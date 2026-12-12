import React, { useEffect, useState } from 'react';
import { Calculator, Loader2, Play, Share2, Trash2, AlertTriangle } from 'lucide-react';
import { api } from '../services/api';
import type { ScopeSimulationItem, TaskItem } from '../types/api';

interface ScopeSimulatorPanelProps {
  projectId: string;
  viewerRole: 'freelancer' | 'customer';
  tasks: TaskItem[];
}

export function ScopeSimulatorPanel({ projectId, viewerRole, tasks }: ScopeSimulatorPanelProps) {
  const [simulations, setSimulations] = useState<ScopeSimulationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState('What-If +1 Dev Acceleration');
  const [scenarioType, setScenarioType] = useState('team_scaling');
  const [teamSize, setTeamSize] = useState('2');
  const [dailyCap, setDailyCap] = useState('6');
  const [quotedRate, setQuotedRate] = useState('55');
  const [internalRate, setInternalRate] = useState('35');
  const [bufferPct, setBufferPct] = useState('15');
  const [shareWithCustomer, setShareWithCustomer] = useState(true);
  const [excludedTaskIds, setExcludedTaskIds] = useState<string[]>([]);

  const loadSimulations = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listSimulations(projectId);
      setSimulations(res.simulations);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load Scope Simulator scenarios.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadSimulations();
  }, [projectId]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    try {
      await api.createSimulation(projectId, {
        name: name.trim(),
        scenario_type: scenarioType,
        team_size: Number(teamSize),
        daily_capacity_hours: Number(dailyCap),
        customer_quoted_rate_per_hour: Number(quotedRate),
        freelancer_internal_rate_per_hour: viewerRole === 'freelancer' && internalRate.trim() ? Number(internalRate) : undefined,
        buffer_pct: Number(bufferPct),
        share_with_customer: shareWithCustomer,
        task_overrides: excludedTaskIds.map((tid) => ({
          task_id: tid,
          override_status: 'excluded',
          note: 'Simulated out-of-scope removal',
        })),
      });
      await loadSimulations();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to run simulation.');
    } finally {
      setCreating(false);
    }
  };

  const handleToggleShare = async (simId: string) => {
    setError(null);
    try {
      await api.toggleShareSimulation(simId);
      await loadSimulations();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Cannot share stale simulation.');
    }
  };

  const handleDelete = async (simId: string) => {
    try {
      await api.deleteSimulation(simId);
      await loadSimulations();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.');
    }
  };

  return (
    <div className="space-y-5">
      <div className="bg-white rounded-2xl border-2 border-[#171717] shadow-[4px_4px_0px_#171717] p-5">
        <div className="flex items-center gap-2.5 mb-3">
          <span className="w-9 h-9 rounded-xl bg-[#FFFBEB] border border-[#F59E0B] text-[#B45309] flex items-center justify-center">
            <Calculator className="w-5 h-5" />
          </span>
          <div>
            <h3 className="text-lg font-bold text-[#171717]">Scope Simulator — What-If CPM &amp; Cost Engine</h3>
            <p className="text-xs text-[#646464]">
              Models topological Critical Path durations &amp; strict Decimal costs in isolation without mutating live project scope.
            </p>
          </div>
        </div>

        {error && (
          <div role="alert" className="mb-4 p-3 rounded-xl bg-[#FEF2F2] border border-[#FCA5A5] text-xs text-[#991B1B]">
            {error}
          </div>
        )}

        {viewerRole === 'freelancer' && (
          <form onSubmit={handleCreate} className="p-4 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC] space-y-3 mb-5">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block text-[11px] font-bold uppercase text-[#404040] mb-1">Scenario Name</label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                  className="w-full rounded-lg border border-[#E3E1DC] bg-white px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-[11px] font-bold uppercase text-[#404040] mb-1">Scenario Mode</label>
                <select
                  value={scenarioType}
                  onChange={(e) => setScenarioType(e.target.value)}
                  className="w-full rounded-lg border border-[#E3E1DC] bg-white px-3 py-1.5 text-sm"
                >
                  <option value="team_scaling">Team Scaling</option>
                  <option value="schedule_compression">Schedule Compression</option>
                  <option value="budget_cap">Budget Cap / De-Scope</option>
                  <option value="baseline">Baseline Recalculation</option>
                  <option value="custom_what_if">Custom What-If</option>
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-bold uppercase text-[#404040] mb-1">Team Size (Contributors)</label>
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={teamSize}
                  onChange={(e) => setTeamSize(e.target.value)}
                  className="w-full rounded-lg border border-[#E3E1DC] bg-white px-3 py-1.5 text-sm"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div>
                <label className="block text-[11px] font-bold uppercase text-[#404040] mb-1">Hours / Day</label>
                <input
                  type="number"
                  step="0.5"
                  min={0.5}
                  max={24}
                  value={dailyCap}
                  onChange={(e) => setDailyCap(e.target.value)}
                  className="w-full rounded-lg border border-[#E3E1DC] bg-white px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-[11px] font-bold uppercase text-[#404040] mb-1">Quoted Rate ($/hr)</label>
                <input
                  type="number"
                  step="0.5"
                  min={0}
                  value={quotedRate}
                  onChange={(e) => setQuotedRate(e.target.value)}
                  className="w-full rounded-lg border border-[#E3E1DC] bg-white px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-[11px] font-bold uppercase text-[#404040] mb-1">Private Cost Rate ($/hr)</label>
                <input
                  type="number"
                  step="0.5"
                  min={0}
                  value={internalRate}
                  onChange={(e) => setInternalRate(e.target.value)}
                  className="w-full rounded-lg border border-[#E3E1DC] bg-white px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label className="block text-[11px] font-bold uppercase text-[#404040] mb-1">Contingency Buffer %</label>
                <input
                  type="number"
                  step="1"
                  min={0}
                  max={200}
                  value={bufferPct}
                  onChange={(e) => setBufferPct(e.target.value)}
                  className="w-full rounded-lg border border-[#E3E1DC] bg-white px-3 py-1.5 text-sm"
                />
              </div>
            </div>

            {tasks.length > 0 && (
              <div>
                <div className="text-[11px] font-bold uppercase text-[#404040] mb-1">
                  Optional What-If Task Exclusion (Simulate Removing Deliverables):
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {tasks.map((t) => {
                    const isExcl = excludedTaskIds.includes(t.id);
                    return (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() =>
                          setExcludedTaskIds((prev) =>
                            isExcl ? prev.filter((x) => x !== t.id) : [...prev, t.id]
                          )
                        }
                        className={`px-2.5 py-1 rounded-full text-xs border cursor-pointer ${
                          isExcl
                            ? 'bg-[#FEF2F2] border-[#DC2626] text-[#991B1B] line-through'
                            : 'bg-white border-[#E3E1DC] text-[#171717]'
                        }`}
                      >
                        {t.title}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <label className="inline-flex items-center gap-2 text-xs text-[#404040]">
                <input
                  type="checkbox"
                  checked={shareWithCustomer}
                  onChange={(e) => setShareWithCustomer(e.target.checked)}
                />
                Share quoted scenario summary with customer (private rate always remains hidden)
              </label>
              <button
                type="submit"
                disabled={creating || tasks.length === 0}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#171717] hover:bg-[#4565EF] text-white text-xs font-bold cursor-pointer disabled:opacity-50"
              >
                {creating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                Run CPM Simulation
              </button>
            </div>
          </form>
        )}

        {loading ? (
          <div className="flex items-center gap-2 text-xs text-[#646464]">
            <Loader2 className="w-4 h-4 animate-spin" /> Loading scenarios...
          </div>
        ) : simulations.length === 0 ? (
          <p className="text-xs text-[#646464]">
            No what-if simulations recorded yet. {viewerRole === 'freelancer' ? 'Create an execution plan and run a simulation above.' : 'Your freelancer has not shared a simulation scenario yet.'}
          </p>
        ) : (
          <div className="space-y-3">
            {simulations.map((sim) => (
              <div
                key={sim.id}
                className={`p-4 rounded-xl border ${
                  sim.is_stale ? 'bg-[#FFF7ED] border-[#FDBA74]' : 'bg-[#F8F7F2] border-[#E3E1DC]'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                  <div>
                    <div className="font-bold text-sm text-[#171717]">{sim.name}</div>
                    <div className="text-[11px] text-[#646464]">
                      Mode: {sim.scenario_type.replace('_', ' ')} · Team {sim.team_size}x · Buffer {sim.buffer_pct}%
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {sim.is_stale && (
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[#FEF2F2] border border-[#FCA5A5] text-[11px] font-bold text-[#991B1B]">
                        <AlertTriangle className="w-3 h-3" /> Stale Baseline
                      </span>
                    )}
                    {viewerRole === 'freelancer' && (
                      <>
                        <button
                          type="button"
                          onClick={() => handleToggleShare(sim.id)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-white border border-[#171717] text-[11px] font-bold cursor-pointer"
                        >
                          <Share2 className="w-3 h-3" /> {sim.is_shared_with_customer ? 'Shared' : 'Private'}
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDelete(sim.id)}
                          className="p-1 rounded-full text-[#991B1B] hover:bg-[#FEE2E2] cursor-pointer"
                          title="Delete simulation"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </>
                    )}
                  </div>
                </div>

                {sim.is_stale && sim.stale_reason && (
                  <div className="text-xs text-[#9A3412] mb-2">{sim.stale_reason}</div>
                )}

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                  <div className="p-2 rounded-lg bg-white border border-[#E3E1DC]">
                    <div className="text-[#646464]">Baseline Duration</div>
                    <div className="font-bold">{sim.baseline_duration_days} days</div>
                  </div>
                  <div className="p-2 rounded-lg bg-white border border-[#E3E1DC]">
                    <div className="text-[#646464]">Simulated Duration</div>
                    <div className="font-bold text-[#4565EF]">{sim.simulated_duration_days} days</div>
                  </div>
                  <div className="p-2 rounded-lg bg-white border border-[#E3E1DC]">
                    <div className="text-[#646464]">Quoted Estimate</div>
                    <div className="font-bold text-[#14532D]">${sim.simulated_cost.toFixed(2)}</div>
                  </div>
                  <div className="p-2 rounded-lg bg-white border border-[#E3E1DC]">
                    <div className="text-[#646464]">Critical Path Tasks</div>
                    <div className="font-bold">{sim.critical_path_task_ids.length} tasks</div>
                  </div>
                </div>

                {viewerRole === 'freelancer' && sim.internal_cost_estimate != null && (
                  <div className="mt-2 text-xs text-[#404040] bg-white px-3 py-1.5 rounded-lg border border-[#E3E1DC]">
                    Private Freelancer Estimate: Internal Cost ${sim.internal_cost_estimate.toFixed(2)} · Projected Margin ${sim.projected_margin?.toFixed(2)}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
