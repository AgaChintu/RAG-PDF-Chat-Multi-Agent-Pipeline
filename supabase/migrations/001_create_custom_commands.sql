-- Migration: 001_create_custom_commands.sql
-- Purpose: Cloud persistence for Custom Slash Commands with Supabase Auth ownership & RLS.
-- Safe to run on an existing Supabase project: creates only `public.custom_commands` and helpers.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Create `public.custom_commands` table
CREATE TABLE IF NOT EXISTS public.custom_commands (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE DEFAULT auth.uid(),
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    instructions TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Custom',
    configuration JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_favorite BOOLEAN NOT NULL DEFAULT false,
    is_builtin BOOLEAN NOT NULL DEFAULT false,
    action_type TEXT NOT NULL DEFAULT 'prompt',
    usage_count INTEGER NOT NULL DEFAULT 0,
    last_used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- Validation & integrity constraints
    CONSTRAINT chk_custom_commands_name_format
        CHECK (name ~ '^/[a-z0-9]+(?:-[a-z0-9]+)*$' AND char_length(name) BETWEEN 2 AND 48),
    CONSTRAINT chk_custom_commands_name_reserved
        CHECK (name NOT IN ('/new', '/manage')),
    CONSTRAINT chk_custom_commands_description_len
        CHECK (char_length(trim(description)) BETWEEN 3 AND 280),
    CONSTRAINT chk_custom_commands_instructions_len
        CHECK (char_length(trim(instructions)) BETWEEN 5 AND 8000),
    CONSTRAINT chk_custom_commands_category
        CHECK (category IN (
            'General',
            'RAG',
            'Document Analysis',
            'Programming',
            'Research',
            'Writing',
            'Data Analysis',
            'Education',
            'Custom'
        )),
    CONSTRAINT chk_custom_commands_action_type
        CHECK (action_type IN ('prompt', 'export_chat')),
    CONSTRAINT chk_custom_commands_usage_non_negative
        CHECK (usage_count >= 0),
    CONSTRAINT uq_custom_commands_user_name UNIQUE (user_id, name)
);

-- 2. Performance indexes
CREATE INDEX IF NOT EXISTS idx_custom_commands_user_id
    ON public.custom_commands (user_id);

CREATE INDEX IF NOT EXISTS idx_custom_commands_user_name
    ON public.custom_commands (user_id, name);

CREATE INDEX IF NOT EXISTS idx_custom_commands_user_category
    ON public.custom_commands (user_id, category);

CREATE INDEX IF NOT EXISTS idx_custom_commands_user_favorite_usage
    ON public.custom_commands (user_id, is_favorite DESC, usage_count DESC);

-- 3. Automatic `updated_at` timestamp trigger
CREATE OR REPLACE FUNCTION public.set_custom_commands_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_custom_commands_updated_at ON public.custom_commands;
CREATE TRIGGER trg_custom_commands_updated_at
    BEFORE UPDATE ON public.custom_commands
    FOR EACH ROW
    EXECUTE FUNCTION public.set_custom_commands_updated_at();

-- 4. Enable Row Level Security (RLS)
ALTER TABLE public.custom_commands ENABLE ROW LEVEL SECURITY;

-- 5. Strict owner-only RLS policies (never trust client-supplied user_id)
DROP POLICY IF EXISTS "custom_commands_select_own" ON public.custom_commands;
CREATE POLICY "custom_commands_select_own"
    ON public.custom_commands
    FOR SELECT
    TO authenticated
    USING (auth.uid() = user_id);

DROP POLICY IF EXISTS "custom_commands_insert_own" ON public.custom_commands;
CREATE POLICY "custom_commands_insert_own"
    ON public.custom_commands
    FOR INSERT
    TO authenticated
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS "custom_commands_update_own" ON public.custom_commands;
CREATE POLICY "custom_commands_update_own"
    ON public.custom_commands
    FOR UPDATE
    TO authenticated
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS "custom_commands_delete_own" ON public.custom_commands;
CREATE POLICY "custom_commands_delete_own"
    ON public.custom_commands
    FOR DELETE
    TO authenticated
    USING (auth.uid() = user_id);
