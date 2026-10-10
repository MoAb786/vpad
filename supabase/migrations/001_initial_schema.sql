-- ─────────────────────────────────────────────────────────────────────────────
-- Vpad initial schema
-- Run in Supabase SQL Editor or: supabase db push
-- ─────────────────────────────────────────────────────────────────────────────

-- profiles (extends auth.users)
CREATE TABLE IF NOT EXISTS profiles (
    id          UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    username    TEXT,
    avatar_url  TEXT,
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE profiles ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users manage own profile"
    ON profiles FOR ALL USING (auth.uid() = id);

-- devices
CREATE TABLE IF NOT EXISTS devices (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    name        TEXT,
    platform    TEXT,   -- 'linux' | 'android' | 'windows' | 'ios' | 'macos'
    created_at  TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE devices ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users manage own devices"
    ON devices FOR ALL USING (auth.uid() = user_id);

-- projects
CREATE TABLE IF NOT EXISTS projects (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE projects ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users manage own projects"
    ON projects FOR ALL USING (auth.uid() = user_id);

-- notes
CREATE TABLE IF NOT EXISTS notes (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    project_id  UUID REFERENCES projects(id) ON DELETE SET NULL,
    title       TEXT,
    body        TEXT,
    created_at  TIMESTAMPTZ DEFAULT NOW(),
    updated_at  TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE notes ENABLE ROW LEVEL SECURITY;
CREATE POLICY "users manage own notes"
    ON notes FOR ALL USING (auth.uid() = user_id);

-- transcriptions (primary data model)
CREATE TABLE IF NOT EXISTS transcriptions (
    id               UUID PRIMARY KEY,          -- generated client-side for idempotency
    user_id          UUID REFERENCES auth.users(id) ON DELETE CASCADE, -- nullable for desktop/anon sync
    project_id       UUID REFERENCES projects(id) ON DELETE SET NULL,
    source_device_id UUID REFERENCES devices(id) ON DELETE SET NULL,
    text             TEXT NOT NULL,
    language         TEXT,
    processing_mode  TEXT DEFAULT 'local',      -- 'local' | 'ai-cleaned'
    created_at       TIMESTAMPTZ NOT NULL,
    updated_at       TIMESTAMPTZ NOT NULL
);
ALTER TABLE transcriptions ENABLE ROW LEVEL SECURITY;

CREATE POLICY "users manage own transcriptions"
    ON transcriptions FOR ALL USING (auth.uid() = user_id);

CREATE POLICY "allow desktop insert transcriptions"
    ON transcriptions FOR INSERT
    WITH CHECK (auth.uid() = user_id OR user_id IS NULL OR auth.uid() IS NULL);

CREATE POLICY "allow desktop select transcriptions"
    ON transcriptions FOR SELECT
    USING (auth.uid() = user_id OR user_id IS NULL);

CREATE POLICY "allow desktop delete transcriptions"
    ON transcriptions FOR DELETE
    USING (auth.uid() = user_id OR user_id IS NULL OR auth.uid() IS NULL);

CREATE INDEX IF NOT EXISTS idx_transcriptions_user_created
    ON transcriptions(user_id, created_at DESC);
