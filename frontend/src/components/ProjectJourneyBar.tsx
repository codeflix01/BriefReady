import React from 'react';
import { ArrowRight, CheckCircle2, Circle, Compass } from 'lucide-react';
import type { ProjectJourney } from '../types/api';

interface ProjectJourneyBarProps {
  journey?: ProjectJourney;
  role: 'freelancer' | 'customer';
  onNavigateSection: (section: string) => void;
  compact?: boolean;
}

export function ProjectJourneyBar({
  journey,
  role,
  onNavigateSection,
  compact = false,
}: ProjectJourneyBarProps) {
  if (!journey || !journey.stages || journey.stages.length === 0) return null;

  const next = journey.next_recommended_action;

  return (
    <section className="editorial-card p-5 space-y-4" aria-label="Project Journey">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Compass className="w-4 h-4 text-[#4565EF]" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-[#646464]">
            Project Journey (Live Status)
          </h2>
        </div>
        <span className="text-[11px] text-[#646464]">
          Click any step to review or jump directly
        </span>
      </div>

      {/* 7-Stage Stepper */}
      <ol className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2">
        {journey.stages.map((st, idx) => {
          const target = role === 'customer' ? st.customer_section : st.freelancer_section;
          const isDone = st.status === 'completed';
          const isCurrent = st.status === 'current';
          return (
            <li key={st.key}>
              <button
                type="button"
                onClick={() => onNavigateSection(target)}
                className={`w-full text-left p-2.5 rounded-2xl border transition-all cursor-pointer flex items-start gap-2 ${
                  isDone
                    ? 'bg-[#EBF9F0] border-[#5AC484] text-[#14532D]'
                    : isCurrent
                    ? 'bg-[#EEF2FF] border-2 border-[#4565EF] text-[#1E3A8A] shadow-sm'
                    : 'bg-[#F8F7F2] border-[#E3E1DC] text-[#646464] hover:border-[#171717]'
                }`}
              >
                <span className="mt-0.5 shrink-0">
                  {isDone ? (
                    <CheckCircle2 className="w-4 h-4 text-[#15803D]" />
                  ) : isCurrent ? (
                    <span className="w-4 h-4 rounded-full bg-[#4565EF] text-white text-[10px] font-bold flex items-center justify-center">
                      {idx + 1}
                    </span>
                  ) : (
                    <Circle className="w-4 h-4 text-[#A3A3A3]" />
                  )}
                </span>
                <span className="text-[11px] font-bold leading-snug">{st.label}</span>
              </button>
            </li>
          );
        })}
      </ol>

      {/* Next Recommended Action Callout */}
      {!compact && next && (
        <div className="rounded-2xl bg-[#171717] text-white px-5 py-3.5 flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-[200px] flex-1">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[#FFC83D]">
              Next Recommended Action
            </div>
            <div className="text-sm font-bold mt-0.5">{next.title}</div>
            <p className="text-xs text-[#D4D2CB] mt-0.5">{next.description}</p>
          </div>
          <button
            type="button"
            onClick={() => onNavigateSection(next.target_section)}
            className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-[#FFC83D] hover:bg-[#F5BA26] text-[#171717] text-xs font-extrabold transition-colors cursor-pointer shrink-0"
          >
            {next.cta_label}
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
    </section>
  );
}
