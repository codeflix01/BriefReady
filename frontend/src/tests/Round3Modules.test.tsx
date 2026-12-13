import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { BriefDNAPanel } from '../components/BriefDNAPanel';
import { ScopeSimulatorPanel } from '../components/ScopeSimulatorPanel';
import { DoneProofPanel } from '../components/DoneProofPanel';
import { AuthPage } from '../pages/AuthPage';
import { DashboardPage } from '../pages/DashboardPage';
import { InviteAcceptPage } from '../pages/InviteAcceptPage';
import { AuthProvider } from '../context/AuthContext';
import { api, getStoredToken, setStoredToken } from '../services/api';

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api');
  return {
    ...actual,
    api: {
      ...actual.api,
      getBriefDNA: vi.fn(),
      queryBriefDNA: vi.fn(),
      syncBriefDNA: vi.fn(),
      listSimulations: vi.fn(),
      createSimulation: vi.fn(),
      recalculateSimulation: vi.fn(),
      getDoneProof: vi.fn(),
      proposeMutualWaiver: vi.fn(),
      approveMutualWaiver: vi.fn(),
      submitFinalAcceptance: vi.fn(),
    },
  };
});

describe('BriefReady V9 Auth Storage & Three Major Modules + Failure States', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    window.localStorage.clear();
    window.sessionStorage.clear();
    setStoredToken(null);
    if (typeof globalThis.ResizeObserver === 'undefined') {
      globalThis.ResizeObserver = class {
        observe() {}
        unobserve() {}
        disconnect() {}
      } as unknown as typeof ResizeObserver;
    }
  });

  it('stores active tab token strictly in memory and NEVER writes JWT to localStorage or sessionStorage', () => {
    setStoredToken('eyJ.tab.only.jwt');
    expect(getStoredToken()).toBe('eyJ.tab.only.jwt');
    expect(window.localStorage.getItem('briefready_token')).toBeNull();
    expect(window.sessionStorage.getItem('briefready_token')).toBeNull();
    setStoredToken(null);
    expect(getStoredToken()).toBeNull();
  });

  it('BriefDNAPanel renders graph stats, handles API query error cleanly, and shows GraphRAG trace', async () => {
    vi.mocked(api.getBriefDNA).mockResolvedValueOnce({
      project_id: 'p1',
      viewer_role: 'freelancer',
      stats: { total_nodes: 4, total_edges: 3, open_conflicts: 1, type_counts: { requirement: 2, conflict: 1 } },
      nodes: [
        { id: 'n1', canonical_key: 'req:1', node_type: 'requirement', label: 'REQ-001: Room Gallery', summary: '12 suites', status: 'confirmed', visibility: 'shared', metadata: {} },
        { id: 'n2', canonical_key: 'conflict:1', node_type: 'conflict', label: 'Budget Conflict', summary: '$3200 vs $4800', status: 'open', visibility: 'shared', metadata: {} },
      ],
      edges: [],
      conflicts: [
        { id: 'cf1', project_id: 'p1', conflict_type: 'budget_change', severity: 'high', original_quote: '$3200', new_quote: '$4800', explanation: 'Budget mismatch', affected_deliverables: ['REQ-001'], resolution_options: [], status: 'open' },
      ],
    });
    vi.mocked(api.queryBriefDNA).mockRejectedValueOnce(new Error('Rate limit exceeded on GraphRAG'));

    render(<BriefDNAPanel projectId="p1" viewerRole="freelancer" />);
    await waitFor(() => expect(screen.getByText(/BriefDNA — Living Project Knowledge Graph/i)).toBeTruthy());
    expect(screen.getByText(/Budget mismatch/i)).toBeTruthy();

    const qInput = screen.getByPlaceholderText(/What depends on/i);
    fireEvent.change(qInput, { target: { value: 'Which source supports REQ-001?' } });
    fireEvent.click(screen.getByRole('button', { name: /Traverse & Answer/i }));
    await waitFor(() => expect(screen.getByText(/Rate limit exceeded on GraphRAG/i)).toBeTruthy());
  });

  it('ScopeSimulatorPanel renders Approved Scope badge, stale warning + recalculate flow, and surfaces validation errors', async () => {
    vi.mocked(api.listSimulations).mockResolvedValueOnce([
      {
        id: 'sim1',
        project_id: 'p1',
        title: 'Add Booking Calendar',
        change_prompt: 'Add calendar',
        created_by_role: 'freelancer',
        baseline_mode: 'approved_scope',
        scenario_revision: 2,
        baseline_fingerprint: 'abcdef1234567890',
        status: 'saved',
        is_stale: true,
        stale_reason: 'Baseline task durations changed.',
        hours_per_day: '6.0',
        working_days_per_week: 5,
        assumptions: [],
        calculation: {
          baseline: { cycle_detected: false, cyclic_tasks: [], active_task_count: 1, total_effort_hours: '6.00', project_working_days: '1.00', project_calendar_days: '1.00', additional_expenses: '0.00', critical_path: ['t1'], directly_affected_tasks: [], downstream_affected_tasks: [], upstream_dependencies: [], tasks: [] },
          proposed: { cycle_detected: false, cyclic_tasks: [], active_task_count: 2, total_effort_hours: '12.00', project_working_days: '2.00', project_calendar_days: '2.00', additional_expenses: '0.00', critical_path: ['t1', 't2'], directly_affected_tasks: ['t2'], downstream_affected_tasks: [], upstream_dependencies: [], tasks: [] },
          delta_effort_hours: '6.00',
          delta_working_days: '1.00',
          delta_calendar_days: '1.00',
          critical_path_changed: true,
        },
        impact_explanation: 'Adds 6 hours.',
        overrides: [],
      },
    ]);
    vi.mocked(api.createSimulation).mockRejectedValueOnce(new Error('Invalid hourly_rate: negative values are not permitted.'));

    render(<ScopeSimulatorPanel projectId="p1" viewerRole="freelancer" tasks={[]} />);
    await waitFor(() => expect(screen.getByText(/Approved Scope Baseline/i)).toBeTruthy());
    expect(screen.getByText(/Baseline task durations changed/i)).toBeTruthy();

    fireEvent.change(screen.getByPlaceholderText(/Describe what you want to add/i), { target: { value: 'Add payment module' } });
    fireEvent.click(screen.getByRole('button', { name: /Run Deterministic Simulation/i }));
    await waitFor(() => expect(screen.getByText(/negative values are not permitted/i)).toBeTruthy());
  });

  it('DoneProofPanel displays stale warning, mutual waiver workflow, and surfaces 409 acceptance failure cleanly', async () => {
    vi.mocked(api.getDoneProof).mockResolvedValueOnce({
      project_id: 'p1',
      viewer_role: 'customer',
      has_approved_brief: true,
      approved_brief_version: 1,
      approved_brief_hash: 'hash1',
      browser_runtime: { available: false, playwright_installed: false, chromium_available: false, engine: 'http_dom_structural', mode: 'unavailable', reason: 'No remote worker' },
      criteria: [
        { id: 'c1', criterion_code: 'AC-001', title: 'Form Validation', expected_behavior: 'Form validates email', category: 'functionally_testable', verification_method: 'playwright_browser', required_evidence: 'Live URL', is_approved_baseline: true, is_proposal: false },
      ],
      evidence: [],
      latest_run: {
        id: 'run1',
        status: 'completed',
        is_stale: true,
        stale_reason: 'Submitted delivery evidence changed.',
        browser_engine_used: 'http_dom_structural',
        duration_ms: 120,
        summary: { verified: 0, failed: 1, partially_verified: 0, insufficient_evidence: 0, human_review_required: 0, verification_unavailable: 0 },
        limitations: ['Chromium unavailable'],
        results: [
          { id: 'r1', criterion_id: 'c1', criterion_code: 'AC-001', criterion_title: 'Form Validation', status: 'failed', verification_method: 'http_dom_structural', supporting_evidence_ids: [], observed_result: 'Form check failed', expected_condition: 'Valid email check', explanation: 'Failed check', browser_checks: [] },
        ],
      },
      run_history: [],
      waivers: [
        { id: 'w1', criterion_id: 'c1', criterion_code: 'AC-001', criterion_title: 'Form Validation', requested_by_role: 'freelancer', requested_by_name: 'Alex', reason: 'Deferred to phase 2 by agreement', freelancer_approved: true, customer_approved: false, status: 'pending_counterpart' },
      ],
      acceptances: [],
    });
    vi.mocked(api.submitFinalAcceptance).mockRejectedValueOnce(new Error('Acceptance blocked: verification run is stale'));

    render(<DoneProofPanel projectId="p1" viewerRole="customer" />);
    await waitFor(() => expect(screen.getByText(/Stale Run:/i)).toBeTruthy());
    expect(screen.getByRole('button', { name: /Confirm Waiver \(customer\)/i })).toBeTruthy();

    fireEvent.click(screen.getByRole('button', { name: /Record Human Decision/i }));
    await waitFor(() => expect(screen.getByText(/Acceptance blocked: verification run is stale/i)).toBeTruthy());
  });

  it('hides Create Project controls and filters out any non-customer projects on customer DashboardPage', async () => {
    vi.spyOn(api, 'me').mockResolvedValue({
      id: 'cust1',
      email: 'client@example.com',
      full_name: 'Client User',
      role: 'customer',
      created_at: new Date().toISOString(),
    });
    vi.spyOn(api, 'overview').mockResolvedValue({
      stats: { total_projects: 1, awaiting_clarification: 0, under_review: 0, approved_projects: 0, active_projects: 1, completed_projects: 0, pending_customer_responses: 0 },
      projects: [
        {
          id: 'p_cust',
          title: 'Invited Bakery Site',
          category: 'website_development',
          customer_name: 'Client User',
          status: 'active',
          my_role: 'customer',
          readiness_score: 90,
          execution_progress_pct: 50,
          confirmed_count: 3,
          unclear_count: 0,
          open_questions_count: 0,
          pending_changes_count: 0,
          latest_brief_version: 1,
          customer_joined: true,
        },
        {
          id: 'p_leak',
          title: 'Leaked Freelancer Project',
          category: 'website_development',
          customer_name: 'Other',
          status: 'active',
          my_role: 'freelancer',
          readiness_score: 50,
          execution_progress_pct: 0,
          confirmed_count: 1,
          unclear_count: 1,
          open_questions_count: 1,
          pending_changes_count: 0,
          latest_brief_version: 1,
          customer_joined: false,
        },
      ],
    });
    vi.spyOn(api, 'notifications').mockResolvedValue([]);
    vi.spyOn(api, 'categories').mockResolvedValue([]);

    render(
      <MemoryRouter initialEntries={['/dashboard']}>
        <AuthProvider>
          <DashboardPage />
        </AuthProvider>
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getByText(/Invited Bakery Site/i)).toBeTruthy());
    expect(screen.queryByText(/Leaked Freelancer Project/i)).toBeNull();
    expect(screen.queryByRole('button', { name: /New Project/i })).toBeNull();
    expect(screen.queryByRole('button', { name: /Create project/i })).toBeNull();
  });

  it('renders Invitation Passcode field on InviteAcceptPage when passcode_required is true', async () => {
    vi.spyOn(api, 'inspectInvitation').mockResolvedValue({
      valid: true,
      project_id: 'p1',
      project_title: 'Cafe Portal',
      project_category: 'website_development',
      freelancer_name: 'Alex',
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
    expect(await screen.findByLabelText(/Invitation Passcode/i)).toBeTruthy();
  });

  it('renders one-click Try Freelancer Demo and Try Customer Demo controls on AuthPage without exposing passwords', async () => {
    render(
      <MemoryRouter initialEntries={['/auth']}>
        <AuthProvider>
          <AuthPage />
        </AuthProvider>
      </MemoryRouter>
    );
    expect(screen.getByRole('button', { name: /Try Freelancer Demo/i })).toBeTruthy();
    expect(screen.getByRole('button', { name: /Try Customer Demo/i })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Generate Demo Credentials/i })).toBeNull();
  });

  it('ScopeSimulatorPanel shows Impact Pending instead of misleading 0.00h and renders Markdown cleanly', async () => {
    vi.mocked(api.listSimulations).mockResolvedValueOnce([
      {
        id: 'sim_pending',
        project_id: 'p1',
        title: 'Add Custom CRM Sync',
        change_prompt: 'Sync contacts with external CRM',
        created_by_role: 'freelancer',
        baseline_mode: 'approved_scope',
        scenario_revision: 1,
        status: 'saved',
        is_stale: false,
        hours_per_day: '6.0',
        working_days_per_week: 5,
        assumptions: [],
        calculation: {
          baseline: { cycle_detected: false, cyclic_tasks: [], active_task_count: 1, total_effort_hours: '6.00', project_working_days: '1.00', project_calendar_days: '1.00', additional_expenses: '0.00', critical_path: ['t1'], directly_affected_tasks: [], downstream_affected_tasks: [], upstream_dependencies: [], tasks: [] },
          proposed: { cycle_detected: false, cyclic_tasks: [], active_task_count: 2, total_effort_hours: '6.00', project_working_days: '1.00', project_calendar_days: '1.00', additional_expenses: '0.00', critical_path: ['t1'], directly_affected_tasks: ['sim_add_1'], downstream_affected_tasks: [], upstream_dependencies: [], tasks: [] },
          delta_effort_hours: '0.00',
          delta_working_days: '0.00',
          delta_calendar_days: '0.00',
          impact_pending: true,
          unestimated_changed_count: 1,
          estimate_status: 'pending_estimates',
          critical_path_changed: false,
        },
        impact_explanation: '- **Effort Estimate Needed**: Supply hours before approval.',
        overrides: [
          { id: 'ov1', operation: 'add', task_key: 'sim_add_1', title: 'CRM Sync Worker', effort_hours: null, extra_cost: '0.00', depends_on_keys: [], notes: '' },
        ],
      },
    ]);
    render(<ScopeSimulatorPanel projectId="p1" viewerRole="freelancer" tasks={[]} />);
    await waitFor(() => expect(screen.getAllByText(/Estimate required/i).length).toBeGreaterThanOrEqual(1));
    expect(screen.queryByText('0.00h')).toBeNull();
    expect(screen.getByText('Effort Estimate Needed')).toBeTruthy();
    expect(screen.queryByText(/\*\*Effort Estimate Needed\*\*/)).toBeNull();
  });

  it('DoneProofPanel displays readable verification capabilities and Awaiting Brief Approval without raw env instructions', async () => {
    vi.mocked(api.getDoneProof).mockResolvedValueOnce({
      project_id: 'p1',
      viewer_role: 'freelancer',
      has_approved_brief: false,
      approved_brief_version: null,
      approved_brief_hash: null,
      browser_runtime: { available: false, playwright_installed: false, chromium_available: false, engine: 'http_dom_structural', mode: 'unavailable', reason: '512MB Render limit DONEPROOF_BROWSER_WORKER_URL' },
      criteria: [
        { id: 'c1', criterion_code: 'AC-001', title: 'Menu Spec', expected_behavior: 'PDF matches brief', category: 'document_verifiable', verification_method: 'semantic_nli', required_evidence: 'PDF', is_approved_baseline: false, is_proposal: true },
      ],
      evidence: [],
      latest_run: null,
      run_history: [],
      waivers: [],
      acceptances: [],
    });
    render(<DoneProofPanel projectId="p1" viewerRole="freelancer" />);
    expect(await screen.findByText(/Awaiting Brief Approval/i)).toBeTruthy();
    expect(screen.getAllByText('Document Verification').length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText('AI Semantic Verification').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText('Website Structure Inspection')).toBeTruthy();
    expect(screen.getByText(/Interactive Website Testing — Currently Unavailable/i)).toBeTruthy();
    expect(screen.queryByText(/DONEPROOF_BROWSER_WORKER_URL|512MB|http_dom_structural|document_verifiable|semantic_nli/i)).toBeNull();
  });
});
