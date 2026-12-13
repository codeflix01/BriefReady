import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileCheck2,
  Globe,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Upload,
  XCircle,
} from 'lucide-react';
import { api } from '../services/api';
import type { DoneProofState, VerificationResultItem } from '../types/api';

interface DoneProofPanelProps {
  projectId: string;
  viewerRole: 'freelancer' | 'customer';
  onAcceptanceUpdated?: () => void;
}

const STATUS_BADGE: Record<string, { label: string; cls: string }> = {
  verified: { label: 'Verified', cls: 'bg-emerald-100 text-emerald-900 border-emerald-300' },
  partially_verified: { label: 'Partially Verified', cls: 'bg-amber-100 text-amber-900 border-amber-300' },
  failed: { label: 'Failed', cls: 'bg-red-100 text-red-900 border-red-300' },
  insufficient_evidence: { label: 'Insufficient Evidence', cls: 'bg-stone-100 text-stone-700 border-stone-300' },
  unverifiable_from_evidence: { label: 'Unverifiable from Evidence', cls: 'bg-stone-100 text-stone-700 border-stone-300' },
  human_review_required: { label: 'Human Review Required', cls: 'bg-indigo-100 text-indigo-900 border-indigo-300' },
  verification_unavailable: { label: 'Currently Unavailable', cls: 'bg-orange-100 text-orange-900 border-orange-300' },
};

const CATEGORY_LABELS: Record<string, string> = {
  document_verifiable: 'Document Verification',
  functionally_testable: 'Website Structure Inspection',
  machine_verifiable: 'Website & Functional Check',
  screenshot_verifiable: 'Visual Verification',
  human_review_required: 'Human Review',
  subjective: 'Human Review',
  currently_unverifiable: 'Manual Confirmation',
};

const METHOD_LABELS: Record<string, string> = {
  semantic_nli: 'AI Semantic Verification',
  document_check: 'Document Verification',
  http_dom: 'Website Structure Inspection',
  http_dom_structural: 'Website Structure Inspection',
  playwright_browser: 'Interactive Website Testing',
  playwright_chromium: 'Interactive Website Testing',
  remote_playwright_worker: 'Interactive Website Testing',
  cloudflare_browser_rendering: 'Interactive Website Testing',
  human_review: 'Human Review',
  provider_unavailable: 'Currently Unavailable',
};

function formatCategoryLabel(raw?: string | null): string {
  if (!raw) return 'Verification Check';
  return CATEGORY_LABELS[raw] || raw.replace(/_/g, ' ');
}

function formatMethodLabel(raw?: string | null): string {
  if (!raw) return 'Document Verification';
  return METHOD_LABELS[raw] || raw.replace(/_/g, ' ');
}

function sanitizeUiNotice(text?: string | null): string {
  if (!text) return '';
  if (/DONEPROOF_BROWSER_WORKER|CLOUDFLARE_|512MB Render|BRIEFREADY_DISABLE_PLAYWRIGHT/i.test(text)) {
    return 'Executed Website Structure Inspection only because Interactive Website Testing is currently unavailable.';
  }
  return text;
}

export function DoneProofPanel({ projectId, viewerRole, onAcceptanceUpdated }: DoneProofPanelProps) {
  const [state, setState] = useState<DoneProofState | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Add Evidence form
  const [evTitle, setEvTitle] = useState('');
  const [evText, setEvText] = useState('');
  const [evUrl, setEvUrl] = useState('');
  const [evFile, setEvFile] = useState<File | null>(null);

  // Add Custom Criterion
  const [showAddCrit, setShowAddCrit] = useState(false);
  const [critTitle, setCritTitle] = useState('');
  const [critExpected, setCritExpected] = useState('');

  // Run verification
  const [targetUrl, setTargetUrl] = useState('');

  // Final Human Acceptance & Mutual Waivers
  const [acceptDecision, setAcceptDecision] = useState<'accepted' | 'revisions_requested'>('accepted');
  const [acceptNotes, setAcceptNotes] = useState('');
  const [waiverReason, setWaiverReason] = useState('');
  const [ackUnverified, setAckUnverified] = useState(false);
  const [waiverCritId, setWaiverCritId] = useState('');
  const [waiverProposalReason, setWaiverProposalReason] = useState('');

  const loadState = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getDoneProof(projectId);
      setState(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load DoneProof state.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadState();
  }, [projectId]);

  const handleRegenerateCriteria = async () => {
    setBusy('criteria');
    setError(null);
    try {
      const res = await api.regenerateDoneProofCriteria(projectId);
      setFeedback(`Synced ${res.count} acceptance criteria from the approved brief and confirmed requirements.`);
      await loadState();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to generate acceptance criteria.');
    } finally {
      setBusy(null);
    }
  };

  const handleAddCriterion = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!critTitle.trim() || !critExpected.trim()) return;
    setBusy('add_crit');
    setError(null);
    try {
      await api.addDoneProofCriterion(projectId, {
        title: critTitle.trim(),
        expected_behavior: critExpected.trim(),
        category: 'functionally_testable',
        verification_method: 'semantic_nli',
        is_proposal: false,
      });
      setCritTitle('');
      setCritExpected('');
      setShowAddCrit(false);
      await loadState();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to add criterion.');
    } finally {
      setBusy(null);
    }
  };

  const handleUploadEvidence = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!evText.trim() && !evUrl.trim() && !evFile) {
      setError('Provide delivery notes, a live staging URL, or a file/screenshot.');
      return;
    }
    setBusy('evidence');
    setError(null);
    setFeedback(null);
    try {
      const form = new FormData();
      form.append('title', evTitle.trim() || evFile?.name || evUrl.trim() || 'Delivery Evidence');
      if (evText.trim()) form.append('content_text', evText.trim());
      if (evUrl.trim()) form.append('source_url', evUrl.trim());
      if (evFile) form.append('file', evFile);
      await api.uploadDeliveryEvidence(projectId, form);
      setEvTitle('');
      setEvText('');
      setEvUrl('');
      setEvFile(null);
      setFeedback('Delivery evidence ingested and SHA-256 hashed.');
      await loadState();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to upload delivery evidence.');
    } finally {
      setBusy(null);
    }
  };

  const handleRunVerification = async () => {
    setBusy('verify');
    setError(null);
    setFeedback(null);
    try {
      const run = await api.runDoneProofVerification(projectId, targetUrl.trim() || undefined);
      setFeedback(
        `DoneProof verification completed in ${run.duration_ms}ms using ${formatMethodLabel(run.browser_engine_used)}. Review every criterion below before final acceptance.`
      );
      await loadState();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification run failed.');
    } finally {
      setBusy(null);
    }
  };

  const handleDownloadReport = async () => {
    setBusy('report');
    setError(null);
    try {
      const rep = await api.getDoneProofReport(projectId);
      const blob = new Blob([rep.markdown_report], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `DoneProof_Verification_Report_${projectId.slice(0, 8)}.md`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to export verification report.');
    } finally {
      setBusy(null);
    }
  };

  const handleFinalAcceptance = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy('accept');
    setError(null);
    setFeedback(null);
    try {
      await api.submitFinalAcceptance(projectId, {
        decision: acceptDecision,
        notes: acceptNotes.trim(),
        unverified_acknowledged: ackUnverified,
        waiver_reason: waiverReason.trim() || acceptNotes.trim(),
        verification_run_id: state?.latest_run?.id || null,
      });
      setAcceptNotes('');
      setWaiverReason('');
      setFeedback(`Human decision '${acceptDecision.replace(/_/g, ' ')}' recorded permanently in the project audit log.`);
      await loadState();
      onAcceptanceUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Final acceptance submission failed.');
    } finally {
      setBusy(null);
    }
  };

  if (loading) {
    return (
      <div className="bg-white border border-[#E6E2D8] rounded-xl p-10 flex items-center justify-center gap-2 text-stone-600">
        <Loader2 className="w-5 h-5 animate-spin text-[#2F5D50]" />
        <span>Loading DoneProof Delivery Verification & Acceptance...</span>
      </div>
    );
  }

  const latestRun = state?.latest_run || null;
  const summary = latestRun?.summary || {};
  const waivers = state?.waivers || [];
  const hasUnverifiedOrFailed =
    (summary.failed || 0) > 0 ||
    (summary.partially_verified || 0) > 0 ||
    (summary.insufficient_evidence || 0) > 0 ||
    (summary.unverifiable_from_evidence || 0) > 0 ||
    (summary.human_review_required || 0) > 0 ||
    (summary.verification_unavailable || 0) > 0;

  return (
    <div className="space-y-6" data-testid="doneproof-panel">
      {/* Header */}
      <div className="bg-white border border-[#E6E2D8] rounded-xl p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <FileCheck2 className="w-5 h-5 text-[#2F5D50]" />
              <h2 className="text-lg font-semibold text-[#1C1B18]">
                DoneProof — Delivery Verification & Final Acceptance
              </h2>
            </div>
            <p className="text-sm text-stone-600 mt-1">
              Verify delivered work against every approved acceptance criterion using Document Verification, AI Semantic Verification, and Website Structure Inspection. Subjective or unavailable interactive checks are never falsely marked verified.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleRegenerateCriteria}
              disabled={busy !== null}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-[#E6E2D8] bg-[#F8F7F4] text-stone-700 hover:bg-stone-100"
            >
              {busy === 'criteria' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
              Sync Criteria from Brief
            </button>
            <button
              type="button"
              onClick={handleDownloadReport}
              disabled={busy !== null || !latestRun}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-[#1C1B18] text-white hover:bg-stone-800 disabled:opacity-50"
            >
              <Download className="w-3.5 h-3.5" />
              Export Report (.md)
            </button>
          </div>
        </div>

        {/* Readable Verification Capabilities */}
        {state?.browser_runtime && (
          <div className="mt-3 p-3 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8] text-xs flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <strong className="text-[#1C1B18]">Verification Capabilities:</strong>
              <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 font-medium">
                Document Verification
              </span>
              <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 font-medium">
                AI Semantic Verification
              </span>
              <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 font-medium">
                Website Structure Inspection
              </span>
              <span
                className={`px-2 py-0.5 rounded-full font-medium ${
                  state.browser_runtime.chromium_available
                    ? 'bg-emerald-100 text-emerald-900'
                    : 'bg-amber-100 text-amber-900'
                }`}
              >
                {state.browser_runtime.chromium_available
                  ? 'Interactive Website Testing — Available'
                  : 'Interactive Website Testing — Currently Unavailable'}
              </span>
            </div>
            <span className="text-stone-500">Explicitly Audited Evidence Only</span>
          </div>
        )}

        {!state?.has_approved_brief && (
          <div className="mt-3 p-3.5 rounded-lg bg-amber-50 border border-amber-300 text-xs text-amber-950 flex flex-wrap items-center justify-between gap-2">
            <div>
              <strong className="uppercase tracking-wider text-[11px] px-2 py-0.5 rounded bg-amber-200 text-amber-950 mr-2">
                Awaiting Brief Approval
              </strong>
              <span>
                Criteria generated from an unapproved draft remain proposals. Both Freelancer and Customer must approve the same project brief version in the Brief tab to unlock authoritative DoneProof verification and final acceptance.
              </span>
            </div>
          </div>
        )}

        {error && (
          <div className="mt-3 p-3 rounded-lg bg-red-50 border border-red-200 text-sm text-red-800">{error}</div>
        )}
        {feedback && (
          <div className="mt-3 p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-sm text-emerald-900">
            {feedback}
          </div>
        )}
      </div>

      {/* Step 1: Approved Acceptance Criteria */}
      <div className="bg-white border border-[#E6E2D8] rounded-xl p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-[#1C1B18]">
            1. Acceptance Criteria ({state?.criteria.length || 0})
          </h3>
          <button
            type="button"
            onClick={() => setShowAddCrit((v) => !v)}
            className="inline-flex items-center gap-1 text-xs font-medium text-[#2F5D50] hover:underline"
          >
            <Plus className="w-3.5 h-3.5" /> Add Criterion
          </button>
        </div>

        {showAddCrit && (
          <form onSubmit={handleAddCriterion} className="p-3 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8] space-y-2">
            <input
              type="text"
              value={critTitle}
              onChange={(e) => setCritTitle(e.target.value)}
              placeholder="Criterion title (e.g., Responsive mobile layout at 390px)"
              className="w-full px-3 py-1.5 text-sm rounded border border-[#E6E2D8] bg-white"
              required
            />
            <textarea
              rows={2}
              value={critExpected}
              onChange={(e) => setCritExpected(e.target.value)}
              placeholder="Expected verifiable behavior..."
              className="w-full px-3 py-1.5 text-sm rounded border border-[#E6E2D8] bg-white"
              required
            />
            <button
              type="submit"
              disabled={busy === 'add_crit'}
              className="px-3 py-1.5 text-xs font-medium rounded bg-[#2F5D50] text-white"
            >
              Save Acceptance Criterion
            </button>
          </form>
        )}

        <div className="grid sm:grid-cols-2 gap-2.5">
          {(state?.criteria || []).map((c) => (
            <div key={c.id} className="p-3 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8] text-xs space-y-1">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono font-semibold text-[#2F5D50]">{c.criterion_code}</span>
                <div className="flex items-center gap-1.5">
                  <span className="px-1.5 py-0.5 rounded bg-white border border-stone-200 text-stone-600">
                    {formatCategoryLabel(c.category)}
                  </span>
                  <span className="px-1.5 py-0.5 rounded bg-white border border-stone-200 text-stone-600">
                    {formatMethodLabel(c.verification_method)}
                  </span>
                </div>
              </div>
              <div className="font-semibold text-sm text-[#1C1B18]">{c.title}</div>
              <div className="text-stone-600">{c.expected_behavior}</div>
              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold ${c.is_approved_baseline ? 'bg-emerald-100 text-emerald-900' : 'bg-amber-100 text-amber-900'}`}>
                  {c.is_approved_baseline ? 'Approved Baseline' : 'Proposal (Requires Mutual Approval)'}
                </span>
                {c.is_proposal && (
                  <button
                    type="button"
                    onClick={async () => {
                      setBusy(`approve-crit:${c.id}`);
                      setError(null);
                      try {
                        await api.approveDoneProofCriterion(projectId, c.id);
                        await loadState();
                      } catch (err) {
                        setError(err instanceof Error ? err.message : 'Unable to approve criterion.');
                      } finally {
                        setBusy(null);
                      }
                    }}
                    className="px-2.5 py-0.5 rounded bg-[#2F5D50] text-white text-[11px] font-semibold hover:bg-[#254A40]"
                  >
                    Approve Criterion ({viewerRole})
                  </button>
                )}
                {c.human_review_status && (
                  <span className="px-2 py-0.5 rounded bg-indigo-100 text-indigo-900 text-[11px] font-semibold">
                    Human Review: {c.human_review_status}
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Step 2: Delivery Evidence & Run Verification */}
      <div className="grid lg:grid-cols-2 gap-5">
        <form onSubmit={handleUploadEvidence} className="bg-white border border-[#E6E2D8] rounded-xl p-5 space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-[#1C1B18]">
            <Upload className="w-4 h-4 text-[#2F5D50]" />
            2. Submit Delivery Evidence ({state?.evidence.length || 0} items)
          </div>
          <input
            type="text"
            value={evTitle}
            onChange={(e) => setEvTitle(e.target.value)}
            placeholder="Evidence title (e.g., Staging Build v1, QA Test Log, Mobile Screenshot)"
            className="w-full px-3 py-2 text-sm rounded-lg border border-[#E6E2D8] bg-[#F8F7F4]"
          />
          <textarea
            rows={3}
            value={evText}
            onChange={(e) => setEvText(e.target.value)}
            placeholder="Paste delivery notes, test output, or completed deliverable summary..."
            className="w-full px-3 py-2 text-sm rounded-lg border border-[#E6E2D8] bg-[#F8F7F4]"
          />
          <div className="grid sm:grid-cols-2 gap-2">
            <input
              type="url"
              value={evUrl}
              onChange={(e) => setEvUrl(e.target.value)}
              placeholder="Optional public preview URL (https://...)"
              className="px-3 py-2 text-xs rounded-lg border border-[#E6E2D8] bg-[#F8F7F4]"
            />
            <input
              type="file"
              onChange={(e) => setEvFile(e.target.files?.[0] || null)}
              className="text-xs text-stone-600 file:mr-2 file:py-1.5 file:px-2.5 file:rounded file:border-0 file:bg-stone-200 file:text-stone-800"
            />
          </div>
          <button
            type="submit"
            disabled={busy !== null}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-xs font-medium rounded-lg bg-[#1C1B18] text-white hover:bg-stone-800 disabled:opacity-60"
          >
            {busy === 'evidence' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
            Ingest Delivery Evidence
          </button>

          {(state?.evidence.length || 0) > 0 && (
            <div className="pt-2 border-t border-[#E6E2D8] space-y-1.5 max-h-44 overflow-y-auto">
              {state!.evidence.map((ev) => (
                <div key={ev.id} className="flex items-center justify-between gap-2 p-2 rounded bg-[#F8F7F4] text-xs">
                  <div className="truncate">
                    <span className="font-medium text-[#1C1B18]">{ev.title}</span>
                    <span className="text-stone-500 ml-2">({ev.evidence_type})</span>
                    <span className="font-mono text-[10px] text-stone-400 ml-2">sha256:{ev.content_hash.slice(0, 8)}</span>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      await api.deleteDeliveryEvidence(projectId, ev.id);
                      await loadState();
                    }}
                    className="text-stone-400 hover:text-red-600"
                    aria-label="Remove evidence"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </form>

        {/* Run Verification Box */}
        <div className="bg-white border border-[#E6E2D8] rounded-xl p-5 space-y-3 flex flex-col justify-between">
          <div className="space-y-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-[#1C1B18]">
              <Globe className="w-4 h-4 text-[#2F5D50]" />
              3. Run Automated + Semantic Verification
            </div>
            <p className="text-xs text-stone-600">
              Optionally provide a public HTTPS staging/production URL to execute allowlisted web checks (page load, mobile 390px responsiveness, forms, internal links, and screenshots). Private IPs and localhost are blocked by SSRF guards.
            </p>
            <input
              type="url"
              value={targetUrl}
              onChange={(e) => setTargetUrl(e.target.value)}
              placeholder="https://your-staging-site.example.com (optional)"
              className="w-full px-3 py-2 text-sm rounded-lg border border-[#E6E2D8] bg-[#F8F7F4] focus:bg-white"
            />
          </div>
          <button
            type="button"
            onClick={handleRunVerification}
            disabled={busy !== null}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 text-sm font-semibold rounded-lg bg-[#2F5D50] text-white hover:bg-[#254A40] disabled:opacity-60"
          >
            {busy === 'verify' ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
            Run DoneProof Verification
          </button>
        </div>
      </div>

      {/* Step 4: Latest Verification Results */}
      {latestRun && (
        <div className="bg-white border border-[#E6E2D8] rounded-xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-[#1C1B18]">
                4. Verification Results ({formatMethodLabel(latestRun.browser_engine_used)} • {latestRun.duration_ms}ms)
              </h3>
              {latestRun.is_stale && (
                <div className="mt-1 inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded bg-amber-100 text-amber-900 border border-amber-300 text-xs font-medium">
                  <AlertTriangle className="w-3.5 h-3.5" />
                  Stale Run: {latestRun.stale_reason || 'Approved brief, criteria, or evidence changed — re-run before acceptance.'}
                </div>
              )}
            </div>
            <div className="flex flex-wrap gap-1.5 text-xs">
              <span className="px-2 py-0.5 rounded bg-emerald-100 text-emerald-900 font-medium">
                Verified: {summary.verified || 0}
              </span>
              <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-900 font-medium">
                Partial: {summary.partially_verified || 0}
              </span>
              <span className="px-2 py-0.5 rounded bg-red-100 text-red-900 font-medium">
                Failed: {summary.failed || 0}
              </span>
              <span className="px-2 py-0.5 rounded bg-indigo-100 text-indigo-900 font-medium">
                Human Review: {summary.human_review_required || 0}
              </span>
              <span className="px-2 py-0.5 rounded bg-stone-100 text-stone-700 font-medium">
                Insufficient: {(summary.insufficient_evidence || 0) + (summary.unverifiable_from_evidence || 0)}
              </span>
              {(summary.verification_unavailable || 0) > 0 && (
                <span className="px-2 py-0.5 rounded bg-orange-100 text-orange-900 font-medium">
                  Unavailable: {summary.verification_unavailable}
                </span>
              )}
            </div>
          </div>

          <div className="space-y-2.5">
            {latestRun.results.map((r: VerificationResultItem) => {
              const badge = STATUS_BADGE[r.status] || { label: r.status, cls: 'bg-stone-100 text-stone-700' };
              return (
                <div key={r.id} className="p-3.5 rounded-lg bg-[#FAF9F6] border border-[#E6E2D8] text-xs space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-sm text-[#1C1B18]">
                      <span className="font-mono text-[#2F5D50] mr-1.5">{r.criterion_code}</span>
                      {r.criterion_title}
                    </div>
                    <span className={`px-2.5 py-0.5 rounded-full border font-semibold ${badge.cls}`}>
                      {badge.label}
                    </span>
                  </div>
                  <div className="grid sm:grid-cols-2 gap-2 pt-1">
                    <div>
                      <span className="font-semibold text-stone-500">Expected:</span>{' '}
                      <span className="text-stone-800">{r.expected_condition}</span>
                    </div>
                    <div>
                      <span className="font-semibold text-stone-500">Observed:</span>{' '}
                      <span className="text-stone-800">{r.observed_result}</span>
                    </div>
                  </div>
                  <div className="text-stone-700">{r.explanation}</div>
                  {r.corrective_action && (
                    <div className="p-2 rounded bg-amber-50 border border-amber-200 text-amber-900">
                      <strong>Next Step:</strong> {r.corrective_action}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* Limitations Disclosure */}
          {(latestRun.limitations || []).length > 0 && (
            <div className="p-3 rounded-lg bg-stone-50 border border-stone-200 text-xs text-stone-700">
              <strong>Verification Scope Notes:</strong>{' '}
              {latestRun.limitations.map((l) => sanitizeUiNotice(l)).join(' ')}
            </div>
          )}
        </div>
      )}

      {/* Step 4b: Mutual Waivers (Required for Failed Contractual Criteria) */}
      {latestRun && hasUnverifiedOrFailed && (
        <div className="bg-white border border-[#E6E2D8] rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-[#1C1B18]">
              Mutual Waiver Records ({waivers.length}) — Never Classified as Verified
            </h3>
            <span className="text-[11px] text-stone-500">Both Freelancer + Customer must approve</span>
          </div>
          <div className="grid sm:grid-cols-3 gap-2">
            <select
              value={waiverCritId}
              onChange={(e) => setWaiverCritId(e.target.value)}
              className="px-2.5 py-1.5 text-xs rounded border border-[#E6E2D8] bg-[#F8F7F4]"
            >
              <option value="">Select failed/unresolved criterion...</option>
              {(state?.criteria || []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.criterion_code}: {c.title}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={waiverProposalReason}
              onChange={(e) => setWaiverProposalReason(e.target.value)}
              placeholder="Written reason for mutual waiver (>= 10 chars)"
              className="px-2.5 py-1.5 text-xs rounded border border-[#E6E2D8] bg-[#F8F7F4]"
            />
            <button
              type="button"
              disabled={busy !== null || !waiverCritId || waiverProposalReason.trim().length < 10}
              onClick={async () => {
                setBusy('propose_waiver');
                setError(null);
                try {
                  await api.proposeMutualWaiver(projectId, {
                    criterion_id: waiverCritId,
                    verification_run_id: latestRun.id,
                    reason: waiverProposalReason.trim(),
                  });
                  setWaiverCritId('');
                  setWaiverProposalReason('');
                  setFeedback('Mutual waiver proposed. Counterpart approval is required before acceptance.');
                  await loadState();
                } catch (err) {
                  setError(err instanceof Error ? err.message : 'Unable to propose waiver.');
                } finally {
                  setBusy(null);
                }
              }}
              className="px-3 py-1.5 text-xs font-semibold rounded bg-[#1C1B18] text-white disabled:opacity-50"
            >
              Propose Mutual Waiver
            </button>
          </div>

          {waivers.length > 0 && (
            <div className="space-y-2 pt-1">
              {waivers.map((w) => (
                <div key={w.id} className="p-2.5 rounded-lg bg-[#FAF9F6] border border-[#E6E2D8] text-xs flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-mono font-semibold text-[#2F5D50] mr-1.5">{w.criterion_code}</span>
                    <span className="font-semibold text-[#1C1B18]">{w.criterion_title}</span>
                    <span className="ml-2 px-2 py-0.5 rounded-full bg-stone-200 text-stone-800 text-[10px] font-semibold">
                      {w.status.replace(/_/g, ' ')}
                    </span>
                    <div className="text-stone-600 mt-0.5">{w.reason}</div>
                  </div>
                  {w.status === 'pending_counterpart' && w.requested_by_role !== viewerRole && (
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={busy !== null}
                        onClick={async () => {
                          setBusy(`approve-waiver:${w.id}`);
                          setError(null);
                          try {
                            await api.approveMutualWaiver(projectId, w.id);
                            setFeedback(`Mutual waiver for ${w.criterion_code} confirmed by ${viewerRole}.`);
                            await loadState();
                          } catch (err) {
                            setError(err instanceof Error ? err.message : 'Unable to confirm mutual waiver.');
                          } finally {
                            setBusy(null);
                          }
                        }}
                        className="px-2.5 py-1 rounded bg-[#2F5D50] text-white font-semibold disabled:opacity-60"
                      >
                        Confirm Waiver ({viewerRole})
                      </button>
                      <button
                        type="button"
                        disabled={busy !== null}
                        onClick={async () => {
                          setBusy(`reject-waiver:${w.id}`);
                          setError(null);
                          try {
                            await api.rejectMutualWaiver(projectId, w.id);
                            setFeedback(`Mutual waiver for ${w.criterion_code} rejected by ${viewerRole}.`);
                            await loadState();
                          } catch (err) {
                            setError(err instanceof Error ? err.message : 'Unable to reject mutual waiver.');
                          } finally {
                            setBusy(null);
                          }
                        }}
                        className="px-2.5 py-1 rounded border border-red-300 text-red-700 font-semibold disabled:opacity-60"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Step 5: Explicit Human Final Acceptance */}
      <div className="bg-white border border-[#E6E2D8] rounded-xl p-5 space-y-4">
        <div className="flex items-center gap-2 text-sm font-semibold text-[#1C1B18]">
          <ShieldCheck className="w-4 h-4 text-[#2F5D50]" />
          5. Explicit Human Final Acceptance ({viewerRole})
        </div>
        <p className="text-xs text-stone-600">
          Automated verification never auto-accepts a project. Final sign-off is always an explicit human decision recorded with timestamp and attribution.
        </p>

        <form onSubmit={handleFinalAcceptance} className="space-y-3">
          <div className="flex flex-wrap gap-2">
            {(
              [
                ['accepted', 'Accept Delivery', CheckCircle2],
                ['revisions_requested', 'Request Revisions', AlertTriangle],
              ] as const
            ).map(([val, label, Icon]) => (
              <button
                key={val}
                type="button"
                onClick={() => setAcceptDecision(val)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border ${
                  acceptDecision === val
                    ? 'bg-[#1C1B18] text-white border-[#1C1B18]'
                    : 'bg-[#F8F7F4] text-stone-700 border-[#E6E2D8]'
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                {label}
              </button>
            ))}
          </div>

          <textarea
            rows={2}
            value={acceptNotes}
            onChange={(e) => setAcceptNotes(e.target.value)}
            placeholder="Record acceptance notes or requested revisions..."
            className="w-full px-3 py-2 text-sm rounded-lg border border-[#E6E2D8] bg-[#F8F7F4]"
          />

          {acceptDecision === 'accepted' && hasUnverifiedOrFailed && (
            <div className="p-3 rounded-lg bg-amber-50 border border-amber-300 space-y-2 text-xs text-amber-900">
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={ackUnverified}
                  onChange={(e) => setAckUnverified(e.target.checked)}
                  className="mt-0.5"
                />
                <span>
                  I explicitly acknowledge that one or more criteria are currently failed, unverified, or pending human review, and I accept this delivery with a recorded waiver.
                </span>
              </label>
              <input
                type="text"
                value={waiverReason}
                onChange={(e) => setWaiverReason(e.target.value)}
                placeholder="Written waiver reason (minimum 10 characters, required for audit trail)..."
                className="w-full px-3 py-1.5 text-xs rounded border border-amber-300 bg-white text-stone-800"
              />
            </div>
          )}

          <button
            type="submit"
            disabled={busy !== null}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded-lg bg-[#2F5D50] text-white hover:bg-[#254A40] disabled:opacity-60"
          >
            {busy === 'accept' ? <Loader2 className="w-4 h-4 animate-spin" /> : <ShieldCheck className="w-4 h-4" />}
            Record Human Decision
          </button>
        </form>

        {(state?.acceptances.length || 0) > 0 && (
          <div className="pt-3 border-t border-[#E6E2D8] space-y-2">
            <div className="text-xs font-semibold text-stone-600">Recorded Acceptance History</div>
            {state!.acceptances.map((a) => (
              <div key={a.id} className="p-2.5 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8] text-xs flex flex-wrap justify-between gap-2">
                <div>
                  <strong className="uppercase text-[#2F5D50]">{a.decision.replace(/_/g, ' ')}</strong> by{' '}
                  <strong>{a.accepted_by_name}</strong> ({a.accepted_by_role})
                  {a.notes && <div className="text-stone-600 mt-0.5">"{a.notes}"</div>}
                </div>
                <span className="text-stone-400">{a.created_at ? new Date(a.created_at).toLocaleString() : ''}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
