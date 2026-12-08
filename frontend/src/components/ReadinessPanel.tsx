import React from 'react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from 'recharts';
import { AlertCircle, Gauge, TrendingUp } from 'lucide-react';
import type { ReadinessResult } from '../types/api';

export function ReadinessPanel({ readiness }: { readiness: ReadinessResult }) {
  const scoreColor =
    readiness.score >= 80
      ? 'text-[#14532D] bg-[#EBF9F0] border-[#5AC484]'
      : readiness.score >= 50
      ? 'text-[#78350F] bg-[#FEF9E7] border-[#FFC83D]'
      : 'text-[#991B1B] bg-[#FEF2F2] border-[#FCA5A5]';

  const chartData = (readiness.categories || [])
    .filter((c) => c.applicable)
    .map((c) => ({
      name: c.label.replace(' & ', '/').split(' ')[0],
      fullLabel: c.label,
      score: Math.round(c.score),
      weight: c.effective_weight,
    }));

  return (
    <div className="editorial-card p-6 space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-[#4565EF]">
            <Gauge className="w-4 h-4" />
            Deterministic Requirement Readiness
          </div>
          <h3 className="text-xl font-bold text-[#171717] mt-1">{readiness.label}</h3>
          <p className="text-sm text-[#646464] mt-0.5">
            Measures requirement completeness across 7 weighted dimensions — separate from AI accuracy or task execution progress.
          </p>
        </div>
        <div className={`px-5 py-3 rounded-2xl border-2 text-right ${scoreColor}`}>
          <div className="text-3xl font-extrabold leading-none" style={{ fontFamily: 'var(--font-display)' }}>
            {readiness.score}%
          </div>
          <div className="text-[11px] font-bold uppercase tracking-wider mt-1">
            Readiness Score
            {typeof readiness.score_delta === 'number' && readiness.score_delta !== 0 && (
              <span className="ml-1.5 px-1.5 py-0.5 rounded bg-white/80 text-[#171717]">
                {readiness.score_delta > 0 ? `+${readiness.score_delta}` : readiness.score_delta} pts
              </span>
            )}
          </div>
        </div>
      </div>

      {readiness.change_summary && readiness.change_summary.length > 0 && (
        <div className="rounded-2xl bg-[#EEF2FF] border border-[#4565EF]/40 px-4 py-3 text-xs text-[#1E3A8A] font-medium">
          {readiness.change_summary.join(' ')}
        </div>
      )}

      {chartData.length > 0 && (
        <div className="h-52 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartData} margin={{ top: 8, right: 12, left: -16, bottom: 4 }}>
              <XAxis dataKey="name" tick={{ fontSize: 12, fill: '#404040' }} />
              <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: '#646464' }} />
              <Tooltip
                formatter={(val: number, _name, props: { payload?: { fullLabel?: string; weight?: number } }) => [
                  `${val}% (Weight: ${props.payload?.weight ?? 0}%)`,
                  props.payload?.fullLabel ?? 'Score',
                ]}
              />
              <Bar dataKey="score" radius={[8, 8, 0, 0]}>
                {chartData.map((entry, idx) => (
                  <Cell
                    key={idx}
                    fill={entry.score >= 80 ? '#5AC484' : entry.score >= 40 ? '#FFC83D' : '#FF793E'}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {readiness.critical_unresolved?.length > 0 && (
        <div className="rounded-2xl bg-[#FEF2F2] border border-[#FCA5A5] p-4">
          <h4 className="text-xs font-bold uppercase tracking-wider text-[#991B1B] flex items-center gap-1.5 mb-2">
            <AlertCircle className="w-4 h-4" />
            Critical Unresolved Decisions ({readiness.critical_unresolved.length})
          </h4>
          <ul className="space-y-1 text-sm text-[#7F1D1D] list-disc list-inside">
            {readiness.critical_unresolved.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      {readiness.improvement_actions?.length > 0 && (
        <div className="rounded-2xl bg-[#F8F7F2] border border-[#E3E1DC] p-4">
          <h4 className="text-xs font-bold uppercase tracking-wider text-[#171717] flex items-center gap-1.5 mb-2">
            <TrendingUp className="w-4 h-4 text-[#4565EF]" />
            How to Improve Readiness
          </h4>
          <ul className="space-y-1 text-sm text-[#404040] list-disc list-inside">
            {readiness.improvement_actions.map((act, i) => (
              <li key={i}>{act}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
