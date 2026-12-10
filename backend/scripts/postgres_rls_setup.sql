-- BriefReady V9 — PostgreSQL Tenant-Isolation Plan & Executable RLS Script
-- IMPORTANT: Test on staging PostgreSQL FIRST using a dedicated non-owner NOBYPASSRLS role.
-- Do NOT alter production Neon database ownership/permissions without explicit approval.

-- 1. Provision restricted non-owner application runtime role (MUST NOT own tables or carry BYPASSRLS)
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'briefready_app_user') THEN
    CREATE ROLE briefready_app_user LOGIN PASSWORD 'CHANGE_ME_STRONG_32BYTE_SECRET' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
  END IF;
END $$;

GRANT USAGE ON SCHEMA public TO briefready_app_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO briefready_app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO briefready_app_user;

-- 2. Enable AND FORCE Row Level Security across all project-scoped tenant tables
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

-- 3. Membership-bound policies relying on transaction-local `app.current_user_id`
CREATE POLICY project_member_read_write ON projects
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = projects.id AND pm.user_id = current_setting('app.current_user_id', true)
  ));

CREATE POLICY source_visibility_policy ON source_documents
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = source_documents.project_id
      AND pm.user_id = current_setting('app.current_user_id', true)
      AND (source_documents.visibility = 'shared' OR pm.role = 'freelancer')
  ));

CREATE POLICY briefdna_node_visibility_policy ON graph_nodes
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = graph_nodes.project_id
      AND pm.user_id = current_setting('app.current_user_id', true)
      AND (graph_nodes.visibility = 'shared' OR pm.role = 'freelancer')
  ));

CREATE POLICY briefdna_edge_visibility_policy ON graph_edges
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = graph_edges.project_id
      AND pm.user_id = current_setting('app.current_user_id', true)
      AND (graph_edges.visibility = 'shared' OR pm.role = 'freelancer')
  ));

CREATE POLICY perspective_privacy_policy ON perspective_submissions
  USING (EXISTS (
    SELECT 1 FROM project_members pm
    WHERE pm.project_id = perspective_submissions.project_id
      AND pm.user_id = current_setting('app.current_user_id', true)
      AND (perspective_submissions.user_id = pm.user_id OR perspective_submissions.status = 'submitted')
  ));
