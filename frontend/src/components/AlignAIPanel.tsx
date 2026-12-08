import React, { useEffect, useRef, useState } from 'react';
import {
  Scale,
  Lock,
  CheckCircle2,
  AlertTriangle,
  AlertOctagon,
  HelpCircle,
  Sparkles,
  Quote,
  RefreshCw,
  ShieldCheck,
  Loader2,
  MessageSquare,
} from 'lucide-react';
import { api } from '../services/api';
import type { AlignAIFinding, AlignAIState } from '../types/api';

interface AlignAIPanelProps {
  projectId: string;
  onUpdated?: () => void;
}

const STATUS_STYLE: Record<
  AlignAIFinding['alignment_status'],
  { label: string; bg: string; border: string; text: string }
> = {
  aligned: { label: 'Aligned', bg: 'bg-[#EBF9F0]', border: 'border-[#5AC484]', text: 'text-[#14532D]' },
  resolved: { label: 'Resolved', bg: 'bg-[#EBF9F0]', border: 'border-[#5AC484]', text: 'text-[#14532D]' },
  partially_aligned: { label: 'Partially Aligned', bg: 'bg-[#FEF9E7]', border: 'border-[#FFC83D]', text: 'text-[#78350F]' },
  awaiting_clarification: { label: 'Awaiting Clarification', bg: 'bg-[#FEF9E7]', border: 'border-[#FFC83D]', text: 'text-[#78350F]' },
  missing_counterpart_confirmation: { label: 'Missing Confirmation', bg: 'bg-[#F7EFFB]', border: 'border-[#C287D8]', text: 'text-[#581C87]' },
  conflicting: { label: 'Conflicting', bg: 'bg-[#FEF2F2]', border: 'border-[#DC2626]', text: 'text-[#991B1B]' },
};

export function AlignAIPanel({ projectId, onUpdated }: AlignAIPanelProps) {
  const [state, setState] = useState<AlignAIState | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [responses, setResponses] = useState<Record<string, string>>({});
  const [freeform, setFreeform] = useState('');
  const [editingForm, setEditingForm] = useState(false);

  const [activeFindingId, setActiveFindingId] = useState<string | null>(null);
  const [mediatingId, setMediatingId] = useState<string | null>(null);
  const [proposalText, setProposalText] = useState<Record<string, string>>({});
  const [proposalType, setProposalType] = useState<Record<string, string>>({});
  const [expandedEvidenceId, setExpandedEvidenceId] = useState<string | null>(null);
  const syncInFlightRef = useRef(false);
  const syncSeqRef = useRef(0);
  const prevServerSigRef = useRef<string>('');

  const loadState = async (silent = false) => {
    if (silent && syncInFlightRef.current) return;
    syncInFlightRef.current = true;
    const seq = ++syncSeqRef.current;
    try {
      const data = await api.getAlignAI(projectId);
      if (seq < syncSeqRef.current) return;
      setState(data);
      // Only hydrate editable form fields on initial/explicit load — NEVER overwrite unsaved private draft during silent background sync!
      if (!silent) {
        if (data.my_submission) {
          setResponses(data.my_submission.responses || {});
          setFreeform(data.my_submission.freeform_summary || '');
          setEditingForm(data.my_submission.status !== 'submitted');
        } else {
          setEditingForm(true);
        }
      }
      const resSig = (data.latest_alignment_run?.findings || [])
        .flatMap((f) => f.resolutions || [])
        .map((r) => `${r.id}:${r.approval_status}:${r.customer_approved}:${r.freelancer_approved}`)
        .join('|');
      const sig = `${data.both_submitted}:${data.counterpart_submission?.status || ''}:${data.latest_alignment_run?.id || ''}:${data.latest_alignment_run?.alignment_score ?? ''}:${resSig}`;
      if (prevServerSigRef.current && prevServerSigRef.current !== sig && silent) {
        onUpdated?.();
      }
      prevServerSigRef.current = sig;
    } catch (err) {
      if (!silent) {
        setError(err instanceof Error ? err.message : 'Could not load AlignAI state.');
      }
    } finally {
      syncInFlightRef.current = false;
      if (!silent) setLoading(false);
    }
  };

  useEffect(() => {
    prevServerSigRef.current = '';
    void loadState(false);
  }, [projectId]);

  // Automatic cross-dashboard sync for Expectation Twin submission status, comparison matrix & Scope Mediator resolutions
  useEffect(() => {
    if (!projectId) return;
    const tick = () => {
      if (typeof document !== 'undefined' && document.hidden) return;
      void loadState(true);
    };
    const timer = window.setInterval(tick, 3000);
    const onFocus = () => {
      if (!document.hidden) void loadState(true);
    };
    document.addEventListener('visibilitychange', onFocus);
    window.addEventListener('focus', onFocus);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onFocus);
      window.removeEventListener('focus', onFocus);
    };
  }, [projectId]);

  const handleSubmitPerspective = async (submit: boolean) => {
    const hasAnyInput =
      Object.values(responses).some((v) => String(v || '').trim().length > 0) ||
      freeform.trim().length > 0;
    if (submit && !hasAnyInput) {
      setError('Please enter your project understanding in at least one field before submitting.');
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.submitAlignAIPerspective(projectId, {
        responses,
        freeform_summary: freeform,
        submit,
      });
      await loadState();
      setNotice(
        res.both_submitted
          ? `Both independent perspectives are submitted! AlignAI calculated a ${res.alignment_score}% alignment score.`
          : submit
          ? 'Your independent understanding has been submitted. The Alignment Matrix will unlock once the other participant submits theirs.'
          : 'Draft saved.'
      );
      if (submit) setEditingForm(false);
      onUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save understanding.');
    } finally {
      setBusy(false);
    }
  };

  const handleRecompare = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.compareAlignAI(projectId, true);
      await loadState();
      setNotice('Dual-perspective expectation comparison refreshed.');
      onUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Comparison failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleMediate = async (findingId: string) => {
    setMediatingId(findingId);
    setActiveFindingId(findingId);
    setError(null);
    try {
      await api.mediateAlignAIFinding(projectId, findingId, true);
      await loadState();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not run AI Scope Mediator.');
    } finally {
      setMediatingId(null);
    }
  };

  const handleProposeResolution = async (findingId: string) => {
    const text = (proposalText[findingId] || '').trim();
    if (!text) return;
    setBusy(true);
    setError(null);
    try {
      await api.proposeAlignAIResolution(projectId, findingId, {
        resolution_type: proposalType[findingId] || 'revised_wording',
        proposed_text: text,
      });
      setProposalText((p) => ({ ...p, [findingId]: '' }));
      await loadState();
      setNotice('Resolution proposed! Counterpart approval will finalize it and update the brief draft.');
      onUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to propose resolution.');
    } finally {
      setBusy(false);
    }
  };

  const handleApproveResolution = async (resolutionId: string) => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.approveAlignAIResolution(projectId, resolutionId, true);
      await loadState();
      setNotice(
        res.mutually_approved
          ? `Resolution mutually approved! Alignment score updated to ${res.new_alignment_score}% and brief draft updated.`
          : 'Your approval has been recorded.'
      );
      onUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to approve resolution.');
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="bg-white rounded-3xl border-2 border-[#171717] p-8 flex items-center justify-center gap-2 text-sm font-semibold text-[#646464]">
        <Loader2 className="w-4 h-4 animate-spin text-[#4565EF]" /> Loading AlignAI Expectation Twin...
      </div>
    );
  }

  if (!state) return null;

  const run = state.latest_alignment_run;
  const myRoleLabel = state.my_role === 'customer' ? 'Customer' : 'Freelancer';
  const otherRoleLabel = state.my_role === 'customer' ? 'Freelancer' : 'Customer';

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="bg-white rounded-3xl border-2 border-[#171717] shadow-[5px_5px_0px_#171717] p-6 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider px-3 py-1 rounded-full bg-[#EEF2FF] text-[#1E3A8A] border border-[#4565EF]/40">
              <Scale className="w-3.5 h-3.5" /> AlignAI · Expectation Twin &amp; Scope Mediator
            </span>
            <h2 className="text-2xl font-bold text-[#171717] mt-2">
              Align expectations before development begins
            </h2>
            <p className="text-sm text-[#646464] mt-1 max-w-2xl">
              Both Customer and Freelancer independently describe their understanding of this project. AlignAI compares both
              perspectives against verified original evidence, explains exact differences neutrally, and supports mutually approved resolutions.
            </p>
          </div>

          {run && state.both_submitted ? (
            <div className="px-5 py-3.5 rounded-2xl border-2 border-[#171717] bg-[#F8F7F2] text-right min-w-[180px]">
              <div className="text-3xl font-extrabold text-[#171717]" style={{ fontFamily: 'var(--font-display)' }}>
                {run.alignment_score}%
              </div>
              <div className="text-[11px] font-bold uppercase tracking-wider text-[#4565EF]">
                Expectation Alignment
              </div>
              <div className="text-[11px] font-mono text-[#646464] mt-0.5">
                {run.score_breakdown?.numerator ?? 0} / {run.score_breakdown?.denominator ?? 0} verified items
              </div>
            </div>
          ) : (
            <div className="px-4 py-3 rounded-2xl border border-[#C287D8] bg-[#F7EFFB] text-xs text-[#581C87] max-w-xs">
              <div className="font-bold flex items-center gap-1.5">
                <Lock className="w-3.5 h-3.5" /> Independent Submission Privacy
              </div>
              <p className="mt-1">
                Alignment score and counterpart statements stay locked until both parties independently submit their understanding.
              </p>
            </div>
          )}
        </div>

        {notice && (
          <div className="p-3.5 rounded-2xl bg-[#EBF9F0] border border-[#5AC484] text-xs font-semibold text-[#14532D]">
            {notice}
          </div>
        )}
        {error && (
          <div className="p-3.5 rounded-2xl bg-[#FEF2F2] border border-[#FCA5A5] text-xs font-semibold text-[#991B1B]">
            {error}
          </div>
        )}

        {/* Independent Submission Status Strip */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
          <div className="p-4 rounded-2xl border border-[#E3E1DC] bg-[#F8F7F2] flex items-center justify-between gap-3">
            <div>
              <div className="text-xs font-bold uppercase text-[#646464]">Your Perspective ({myRoleLabel})</div>
              <div className="text-sm font-bold text-[#171717] mt-0.5">
                {state.my_submission?.status === 'submitted'
                  ? `Submitted (v${state.my_submission.version_number})`
                  : state.my_submission
                  ? 'Draft in progress'
                  : 'Not submitted yet'}
              </div>
            </div>
            <button
              type="button"
              onClick={() => setEditingForm((v) => !v)}
              className="px-3.5 py-1.5 rounded-full border border-[#171717] bg-white hover:bg-[#171717] hover:text-white text-xs font-bold transition-colors cursor-pointer"
            >
              {editingForm ? 'Hide Form' : state.my_submission?.status === 'submitted' ? 'Update Understanding' : 'Submit My Understanding'}
            </button>
          </div>

          <div className="p-4 rounded-2xl border border-[#E3E1DC] bg-[#F8F7F2] flex items-center justify-between gap-3">
            <div>
              <div className="text-xs font-bold uppercase text-[#646464]">Counterpart ({otherRoleLabel})</div>
              <div className="text-sm font-bold text-[#171717] mt-0.5">
                {state.counterpart_submission?.status === 'submitted'
                  ? state.both_submitted
                    ? `Submitted (${state.counterpart_submission.author_name || otherRoleLabel})`
                    : 'Submitted (Locked until you submit)'
                  : 'Awaiting independent submission'}
              </div>
            </div>
            {state.both_submitted && (
              <button
                type="button"
                disabled={busy}
                onClick={handleRecompare}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-[#4565EF] hover:bg-[#3251DB] text-white text-xs font-bold cursor-pointer"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />
                Re-compare
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Independent Perspective Capture Form */}
      {editingForm && (
        <div className="bg-white rounded-3xl border-2 border-[#171717] p-6 space-y-4">
          <div>
            <h3 className="text-lg font-bold text-[#171717]">
              Submit My Understanding ({myRoleLabel} Perspective)
            </h3>
            <p className="text-xs text-[#646464] mt-0.5">
              These prompts are dynamically tailored to this project. Describe your own understanding honestly — your
              counterpart will not see your draft until both sides have submitted.
            </p>
          </div>

          <div className="space-y-4">
            {state.dynamic_prompts.map((p) => (
              <div key={p.key}>
                <label htmlFor={`align-${p.key}`} className="block text-xs font-bold text-[#171717] mb-1.5">
                  {p.label}
                </label>
                <textarea
                  id={`align-${p.key}`}
                  rows={2}
                  value={responses[p.key] || ''}
                  onChange={(e) => setResponses((prev) => ({ ...prev, [p.key]: e.target.value }))}
                  placeholder={p.placeholder}
                  className="w-full rounded-2xl border border-[#E3E1DC] focus:border-[#171717] bg-[#F8F7F2] focus:bg-white p-3 text-sm text-[#171717]"
                />
              </div>
            ))}

            <div>
              <label htmlFor="align-freeform" className="block text-xs font-bold text-[#171717] mb-1.5">
                Additional notes or boundaries (optional)
              </label>
              <textarea
                id="align-freeform"
                rows={2}
                value={freeform}
                onChange={(e) => setFreeform(e.target.value)}
                placeholder="Any extra expectations, revision rules, or exclusions..."
                className="w-full rounded-2xl border border-[#E3E1DC] focus:border-[#171717] bg-[#F8F7F2] focus:bg-white p-3 text-sm text-[#171717]"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-3 pt-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => handleSubmitPerspective(false)}
              className="px-4 py-2 rounded-full border border-[#E3E1DC] bg-white hover:border-[#171717] text-xs font-bold text-[#404040] cursor-pointer"
            >
              Save Private Draft
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => handleSubmitPerspective(true)}
              className="inline-flex items-center gap-1.5 px-6 py-2.5 rounded-full bg-[#171717] hover:bg-[#4565EF] text-white text-xs font-bold transition-colors cursor-pointer"
            >
              <Sparkles className="w-3.5 h-3.5 text-[#FFC83D]" />
              {busy ? 'Submitting...' : 'Submit My Understanding'}
            </button>
          </div>
        </div>
      )}

      {/* Alignment Matrix & AI Scope Mediator (Unlocked ONLY when both parties have submitted!) */}
      {run && state.both_submitted && (
        <div className="space-y-5">
          {/* Critical Unresolved Mismatches Callout */}
          {run.critical_mismatches.length > 0 && (
            <div className="rounded-3xl bg-[#FEF2F2] border-2 border-[#DC2626] p-5 space-y-2">
              <h3 className="text-sm font-bold text-[#991B1B] flex items-center gap-2">
                <AlertOctagon className="w-4 h-4 text-[#DC2626]" />
                Critical Unresolved Expectation Mismatches ({run.critical_mismatches.length})
              </h3>
              <ul className="list-disc list-inside text-xs text-[#7F1D1D] space-y-1">
                {run.critical_mismatches.map((cm, i) => (
                  <li key={i}>{cm}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Alignment Matrix Cards */}
          <div className="bg-white rounded-3xl border-2 border-[#171717] p-6 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-lg font-bold text-[#171717]">
                  Expectation Alignment Matrix ({run.findings.length})
                </h3>
                <p className="text-xs text-[#646464]">
                  Formula: {run.score_formula} · Mode: <span className="font-mono">{run.processing_mode}</span>
                </p>
              </div>
              <div className="flex flex-wrap gap-2 text-[11px] font-bold">
                <span className="px-2.5 py-0.5 rounded-full bg-[#EBF9F0] text-[#14532D] border border-[#5AC484]">
                  Aligned/Resolved: {(run.score_breakdown?.counts?.aligned || 0) + (run.score_breakdown?.counts?.resolved || 0)}
                </span>
                <span className="px-2.5 py-0.5 rounded-full bg-[#FEF9E7] text-[#78350F] border border-[#FFC83D]">
                  Clarify/Partial: {(run.score_breakdown?.counts?.partially_aligned || 0) + (run.score_breakdown?.counts?.awaiting_clarification || 0)}
                </span>
                <span className="px-2.5 py-0.5 rounded-full bg-[#F7EFFB] text-[#581C87] border border-[#C287D8]">
                  Unconfirmed: {run.score_breakdown?.counts?.missing_counterpart_confirmation || 0}
                </span>
                <span className="px-2.5 py-0.5 rounded-full bg-[#FEF2F2] text-[#991B1B] border border-[#DC2626]">
                  Conflicting: {run.score_breakdown?.counts?.conflicting || 0}
                </span>
              </div>
            </div>

            <div className="space-y-4">
              {run.findings.map((f) => {
                const st = STATUS_STYLE[f.alignment_status] || STATUS_STYLE.awaiting_clarification;
                const isMedOpen = activeFindingId === f.id || Boolean(f.mediation_evidence?.neutral_summary);
                return (
                  <div key={f.id} className={`rounded-2xl border-2 ${st.border} bg-[#F8F7F2]/60 p-4 space-y-3`}>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className={`text-[11px] font-bold uppercase px-2.5 py-0.5 rounded-full border ${st.bg} ${st.border} ${st.text}`}>
                            {st.label}
                          </span>
                          <span className="text-[11px] font-bold uppercase px-2 py-0.5 rounded-full bg-white border border-[#E3E1DC] text-[#404040]">
                            Impact: {f.impact_level}
                          </span>
                          <span className="text-[11px] text-[#646464] capitalize">
                            {f.disagreement_category.replace(/_/g, ' ')}
                          </span>
                        </div>
                        <h4 className="font-bold text-[15px] text-[#171717] mt-1.5">{f.topic_title}</h4>
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        {f.original_evidence_quote && (
                          <button
                            type="button"
                            onClick={() => setExpandedEvidenceId(expandedEvidenceId === f.id ? null : f.id)}
                            className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-white border border-[#E3E1DC] hover:border-[#171717] text-xs font-semibold text-[#171717] cursor-pointer"
                          >
                            <Quote className="w-3 h-3 text-[#4565EF]" />
                            Compare Evidence
                          </button>
                        )}
                        {f.alignment_status !== 'aligned' && f.alignment_status !== 'resolved' && (
                          <button
                            type="button"
                            disabled={mediatingId === f.id}
                            onClick={() => handleMediate(f.id)}
                            className="inline-flex items-center gap-1 px-3.5 py-1 rounded-full bg-[#171717] hover:bg-[#4565EF] text-white text-xs font-bold cursor-pointer"
                          >
                            {mediatingId === f.id ? <Loader2 className="w-3 h-3 animate-spin" /> : <Scale className="w-3 h-3 text-[#FFC83D]" />}
                            AI Scope Mediator
                          </button>
                        )}
                      </div>
                    </div>

                    {/* Side-by-side Customer vs Freelancer Interpretations */}
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                      <div className="p-3 rounded-xl bg-white border border-[#E3E1DC]">
                        <div className="font-bold uppercase text-[#4565EF] mb-1">Customer Submitted Interpretation</div>
                        <p className="text-[#171717] leading-relaxed">
                          {f.customer_statement || <em className="text-[#8A8A8A]">Not mentioned in customer submission</em>}
                        </p>
                      </div>
                      <div className="p-3 rounded-xl bg-white border border-[#E3E1DC]">
                        <div className="font-bold uppercase text-[#FF793E] mb-1">Freelancer Submitted Interpretation</div>
                        <p className="text-[#171717] leading-relaxed">
                          {f.freelancer_statement || <em className="text-[#8A8A8A]">Not mentioned in freelancer submission</em>}
                        </p>
                      </div>
                    </div>

                    {/* Exact Documented Difference & Why It Matters */}
                    <div className="text-xs text-[#404040] space-y-1">
                      <p><strong>Documented difference:</strong> {f.exact_difference}</p>
                      <p><strong>Why it matters:</strong> {f.why_it_matters}</p>
                    </div>

                    {/* Original Source Evidence Popover */}
                    {expandedEvidenceId === f.id && f.original_evidence_quote && (
                      <div className="p-3 rounded-xl bg-[#EEF2FF] border border-[#4565EF]/40 text-xs text-[#1E3A8A]">
                        <div className="font-bold uppercase mb-1">
                          Original Project Request Evidence ({f.original_source_code || 'SRC-001'})
                        </div>
                        <p className="italic">&ldquo;{f.original_evidence_quote}&rdquo;</p>
                      </div>
                    )}

                    {/* Neutral AI Scope Mediator & Resolution Workflow */}
                    {isMedOpen && f.alignment_status !== 'aligned' && (
                      <div className="p-4 rounded-2xl bg-white border border-[#171717] space-y-3">
                        {f.mediation_evidence?.neutral_summary && (
                          <div className="space-y-2">
                            <div className="flex items-center justify-between text-xs">
                              <span className="font-bold text-[#171717] flex items-center gap-1.5">
                                <Scale className="w-3.5 h-3.5 text-[#4565EF]" /> Neutral AI Scope Mediator
                              </span>
                              <span className="font-mono text-[11px] text-[#646464]">
                                {f.mediation_evidence.mediation_mode}
                              </span>
                            </div>
                            <p className="text-xs text-[#404040] leading-relaxed">
                              {f.mediation_evidence.neutral_summary}
                            </p>
                            {f.mediation_evidence.neutral_options && f.mediation_evidence.neutral_options.length > 0 && (
                              <div className="flex flex-wrap gap-1.5 pt-1">
                                {f.mediation_evidence.neutral_options.map((opt, oi) => (
                                  <button
                                    key={oi}
                                    type="button"
                                    onClick={() => {
                                      setProposalText((p) => ({ ...p, [f.id]: opt.suggested_wording }));
                                      setProposalType((p) => ({ ...p, [f.id]: opt.resolution_type }));
                                    }}
                                    className="text-[11px] px-3 py-1 rounded-full bg-[#F8F7F2] border border-[#171717] hover:bg-[#FFC83D] font-semibold text-[#171717] cursor-pointer"
                                  >
                                    Use: {opt.label}
                                  </button>
                                ))}
                              </div>
                            )}
                          </div>
                        )}

                        {/* Existing Proposed Resolutions + Mutual Approval */}
                        {f.resolutions && f.resolutions.length > 0 && (
                          <div className="space-y-2 pt-2 border-t border-[#E3E1DC]">
                            <div className="text-xs font-bold text-[#171717]">Resolution Proposals &amp; Mutual Approval</div>
                            {f.resolutions.map((res) => {
                              const iAlreadyApproved =
                                (state.my_role === 'customer' && res.customer_approved) ||
                                (state.my_role === 'freelancer' && res.freelancer_approved);
                              return (
                                <div key={res.id} className="p-3 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC] flex flex-wrap items-center justify-between gap-2 text-xs">
                                  <div className="space-y-0.5 max-w-2xl">
                                    <div className="font-bold text-[#171717]">
                                      [{res.resolution_type.replace(/_/g, ' ')}] by {res.proposed_by_name} ({res.proposed_by_role})
                                    </div>
                                    <p className="text-[#404040]">{res.proposed_text}</p>
                                    <div className="text-[11px] font-semibold text-[#646464]">
                                      Customer: {res.customer_approved ? 'Approved' : 'Pending'} · Freelancer:{' '}
                                      {res.freelancer_approved ? 'Approved' : 'Pending'}
                                    </div>
                                  </div>
                                  {res.approval_status === 'mutually_approved' ? (
                                    <span className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-[#EBF9F0] border border-[#5AC484] text-[#14532D] font-bold">
                                      <CheckCircle2 className="w-3.5 h-3.5" /> Mutually Approved
                                    </span>
                                  ) : !iAlreadyApproved ? (
                                    <button
                                      type="button"
                                      disabled={busy}
                                      onClick={() => handleApproveResolution(res.id)}
                                      className="inline-flex items-center gap-1 px-4 py-1.5 rounded-full bg-[#5AC484] hover:bg-[#44B06E] text-[#171717] font-bold cursor-pointer"
                                    >
                                      <ShieldCheck className="w-3.5 h-3.5" /> Approve Resolution
                                    </button>
                                  ) : (
                                    <span className="px-3 py-1 rounded-full bg-[#FEF9E7] border border-[#FFC83D] text-[#78350F] font-bold">
                                      Awaiting {otherRoleLabel}
                                    </span>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )}

                        {/* Propose New Resolution Form */}
                        {f.alignment_status !== 'resolved' && (
                          <div className="pt-2 border-t border-[#E3E1DC] space-y-2">
                            <div className="flex flex-wrap items-center gap-2">
                              <select
                                value={proposalType[f.id] || 'revised_wording'}
                                onChange={(e) => setProposalType((p) => ({ ...p, [f.id]: e.target.value }))}
                                className="rounded-full border border-[#E3E1DC] bg-[#F8F7F2] px-3 py-1 text-xs font-semibold text-[#171717]"
                              >
                                <option value="revised_wording">Proposed Revised Wording</option>
                                <option value="customer_clarification">Customer Clarification</option>
                                <option value="freelancer_clarification">Freelancer Clarification</option>
                                <option value="explicit_exclusion">Explicit Exclusion</option>
                                <option value="deferred_decision">Defer to Phase 2</option>
                                <option value="new_scope_request">New Scope Addition</option>
                              </select>
                            </div>
                            <div className="flex gap-2">
                              <input
                                type="text"
                                value={proposalText[f.id] || ''}
                                onChange={(e) => setProposalText((p) => ({ ...p, [f.id]: e.target.value }))}
                                placeholder="Write agreed wording or click a neutral option above..."
                                className="flex-1 rounded-xl border border-[#E3E1DC] px-3 py-2 text-xs text-[#171717]"
                              />
                              <button
                                type="button"
                                disabled={busy || !(proposalText[f.id] || '').trim()}
                                onClick={() => handleProposeResolution(f.id)}
                                className="inline-flex items-center gap-1 px-4 py-2 rounded-xl bg-[#4565EF] hover:bg-[#3251DB] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
                              >
                                <MessageSquare className="w-3.5 h-3.5" /> Propose Resolution
                              </button>
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
