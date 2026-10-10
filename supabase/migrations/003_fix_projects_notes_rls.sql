-- ─────────────────────────────────────────────────────────────────────────────
-- 003_fix_projects_notes_rls.sql
-- Allow projects and notes to be managed cleanly by signed-in users or guest users
-- Run in Supabase SQL Editor
-- ─────────────────────────────────────────────────────────────────────────────

-- 1. Projects: make user_id nullable for local/guest workspaces
ALTER TABLE projects ALTER COLUMN user_id DROP NOT NULL;

DROP POLICY IF EXISTS "users manage own projects" ON projects;
CREATE POLICY "users manage own projects"
    ON projects FOR ALL
    USING (auth.uid() = user_id OR user_id IS NULL OR auth.uid() IS NULL);

-- 2. Notes: make user_id nullable for local/guest notes
ALTER TABLE notes ALTER COLUMN user_id DROP NOT NULL;

DROP POLICY IF EXISTS "users manage own notes" ON notes;
CREATE POLICY "users manage own notes"
    ON notes FOR ALL
    USING (auth.uid() = user_id OR user_id IS NULL OR auth.uid() IS NULL);

-- 3. Add realtime for projects and notes
ALTER PUBLICATION supabase_realtime ADD TABLE projects;
ALTER PUBLICATION supabase_realtime ADD TABLE notes;
