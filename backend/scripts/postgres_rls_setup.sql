-- BriefReady PostgreSQL Tenant Isolation & Row-Level Security (RLS) Setup
-- STAGING / PRODUCTION DEPLOYMENT SCRIPT — DO NOT RUN UNTESTED ON OWNER ROLE.
-- Requires a non-owner application database role (`briefready_app`) with NOBYPASSRLS.

BEGIN;

-- 1. Create restricted non-owner application role if it does not exist
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'briefready_app') THEN
        CREATE ROLE briefready_app LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END $$;

GRANT USAGE ON SCHEMA public TO briefready_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO briefready_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO briefready_app;

-- 2. Enable and enforce Row Level Security on project-scoped tenant tables
ALTER TABLE projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE requirements ENABLE ROW LEVEL SECURITY;
ALTER TABLE clarification_questions ENABLE ROW LEVEL SECURITY;
ALTER TABLE brief_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE brief_approvals ENABLE ROW LEVEL SECURITY;
ALTER TABLE tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_messages ENABLE ROW LEVEL SECURITY;

-- Drop & recreate policies idempotently
DROP POLICY IF EXISTS briefready_projects_member_policy ON projects;
CREATE POLICY briefready_projects_member_policy ON projects
    USING (
        EXISTS (
            SELECT 1 FROM project_members pm
            WHERE pm.project_id = projects.id
              AND pm.user_id = current_setting('app.current_user_id', true)
        )
    );

DROP POLICY IF EXISTS briefready_members_self_policy ON project_members;
CREATE POLICY briefready_members_self_policy ON project_members
    USING (
        user_id = current_setting('app.current_user_id', true)
        OR EXISTS (
            SELECT 1 FROM project_members pm
            WHERE pm.project_id = project_members.project_id
              AND pm.user_id = current_setting('app.current_user_id', true)
        )
    );

-- Shared template policy across project child tables
DO $$
DECLARE
    tbl text;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'project_sources',
        'requirements',
        'clarification_questions',
        'brief_versions',
        'brief_approvals',
        'tasks',
        'project_messages'
    ] LOOP
        EXECUTE format('DROP POLICY IF EXISTS briefready_tenant_isolation ON %I', tbl);
        EXECUTE format(
            'CREATE POLICY briefready_tenant_isolation ON %I USING (
                EXISTS (
                    SELECT 1 FROM project_members pm
                    WHERE pm.project_id = %I.project_id
                      AND pm.user_id = current_setting(''app.current_user_id'', true)
                )
            )',
            tbl, tbl
        );
    END LOOP;
END $$;

COMMIT;
