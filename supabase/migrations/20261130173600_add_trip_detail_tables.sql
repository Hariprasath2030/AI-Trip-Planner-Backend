/*
  Add the child records used by the trip-detail screen:
  categorized bookings, packing checklist entries, and photo references.
  Every row is scoped to its parent trip with authenticated-user RLS.
*/

CREATE TABLE IF NOT EXISTS trip_bookings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  trip_id uuid NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
  category text NOT NULL CHECK (category IN ('flight', 'car_rental', 'hotel', 'extra')),
  title text NOT NULL,
  provider_name text,
  confirmation_code text,
  starts_at timestamptz,
  ends_at timestamptz,
  location text,
  details jsonb NOT NULL DEFAULT '{}'::jsonb,
  notes text,
  sort_order integer NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS trip_packing_items (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  trip_id uuid NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
  item text NOT NULL,
  category text NOT NULL DEFAULT 'Other',
  quantity integer NOT NULL DEFAULT 1 CHECK (quantity > 0),
  is_packed boolean NOT NULL DEFAULT false,
  sort_order integer NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
  notes text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS trip_photos (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  trip_id uuid NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
  image_url text NOT NULL,
  caption text,
  taken_at timestamptz,
  sort_order integer NOT NULL DEFAULT 0 CHECK (sort_order >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS trip_bookings_trip_order_idx
  ON trip_bookings (trip_id, sort_order, created_at);
CREATE INDEX IF NOT EXISTS trip_bookings_trip_category_idx
  ON trip_bookings (trip_id, category);
CREATE INDEX IF NOT EXISTS trip_packing_items_trip_order_idx
  ON trip_packing_items (trip_id, sort_order, created_at);
CREATE INDEX IF NOT EXISTS trip_photos_trip_order_idx
  ON trip_photos (trip_id, sort_order, created_at);

DROP TRIGGER IF EXISTS trip_bookings_set_updated_at ON trip_bookings;
CREATE TRIGGER trip_bookings_set_updated_at
BEFORE UPDATE ON trip_bookings
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trip_packing_items_set_updated_at ON trip_packing_items;
CREATE TRIGGER trip_packing_items_set_updated_at
BEFORE UPDATE ON trip_packing_items
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trip_photos_set_updated_at ON trip_photos;
CREATE TRIGGER trip_photos_set_updated_at
BEFORE UPDATE ON trip_photos
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

ALTER TABLE trip_bookings ENABLE ROW LEVEL SECURITY;
ALTER TABLE trip_packing_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE trip_photos ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Users can manage bookings for own trips" ON trip_bookings;
CREATE POLICY "Users can manage bookings for own trips"
ON trip_bookings FOR ALL
TO authenticated
USING (
  EXISTS (
    SELECT 1 FROM trips
    WHERE trips.id = trip_bookings.trip_id
      AND trips.user_id = auth.uid()
  )
)
WITH CHECK (
  EXISTS (
    SELECT 1 FROM trips
    WHERE trips.id = trip_bookings.trip_id
      AND trips.user_id = auth.uid()
  )
);

DROP POLICY IF EXISTS "Users can manage packing items for own trips" ON trip_packing_items;
CREATE POLICY "Users can manage packing items for own trips"
ON trip_packing_items FOR ALL
TO authenticated
USING (
  EXISTS (
    SELECT 1 FROM trips
    WHERE trips.id = trip_packing_items.trip_id
      AND trips.user_id = auth.uid()
  )
)
WITH CHECK (
  EXISTS (
    SELECT 1 FROM trips
    WHERE trips.id = trip_packing_items.trip_id
      AND trips.user_id = auth.uid()
  )
);

DROP POLICY IF EXISTS "Users can manage photos for own trips" ON trip_photos;
CREATE POLICY "Users can manage photos for own trips"
ON trip_photos FOR ALL
TO authenticated
USING (
  EXISTS (
    SELECT 1 FROM trips
    WHERE trips.id = trip_photos.trip_id
      AND trips.user_id = auth.uid()
  )
)
WITH CHECK (
  EXISTS (
    SELECT 1 FROM trips
    WHERE trips.id = trip_photos.trip_id
      AND trips.user_id = auth.uid()
  )
);

REVOKE ALL ON trip_bookings FROM anon;
REVOKE ALL ON trip_packing_items FROM anon;
REVOKE ALL ON trip_photos FROM anon;

GRANT SELECT, INSERT, UPDATE, DELETE ON trip_bookings TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON trip_packing_items TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON trip_photos TO authenticated;
GRANT ALL ON trip_bookings TO service_role;
GRANT ALL ON trip_packing_items TO service_role;
GRANT ALL ON trip_photos TO service_role;
