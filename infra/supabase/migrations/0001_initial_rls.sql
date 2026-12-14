-- RepoIntel Supabase PostgreSQL Schema & Row Level Security (RLS)
-- NOTE: Supabase service_role connections bypass RLS. Backend services using
-- service_role MUST enforce AuthorizationService.require_permission() unconditionally.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TABLE IF NOT EXISTS public.profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.workspaces (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    owner_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_workspaces_owner ON public.workspaces(owner_id);

CREATE TABLE IF NOT EXISTS public.workspace_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('OWNER', 'ADMIN', 'DEVELOPER', 'VIEWER')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_workspace_members_user ON public.workspace_members(user_id);

CREATE TABLE IF NOT EXISTS public.repositories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN ('git', 'upload')),
    storage_location TEXT NOT NULL,
    indexing_status TEXT NOT NULL DEFAULT 'queued',
    created_by UUID NOT NULL REFERENCES public.profiles(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_repositories_workspace ON public.repositories(workspace_id);

CREATE TABLE IF NOT EXISTS public.investigations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
    repository_id UUID NOT NULL REFERENCES public.repositories(id) ON DELETE CASCADE,
    created_by UUID NOT NULL REFERENCES public.profiles(id),
    task_type TEXT NOT NULL CHECK (task_type IN ('ask', 'review')),
    status TEXT NOT NULL DEFAULT 'queued',
    result JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_investigations_workspace ON public.investigations(workspace_id);
CREATE INDEX IF NOT EXISTS idx_investigations_repo ON public.investigations(repository_id);

CREATE TABLE IF NOT EXISTS public.indexing_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
    repository_id UUID NOT NULL REFERENCES public.repositories(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'queued',
    progress INT NOT NULL DEFAULT 0 CHECK (progress >= 0 AND progress <= 100),
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_indexing_jobs_workspace ON public.indexing_jobs(workspace_id);

CREATE TABLE IF NOT EXISTS public.audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES public.workspaces(id) ON DELETE CASCADE,
    actor_id UUID NOT NULL,
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT NOT NULL DEFAULT '',
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_audit_logs_workspace ON public.audit_logs(workspace_id, created_at DESC);

-- Helper functions evaluated under caller JWT context (auth.uid())
CREATE OR REPLACE FUNCTION public.is_workspace_member(ws_id UUID)
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.workspace_members
        WHERE workspace_id = ws_id AND user_id = auth.uid()
    );
$$;

CREATE OR REPLACE FUNCTION public.has_workspace_role(ws_id UUID, allowed_roles TEXT[])
RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.workspace_members
        WHERE workspace_id = ws_id AND user_id = auth.uid() AND role = ANY(allowed_roles)
    );
$$;

ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.workspace_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.repositories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.investigations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.indexing_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;

-- Profiles: users can read/update only their own profile
CREATE POLICY profiles_self_select ON public.profiles FOR SELECT USING (id = auth.uid());
CREATE POLICY profiles_self_update ON public.profiles FOR UPDATE USING (id = auth.uid());

-- Workspaces: members read; owner/admin update; owner delete
CREATE POLICY workspaces_member_select ON public.workspaces FOR SELECT
    USING (public.is_workspace_member(id));
CREATE POLICY workspaces_owner_insert ON public.workspaces FOR INSERT
    WITH CHECK (owner_id = auth.uid());
CREATE POLICY workspaces_admin_update ON public.workspaces FOR UPDATE
    USING (public.has_workspace_role(id, ARRAY['OWNER', 'ADMIN']));
CREATE POLICY workspaces_owner_delete ON public.workspaces FOR DELETE
    USING (public.has_workspace_role(id, ARRAY['OWNER']));

-- Workspace Members: members view; owner/admin manage
CREATE POLICY members_select ON public.workspace_members FOR SELECT
    USING (public.is_workspace_member(workspace_id));
CREATE POLICY members_manage ON public.workspace_members FOR ALL
    USING (public.has_workspace_role(workspace_id, ARRAY['OWNER', 'ADMIN']))
    WITH CHECK (public.has_workspace_role(workspace_id, ARRAY['OWNER', 'ADMIN']));

-- Repositories: all members read; OWNER/ADMIN/DEVELOPER write; OWNER/ADMIN delete
CREATE POLICY repos_select ON public.repositories FOR SELECT
    USING (public.is_workspace_member(workspace_id));
CREATE POLICY repos_insert ON public.repositories FOR INSERT
    WITH CHECK (public.has_workspace_role(workspace_id, ARRAY['OWNER', 'ADMIN', 'DEVELOPER']));
CREATE POLICY repos_update ON public.repositories FOR UPDATE
    USING (public.has_workspace_role(workspace_id, ARRAY['OWNER', 'ADMIN', 'DEVELOPER']));
CREATE POLICY repos_delete ON public.repositories FOR DELETE
    USING (public.has_workspace_role(workspace_id, ARRAY['OWNER', 'ADMIN']));

-- Investigations: all members read; OWNER/ADMIN/DEVELOPER create
CREATE POLICY investigations_select ON public.investigations FOR SELECT
    USING (public.is_workspace_member(workspace_id));
CREATE POLICY investigations_insert ON public.investigations FOR INSERT
    WITH CHECK (public.has_workspace_role(workspace_id, ARRAY['OWNER', 'ADMIN', 'DEVELOPER']));

-- Indexing Jobs: all members read; OWNER/ADMIN/DEVELOPER manage
CREATE POLICY jobs_select ON public.indexing_jobs FOR SELECT
    USING (public.is_workspace_member(workspace_id));
CREATE POLICY jobs_manage ON public.indexing_jobs FOR ALL
    USING (public.has_workspace_role(workspace_id, ARRAY['OWNER', 'ADMIN', 'DEVELOPER']));

-- Audit Logs: append-only for ordinary users (no UPDATE or DELETE policies)
CREATE POLICY audit_select ON public.audit_logs FOR SELECT
    USING (public.has_workspace_role(workspace_id, ARRAY['OWNER', 'ADMIN']));
CREATE POLICY audit_insert ON public.audit_logs FOR INSERT
    WITH CHECK (public.is_workspace_member(workspace_id) AND actor_id = auth.uid());
