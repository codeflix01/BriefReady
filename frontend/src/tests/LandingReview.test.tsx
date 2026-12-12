import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { AuthProvider } from '../context/AuthContext';
import { LandingReviewPage } from '../pages/LandingReviewPage';
import { EvidenceCanvas } from '../components/EvidenceCanvas';
import type { AnalysisResult, RequirementItem } from '../types/api';

const ORIG =
  'Hi, I need a modern website for my cafe. Customers should see the menu and reserve tables. It should work on mobile, look premium and be completed ASAP.';
const Q1 = 'modern website for my cafe';
const Q2 = 'completed ASAP';

const MOCK_RESULT: AnalysisResult = {
  original_request: ORIG,
  project_category: 'website_development',
  detected_category_confidence: 0.92,
  category_overridden: false,
  requirements: [
    {
      id: 'REQ-001',
      req_code: 'REQ-001',
      title: 'Cafe website',
      description: 'Build a website for cafe.',
      category: 'objectives',
      requirement_type: 'deliverable',
      status: 'confirmed',
      priority: 'high',
      source_id: 'SRC-001',
      source_quote: Q1,
      source_start: ORIG.indexOf(Q1),
      source_end: ORIG.indexOf(Q1) + Q1.length,
      page_number: 1,
      exact_match_verified: true,
      semantic_support: 'supported',
      requires_human_review: false,
      human_corrected: false,
      provenance: 'customer_stated',
    },
    {
      id: 'REQ-002',
      req_code: 'REQ-002',
      title: 'ASAP deadline',
      description: 'Vague timeline ASAP.',
      category: 'timeline',
      requirement_type: 'timeline',
      status: 'unclear',
      priority: 'high',
      source_id: 'SRC-001',
      source_quote: Q2,
      source_start: ORIG.indexOf(Q2),
      source_end: ORIG.indexOf(Q2) + Q2.length,
      page_number: 1,
      exact_match_verified: true,
      semantic_support: 'partial',
      uncertainty_reason: 'ASAP is not a calendar date.',
      requires_human_review: true,
      human_corrected: false,
      provenance: 'customer_stated',
    },
  ],
  confirmed_requirements: [],
  unclear_requirements: [],
  missing_decisions: [
    {
      id: 'MISS-001',
      title: 'Approved budget range',
      description: 'Budget is required.',
      dimension: 'budget',
      status: 'missing',
      priority: 'high',
      is_critical: true,
    },
  ],
  clarification_questions: [
    {
      id: 'Q-001',
      question_code: 'Q-001',
      question: 'What is the target budget range?',
      simple_question: 'What budget do you have in mind?',
      priority: 'high',
      reason: 'Aligns technical scope.',
      dimension: 'budget',
      status: 'open',
      suggested_options: ['$1,000 - $3,000'],
    },
  ],
  conflicts: [],
  readiness: {
    score: 36.5,
    label: 'Early Draft — Significant Gaps Remaining',
    formula: 'Weighted sum',
    categories: [],
    critical_unresolved: ['Approved budget range'],
    score_reasons: [],
    improvement_actions: [],
  },
  brief: {
    project_title: 'Cafe Website — Project Brief',
    project_objective: 'Build a cafe website.',
    confirmed_scope: [],
    confirmed_functional_requirements: [],
    confirmed_non_functional_requirements: [],
    deliverables_checklist: [{ text: 'Cafe website', provenance: 'customer_stated', source_quote: 'modern website for my cafe' }],
    design_preferences: 'To be confirmed',
    constraints: [],
    responsibilities: 'To be confirmed',
    deadline: 'To be confirmed',
    budget: 'To be confirmed',
    acceptance_criteria: 'To be confirmed',
    dependencies: [],
    open_decisions: ['Approved budget range — To be confirmed'],
    clarification_questions: ['[HIGH] What is the target budget range?'],
    markdown: '# Cafe Website — Project Brief\n- Budget: To be confirmed',
  },
  rag_context_used: [],
  metadata: {
    correlation_id: 'br-test123',
    provider_used: 'deterministic_nlp_rag_fallback',
    model_used: 'briefready-hybrid-nlp-v2',
    used_fallback: true,
    latency_ms: 14,
    prompt_tokens: 0,
    completion_tokens: 0,
    prompt_injection_warnings: [],
    external_processing_notice: 'Transient guest analysis.',
    stage_logs: [],
  },
};
MOCK_RESULT.confirmed_requirements = [MOCK_RESULT.requirements[0]];
MOCK_RESULT.unclear_requirements = [MOCK_RESULT.requirements[1]];

describe('BriefReady Frontend Core Workflow A', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders guest instant review without requiring login, loads editable example, and displays verified evidence', async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => {
      if (url.includes('/api/categories')) {
        return Promise.resolve({ ok: true, json: () => Promise.resolve([{ slug: 'website_development', label: 'Website Development' }]) });
      }
      if (url.includes('/api/analyse')) {
        return Promise.resolve({ ok: true, json: () => Promise.resolve(MOCK_RESULT) });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve({}) });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter>
        <AuthProvider>
          <LandingReviewPage />
        </AuthProvider>
      </MemoryRouter>
    );

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/Clear briefs/i);
    expect(screen.getByText(/No account required for instant analysis/i)).toBeInTheDocument();
    expect(screen.queryByText(/Team Pookie/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/BriefReady V2/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Prasheeta|Shreyas|Pravarchu/i)).not.toBeInTheDocument();

    // Click editable example button
    fireEvent.click(screen.getByRole('button', { name: /Load Editable Cafe Example/i }));
    const textarea = screen.getByLabelText(/Customer Project Request/i) as HTMLTextAreaElement;
    expect(textarea.value).toContain('reserve tables');

    // Run analysis
    fireEvent.click(screen.getByRole('button', { name: /Analyse Request/i }));

    await waitFor(() => {
      expect(screen.getByText('Cafe website')).toBeInTheDocument();
      expect(screen.getByText('ASAP deadline')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Copy original/i })).toBeInTheDocument();
    });

    // Switch to Editable Brief tab and check To be confirmed + Copy buttons
    fireEvent.click(screen.getByRole('button', { name: /Editable Brief & Checklist/i }));
    expect(screen.getByText('Cafe Website — Project Brief')).toBeInTheDocument();
    expect(screen.getAllByText('To be confirmed').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByRole('button', { name: /Copy Brief/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Copy Questions/i })).toBeInTheDocument();
  });

  it('highlights exact verified phrases in EvidenceCanvas without altering original text', () => {
    const onSelect = vi.fn();
    render(
      <EvidenceCanvas
        originalRequest={MOCK_RESULT.original_request}
        requirements={MOCK_RESULT.requirements as RequirementItem[]}
        selectedReqId="REQ-001"
        onSelectReq={onSelect}
      />
    );
    expect(screen.getByText('modern website for my cafe')).toBeInTheDocument();
    expect(screen.getByText('completed ASAP')).toBeInTheDocument();
    fireEvent.click(screen.getByText('completed ASAP'));
    expect(onSelect).toHaveBeenCalledWith('REQ-002');
  });

  it('shows validation error when submitting empty request', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: () => Promise.resolve([]) }));
    render(
      <MemoryRouter>
        <AuthProvider>
          <LandingReviewPage />
        </AuthProvider>
      </MemoryRouter>
    );
    fireEvent.click(screen.getByRole('button', { name: /Analyse Request/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/Please paste a customer project request/i);
  });
});
