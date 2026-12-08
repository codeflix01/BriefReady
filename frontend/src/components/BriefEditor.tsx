import React, { useEffect, useState } from 'react';
import { Copy, Check, FileText, CheckSquare, Edit3, Save, Download } from 'lucide-react';
import type { ClarificationQuestion, GeneratedBrief } from '../types/api';

interface BriefEditorProps {
  brief: GeneratedBrief;
  questions: ClarificationQuestion[];
  markdownValue?: string;
  onMarkdownChange?: (val: string) => void;
  onSaveMarkdown?: (val: string) => Promise<void> | void;
  saving?: boolean;
  readOnly?: boolean;
}

export function BriefEditor({
  brief,
  questions,
  markdownValue,
  onMarkdownChange,
  onSaveMarkdown,
  saving = false,
  readOnly = false,
}: BriefEditorProps) {
  const [localMd, setLocalMd] = useState(markdownValue ?? brief.markdown);
  const [mode, setMode] = useState<'structured' | 'edit'>('structured');
  const [copiedBrief, setCopiedBrief] = useState(false);
  const [copiedChecklist, setCopiedChecklist] = useState(false);
  const [copiedQs, setCopiedQs] = useState(false);

  useEffect(() => {
    setLocalMd(markdownValue ?? brief.markdown);
  }, [markdownValue, brief.markdown]);

  const handleCopyBrief = async () => {
    await navigator.clipboard.writeText(localMd);
    setCopiedBrief(true);
    setTimeout(() => setCopiedBrief(false), 2000);
  };

  const handleDownloadMarkdown = () => {
    const slug = (brief.project_title || 'briefready-project-brief')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-|-$/g, '');
    const blob = new Blob([localMd], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${slug || 'project-brief'}.md`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  const handleCopyChecklist = async () => {
    const items = brief.deliverables_checklist || [];
    const text =
      items.length > 0
        ? items.map((d) => `- [ ] ${d.text}${d.source_quote ? ` (Source: "${d.source_quote}")` : ''}`).join('\n')
        : 'To be confirmed (no concrete deliverables verified yet).';
    await navigator.clipboard.writeText(text);
    setCopiedChecklist(true);
    setTimeout(() => setCopiedChecklist(false), 2000);
  };

  const handleCopyQuestions = async () => {
    const text = questions
      .map((q, idx) => `${idx + 1}. [${q.priority.toUpperCase()}] ${q.question}\n   Why it matters: ${q.reason}`)
      .join('\n\n');
    await navigator.clipboard.writeText(text || 'No open clarification questions.');
    setCopiedQs(true);
    setTimeout(() => setCopiedQs(false), 2000);
  };

  return (
    <div className="editorial-card overflow-hidden">
      <div className="px-6 py-4 border-b border-[#E3E1DC] bg-[#F8F7F2] flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <FileText className="w-5 h-5 text-[#4565EF]" />
          <div>
            <h3 className="font-bold text-[#171717] text-base">Editable Project Brief</h3>
            <p className="text-xs text-[#646464]">
              Unresolved fields stay &ldquo;To be confirmed&rdquo;. Deliverables checklist includes confirmed items only.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-full border border-[#E3E1DC] bg-white p-1 text-xs">
            <button
              type="button"
              onClick={() => setMode('structured')}
              className={`px-3.5 py-1.5 rounded-full font-semibold cursor-pointer ${
                mode === 'structured' ? 'bg-[#171717] text-white' : 'text-[#404040] hover:bg-[#F8F7F2]'
              }`}
            >
              Structured View
            </button>
            <button
              type="button"
              onClick={() => setMode('edit')}
              className={`inline-flex items-center gap-1 px-3.5 py-1.5 rounded-full font-semibold cursor-pointer ${
                mode === 'edit' ? 'bg-[#171717] text-white' : 'text-[#404040] hover:bg-[#F8F7F2]'
              }`}
            >
              <Edit3 className="w-3.5 h-3.5" />
              Edit Markdown
            </button>
          </div>

          <button
            type="button"
            onClick={handleCopyBrief}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full border border-[#171717] bg-white hover:bg-[#171717] hover:text-white text-xs font-semibold text-[#171717] transition-colors cursor-pointer"
          >
            {copiedBrief ? <Check className="w-3.5 h-3.5 text-[#5AC484]" /> : <Copy className="w-3.5 h-3.5" />}
            {copiedBrief ? 'Copied Brief' : 'Copy Brief'}
          </button>

          <button
            type="button"
            onClick={handleCopyChecklist}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full border border-[#5AC484] bg-[#EBF9F0] hover:bg-[#15803D] hover:text-white text-xs font-semibold text-[#14532D] transition-colors cursor-pointer"
          >
            {copiedChecklist ? <Check className="w-3.5 h-3.5" /> : <CheckSquare className="w-3.5 h-3.5" />}
            {copiedChecklist ? 'Copied Checklist' : 'Copy Checklist'}
          </button>

          <button
            type="button"
            onClick={handleDownloadMarkdown}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full border border-[#E3E1DC] bg-white hover:border-[#171717] text-xs font-semibold text-[#171717] transition-colors cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            Export .md
          </button>

          <button
            type="button"
            onClick={handleCopyQuestions}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full border border-[#E3E1DC] bg-white hover:border-[#171717] text-xs font-semibold text-[#171717] transition-colors cursor-pointer"
          >
            {copiedQs ? <Check className="w-3.5 h-3.5 text-[#5AC484]" /> : <Copy className="w-3.5 h-3.5" />}
            {copiedQs ? 'Copied Questions' : 'Copy Questions'}
          </button>
        </div>
      </div>

      {mode === 'edit' ? (
        <div className="p-6 space-y-3">
          <label htmlFor="brief-markdown-editor" className="block text-xs font-bold uppercase tracking-wider text-[#646464]">
            Edit Brief Markdown Directly (Original Request Stays Preserved Separately)
          </label>
          <textarea
            id="brief-markdown-editor"
            value={localMd}
            readOnly={readOnly}
            onChange={(e) => {
              setLocalMd(e.target.value);
              onMarkdownChange?.(e.target.value);
            }}
            rows={18}
            className="w-full rounded-2xl border border-[#E3E1DC] p-4 font-mono text-sm text-[#171717] bg-[#F8F7F2] focus:bg-white"
          />
          {onSaveMarkdown && !readOnly && (
            <div className="flex justify-end">
              <button
                type="button"
                disabled={saving}
                onClick={() => onSaveMarkdown(localMd)}
                className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-[#4565EF] hover:bg-[#3552D6] text-white text-sm font-semibold disabled:opacity-60 cursor-pointer"
              >
                <Save className="w-4 h-4" />
                {saving ? 'Saving...' : 'Save Brief Changes'}
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className="p-6 space-y-6">
          <div>
            <h4 className="text-2xl font-bold text-[#171717]">{brief.project_title}</h4>
            <p className="text-[15px] text-[#646464] mt-1">{brief.project_objective}</p>
          </div>

          {/* Confirmed-Only Deliverables Checklist */}
          <div className="rounded-2xl border-2 border-[#5AC484] bg-[#EBF9F0] p-5">
            <h5 className="text-xs font-bold uppercase tracking-wider text-[#14532D] flex items-center gap-1.5 mb-3">
              <CheckSquare className="w-4 h-4 text-[#15803D]" />
              Confirmed-Only Deliverables Checklist ({brief.deliverables_checklist.length})
            </h5>
            {brief.deliverables_checklist.length === 0 ? (
              <p className="text-sm text-[#404040]">To be confirmed (no concrete deliverables verified yet).</p>
            ) : (
              <ul className="space-y-2.5">
                {brief.deliverables_checklist.map((item, idx) => (
                  <li key={idx} className="flex items-start gap-2.5 text-[15px] text-[#171717]">
                    <input type="checkbox" readOnly className="mt-1.5 rounded border-[#5AC484]" aria-label={item.text} />
                    <div>
                      <span className="font-semibold">{item.text}</span>
                      {item.source_quote && (
                        <span className="ml-2 text-xs text-[#14532D] bg-white px-2.5 py-0.5 rounded-full border border-[#5AC484]/50">
                          Source: &ldquo;{item.source_quote}&rdquo;
                        </span>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Key Parameters Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {[
              { label: 'Deadline', value: brief.deadline },
              { label: 'Budget', value: brief.budget },
              { label: 'Design Preferences', value: brief.design_preferences },
              { label: 'Responsibilities', value: brief.responsibilities },
              { label: 'Acceptance Criteria', value: brief.acceptance_criteria },
            ].map((field) => {
              const isTbc = field.value === 'To be confirmed';
              return (
                <div
                  key={field.label}
                  className={`p-4 rounded-2xl border ${
                    isTbc ? 'border-[#FCA5A5] bg-[#FEF2F2]/70' : 'border-[#E3E1DC] bg-[#F8F7F2]'
                  }`}
                >
                  <div className="text-xs font-bold uppercase tracking-wider text-[#646464]">{field.label}</div>
                  <div className={`text-[15px] mt-1 font-semibold ${isTbc ? 'text-[#991B1B] italic' : 'text-[#171717]'}`}>
                    {field.value}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Constraints & Exclusions */}
          {brief.constraints.length > 0 && (
            <div className="rounded-2xl border border-[#C287D8] bg-[#F7EFFB]/60 p-4">
              <h5 className="text-xs font-bold uppercase tracking-wider text-[#581C87] mb-2">
                Explicit Constraints &amp; Exclusions
              </h5>
              <ul className="space-y-1.5 text-sm text-[#171717] list-disc list-inside">
                {brief.constraints.map((c, idx) => (
                  <li key={idx}>{c.text}</li>
                ))}
              </ul>
            </div>
          )}

          {/* Open Decisions */}
          {brief.open_decisions.length > 0 && (
            <div className="rounded-2xl border border-[#FFC83D] bg-[#FEF9E7] p-4">
              <h5 className="text-xs font-bold uppercase tracking-wider text-[#78350F] mb-2">
                Open Decisions (To Be Confirmed)
              </h5>
              <ul className="space-y-1 text-sm text-[#78350F] list-disc list-inside">
                {brief.open_decisions.map((od, idx) => (
                  <li key={idx}>{od}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
