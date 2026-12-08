import React, { useMemo, useRef, useState } from 'react';
import { ShieldCheck, AlertTriangle, CheckCircle2, Quote, Info, Copy, Check, Ban } from 'lucide-react';
import type { RequirementItem } from '../types/api';
import { StatusBadge } from './StatusBadge';

interface EvidenceCanvasProps {
  originalRequest: string;
  requirements: RequirementItem[];
  selectedReqId: string | null;
  onSelectReq: (id: string) => void;
  onUpdateStatus?: (req: RequirementItem, newStatus: 'confirmed' | 'unclear' | 'rejected') => void;
}

interface TextSegment {
  text: string;
  req?: RequirementItem;
}

export function EvidenceCanvas({
  originalRequest,
  requirements,
  selectedReqId,
  onSelectReq,
  onUpdateStatus,
}: EvidenceCanvasProps) {
  const highlightRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [copiedOriginal, setCopiedOriginal] = useState(false);

  const segments = useMemo<TextSegment[]>(() => {
    const valid = requirements
      .filter(
        (r) =>
          (!r.source_id || r.source_id === 'SRC-001') &&
          r.exact_match_verified &&
          r.source_start >= 0 &&
          r.source_end > r.source_start &&
          r.source_end <= originalRequest.length
      )
      .sort((a, b) => a.source_start - b.source_start || (b.source_end - b.source_start) - (a.source_end - a.source_start));

    const selected = valid.find((r) => r.id === selectedReqId);
    const chosen: RequirementItem[] = [];
    if (selected) chosen.push(selected);
    for (const r of valid) {
      if (selected && r.id === selected.id) continue;
      const overlaps = chosen.some((c) => !(r.source_end <= c.source_start || r.source_start >= c.source_end));
      if (!overlaps) chosen.push(r);
    }
    chosen.sort((a, b) => a.source_start - b.source_start);

    const out: TextSegment[] = [];
    let cursor = 0;
    for (const r of chosen) {
      if (r.source_start > cursor) {
        out.push({ text: originalRequest.slice(cursor, r.source_start) });
      }
      out.push({ text: originalRequest.slice(r.source_start, r.source_end), req: r });
      cursor = r.source_end;
    }
    if (cursor < originalRequest.length) {
      out.push({ text: originalRequest.slice(cursor) });
    }
    return out;
  }, [originalRequest, requirements, selectedReqId]);

  const handleCardSelect = (reqId: string) => {
    onSelectReq(reqId);
    setTimeout(() => {
      highlightRefs.current[reqId]?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 40);
  };

  const handleCopyOriginal = async () => {
    await navigator.clipboard.writeText(originalRequest);
    setCopiedOriginal(true);
    setTimeout(() => setCopiedOriginal(false), 1800);
  };

  const confirmedPositive = requirements.filter((r) => r.status === 'confirmed' && r.requirement_type !== 'negative_constraint');
  const negativeConstraints = requirements.filter((r) => r.status === 'confirmed' && r.requirement_type === 'negative_constraint');
  const unclear = requirements.filter((r) => r.status === 'unclear');

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
      {/* Left: Unmodified Original Request Source Canvas */}
      <div className="lg:col-span-5 bg-white rounded-3xl border-2 border-[#171717] shadow-[4px_4px_0px_#171717] overflow-hidden flex flex-col h-fit lg:sticky lg:top-24">
        <div className="px-5 py-4 border-b border-[#E3E1DC] flex items-center justify-between bg-[#171717] text-white">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-[#5AC484]" />
            <span className="text-xs font-bold uppercase tracking-wider text-[#F8F7F2]">
              EvidenceTrace Source Canvas
            </span>
          </div>
          <button
            type="button"
            onClick={handleCopyOriginal}
            className="inline-flex items-center gap-1 text-[11px] font-semibold px-2.5 py-1 rounded-full bg-white/15 hover:bg-white/25 text-white transition-colors cursor-pointer"
          >
            {copiedOriginal ? <Check className="w-3 h-3 text-[#5AC484]" /> : <Copy className="w-3 h-3" />}
            {copiedOriginal ? 'Copied' : 'Copy original'}
          </button>
        </div>

        <div className="p-5 flex-1 bg-[#F8F7F2]">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[11px] font-bold uppercase tracking-wider text-[#646464]">
              Unmodified Original Request
            </span>
            <span className="text-[11px] font-mono text-[#646464]">{originalRequest.length} chars</span>
          </div>
          <div className="bg-white text-[#171717] rounded-2xl p-5 leading-relaxed text-[15.5px] whitespace-pre-wrap border border-[#E3E1DC]">
            {segments.map((seg, i) => {
              if (!seg.req) return <span key={i}>{seg.text}</span>;
              const isSelected = seg.req.id === selectedReqId;
              const isNeg = seg.req.requirement_type === 'negative_constraint';
              const isConfirmed = seg.req.status === 'confirmed';
              const baseCls = isNeg
                ? isSelected
                  ? 'bg-[#C287D8] text-[#171717] ring-2 ring-[#171717]'
                  : 'bg-[#F7EFFB] text-[#581C87] border-b-2 border-[#C287D8] hover:bg-[#EFE0F8]'
                : isConfirmed
                ? isSelected
                  ? 'bg-[#5AC484] text-[#171717] ring-2 ring-[#171717]'
                  : 'bg-[#EBF9F0] text-[#14532D] border-b-2 border-[#5AC484] hover:bg-[#D5F5E3]'
                : isSelected
                ? 'bg-[#FFC83D] text-[#171717] ring-2 ring-[#171717]'
                : 'bg-[#FEF9E7] text-[#78350F] border-b-2 border-[#FFC83D] hover:bg-[#FDE68A]';

              return (
                <button
                  key={`${seg.req.id}-${i}`}
                  ref={(el) => {
                    if (seg.req) highlightRefs.current[seg.req.id] = el;
                  }}
                  type="button"
                  onClick={() => onSelectReq(seg.req!.id)}
                  className={`inline px-1.5 py-0.5 rounded-md transition-all cursor-pointer font-semibold ${baseCls}`}
                  title={`${seg.req.req_code}: ${seg.req.title} (${seg.req.status})`}
                >
                  {seg.text}
                </button>
              );
            })}
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-3 text-xs text-[#404040] font-medium">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-3 rounded-full bg-[#5AC484] border border-[#171717]/20 inline-block" /> Confirmed ({confirmedPositive.length})
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-3 h-3 rounded-full bg-[#FFC83D] border border-[#171717]/20 inline-block" /> Unclear ({unclear.length})
            </span>
            {negativeConstraints.length > 0 && (
              <span className="inline-flex items-center gap-1.5">
                <span className="w-3 h-3 rounded-full bg-[#C287D8] border border-[#171717]/20 inline-block" /> Excluded ({negativeConstraints.length})
              </span>
            )}
          </div>
          <p className="mt-3 text-xs text-[#646464] flex items-start gap-1.5">
            <Info className="w-3.5 h-3.5 mt-0.5 shrink-0 text-[#4565EF]" />
            Click any requirement card on the right to highlight its exact verbatim phrase in the original text.
          </p>
        </div>
      </div>

      {/* Right: Verified Requirements Cards */}
      <div className="lg:col-span-7 space-y-6">
        {/* Confirmed Positive Requirements */}
        <div>
          <h3 className="text-sm font-bold uppercase tracking-wider text-[#14532D] mb-3 flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-[#5AC484]" />
            Confirmed Requirements ({confirmedPositive.length})
          </h3>
          {confirmedPositive.length === 0 ? (
            <div className="p-4 rounded-2xl border border-dashed border-[#D4D2CC] bg-white text-sm text-[#646464]">
              No explicitly confirmed requirements verified yet.
            </div>
          ) : (
            <div className="space-y-3">
              {confirmedPositive.map((req) => {
                const active = req.id === selectedReqId;
                return (
                  <div
                    key={req.id}
                    onClick={() => handleCardSelect(req.id)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => e.key === 'Enter' && handleCardSelect(req.id)}
                    className={`p-4 rounded-2xl border-2 bg-white transition-all cursor-pointer ${
                      active
                        ? 'border-[#171717] shadow-[3px_3px_0px_#5AC484]'
                        : 'border-[#E3E1DC] hover:border-[#5AC484]'
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="text-xs font-mono font-bold text-[#646464]">{req.req_code}</span>
                          <h4 className="font-bold text-[#171717] text-[15px]">{req.title}</h4>
                        </div>
                        <p className="text-sm text-[#646464] mt-1">{req.description}</p>
                        {req.priority_justification && (
                          <p className="text-[11px] text-[#4565EF] mt-1 font-medium">
                            <span className="uppercase font-bold mr-1">
                              {req.priority} ({req.priority_source === 'customer_confirmed' ? 'Customer priority' : 'AI-suggested'}):
                            </span>
                            {req.priority_justification}
                          </p>
                        )}
                      </div>
                      <div className="flex flex-col items-end gap-1">
                        <StatusBadge status={req.status} />
                        {req.verification_label && (
                          <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-[#F8F7F2] border border-[#E3E1DC] text-[#404040]">
                            {req.verification_label}
                          </span>
                        )}
                      </div>
                    </div>

                    {req.source_quote && (
                      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 pt-2.5 border-t border-[#F0EFEA] text-xs">
                        <span className="inline-flex items-center gap-1.5 text-[#14532D] bg-[#EBF9F0] px-2.5 py-1 rounded-lg font-semibold">
                          <Quote className="w-3 h-3 text-[#15803D]" />
                          &ldquo;{req.source_quote}&rdquo;
                        </span>
                        <span className="text-[#646464] font-mono">
                          {req.source_id && (
                            <span className="mr-1.5 px-1.5 py-0.5 rounded bg-[#EEF2FF] text-[#1E3A8A] font-bold">
                              {req.source_id}
                              {req.source_filename ? ` · ${req.source_filename}` : req.source_title ? ` · ${req.source_title}` : ''}
                              {req.page_number && req.page_number > 1 ? ` · p.${req.page_number}` : ''}
                            </span>
                          )}
                          {req.exact_match_verified
                            ? `Verified [${req.source_start}:${req.source_end}] · NLI: ${req.semantic_support}`
                            : 'Unverified quote'}
                        </span>
                      </div>
                    )}

                    {onUpdateStatus && (
                      <div className="mt-2.5 flex items-center gap-2 justify-end" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          onClick={() => onUpdateStatus(req, 'unclear')}
                          className="text-xs font-semibold px-3 py-1 rounded-full border border-[#FFC83D] bg-[#FEF9E7] text-[#78350F] hover:bg-[#FDE68A] cursor-pointer"
                        >
                          Mark Unclear
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Explicit Negative Constraints (Exclusions — Soft Lilac) */}
        {negativeConstraints.length > 0 && (
          <div>
            <h3 className="text-sm font-bold uppercase tracking-wider text-[#581C87] mb-3 flex items-center gap-2">
              <Ban className="w-4 h-4 text-[#C287D8]" />
              Explicit Exclusions / Negative Constraints ({negativeConstraints.length})
            </h3>
            <div className="space-y-3">
              {negativeConstraints.map((req) => {
                const active = req.id === selectedReqId;
                return (
                  <div
                    key={req.id}
                    onClick={() => handleCardSelect(req.id)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => e.key === 'Enter' && handleCardSelect(req.id)}
                    className={`p-4 rounded-2xl border-2 bg-[#FDFBFF] transition-all cursor-pointer ${
                      active
                        ? 'border-[#171717] shadow-[3px_3px_0px_#C287D8]'
                        : 'border-[#E6D4F0] hover:border-[#C287D8]'
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="text-xs font-mono font-bold text-[#646464]">{req.req_code}</span>
                          <h4 className="font-bold text-[#171717] text-[15px]">{req.title}</h4>
                        </div>
                        <p className="text-sm text-[#646464] mt-1">{req.description}</p>
                      </div>
                      <StatusBadge status="negative_constraint" />
                    </div>
                    {req.source_quote && (
                      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 pt-2.5 border-t border-[#F3E8FF] text-xs">
                        <span className="inline-flex items-center gap-1.5 text-[#581C87] bg-[#F7EFFB] px-2.5 py-1 rounded-lg font-semibold">
                          <Quote className="w-3 h-3 text-[#7E22CE]" />
                          &ldquo;{req.source_quote}&rdquo;
                        </span>
                        <span className="text-[#646464] font-mono">
                          {req.source_id && (
                            <span className="mr-1.5 px-1.5 py-0.5 rounded bg-[#F7EFFB] text-[#581C87] font-bold">
                              {req.source_id}
                              {req.source_filename ? ` · ${req.source_filename}` : req.source_title ? ` · ${req.source_title}` : ''}
                              {req.page_number && req.page_number > 1 ? ` · p.${req.page_number}` : ''}
                            </span>
                          )}
                          Verified [{req.source_start}:{req.source_end}] · NLI: {req.semantic_support}
                        </span>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Unclear & Vague Statements */}
        <div>
          <h3 className="text-sm font-bold uppercase tracking-wider text-[#78350F] mb-3 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-[#FF793E]" />
            Unclear &amp; Vague Statements ({unclear.length})
          </h3>
          {unclear.length === 0 ? (
            <div className="p-4 rounded-2xl border border-dashed border-[#D4D2CC] bg-white text-sm text-[#646464]">
              No vague or ambiguous terms detected.
            </div>
          ) : (
            <div className="space-y-3">
              {unclear.map((req) => {
                const active = req.id === selectedReqId;
                return (
                  <div
                    key={req.id}
                    onClick={() => handleCardSelect(req.id)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => e.key === 'Enter' && handleCardSelect(req.id)}
                    className={`p-4 rounded-2xl border-2 bg-white transition-all cursor-pointer ${
                      active
                        ? 'border-[#171717] shadow-[3px_3px_0px_#FFC83D]'
                        : 'border-[#E3E1DC] hover:border-[#FFC83D]'
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-mono font-bold text-[#646464]">{req.req_code}</span>
                          <h4 className="font-bold text-[#171717] text-[15px]">{req.title}</h4>
                        </div>
                        <p className="text-sm text-[#646464] mt-1">{req.uncertainty_reason || req.description}</p>
                        {req.priority_justification && (
                          <p className="text-[11px] text-[#B45309] mt-1 font-medium">
                            {req.priority_justification}
                          </p>
                        )}
                      </div>
                      <div className="flex flex-col items-end gap-1">
                        <StatusBadge status={req.status} />
                        {req.verification_label && (
                          <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-[#FEF9E7] border border-[#FFC83D] text-[#78350F]">
                            {req.verification_label}
                          </span>
                        )}
                      </div>
                    </div>

                    {req.source_quote && (
                      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 pt-2.5 border-t border-[#F0EFEA] text-xs">
                        <span className="inline-flex items-center gap-1.5 text-[#78350F] bg-[#FEF9E7] px-2.5 py-1 rounded-lg font-semibold">
                          <Quote className="w-3 h-3 text-[#B45309]" />
                          &ldquo;{req.source_quote}&rdquo;
                        </span>
                        <span className="text-[#646464] font-mono">
                          {req.source_id && (
                            <span className="mr-1.5 px-1.5 py-0.5 rounded bg-[#FEF9E7] text-[#78350F] font-bold">
                              {req.source_id}
                              {req.source_filename ? ` · ${req.source_filename}` : req.source_title ? ` · ${req.source_title}` : ''}
                              {req.page_number && req.page_number > 1 ? ` · p.${req.page_number}` : ''}
                            </span>
                          )}
                          {req.exact_match_verified ? `Span [${req.source_start}:${req.source_end}]` : 'Needs human review'}
                        </span>
                      </div>
                    )}

                    {onUpdateStatus && (
                      <div className="mt-2.5 flex items-center gap-2 justify-end" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          onClick={() => onUpdateStatus(req, 'confirmed')}
                          className="text-xs font-semibold px-3 py-1 rounded-full border border-[#5AC484] bg-[#EBF9F0] text-[#14532D] hover:bg-[#D5F5E3] cursor-pointer"
                        >
                          Confirm Manually
                        </button>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
