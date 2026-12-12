import React, { useEffect, useState } from 'react';
import { CheckCircle2, FileCheck2, Globe, Loader2, ShieldAlert, Upload } from 'lucide-react';
import { api } from '../services/api';
import type { DoneProofState } from '../types/api';

interface DoneProofPanelProps {
  projectId: string;
  viewerRole: 'freelancer' | 'customer';
  onProjectUpdated?: () => Promise<void> | void;
}

export function DoneProofPanel({ projectId, viewerRole, onProjectUpdated }: DoneProofPanelProps) {
  const [state, setState] = useState<DoneProofState | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const [targetUrl, setTargetUrl] = useState('');
  const [selectedEvidenceId, setSelectedEvidenceId] = useState('');
  const [evidenceNote, setEvidenceNote] = useState('');
  const [evidenceFile, setEvidenceFile] = useState<File | null>(null);
  const [waiverReason, setWaiverReason] = useState<Record<string, string>>({});
  const [acceptanceNote, setAcceptanceNote] = useState('Reviewed verified deliverables and approved delivery.');

  const loadState = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getDoneProof(projectId);
      setState(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load DoneProof state.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadState();
  }, [projectId]);

  const handleDerive = async () => {
    setBusy('derive');
    setError(null);
    try {
      const res = await api.deriveDoneProof(projectId, false);
      setState(res);
      setMessage('Acceptance criteria locked to mutually approved Brief version.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not derive criteria.');
    } finally {
      setBusy(null);
    }
  };

  const handleUploadEvidence = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy('evidence');
    setError(null);
    try {
      const fd = new FormData();
      if (evidenceNote.trim()) fd.append('evidence_note', evidenceNote.trim());
      if (evidenceFile) fd.append('file', evidenceFile);
      const uploaded = await api.uploadDoneProofEvidence(projectId, fd);
      setSelectedEvidenceId(uploaded.id);
      setEvidenceNote('');
      setEvidenceFile(null);
      await loadState();
      setMessage('Delivery evidence recorded with SHA-256 fingerprint.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Evidence upload failed.');
    } finally {
      setBusy(null);
    }
  };

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy('verify');
    setError(null);
    setMessage(null);
    try {
      const res = await api.runDoneProofVerification(projectId, {
        target_url: targetUrl.trim() || undefined,
        evidence_id: selectedEvidenceId || undefined,
      });
      setState(res);
      const latestRun = res.runs[0];
      if (latestRun) {
        setMessage(
          `Verification (${latestRun.worker_mode}): ${latestRun.passed_count} passed, ${latestRun.failed_count} failed, ${latestRun.unavailable_count} unavailable.`
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification failed.');
    } finally {
      setBusy(null);
    }
  };

  const handleReviewCriterion = async (critId: string, action: 'approve' | 'flag_issue') => {
    setBusy(critId);
    setError(null);
    try {
      const res = await api.reviewDoneProofCriterion(
        projectId,
        critId,
        action,
        action === 'approve' ? 'Customer inspected and approved criterion.' : 'Flagged for rework.'
      );
      setState(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Criterion review action failed.');
    } finally {
      setBusy(null);
    }
  };

  const handleProposeWaiver = async (critId: string) => {
    const latestRun = state?.runs[0];
    if (!latestRun) {
      setError('Run DoneProof verification first before proposing a waiver.');
      return;
    }
    const reason = (waiverReason[critId] || '').trim() || 'Mutually agreed alternative delivery artifact.';
    setBusy(`waive_${critId}`);
    setError(null);
    try {
      const res = await api.proposeDoneProofWaiver(projectId, {
        criterion_id: critId,
        verification_run_id: latestRun.id,
        reason,
      });
      setState(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not propose waiver.');
    } finally {
      setBusy(null);
    }
  };

  const handleRespondWaiver = async (waiverId: string, decision: 'approve' | 'reject') => {
    setBusy(waiverId);
    setError(null);
    try {
      const res = await api.respondDoneProofWaiver(projectId, waiverId, decision);
      setState(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not respond to waiver.');
    } finally {
      setBusy(null);
    }
  };

  const handleFinalAcceptance = async (decision: 'accepted' | 'changes_requested') => {
    const latestRun = state?.runs[0];
    if (!latestRun) {
      setError('Run a verification check first before recording final acceptance.');
      return;
    }
    setBusy('accept');
    setError(null);
    try {
      const res = await api.acceptDoneProofDelivery(projectId, {
        verification_run_id: latestRun.id,
        customer_decision: decision,
        decision_note: acceptanceNote.trim() || 'Recorded via DoneProof portal.',
      });
      setState(res);
      setMessage(
        decision === 'accepted'
          ? 'Final customer delivery acceptance recorded!'
          : 'Rework / changes requested via DoneProof.'
      );
      if (onProjectUpdated) await onProjectUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not record final acceptance.');
    } finally {
      setBusy(null);
    }
  };

  if (loading) {
    return (
      <div className="p-8 bg-white rounded-2xl border-2 border-[#171717] flex items-center gap-3 text-sm text-[#646464]">
        <Loader2 className="w-5 h-5 animate-spin text-[#4565EF]" />
        Loading DoneProof Acceptance &amp; Delivery Verification...
      </div>
    );
  }

  return (
    <div className="bg-white rounded-2xl border-2 border-[#171717] shadow-[4px_4px_0px_#171717] p-5 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="w-9 h-9 rounded-xl bg-[#EBF9F0] border border-[#5AC484] text-[#14532D] flex items-center justify-center">
            <FileCheck2 className="w-5 h-5" />
          </span>
          <div>
            <h3 className="text-lg font-bold text-[#171717]">DoneProof — Evidence-Backed Delivery Verification &amp; Acceptance</h3>
            <p className="text-xs text-[#646464]">
              Anchored strictly to the mutually approved brief. Runs pinned staging checks, document NLI checks, mutual waivers &amp; customer sign-off.
            </p>
          </div>
        </div>
        {state?.ready_for_doneproof && (
          <button
            type="button"
            onClick={handleDerive}
            disabled={busy === 'derive'}
            className="px-3.5 py-2 rounded-full bg-[#171717] hover:bg-[#4565EF] text-white text-xs font-bold cursor-pointer"
          >
            {busy === 'derive' ? 'Deriving...' : 'Sync Approved Criteria'}
          </button>
        )}
      </div>

      {error && (
        <div role="alert" className="p-3 rounded-xl bg-[#FEF2F2] border border-[#FCA5A5] text-xs text-[#991B1B]">
          {error}
        </div>
      )}
      {message && (
        <div className="p-3 rounded-xl bg-[#EBF9F0] border border-[#5AC484] text-xs text-[#14532D] font-medium">
          {message}
        </div>
      )}

      {!state?.ready_for_doneproof ? (
        <div className="p-4 rounded-xl bg-[#FFFBEB] border border-[#F59E0B] text-xs text-[#92400E] flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 shrink-0" />
          <span>{state?.blocker || 'Mutually approve a Project Brief version first to unlock DoneProof verification.'}</span>
        </div>
      ) : (
        <>
          <div className="text-xs bg-[#F8F7F2] px-3.5 py-2 rounded-xl border border-[#E3E1DC] flex flex-wrap justify-between gap-2">
            <span>
              Anchored Brief: <strong>{state.approved_brief_label}</strong>
            </span>
            <span className="font-mono text-[11px] text-[#646464]">
              Hash: {state.brief_content_hash?.slice(0, 12)}...
            </span>
          </div>

          {/* Evidence & Verification Controls */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <form onSubmit={handleUploadEvidence} className="p-4 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC] space-y-2.5">
              <div className="text-xs font-bold uppercase text-[#404040] flex items-center gap-1.5">
                <Upload className="w-3.5 h-3.5" /> 1. Submit Delivery Artifact / Release Notes
              </div>
              <textarea
                rows={2}
                value={evidenceNote}
                onChange={(e) => setEvidenceNote(e.target.value)}
                placeholder="Paste release notes or completed deliverables summary..."
                className="w-full rounded-lg border border-[#E3E1DC] bg-white px-3 py-2 text-xs"
              />
              <div className="flex flex-wrap items-center justify-between gap-2">
                <input
                  type="file"
                  accept=".txt,.md,.pdf,.docx,.png,.jpg,.jpeg,.webp"
                  onChange={(e) => setEvidenceFile(e.target.files?.[0] || null)}
                  className="text-xs"
                />
                <button
                  type="submit"
                  disabled={busy === 'evidence'}
                  className="px-3.5 py-1.5 rounded-full bg-white border-2 border-[#171717] text-xs font-bold cursor-pointer"
                >
                  {busy === 'evidence' ? 'Hashing...' : 'Save Evidence'}
                </button>
              </div>
            </form>

            <form onSubmit={handleVerify} className="p-4 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC] space-y-2.5">
              <div className="text-xs font-bold uppercase text-[#404040] flex items-center gap-1.5">
                <Globe className="w-3.5 h-3.5" /> 2. Execute DoneProof Verification Run
              </div>
              <input
                type="url"
                value={targetUrl}
                onChange={(e) => setTargetUrl(e.target.value)}
                placeholder="Public staging URL (optional, e.g. https://demo.example.com)"
                className="w-full rounded-lg border border-[#E3E1DC] bg-white px-3 py-1.5 text-xs"
              />
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={selectedEvidenceId}
                  onChange={(e) => setSelectedEvidenceId(e.target.value)}
                  className="flex-1 rounded-lg border border-[#E3E1DC] bg-white px-2.5 py-1.5 text-xs"
                >
                  <option value="">-- Select uploaded evidence note/file (optional) --</option>
                  {state.evidences.map((ev) => (
                    <option key={ev.id} value={ev.id}>
                      {ev.filename || ev.evidence_type} ({ev.file_sha256?.slice(0, 8)})
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  disabled={busy === 'verify'}
                  className="px-4 py-1.5 rounded-full bg-[#4565EF] hover:bg-[#171717] text-white text-xs font-bold cursor-pointer"
                >
                  {busy === 'verify' ? 'Verifying...' : 'Run Verification'}
                </button>
              </div>
            </form>
          </div>

          {/* Acceptance Criteria List */}
          <div className="space-y-2.5">
            <h4 className="text-xs font-bold uppercase text-[#404040]">
              Acceptance Criteria ({state.criteria.length})
            </h4>
            {state.criteria.map((c) => (
              <div key={c.id} className="p-3.5 rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="font-bold text-sm text-[#171717]">
                    <span className="font-mono text-xs text-[#4565EF] mr-1.5">{c.criterion_code}</span>
                    {c.title}
                    {c.is_exclusion_check && (
                      <span className="ml-2 px-2 py-0.5 rounded-full bg-[#FEF2F2] text-[#991B1B] text-[10px] font-bold">
                        Exclusion Guard
                      </span>
                    )}
                  </div>
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold uppercase ${
                      c.status === 'passed' || c.status === 'human_approved' || c.status === 'waived'
                        ? 'bg-[#EBF9F0] text-[#14532D]'
                        : c.status === 'failed'
                        ? 'bg-[#FEF2F2] text-[#991B1B]'
                        : 'bg-[#FFFBEB] text-[#92400E]'
                    }`}
                  >
                    {c.status.replace('_', ' ')}
                  </span>
                </div>

                {c.latest_result && (
                  <div className="text-xs bg-white p-2.5 rounded-lg border border-[#E3E1DC] text-[#404040]">
                    {c.latest_result.evidence_summary}
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-2 pt-1">
                  {viewerRole === 'customer' && c.status !== 'human_approved' && (
                    <button
                      type="button"
                      onClick={() => handleReviewCriterion(c.id, 'approve')}
                      disabled={busy === c.id}
                      className="inline-flex items-center gap-1 px-3 py-1 rounded-full bg-[#14532D] text-white text-xs font-bold cursor-pointer"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Approve Criterion
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => handleReviewCriterion(c.id, 'flag_issue')}
                    disabled={busy === c.id}
                    className="px-3 py-1 rounded-full bg-white border border-[#991B1B] text-[#991B1B] text-xs font-bold cursor-pointer"
                  >
                    Flag Issue
                  </button>
                  {state.runs.length > 0 && c.status !== 'waived' && c.status !== 'passed' && (
                    <>
                      <input
                        type="text"
                        value={waiverReason[c.id] || ''}
                        onChange={(e) => setWaiverReason((p) => ({ ...p, [c.id]: e.target.value }))}
                        placeholder="Waiver justification..."
                        className="rounded-lg border border-[#E3E1DC] bg-white px-2.5 py-1 text-xs"
                      />
                      <button
                        type="button"
                        onClick={() => handleProposeWaiver(c.id)}
                        disabled={busy === `waive_${c.id}`}
                        className="px-3 py-1 rounded-full bg-white border border-[#171717] text-xs font-bold cursor-pointer"
                      >
                        Propose Mutual Waiver
                      </button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>

          {/* Pending Waivers */}
          {state.waivers.length > 0 && (
            <div className="space-y-2">
              <h4 className="text-xs font-bold uppercase text-[#404040]">Mutual Acceptance Waivers</h4>
              {state.waivers.map((w) => (
                <div key={w.id} className="p-3 rounded-xl bg-[#FFFBEB] border border-[#F59E0B] text-xs flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <strong>{w.status.replace('_', ' ')}</strong>: {w.reason}
                    <div className="text-[11px] text-[#646464]">
                      Freelancer: {w.freelancer_approved ? 'Approved' : 'Pending'} · Customer: {w.customer_approved ? 'Approved' : 'Pending'}
                    </div>
                  </div>
                  {w.status === 'pending_counterpart' && (
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleRespondWaiver(w.id, 'approve')}
                        className="px-3 py-1 rounded-full bg-[#14532D] text-white font-bold cursor-pointer"
                      >
                        Approve Waiver
                      </button>
                      <button
                        type="button"
                        onClick={() => handleRespondWaiver(w.id, 'reject')}
                        className="px-3 py-1 rounded-full bg-white border border-[#991B1B] text-[#991B1B] font-bold cursor-pointer"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {/* Customer Final Acceptance Gate */}
          {viewerRole === 'customer' && state.runs.length > 0 && (
            <div className="p-4 rounded-xl bg-[#EBF9F0] border-2 border-[#5AC484] space-y-2.5">
              <div className="text-sm font-bold text-[#14532D]">Customer Final Delivery Sign-Off</div>
              <textarea
                rows={2}
                value={acceptanceNote}
                onChange={(e) => setAcceptanceNote(e.target.value)}
                className="w-full rounded-lg border border-[#A7F3D0] bg-white px-3 py-2 text-xs"
              />
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => handleFinalAcceptance('accepted')}
                  disabled={busy === 'accept'}
                  className="px-4 py-2 rounded-full bg-[#14532D] text-white text-xs font-bold cursor-pointer"
                >
                  Accept Final Delivery
                </button>
                <button
                  type="button"
                  onClick={() => handleFinalAcceptance('changes_requested')}
                  disabled={busy === 'accept'}
                  className="px-4 py-2 rounded-full bg-white border border-[#991B1B] text-[#991B1B] text-xs font-bold cursor-pointer"
                >
                  Request Changes
                </button>
              </div>
            </div>
          )}

          {state.final_acceptances.length > 0 && (
            <div className="p-3 rounded-xl bg-[#EBF9F0] border border-[#5AC484] text-xs text-[#14532D]">
              <strong>Latest Final Decision ({state.final_acceptances[0].customer_decision}):</strong>{' '}
              {state.final_acceptances[0].decision_note}
            </div>
          )}
        </>
      )}
    </div>
  );
}
