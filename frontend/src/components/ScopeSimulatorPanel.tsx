import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Calculator,
  CheckCircle2,
  Clock,
  GitCompare,
  Loader2,
  Plus,
  Send,
  ShieldAlert,
  Sliders,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { api } from '../services/api';
import type {
  ScopeSimulationComparison,
  ScopeSimulationItem,
  TaskItem,
} from '../types/api';

interface ScopeSimulatorPanelProps {
  projectId: string;
  viewerRole: 'freelancer' | 'customer';
  tasks: TaskItem[];
  onSubmittedForApproval?: () => void;
}

export function ScopeSimulatorPanel({
  projectId,
  viewerRole,
  tasks,
  onSubmittedForApproval,
}: ScopeSimulatorPanelProps) {
  const [simulations, setSimulations] = useState<ScopeSimulationItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Create form
  const [title, setTitle] = useState('');
  const [changeText, setChangeText] = useState('');
  const [hoursPerDay, setHoursPerDay] = useState('6.0');
  const [hourlyRate, setHourlyRate] = useState('');
  const [baselineBudget, setBaselineBudget] = useState('');

  // Optional manual override builder
  const [showOverrideForm, setShowOverrideForm] = useState(false);
  const [overrideOp, setOverrideOp] = useState<'add' | 'modify' | 'remove'>('add');
  const [overrideTargetId, setOverrideTargetId] = useState('');
  const [overrideTitle, setOverrideTitle] = useState('');
  const [overrideHours, setOverrideHours] = useState('8.0');
  const [draftOverrides, setDraftOverrides] = useState<
    Array<{
      operation: 'add' | 'modify' | 'remove';
      target_task_id?: string | null;
      task_key: string;
      title: string;
      effort_hours?: string | null;
      depends_on_keys?: string[];
    }>
  >([]);

  // Compare
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [comparison, setComparison] = useState<ScopeSimulationComparison | null>(null);

  const loadSimulations = async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listSimulations(projectId);
      setSimulations(list);
      if (list.length > 0 && !selectedId) {
        setSelectedId(list[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load scope simulations.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadSimulations();
  }, [projectId]);

  const handleAddDraftOverride = () => {
    const targetTask = tasks.find((t) => t.id === overrideTargetId);
    const cleanTitle = overrideTitle.trim() || targetTask?.title || '';
    if (!cleanTitle) return;
    setDraftOverrides((prev) => [
      ...prev,
      {
        operation: overrideOp,
        target_task_id: overrideOp === 'add' ? null : overrideTargetId || null,
        task_key: overrideOp === 'add' ? `sim-custom-${prev.length + 1}` : overrideTargetId || `sim-custom-${prev.length + 1}`,
        title: cleanTitle,
        effort_hours: overrideOp === 'remove' ? null : overrideHours.trim() || '0.0',
        depends_on_keys: [],
      },
    ]);
    setOverrideTitle('');
  };

  const handleRunSimulation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!changeText.trim()) return;
    setRunning(true);
    setError(null);
    setFeedback(null);
    try {
      const sim = await api.createSimulation(projectId, {
        title: title.trim() || undefined,
        change_prompt: changeText.trim(),
        hours_per_day: hoursPerDay.trim() || '6.0',
        hourly_rate: hourlyRate.trim() || null,
        baseline_budget: baselineBudget.trim() || null,
        task_overrides: draftOverrides.length > 0 ? draftOverrides : undefined,
      });
      setSimulations((prev) => [sim, ...prev]);
      setSelectedId(sim.id);
      setTitle('');
      setChangeText('');
      setDraftOverrides([]);
      setFeedback(
        'Simulation computed deterministically via Critical Path Method (CPM). Your approved brief and active tasks were NOT modified.'
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Simulation failed.');
    } finally {
      setRunning(false);
    }
  };

  const handleCompare = async () => {
    if (compareIds.length < 2) return;
    setError(null);
    try {
      const res = await api.compareSimulations(projectId, compareIds);
      setComparison(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to compare scenarios.');
    }
  };

  const handleSubmitForApproval = async (simId: string) => {
    setSubmittingId(simId);
    setError(null);
    try {
      const res = await api.submitSimulationForApproval(projectId, simId);
      setFeedback(
        `Scenario submitted for mutual approval (Change Request ${res.change_request_id.slice(0, 8)}). Nothing was auto-approved.`
      );
      await loadSimulations();
      onSubmittedForApproval?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit simulation for mutual approval.');
    } finally {
      setSubmittingId(null);
    }
  };

  const handleDelete = async (simId: string) => {
    setError(null);
    try {
      await api.deleteSimulation(projectId, simId);
      setSimulations((prev) => prev.filter((s) => s.id !== simId));
      if (selectedId === simId) setSelectedId(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to discard scenario.');
    }
  };

  const activeSim = simulations.find((s) => s.id === selectedId) || simulations[0] || null;
  const activeCalc = activeSim?.calculation;
  const proposedTaskByKey = new Map((activeCalc?.proposed?.tasks || []).map((t) => [t.task_key, t.title]));

  return (
    <div className="space-y-6" data-testid="scope-simulator-panel">
      {/* Header */}
      <div className="bg-white border border-[#E6E2D8] rounded-xl p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <Calculator className="w-5 h-5 text-[#2F5D50]" />
              <h2 className="text-lg font-semibold text-[#1C1B18]">
                Scope Simulator — What-If Impact & Critical Path Engine
              </h2>
              <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-50 text-[#2F5D50] border border-emerald-200 font-medium">
                Isolated Sandbox ({viewerRole})
              </span>
            </div>
            <p className="text-sm text-stone-600 mt-1">
              Test proposed scope changes before approving them. Schedules are computed deterministically with Critical Path Method (CPM) and exact Decimal math. Nothing mutates your approved brief or live tasks unless explicitly submitted for mutual approval.
            </p>
          </div>
        </div>

        {error && (
          <div className="mt-3 p-3 rounded-lg bg-red-50 border border-red-200 text-sm text-red-800">{error}</div>
        )}
        {feedback && (
          <div className="mt-3 p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-sm text-emerald-900">
            {feedback}
          </div>
        )}
      </div>

      {/* Create New What-If Scenario */}
      <form onSubmit={handleRunSimulation} className="bg-white border border-[#E6E2D8] rounded-xl p-5 space-y-4">
        <div className="flex items-center gap-2 text-sm font-semibold text-[#1C1B18]">
          <Sparkles className="w-4 h-4 text-[#2F5D50]" />
          Run a New What-If Scope Simulation
        </div>

        <div className="grid sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-medium text-stone-600 mb-1">Scenario Title (optional)</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Add Stripe Checkout + Remove Blog"
              className="w-full px-3 py-2 text-sm rounded-lg border border-[#E6E2D8] bg-[#F8F7F4] focus:bg-white focus:outline-none"
            />
          </div>
          <div className="grid grid-cols-3 gap-2">
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Hours / Day</label>
              <input
                type="number"
                step="0.5"
                min="1"
                max="16"
                value={hoursPerDay}
                onChange={(e) => setHoursPerDay(e.target.value)}
                className="w-full px-2.5 py-2 text-sm rounded-lg border border-[#E6E2D8] bg-[#F8F7F4]"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Hourly Rate</label>
              <input
                type="number"
                step="0.01"
                min="0"
                placeholder="Optional"
                value={hourlyRate}
                onChange={(e) => setHourlyRate(e.target.value)}
                className="w-full px-2.5 py-2 text-sm rounded-lg border border-[#E6E2D8] bg-[#F8F7F4]"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Baseline Budget</label>
              <input
                type="number"
                step="0.01"
                min="0"
                placeholder="Optional"
                value={baselineBudget}
                onChange={(e) => setBaselineBudget(e.target.value)}
                className="w-full px-2.5 py-2 text-sm rounded-lg border border-[#E6E2D8] bg-[#F8F7F4]"
              />
            </div>
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium text-stone-600 mb-1">
            Proposed Scope Change (natural language)
          </label>
          <textarea
            rows={3}
            value={changeText}
            onChange={(e) => setChangeText(e.target.value)}
            placeholder="Describe what you want to add, remove, or modify — e.g., 'Add user login and customer order history dashboard taking 14 hours.'"
            className="w-full px-3.5 py-2 text-sm rounded-lg border border-[#E6E2D8] bg-[#F8F7F4] focus:bg-white focus:outline-none focus:border-[#2F5D50]"
            required
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => setShowOverrideForm((v) => !v)}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[#2F5D50] hover:underline"
          >
            <Sliders className="w-3.5 h-3.5" />
            {showOverrideForm ? 'Hide Explicit Task Overrides' : 'Add Explicit Task Overrides (Optional)'}
          </button>

          <button
            type="submit"
            disabled={running || !changeText.trim()}
            className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded-lg bg-[#2F5D50] text-white hover:bg-[#254A40] disabled:opacity-60"
          >
            {running ? <Loader2 className="w-4 h-4 animate-spin" /> : <Calculator className="w-4 h-4" />}
            Run Deterministic Simulation
          </button>
        </div>

        {showOverrideForm && (
          <div className="p-3.5 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8] space-y-2.5">
            <div className="text-xs font-semibold text-stone-700">Explicit Task Overrides (Deterministic Input)</div>
            <div className="grid sm:grid-cols-4 gap-2">
              <select
                value={overrideOp}
                onChange={(e) => setOverrideOp(e.target.value as 'add' | 'modify' | 'remove')}
                className="px-2.5 py-1.5 text-xs rounded border border-[#E6E2D8] bg-white"
              >
                <option value="add">Add New Task</option>
                <option value="modify">Modify Existing Task</option>
                <option value="remove">Remove Existing Task</option>
              </select>
              {overrideOp !== 'add' ? (
                <select
                  value={overrideTargetId}
                  onChange={(e) => setOverrideTargetId(e.target.value)}
                  className="px-2.5 py-1.5 text-xs rounded border border-[#E6E2D8] bg-white"
                >
                  <option value="">Select task...</option>
                  {tasks.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.title}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="text"
                  value={overrideTitle}
                  onChange={(e) => setOverrideTitle(e.target.value)}
                  placeholder="New task title"
                  className="px-2.5 py-1.5 text-xs rounded border border-[#E6E2D8] bg-white"
                />
              )}
              <input
                type="number"
                step="0.5"
                min="0"
                disabled={overrideOp === 'remove'}
                value={overrideHours}
                onChange={(e) => setOverrideHours(e.target.value)}
                placeholder="Hours"
                className="px-2.5 py-1.5 text-xs rounded border border-[#E6E2D8] bg-white disabled:opacity-50"
              />
              <button
                type="button"
                onClick={handleAddDraftOverride}
                className="inline-flex items-center justify-center gap-1 px-2.5 py-1.5 text-xs font-medium rounded bg-[#1C1B18] text-white"
              >
                <Plus className="w-3.5 h-3.5" /> Add Override
              </button>
            </div>
            {draftOverrides.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {draftOverrides.map((ov, i) => (
                  <span
                    key={i}
                    className="inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full bg-white border border-stone-300"
                  >
                    <strong className="uppercase">{ov.operation}</strong>: {ov.title}
                    {ov.effort_hours != null ? ` (${ov.effort_hours}h)` : ''}
                    <button
                      type="button"
                      onClick={() => setDraftOverrides((prev) => prev.filter((_, idx) => idx !== i))}
                      className="text-red-600 font-bold"
                    >
                      ×
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </form>

      {/* Scenario List & Active Scenario Detail */}
      {loading ? (
        <div className="bg-white border border-[#E6E2D8] rounded-xl p-8 flex items-center justify-center gap-2 text-stone-500">
          <Loader2 className="w-4 h-4 animate-spin" /> Loading simulations...
        </div>
      ) : simulations.length === 0 ? (
        <div className="bg-white border border-[#E6E2D8] rounded-xl p-8 text-center text-sm text-stone-500">
          No what-if simulations yet. Enter a proposed scope change above to calculate exact CPM schedule, critical path, and cost impact.
        </div>
      ) : (
        <div className="grid lg:grid-cols-3 gap-5">
          {/* History Sidebar */}
          <div className="bg-white border border-[#E6E2D8] rounded-xl p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-500">
                Saved Scenarios ({simulations.length})
              </h3>
              {compareIds.length >= 2 && (
                <button
                  type="button"
                  onClick={handleCompare}
                  className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium rounded bg-[#1C1B18] text-white"
                >
                  <GitCompare className="w-3.5 h-3.5" /> Compare ({compareIds.length})
                </button>
              )}
            </div>
            <div className="space-y-2 max-h-[520px] overflow-y-auto">
              {simulations.map((s) => {
                const isSelected = activeSim?.id === s.id;
                const isChecked = compareIds.includes(s.id);
                const effDelta = s.calculation?.delta_effort_hours ?? '0.00';
                const dayDelta = s.calculation?.delta_working_days ?? '0.00';
                return (
                  <div
                    key={s.id}
                    className={`p-3 rounded-lg border cursor-pointer transition ${
                      isSelected ? 'border-[#2F5D50] bg-emerald-50/40' : 'border-[#E6E2D8] bg-[#F8F7F4] hover:bg-stone-100'
                    }`}
                    onClick={() => setSelectedId(s.id)}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <label
                        className="flex items-center gap-2 cursor-pointer"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={(e) =>
                            setCompareIds((prev) =>
                              e.target.checked ? [...prev, s.id] : prev.filter((x) => x !== s.id)
                            )
                          }
                        />
                        <span className="text-sm font-medium text-[#1C1B18]">{s.title}</span>
                      </label>
                      <span className="text-[11px] px-2 py-0.5 rounded-full bg-stone-200 text-stone-700 font-medium">
                        {s.status.replace(/_/g, ' ')}
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-2 mt-2 text-xs text-stone-600">
                      <span>Effort: {effDelta}h</span>
                      <span>Working days: {dayDelta}d</span>
                      {s.is_stale && <span className="text-amber-700 font-semibold">• Stale baseline</span>}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Active Scenario Breakdown */}
          {activeSim && activeCalc && (
            <div className="lg:col-span-2 bg-white border border-[#E6E2D8] rounded-xl p-5 space-y-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-base font-semibold text-[#1C1B18]">{activeSim.title}</h3>
                    <span className="text-xs px-2 py-0.5 rounded-full bg-stone-100 text-stone-700">
                      {activeSim.status.replace(/_/g, ' ')}
                    </span>
                    <span
                      className={`text-[11px] px-2 py-0.5 rounded-full font-medium ${
                        activeSim.baseline_mode === 'approved_scope'
                          ? 'bg-emerald-100 text-emerald-900'
                          : 'bg-amber-100 text-amber-900'
                      }`}
                    >
                      {activeSim.baseline_mode === 'approved_scope' ? 'Approved Scope Baseline' : 'Exploratory Draft'}
                    </span>
                    {activeSim.scenario_revision && (
                      <span className="text-[11px] font-mono text-stone-500">
                        rev.{activeSim.scenario_revision}
                        {activeSim.baseline_fingerprint ? ` · fp:${activeSim.baseline_fingerprint.slice(0, 8)}` : ''}
                      </span>
                    )}
                  </div>
                  <p className="text-sm text-stone-600 mt-1">{activeSim.change_prompt}</p>
                </div>
                <div className="flex items-center gap-2">
                  {activeSim.status !== 'submitted_for_approval' && (
                    <button
                      type="button"
                      disabled={submittingId === activeSim.id}
                      onClick={() => handleSubmitForApproval(activeSim.id)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-[#2F5D50] text-white hover:bg-[#254A40] disabled:opacity-60"
                    >
                      {submittingId === activeSim.id ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <Send className="w-3.5 h-3.5" />
                      )}
                      Submit for Mutual Approval
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => handleDelete(activeSim.id)}
                    aria-label="Delete simulation"
                    className="p-1.5 rounded-lg border border-stone-200 text-stone-500 hover:text-red-600 hover:border-red-200"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>

              {activeSim.is_stale && (
                <div className="p-3 rounded-lg bg-amber-50 border border-amber-300 text-xs text-amber-900 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <span>{activeSim.stale_reason || 'Project baseline changed since this simulation ran.'}</span>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      setError(null);
                      try {
                        const updated = await api.recalculateSimulation(projectId, activeSim.id);
                        setSimulations((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
                        setFeedback('Scenario recalculated cleanly against the latest project baseline fingerprint.');
                      } catch (err) {
                        setError(err instanceof Error ? err.message : 'Recalculation failed.');
                      }
                    }}
                    className="px-3 py-1 rounded-md bg-amber-900 text-white font-semibold hover:bg-amber-800"
                  >
                    Recalculate Against Latest Baseline
                  </button>
                </div>
              )}
              {activeCalc.cycle_detected && (
                <div className="p-3 rounded-lg bg-red-50 border border-red-300 text-xs text-red-900 flex items-center gap-2">
                  <ShieldAlert className="w-4 h-4 shrink-0" />
                  <span>
                    Dependency cycle detected among tasks: {(activeCalc.cyclic_tasks || []).join(', ')}.
                  </span>
                </div>
              )}

              {/* Delta Cards */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <div className="p-3 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8]">
                  <div className="text-xs text-stone-500">Effort Delta</div>
                  <div className="text-lg font-semibold text-[#1C1B18]">{activeCalc.delta_effort_hours}h</div>
                  <div className="text-[11px] text-stone-500">
                    {activeCalc.baseline?.total_effort_hours}h → {activeCalc.proposed?.total_effort_hours}h
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8]">
                  <div className="text-xs text-stone-500">Working Days Delta</div>
                  <div className="text-lg font-semibold text-[#1C1B18]">{activeCalc.delta_working_days}d</div>
                  <div className="text-[11px] text-stone-500">
                    Calendar delta: {activeCalc.delta_calendar_days}d
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8]">
                  <div className="text-xs text-stone-500">Cost Delta (Decimal)</div>
                  <div className="text-lg font-semibold text-[#1C1B18]">
                    {activeCalc.delta_cost != null ? activeCalc.delta_cost : 'Rate not set'}
                  </div>
                  <div className="text-[11px] text-stone-500">
                    {activeCalc.revised_estimated_budget ? `Revised: ${activeCalc.revised_estimated_budget}` : 'Exact Decimal math'}
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8]">
                  <div className="text-xs text-stone-500">Critical Path</div>
                  <div className="text-lg font-semibold text-[#1C1B18]">
                    {activeCalc.critical_path_changed ? 'Shifted' : 'Unchanged'}
                  </div>
                  <div className="text-[11px] text-stone-500">
                    {activeCalc.proposed?.critical_path?.length || 0} critical tasks
                  </div>
                </div>
              </div>

              {/* AI Explanation Bound to Deterministic Output */}
              <div className="p-4 rounded-lg bg-[#FAF9F6] border border-[#E6E2D8] space-y-1.5">
                <div className="text-xs font-semibold text-[#2F5D50] flex items-center gap-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Impact Explanation (Grounded in Deterministic CPM)
                </div>
                <p className="text-sm text-[#1C1B18] whitespace-pre-wrap">{activeSim.impact_explanation}</p>
              </div>

              {/* Critical Path Chain */}
              {(activeCalc.proposed?.critical_path || []).length > 0 && (
                <div>
                  <div className="text-xs font-semibold text-stone-600 mb-2 flex items-center gap-1.5">
                    <Clock className="w-3.5 h-3.5 text-[#2F5D50]" />
                    Proposed Critical Path ({activeCalc.proposed.project_working_days} working days)
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {activeCalc.proposed.critical_path.map((k, i) => (
                      <React.Fragment key={k}>
                        <span className="text-xs px-2.5 py-1 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-900 font-medium">
                          {proposedTaskByKey.get(k) || k}
                        </span>
                        {i < activeCalc.proposed.critical_path.length - 1 && (
                          <ArrowRight className="w-3.5 h-3.5 text-stone-400" />
                        )}
                      </React.Fragment>
                    ))}
                  </div>
                </div>
              )}

              {/* Task CPM Schedule Table */}
              {(activeCalc.proposed?.tasks || []).length > 0 && (
                <div className="overflow-x-auto border border-[#E6E2D8] rounded-lg">
                  <table className="w-full text-xs text-left">
                    <thead className="bg-[#F8F7F4] border-b border-[#E6E2D8] text-stone-500 uppercase">
                      <tr>
                        <th className="px-3 py-2">Task</th>
                        <th className="px-3 py-2">Effort (h)</th>
                        <th className="px-3 py-2">ES → EF (d)</th>
                        <th className="px-3 py-2">LS → LF (d)</th>
                        <th className="px-3 py-2">Slack (d)</th>
                        <th className="px-3 py-2">Path</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E6E2D8]">
                      {activeCalc.proposed.tasks.map((row) => (
                        <tr key={row.task_key} className={row.is_critical ? 'bg-amber-50/40' : ''}>
                          <td className="px-3 py-2 font-medium text-[#1C1B18]">
                            {row.title}
                            {row.change_tag !== 'baseline' && (
                              <span className="ml-1.5 text-[10px] uppercase px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800">
                                {row.change_tag}
                              </span>
                            )}
                          </td>
                          <td className="px-3 py-2 font-mono">{row.effort_hours ?? '—'}</td>
                          <td className="px-3 py-2 font-mono">
                            {row.earliest_start} → {row.earliest_finish}
                          </td>
                          <td className="px-3 py-2 font-mono">
                            {row.latest_start} → {row.latest_finish}
                          </td>
                          <td className="px-3 py-2 font-mono">{row.slack_days}</td>
                          <td className="px-3 py-2">
                            {row.is_critical ? (
                              <span className="px-1.5 py-0.5 rounded bg-red-100 text-red-800 font-semibold">Critical</span>
                            ) : (
                              <span className="text-stone-500">Flex</span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Multi-Scenario Comparison Table */}
      {comparison && (
        <div className="bg-white border-2 border-[#1C1B18] rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-[#1C1B18] flex items-center gap-2">
              <GitCompare className="w-4 h-4 text-[#2F5D50]" />
              Side-by-Side Scenario Comparison
            </h3>
            <button
              type="button"
              onClick={() => setComparison(null)}
              className="text-xs px-2.5 py-1 rounded border border-stone-300 text-stone-600"
            >
              Close
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-[#F8F7F4] border-b border-[#E6E2D8] uppercase text-stone-500">
                <tr>
                  <th className="px-3 py-2">Scenario</th>
                  <th className="px-3 py-2">Effort Delta</th>
                  <th className="px-3 py-2">Working Days Delta</th>
                  <th className="px-3 py-2">Cost Delta</th>
                  <th className="px-3 py-2">Critical Path</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E6E2D8]">
                {comparison.scenarios.map((row) => (
                  <tr key={row.id}>
                    <td className="px-3 py-2 font-medium text-[#1C1B18]">{row.title}</td>
                    <td className="px-3 py-2 font-mono">{row.delta_effort_hours ?? '0.00'}h</td>
                    <td className="px-3 py-2 font-mono">{row.delta_working_days ?? '0.00'}d</td>
                    <td className="px-3 py-2 font-mono">{row.delta_cost ?? '—'}</td>
                    <td className="px-3 py-2">{row.critical_path_changed ? 'Shifted' : 'Unchanged'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
