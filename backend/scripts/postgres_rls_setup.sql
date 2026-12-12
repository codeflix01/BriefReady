-- BriefReady V9 — PostgreSQL Tenant-Isolation Plan & Executable RLS Script
-- IMPORTANT: Test on an isolated PostgreSQL STAGING branch FIRST using the restricted non-owner role.
-- Do NOT execute directly against production Neon without staging verification and explicit authorization.

-- 1. Provision restricted non-owner application runtime role (MUST NOT own tables or carry BYPASSRLS)
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'briefready_app_user') THEN
    CREATE ROLE briefready_app_user LOGIN PASSWORD 'CHANGE_ME_STRONG_32BYTE_SECRET' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
  END IF;
END $$;

GRANT USAGE ON SCHEMA public TO briefready_app_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO briefready_app_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO briefready_app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO briefready_app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO briefready_app_user;

-- 2. Enable AND FORCE Row Level Security across all 14 project-scoped tenant tables
ALTER TABLE projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE projects FORCE ROW LEVEL SECURITY;

ALTER TABLE project_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_members FORCE ROW LEVEL SECURITY;

ALTER TABLE source_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE source_documents FORCE ROW LEVEL SECURITY;

ALTER TABLE requirements ENABLE ROW LEVEL SECURITY;
ALTER TABLE requirements FORCE ROW LEVEL SECURITY;

ALTER TABLE brief_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE brief_versions FORCE ROW LEVEL SECURITY;

ALTER TABLE perspective_submissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE perspective_submissions FORCE ROW LEVEL SECURITY;

ALTER TABLE graph_nodes ENABLE ROW LEVEL SECURITY;
ALTER TABLE graph_nodes FORCE ROW LEVEL SECURITY;

ALTER TABLE graph_edges ENABLE ROW LEVEL SECURITY;
ALTER TABLE graph_edges FORCE ROW LEVEL SECURITY;

ALTER TABLE scope_simulations ENABLE ROW LEVEL SECURITY;
ALTER TABLE scope_simulations FORCE ROW LEVEL SECURITY;

ALTER TABLE acceptance_criteria ENABLE ROW LEVEL SECURITY;
ALTER TABLE acceptance_criteria FORCE ROW LEVEL SECURITY;

ALTER TABLE delivery_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE delivery_evidence FORCE ROW LEVEL SECURITY;

ALTER TABLE verification_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE verification_runs FORCE ROW LEVEL SECURITY;

ALTER TABLE acceptance_waivers ENABLE ROW LEVEL SECURITY;
ALTER TABLE acceptance_waivers FORCE ROW LEVEL SECURITY;

ALTER TABLE project_acceptances ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_acceptances FORCE ROW LEVEL SECURITY;

-- 3. Complete membership-bound policies for EVERY table where RLS is enabled
-- Uses transaction-local `app.current_user_id` (populated by `set_pg_tenant_context(db, user.id)`).

DROP POLICY IF EXISTS projects_select_member ON projects;
CREATE POLICY projects_select_member ON projects FOR SELECT
  USING (
    created_by_id = NULLIF(current_setting('app.current_user_id', true), '')
    OR EXISTS (
      SELECT 1 FROM project_members pm
      WHERE pm.project_id = projects.id
        AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
    )
  );

DROP POLICY IF EXISTS projects_insert_creator ON projects;
CREATE POLICY projects_insert_creator ON projects FOR INSERT
  WITH CHECK (created_by_id = NULLIF(current_setting('app.current_user_id', true), ''));

DROP POLICY IF EXISTS projects_update_delete_member ON projects;
CREATE POLICY projects_update_delete_member ON projects FOR UPDATE
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = projects.id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ));

DROP POLICY IF EXISTS project_members_tenant_policy ON project_members;
CREATE POLICY project_members_tenant_policy ON project_members
  USING (
    user_id = NULLIF(current_setting('app.current_user_id', true), '')
    OR EXISTS (
      SELECT 1 FROM project_members pm2
      WHERE pm2.project_id = project_members.project_id
        AND pm2.user_id = NULLIF(current_setting('app.current_user_id', true), '')
    )
  )
  WITH CHECK (
    user_id = NULLIF(current_setting('app.current_user_id', true), '')
    OR EXISTS (
      SELECT 1 FROM projects p
      WHERE p.id = project_members.project_id
        AND p.created_by_id = NULLIF(current_setting('app.current_user_id', true), '')
    )
  );

DROP POLICY IF EXISTS source_visibility_policy ON source_documents;
CREATE POLICY source_visibility_policy ON source_documents
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = source_documents.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
      AND (source_documents.visibility = 'shared' OR pm.role = 'freelancer')
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = source_documents.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ));

DROP POLICY IF EXISTS requirements_member_policy ON requirements;
CREATE POLICY requirements_member_policy ON requirements
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = requirements.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = requirements.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ));

DROP POLICY IF EXISTS brief_versions_member_policy ON brief_versions;
CREATE POLICY brief_versions_member_policy ON brief_versions
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = brief_versions.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = brief_versions.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ));

DROP POLICY IF EXISTS perspective_privacy_policy ON perspective_submissions;
CREATE POLICY perspective_privacy_policy ON perspective_submissions
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = perspective_submissions.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
      AND (perspective_submissions.user_id = pm.user_id OR perspective_submissions.status = 'submitted')
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = perspective_submissions.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
      AND perspective_submissions.user_id = pm.user_id
  ));

DROP POLICY IF EXISTS briefdna_node_visibility_policy ON graph_nodes;
CREATE POLICY briefdna_node_visibility_policy ON graph_nodes
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = graph_nodes.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
      AND (graph_nodes.visibility = 'shared' OR pm.role = 'freelancer')
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = graph_nodes.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ));

DROP POLICY IF EXISTS briefdna_edge_visibility_policy ON graph_edges;
CREATE POLICY briefdna_edge_visibility_policy ON graph_edges
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = graph_edges.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
      AND (graph_edges.visibility = 'shared' OR pm.role = 'freelancer')
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = graph_edges.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ));

DROP POLICY IF EXISTS scope_simulations_member_policy ON scope_simulations;
CREATE POLICY scope_simulations_member_policy ON scope_simulations
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = scope_simulations.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = scope_simulations.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ));

DROP POLICY IF EXISTS acceptance_criteria_member_policy ON acceptance_criteria;
CREATE POLICY acceptance_criteria_member_policy ON acceptance_criteria
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = acceptance_criteria.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = acceptance_criteria.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ));

DROP POLICY IF EXISTS delivery_evidence_member_policy ON delivery_evidence;
CREATE POLICY delivery_evidence_member_policy ON delivery_evidence
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = delivery_evidence.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = delivery_evidence.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ));

DROP POLICY IF EXISTS verification_runs_member_policy ON verification_runs;
CREATE POLICY verification_runs_member_policy ON verification_runs
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = verification_runs.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = verification_runs.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ));

DROP POLICY IF EXISTS acceptance_waivers_member_policy ON acceptance_waivers;
CREATE POLICY acceptance_waivers_member_policy ON acceptance_waivers
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = acceptance_waivers.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = acceptance_waivers.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ));

DROP POLICY IF EXISTS project_acceptances_member_policy ON project_acceptances;
CREATE POLICY project_acceptances_member_policy ON project_acceptances
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = project_acceptances.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = project_acceptances.project_id
      AND pm.user_id = NULLIF(current_setting('app.current_user_id', true), '')
  ));

-- NOTE: Staging testing checklist before enabling on production:
--   Test invitation acceptance (customer not yet in project_members when resolving token),
--   user registration/login, background tasks running outside HTTP request context,
--   and PgBouncer/Neon transaction-pooling reset guarantees for `set_config(..., true)`.
