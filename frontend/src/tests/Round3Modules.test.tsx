import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { BriefDNAPanel } from '../components/BriefDNAPanel';
import { ScopeSimulatorPanel } from '../components/ScopeSimulatorPanel';
import { DoneProofPanel } from '../components/DoneProofPanel';
import { SupportingMaterialsPanel } from '../components/SupportingMaterialsPanel';
import { AuthPage } from '../pages/AuthPage';
import { DashboardPage } from '../pages/DashboardPage';
import { InviteAcceptPage } from '../pages/InviteAcceptPage';
import { AuthProvider } from '../context/AuthContext';
import { api } from '../services/api';

describe('Round 3 Modules UI & Failure-State Regression Suite', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders BriefDNAPanel with cross-document conflicts and GraphRAG query results', async () => {
    vi.spyOn(api, 'getBriefDNA').mockResolvedValue({
      project_id: 'p1',
      viewer_role: 'freelancer',
      stats: { total_nodes: 3, total_edges: 2, open_cross_conflicts: 1, nodes_by_type: { requirement: 2, conflict: 1 } },
      nodes: [
        { id: 'n1', node_key: 'req:1', node_type: 'requirement', label: 'REQ-001: Seasonal menu', canonical_key: 'menu', status: 'confirmed', visibility: 'shared', confidence: 0.95 },
      ],
      edges: [],
      cross_conflicts: [
        {
          id: 'c1',
          title: 'SRC-001 vs SRC-002: Deadline conflict',
          conflict_type: 'cross_source_contradiction',
          severity: 'high',
          statement_a: 'Launch by July 20, 2026',
          source_a_ref: 'SRC-001',
          statement_b: 'Target July 10, 2026',
          source_b_ref: 'SRC-002',
          nli_contradiction_score: 0.85,
          status: 'open',
        },
      ],
    });
    vi.spyOn(api, 'queryBriefDNA').mockResolvedValue({
      query: 'deadline',
      nodes: [{ id: 'n1', node_type: 'timeline', label: 'REQ-005: July 20, 2026', status: 'confirmed', score: 0.91 }],
      evidence_paths: [{ from: 'REQ-005', relation: 'evidenced_by', to: 'SRC-001' }],
      context_snippets: ['REQ-005: July 20, 2026'],
    });

    render(<BriefDNAPanel projectId="p1" viewerRole="freelancer" />);
    expect(await screen.findByText(/BriefDNA — Project Knowledge Graph/i)).toBeInTheDocument();
    expect(screen.getByText(/SRC-001 vs SRC-002: Deadline conflict/i)).toBeInTheDocument();

    const input = screen.getByPlaceholderText(/Ask GraphRAG/i);
    fireEvent.change(input, { target: { value: 'deadline' } });
    fireEvent.click(screen.getByRole('button', { name: /Query GraphRAG/i }));
    await waitFor(() => expect(screen.getByText(/REQ-005: July 20, 2026/i)).toBeInTheDocument());
  });

  it('hides freelancer private rate controls in customer ScopeSimulatorPanel and surfaces stale warning', async () => {
    vi.spyOn(api, 'listSimulations').mockResolvedValue({
      project_id: 'p1',
      approved_baseline_brief_id: 'b1',
      current_baseline_fingerprint: 'abc',
      task_count: 2,
      simulations: [
        {
          id: 's1',
          project_id: 'p1',
          name: 'Stale Scenario',
          scenario_type: 'team_scaling',
          creator_role: 'freelancer',
          baseline_fingerprint: 'old',
          team_size: 2,
          daily_capacity_hours: 6,
          customer_quoted_rate_per_hour: 55,
          buffer_pct: 15,
          baseline_duration_days: 5,
          simulated_duration_days: 3.5,
          baseline_cost: 1500,
          simulated_cost: 1200,
          critical_path_task_ids: ['t1'],
          schedule_result: {},
          is_shared_with_customer: true,
          is_stale: true,
          stale_reason: 'Tasks changed after calculation.',
        },
      ],
    });

    render(<ScopeSimulatorPanel projectId="p1" viewerRole="customer" tasks={[]} />);
    expect(await screen.findByText('Stale Scenario')).toBeInTheDocument();
    expect(screen.getByText(/Stale Baseline/i)).toBeInTheDocument();
    expect(screen.queryByText(/Private Cost Rate/i)).not.toBeInTheDocument();
  });

  it('displays explicit blocker in DoneProofPanel when brief is not mutually approved and enforces role UI', async () => {
    vi.spyOn(api, 'getDoneProof').mockResolvedValue({
      project_id: 'p1',
      ready_for_doneproof: false,
      blocker: 'Awaiting mutual approval on a Project Brief version before DoneProof criteria lock.',
      criteria: [],
      evidences: [],
      runs: [],
      waivers: [],
      final_acceptances: [],
    });

    render(<DoneProofPanel projectId="p1" viewerRole="freelancer" />);
    expect(await screen.findByText(/Awaiting mutual approval on a Project Brief version/i)).toBeInTheDocument();
  });

  it('renders 1-click Judge Demo launcher button on AuthPage', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 401, json: () => Promise.resolve({}) }));
    render(
      <MemoryRouter>
        <AuthProvider>
          <AuthPage />
        </AuthProvider>
      </MemoryRouter>
    );
    expect(await screen.findByRole('button', { name: /Launch Isolated Judge Demo Workspace/i })).toBeInTheDocument();
  });

  it('hides Create project controls for customer accounts on DashboardPage', async () => {
    vi.spyOn(api, 'me').mockResolvedValue({
      id: 'cust-1',
      email: 'cust@example.com',
      full_name: 'Customer Viewer',
      role: 'customer',
      is_demo: false,
      created_at: new Date().toISOString(),
    });
    vi.spyOn(api, 'overview').mockResolvedValue({
      stats: {
        total_projects: 0,
        awaiting_clarification: 0,
        under_review: 0,
        approved_projects: 0,
        active_projects: 0,
        completed_projects: 0,
        pending_customer_responses: 0,
      },
      projects: [],
    });
    vi.spyOn(api, 'notifications').mockResolvedValue([]);
    vi.spyOn(api, 'categories').mockResolvedValue([]);

    render(
      <MemoryRouter>
        <AuthProvider>
          <DashboardPage />
        </AuthProvider>
      </MemoryRouter>
    );
    expect(await screen.findByText(/Workspace Overview/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Create project/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /New Project/i })).not.toBeInTheDocument();
  });

  it('renders Invitation Passcode field on InviteAcceptPage when passcode_required is true', async () => {
    vi.spyOn(api, 'me').mockRejectedValue(new Error('unauth'));
    vi.spyOn(api, 'inspectInvitation').mockResolvedValue({
      valid: true,
      project_id: 'p1',
      project_title: 'Protected Project',
      project_category: 'website_development',
      freelancer_name: 'Alice',
      recipient_email_required: false,
      expires_at: new Date(Date.now() + 86400000).toISOString(),
      passcode_required: true,
      email_otp_enabled: false,
      email_otp_required: false,
    });

    render(
      <MemoryRouter initialEntries={['/invite/tok123']}>
        <AuthProvider>
          <Routes>
            <Route path="/invite/:token" element={<InviteAcceptPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    );
    expect(await screen.findByLabelText(/Invitation Passcode/i)).toBeInTheDocument();
  });

  it('renders completed Project Sources as Analysed rather than Failed', () => {
    render(
      <SupportingMaterialsPanel
        mode="project"
        projectId="p1"
        currentUserRole="customer"
        existingSources={[
          {
            id: 's1',
            source_code: 'SRC-001',
            source_type: 'document',
            title: 'Original Email',
            filename: 'email.txt',
            extraction_status: 'completed',
            extracted_preview: 'Build menu portal',
            created_at: new Date().toISOString(),
          } as any,
        ]}
      />
    );
    expect(screen.getByText('Analysed')).toBeInTheDocument();
    expect(screen.queryByText(/Failed/i)).not.toBeInTheDocument();
  });
});
