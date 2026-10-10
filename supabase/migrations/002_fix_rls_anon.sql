-- ─────────────────────────────────────────────────────────────────────────────
-- Fix Row-Level Security for Desktop Sync & Anon Records
-- Run this in Supabase Dashboard -> SQL Editor -> New Query
-- ─────────────────────────────────────────────────────────────────────────────

-- 1. Make user_id nullable so local desktop dictations can be saved before/without auth
ALTER TABLE transcriptions ALTER COLUMN user_id DROP NOT NULL;

-- 2. Drop the restrictive old policy
DROP POLICY IF EXISTS "users manage own transcriptions" ON transcriptions;

-- 3. Allow signed-in users to view, update, delete their own transcriptions
CREATE POLICY "users manage own transcriptions"
    ON transcriptions FOR ALL
    USING (auth.uid() = user_id);

-- 4. Allow desktop agent (anon key) to insert transcriptions safely
CREATE POLICY "allow desktop insert transcriptions"
    ON transcriptions FOR INSERT
    WITH CHECK (auth.uid() = user_id OR user_id IS NULL OR auth.uid() IS NULL);

-- 5. Allow reading transcriptions that belong to the user or are unassigned
CREATE POLICY "allow desktop select transcriptions"
    ON transcriptions FOR SELECT
    USING (auth.uid() = user_id OR user_id IS NULL);

-- 6. Allow deleting transcriptions (either user's own or unassigned/anon)
CREATE POLICY "allow desktop delete transcriptions"
    ON transcriptions FOR DELETE
    USING (auth.uid() = user_id OR user_id IS NULL OR auth.uid() IS NULL);

-- 7. Enable instant Realtime broadcasts for Web and Desktop clients
ALTER PUBLICATION supabase_realtime ADD TABLE transcriptions;
