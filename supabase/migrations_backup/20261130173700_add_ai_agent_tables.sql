/*
  Persist AI trip-planning conversations and draft plans. Saving a plan uses
  one database function so trip changes and itinerary replacement are atomic.
*/

CREATE TABLE IF NOT EXISTS ai_chat_sessions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  trip_id uuid REFERENCES trips(id) ON DELETE SET NULL,
  title text NOT NULL DEFAULT 'New trip plan',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ai_chat_messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id uuid NOT NULL REFERENCES ai_chat_sessions(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  role text NOT NULL CHECK (role IN ('user', 'assistant')),
  content text NOT NULL,
  suggestions jsonb NOT NULL DEFAULT '[]'::jsonb
    CHECK (jsonb_typeof(suggestions) = 'array'),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ai_trip_plans (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id uuid NOT NULL REFERENCES ai_chat_sessions(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  trip_id uuid REFERENCES trips(id) ON DELETE SET NULL,
  saved_trip_id uuid REFERENCES trips(id) ON DELETE SET NULL,
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'saved')),
  plan jsonb NOT NULL CHECK (jsonb_typeof(plan) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ai_chat_sessions_user_updated_idx
  ON ai_chat_sessions (user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS ai_chat_messages_session_created_idx
  ON ai_chat_messages (session_id, created_at);
CREATE INDEX IF NOT EXISTS ai_trip_plans_session_created_idx
  ON ai_trip_plans (session_id, created_at DESC);

DROP TRIGGER IF EXISTS ai_chat_sessions_set_updated_at ON ai_chat_sessions;
CREATE TRIGGER ai_chat_sessions_set_updated_at
BEFORE UPDATE ON ai_chat_sessions
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS ai_trip_plans_set_updated_at ON ai_trip_plans;
CREATE TRIGGER ai_trip_plans_set_updated_at
BEFORE UPDATE ON ai_trip_plans
FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE OR REPLACE FUNCTION touch_ai_chat_session_from_message()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  UPDATE ai_chat_sessions SET updated_at = now() WHERE id = NEW.session_id;
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS ai_chat_messages_touch_session ON ai_chat_messages;
CREATE TRIGGER ai_chat_messages_touch_session
AFTER INSERT ON ai_chat_messages
FOR EACH ROW EXECUTE FUNCTION touch_ai_chat_session_from_message();

ALTER TABLE ai_chat_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_chat_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_trip_plans ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Users can manage own AI chat sessions" ON ai_chat_sessions;
CREATE POLICY "Users can manage own AI chat sessions"
ON ai_chat_sessions FOR ALL
TO authenticated
USING (auth.uid() = user_id)
WITH CHECK (
  auth.uid() = user_id
  AND (
    trip_id IS NULL
    OR EXISTS (SELECT 1 FROM trips WHERE trips.id = trip_id AND trips.user_id = auth.uid())
  )
);

DROP POLICY IF EXISTS "Users can manage own AI chat messages" ON ai_chat_messages;
CREATE POLICY "Users can manage own AI chat messages"
ON ai_chat_messages FOR ALL
TO authenticated
USING (
  auth.uid() = user_id
  AND EXISTS (
    SELECT 1 FROM ai_chat_sessions
    WHERE ai_chat_sessions.id = ai_chat_messages.session_id
      AND ai_chat_sessions.user_id = auth.uid()
  )
)
WITH CHECK (
  auth.uid() = user_id
  AND EXISTS (
    SELECT 1 FROM ai_chat_sessions
    WHERE ai_chat_sessions.id = ai_chat_messages.session_id
      AND ai_chat_sessions.user_id = auth.uid()
  )
);

DROP POLICY IF EXISTS "Users can manage own AI trip plans" ON ai_trip_plans;
CREATE POLICY "Users can manage own AI trip plans"
ON ai_trip_plans FOR ALL
TO authenticated
USING (
  auth.uid() = user_id
  AND EXISTS (
    SELECT 1 FROM ai_chat_sessions
    WHERE ai_chat_sessions.id = ai_trip_plans.session_id
      AND ai_chat_sessions.user_id = auth.uid()
  )
)
WITH CHECK (
  auth.uid() = user_id
  AND EXISTS (
    SELECT 1 FROM ai_chat_sessions
    WHERE ai_chat_sessions.id = ai_trip_plans.session_id
      AND ai_chat_sessions.user_id = auth.uid()
  )
  AND (
    trip_id IS NULL
    OR EXISTS (SELECT 1 FROM trips WHERE trips.id = trip_id AND trips.user_id = auth.uid())
  )
);

REVOKE ALL ON ai_chat_sessions FROM anon;
REVOKE ALL ON ai_chat_messages FROM anon;
REVOKE ALL ON ai_trip_plans FROM anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON ai_chat_sessions TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON ai_chat_messages TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON ai_trip_plans TO authenticated;
GRANT ALL ON ai_chat_sessions TO service_role;
GRANT ALL ON ai_chat_messages TO service_role;
GRANT ALL ON ai_trip_plans TO service_role;

CREATE OR REPLACE FUNCTION save_ai_trip_plan(p_plan_id uuid)
RETURNS uuid
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
  v_plan ai_trip_plans%ROWTYPE;
  v_trip jsonb;
  v_item jsonb;
  v_trip_id uuid;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Authentication required' USING ERRCODE = '42501';
  END IF;

  SELECT * INTO v_plan
  FROM ai_trip_plans
  WHERE id = p_plan_id
    AND user_id = auth.uid()
  FOR UPDATE;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'Trip plan not found' USING ERRCODE = 'P0002';
  END IF;

  IF v_plan.status = 'saved' AND v_plan.saved_trip_id IS NOT NULL THEN
    RETURN v_plan.saved_trip_id;
  END IF;

  v_trip := v_plan.plan->'trip';
  IF v_plan.trip_id IS NULL THEN
    INSERT INTO trips (
      user_id, title, destination, source, start_date, end_date, budget,
      interests, travelers, description, status, cover_image_path
    )
    VALUES (
      auth.uid(),
      v_trip->>'title',
      v_trip->>'destination',
      v_trip->>'source',
      (v_trip->>'start_date')::date,
      (v_trip->>'end_date')::date,
      NULLIF(v_trip->>'budget', '')::numeric,
      ARRAY(SELECT jsonb_array_elements_text(COALESCE(v_trip->'interests', '[]'::jsonb))),
      COALESCE(NULLIF(v_trip->>'travelers', '')::integer, 1),
      v_trip->>'description',
      COALESCE(v_trip->>'status', 'Planning'),
      v_trip->>'cover_image_path'
    )
    RETURNING id INTO v_trip_id;
  ELSE
    UPDATE trips
    SET title = v_trip->>'title',
        destination = v_trip->>'destination',
        source = v_trip->>'source',
        start_date = (v_trip->>'start_date')::date,
        end_date = (v_trip->>'end_date')::date,
        budget = NULLIF(v_trip->>'budget', '')::numeric,
        interests = ARRAY(SELECT jsonb_array_elements_text(COALESCE(v_trip->'interests', '[]'::jsonb))),
        travelers = COALESCE(NULLIF(v_trip->>'travelers', '')::integer, 1),
        description = v_trip->>'description',
        status = COALESCE(v_trip->>'status', status),
        cover_image_path = v_trip->>'cover_image_path'
    WHERE id = v_plan.trip_id
      AND user_id = auth.uid()
    RETURNING id INTO v_trip_id;

    IF v_trip_id IS NULL THEN
      RAISE EXCEPTION 'Trip not found' USING ERRCODE = 'P0002';
    END IF;

    DELETE FROM trip_itinerary_items WHERE trip_id = v_trip_id;
  END IF;

  FOR v_item IN SELECT value FROM jsonb_array_elements(v_plan.plan->'itinerary')
  LOOP
    INSERT INTO trip_itinerary_items (
      trip_id, day_number, title, category, start_time, description, metadata
    )
    VALUES (
      v_trip_id,
      (v_item->>'day_number')::integer,
      v_item->>'title',
      v_item->>'category',
      v_item->>'start_time',
      v_item->>'description',
      NULLIF(v_item->'metadata', 'null'::jsonb)
    );
  END LOOP;

  UPDATE ai_trip_plans
  SET status = 'saved', saved_trip_id = v_trip_id, updated_at = now()
  WHERE id = v_plan.id;

  RETURN v_trip_id;
END;
$$;

REVOKE ALL ON FUNCTION save_ai_trip_plan(uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION save_ai_trip_plan(uuid) TO authenticated;
