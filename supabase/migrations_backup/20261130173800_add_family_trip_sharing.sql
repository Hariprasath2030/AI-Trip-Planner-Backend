/*
  Family trip sharing with expiring, single-use-visible invite codes and
  per-section member permissions. Owners remain the trips.user_id.
*/

CREATE TABLE IF NOT EXISTS trip_memberships (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  trip_id uuid NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  can_view_trip boolean NOT NULL DEFAULT true,
  can_edit_trip boolean NOT NULL DEFAULT false,
  can_view_itinerary boolean NOT NULL DEFAULT true,
  can_edit_itinerary boolean NOT NULL DEFAULT false,
  can_view_bookings boolean NOT NULL DEFAULT true,
  can_edit_bookings boolean NOT NULL DEFAULT false,
  can_view_packing boolean NOT NULL DEFAULT true,
  can_edit_packing boolean NOT NULL DEFAULT false,
  can_view_photos boolean NOT NULL DEFAULT true,
  can_edit_photos boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (trip_id, user_id)
);

CREATE TABLE IF NOT EXISTS trip_share_invites (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  trip_id uuid NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
  created_by uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  code_hash text NOT NULL UNIQUE,
  expires_at timestamptz NOT NULL,
  max_uses integer CHECK (max_uses IS NULL OR max_uses > 0),
  uses_count integer NOT NULL DEFAULT 0 CHECK (uses_count >= 0),
  active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS trip_memberships_user_idx
  ON trip_memberships (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS trip_share_invites_trip_active_idx
  ON trip_share_invites (trip_id, active, expires_at);
CREATE UNIQUE INDEX IF NOT EXISTS trip_share_invites_one_active_per_trip_idx
  ON trip_share_invites (trip_id) WHERE active;

DROP TRIGGER IF EXISTS trip_memberships_set_updated_at ON trip_memberships;
CREATE TRIGGER trip_memberships_set_updated_at
BEFORE UPDATE ON trip_memberships
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE OR REPLACE FUNCTION has_trip_permission(
  p_trip_id uuid,
  p_permission text
) RETURNS boolean
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  v_owner_id uuid;
  v_allowed boolean;
BEGIN
  IF auth.uid() IS NULL THEN
    RETURN false;
  END IF;

  SELECT user_id INTO v_owner_id FROM trips WHERE id = p_trip_id;
  IF v_owner_id IS NULL THEN
    RETURN false;
  END IF;
  IF v_owner_id = auth.uid() THEN
    RETURN true;
  END IF;

  SELECT CASE p_permission
    WHEN 'can_view_trip' THEN can_view_trip
    WHEN 'can_edit_trip' THEN can_edit_trip
    WHEN 'can_view_itinerary' THEN can_view_itinerary
    WHEN 'can_edit_itinerary' THEN can_edit_itinerary
    WHEN 'can_view_bookings' THEN can_view_bookings
    WHEN 'can_edit_bookings' THEN can_edit_bookings
    WHEN 'can_view_packing' THEN can_view_packing
    WHEN 'can_edit_packing' THEN can_edit_packing
    WHEN 'can_view_photos' THEN can_view_photos
    WHEN 'can_edit_photos' THEN can_edit_photos
    ELSE false
  END
  INTO v_allowed
  FROM trip_memberships
  WHERE trip_id = p_trip_id AND user_id = auth.uid();

  RETURN COALESCE(v_allowed, false);
END;
$$;

CREATE OR REPLACE FUNCTION users_share_trip(p_other_user_id uuid)
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
  SELECT auth.uid() IS NOT NULL AND EXISTS (
    SELECT 1
    FROM trips t
    WHERE (t.user_id = auth.uid() OR has_trip_permission(t.id, 'can_view_trip'))
      AND (
        t.user_id = p_other_user_id
        OR EXISTS (
          SELECT 1 FROM trip_memberships m
          WHERE m.trip_id = t.id AND m.user_id = p_other_user_id
        )
      )
  );
$$;

CREATE OR REPLACE FUNCTION join_trip_by_code(p_code_hash text)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  v_invite trip_share_invites%ROWTYPE;
  v_membership_id uuid;
BEGIN
  IF auth.uid() IS NULL THEN
    RETURN NULL;
  END IF;

  SELECT * INTO v_invite
  FROM trip_share_invites
  WHERE code_hash = p_code_hash
    AND active
    AND expires_at > now()
    AND (max_uses IS NULL OR uses_count < max_uses)
  FOR UPDATE;

  IF NOT FOUND THEN
    RETURN NULL;
  END IF;
  IF v_invite.created_by = auth.uid() THEN
    RETURN NULL;
  END IF;

  SELECT id INTO v_membership_id
  FROM trip_memberships
  WHERE trip_id = v_invite.trip_id AND user_id = auth.uid();
  IF v_membership_id IS NOT NULL THEN
    RETURN v_invite.trip_id;
  END IF;

  INSERT INTO trip_memberships (trip_id, user_id)
  VALUES (v_invite.trip_id, auth.uid())
  ON CONFLICT (trip_id, user_id) DO NOTHING;

  UPDATE trip_share_invites
  SET uses_count = uses_count + 1
  WHERE id = v_invite.id;

  RETURN v_invite.trip_id;
END;
$$;

REVOKE ALL ON FUNCTION has_trip_permission(uuid, text) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION users_share_trip(uuid) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION join_trip_by_code(text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION has_trip_permission(uuid, text) TO authenticated;
GRANT EXECUTE ON FUNCTION users_share_trip(uuid) TO authenticated;
GRANT EXECUTE ON FUNCTION join_trip_by_code(text) TO authenticated;

ALTER TABLE trip_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE trip_share_invites ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Users can read own profile" ON profiles;
DROP POLICY IF EXISTS "Users can read own or shared-trip profiles" ON profiles;
CREATE POLICY "Users can read own or shared-trip profiles"
ON profiles FOR SELECT
TO authenticated
USING (auth.uid() = id OR users_share_trip(id));

DROP POLICY IF EXISTS "Users can read own trips" ON trips;
DROP POLICY IF EXISTS "Users can update own trips" ON trips;
DROP POLICY IF EXISTS "Users can delete own trips" ON trips;
DROP POLICY IF EXISTS "Users can read trips they can view" ON trips;
DROP POLICY IF EXISTS "Users can update trips they can edit" ON trips;
DROP POLICY IF EXISTS "Owners can delete own trips" ON trips;
CREATE POLICY "Users can read trips they can view"
ON trips FOR SELECT
TO authenticated
USING (has_trip_permission(id, 'can_view_trip'));
CREATE POLICY "Users can update trips they can edit"
ON trips FOR UPDATE
TO authenticated
USING (has_trip_permission(id, 'can_edit_trip'))
WITH CHECK (has_trip_permission(id, 'can_edit_trip'));
CREATE POLICY "Owners can delete own trips"
ON trips FOR DELETE
TO authenticated
USING (auth.uid() = user_id);

DROP POLICY IF EXISTS "Users can read own itinerary items" ON trip_itinerary_items;
DROP POLICY IF EXISTS "Users can insert own itinerary items" ON trip_itinerary_items;
DROP POLICY IF EXISTS "Users can update own itinerary items" ON trip_itinerary_items;
DROP POLICY IF EXISTS "Users can delete own itinerary items" ON trip_itinerary_items;
DROP POLICY IF EXISTS "Users can view permitted itinerary items" ON trip_itinerary_items;
DROP POLICY IF EXISTS "Users can insert permitted itinerary items" ON trip_itinerary_items;
DROP POLICY IF EXISTS "Users can update permitted itinerary items" ON trip_itinerary_items;
DROP POLICY IF EXISTS "Users can delete permitted itinerary items" ON trip_itinerary_items;
CREATE POLICY "Users can view permitted itinerary items"
ON trip_itinerary_items FOR SELECT
TO authenticated
USING (has_trip_permission(trip_id, 'can_view_itinerary'));
CREATE POLICY "Users can insert permitted itinerary items"
ON trip_itinerary_items FOR INSERT
TO authenticated
WITH CHECK (has_trip_permission(trip_id, 'can_edit_itinerary'));
CREATE POLICY "Users can update permitted itinerary items"
ON trip_itinerary_items FOR UPDATE
TO authenticated
USING (has_trip_permission(trip_id, 'can_edit_itinerary'))
WITH CHECK (has_trip_permission(trip_id, 'can_edit_itinerary'));
CREATE POLICY "Users can delete permitted itinerary items"
ON trip_itinerary_items FOR DELETE
TO authenticated
USING (has_trip_permission(trip_id, 'can_edit_itinerary'));

DROP POLICY IF EXISTS "Users can manage bookings for own trips" ON trip_bookings;
DROP POLICY IF EXISTS "Users can view permitted trip bookings" ON trip_bookings;
DROP POLICY IF EXISTS "Users can insert permitted trip bookings" ON trip_bookings;
DROP POLICY IF EXISTS "Users can update permitted trip bookings" ON trip_bookings;
DROP POLICY IF EXISTS "Users can delete permitted trip bookings" ON trip_bookings;
CREATE POLICY "Users can view permitted trip bookings"
ON trip_bookings FOR SELECT TO authenticated
USING (has_trip_permission(trip_id, 'can_view_bookings'));
CREATE POLICY "Users can insert permitted trip bookings"
ON trip_bookings FOR INSERT TO authenticated
WITH CHECK (has_trip_permission(trip_id, 'can_edit_bookings'));
CREATE POLICY "Users can update permitted trip bookings"
ON trip_bookings FOR UPDATE TO authenticated
USING (has_trip_permission(trip_id, 'can_edit_bookings'))
WITH CHECK (has_trip_permission(trip_id, 'can_edit_bookings'));
CREATE POLICY "Users can delete permitted trip bookings"
ON trip_bookings FOR DELETE TO authenticated
USING (has_trip_permission(trip_id, 'can_edit_bookings'));

DROP POLICY IF EXISTS "Users can manage packing items for own trips" ON trip_packing_items;
DROP POLICY IF EXISTS "Users can view permitted packing items" ON trip_packing_items;
DROP POLICY IF EXISTS "Users can insert permitted packing items" ON trip_packing_items;
DROP POLICY IF EXISTS "Users can update permitted packing items" ON trip_packing_items;
DROP POLICY IF EXISTS "Users can delete permitted packing items" ON trip_packing_items;
CREATE POLICY "Users can view permitted packing items"
ON trip_packing_items FOR SELECT TO authenticated
USING (has_trip_permission(trip_id, 'can_view_packing'));
CREATE POLICY "Users can insert permitted packing items"
ON trip_packing_items FOR INSERT TO authenticated
WITH CHECK (has_trip_permission(trip_id, 'can_edit_packing'));
CREATE POLICY "Users can update permitted packing items"
ON trip_packing_items FOR UPDATE TO authenticated
USING (has_trip_permission(trip_id, 'can_edit_packing'))
WITH CHECK (has_trip_permission(trip_id, 'can_edit_packing'));
CREATE POLICY "Users can delete permitted packing items"
ON trip_packing_items FOR DELETE TO authenticated
USING (has_trip_permission(trip_id, 'can_edit_packing'));

DROP POLICY IF EXISTS "Users can manage photos for own trips" ON trip_photos;
DROP POLICY IF EXISTS "Users can view permitted trip photos" ON trip_photos;
DROP POLICY IF EXISTS "Users can insert permitted trip photos" ON trip_photos;
DROP POLICY IF EXISTS "Users can update permitted trip photos" ON trip_photos;
DROP POLICY IF EXISTS "Users can delete permitted trip photos" ON trip_photos;
CREATE POLICY "Users can view permitted trip photos"
ON trip_photos FOR SELECT TO authenticated
USING (has_trip_permission(trip_id, 'can_view_photos'));
CREATE POLICY "Users can insert permitted trip photos"
ON trip_photos FOR INSERT TO authenticated
WITH CHECK (has_trip_permission(trip_id, 'can_edit_photos'));
CREATE POLICY "Users can update permitted trip photos"
ON trip_photos FOR UPDATE TO authenticated
USING (has_trip_permission(trip_id, 'can_edit_photos'))
WITH CHECK (has_trip_permission(trip_id, 'can_edit_photos'));
CREATE POLICY "Users can delete permitted trip photos"
ON trip_photos FOR DELETE TO authenticated
USING (has_trip_permission(trip_id, 'can_edit_photos'));

DROP POLICY IF EXISTS "Users can manage own trip memberships" ON trip_memberships;
DROP POLICY IF EXISTS "Users can view own or owned-trip memberships" ON trip_memberships;
DROP POLICY IF EXISTS "Trip owners can update membership permissions" ON trip_memberships;
DROP POLICY IF EXISTS "Owners or members can delete memberships" ON trip_memberships;
CREATE POLICY "Users can view own or owned-trip memberships"
ON trip_memberships FOR SELECT TO authenticated
USING (
  user_id = auth.uid()
  OR EXISTS (SELECT 1 FROM trips WHERE trips.id = trip_id AND trips.user_id = auth.uid())
);
CREATE POLICY "Trip owners can update membership permissions"
ON trip_memberships FOR UPDATE TO authenticated
USING (
  EXISTS (SELECT 1 FROM trips WHERE trips.id = trip_id AND trips.user_id = auth.uid())
)
WITH CHECK (
  EXISTS (SELECT 1 FROM trips WHERE trips.id = trip_id AND trips.user_id = auth.uid())
);
CREATE POLICY "Owners or members can delete memberships"
ON trip_memberships FOR DELETE TO authenticated
USING (
  user_id = auth.uid()
  OR EXISTS (SELECT 1 FROM trips WHERE trips.id = trip_id AND trips.user_id = auth.uid())
);

DROP POLICY IF EXISTS "Trip owners can manage share invites" ON trip_share_invites;
CREATE POLICY "Trip owners can manage share invites"
ON trip_share_invites FOR ALL TO authenticated
USING (
  created_by = auth.uid()
  AND EXISTS (SELECT 1 FROM trips WHERE trips.id = trip_id AND trips.user_id = auth.uid())
)
WITH CHECK (
  created_by = auth.uid()
  AND EXISTS (SELECT 1 FROM trips WHERE trips.id = trip_id AND trips.user_id = auth.uid())
);

REVOKE ALL ON trip_memberships FROM anon;
REVOKE ALL ON trip_share_invites FROM anon;
GRANT SELECT, UPDATE, DELETE ON trip_memberships TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON trip_share_invites TO authenticated;
GRANT ALL ON trip_memberships TO service_role;
GRANT ALL ON trip_share_invites TO service_role;
