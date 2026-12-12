import React, { useEffect, useState } from 'react';
import { AlertTriangle, GitBranch, Loader2, Network, RefreshCw, Search, CheckCircle2 } from 'lucide-react';
import { api } from '../services/api';
import type { BriefDNAState } from '../types/api';

interface BriefDNAPanelProps {
  projectId: string;
  viewerRole: 'freelancer' | 'customer';
}

export function BriefDNAPanel({ projectId, viewerRole }: BriefDNAPanelProps) {
  const [data, setData] = useState<BriefDNAState | null>(null);
  const [loading, setLoading] = useState(true);
  const [rebuilding, setRebuilding] = useState(false);
  const [queryText, setQueryText] = useState('');
  const [queryLoading, setQueryLoading] = useState(false);
  const [queryResult, setQueryResult] = useState<{
    nodes: Array<{ id: string; node_type: string; label: string; status: string; source_quote?: string | null; score: number }>;
    evidence_paths: Array<{ from: string; relation: string; to: string; evidence_quote?: string | null }>;
  } | null>(null);
  const [typeFilter, setTypeFilter] = useState<string>('all');
  const [error, setError] = useState<string | null>(null);
  const [conflictNotes, setConflictNotes] = useState<Record<string, string>>({});

  const loadGraph = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getBriefDNA(projectId);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load BriefDNA Knowledge Graph.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadGraph();
  }, [projectId]);

  const handleRebuild = async () => {
    setRebuilding(true);
    setError(null);
    try {
      const res = await api.rebuildBriefDNA(projectId);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to rebuild BriefDNA.');
    } finally {
      setRebuilding(false);
    }
  };

  const handleQuery = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!queryText.trim()) return;
    setQueryLoading(true);
    setError(null);
    try {
      const res = await api.queryBriefDNA(projectId, queryText.trim());
      setQueryResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'GraphRAG query failed.');
    } finally {
      setQueryLoading(false);
    }
  };

  const handleResolveConflict = async (conflictId: string, action: 'resolve' | 'dismiss') => {
    const note = (conflictNotes[conflictId] || '').trim() || `Marked ${action}d by ${viewerRole}`;
    try {
      await api.resolveBriefDNAConflict(projectId, conflictId, action, note);
      await loadGraph();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update conflict.');
    }
  };

  if (loading) {
    return (
      <div className="p-8 bg-white rounded-2xl border-2 border-[#171717] flex items-center gap-3 text-sm text-[#646464]">
        <Loader2 className="w-5 h-5 animate-spin text-[#4565EF]" />
        Loading BriefDNA Living Project Knowledge Graph...
      </div>
    );
  }

  const visibleNodes = (data?.nodes || []).filter((n) => typeFilter === 'all' || n.node_type === typeFilter);
  const nodeTypes = Object.keys(data?.stats.nodes_by_type || {});

  return (
    <div className="space-y-5">
      <div className="bg-white rounded-2xl border-2 border-[#171717] shadow-[4px_4px_0px_#171717] p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div className="flex items-center gap-2.5">
            <span className="w-9 h-9 rounded-xl bg-[#EFF3FE] border border-[#4565EF] text-[#4565EF] flex items-center justify-center">
              <Network className="w-5 h-5" />
            </span>
            <div>
              <h3 className="text-lg font-bold text-[#171717]">BriefDNA — Project Knowledge Graph &amp; GraphRAG</h3>
              <p className="text-xs text-[#646464]">
                Links requirements, source quotes, exclusions, milestones, and cross-document contradictions.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleRebuild}
            disabled={rebuilding}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-[#171717] hover:bg-[#4565EF] text-white text-xs font-bold cursor-pointer disabled:opacity-50"
          >
            {rebuilding ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
            Refresh Knowledge Graph
          </button>
        </div>

        {error && (
          <div role="alert" className="mb-4 p-3 rounded-xl bg-[#FEF2F2] border border-[#FCA5A5] text-xs text-[#991B1B]">
            {error}
          </div>
        )}

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-4">
          <div className="p-3 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC]">
            <div className="text-[11px] font-bold uppercase text-[#646464]">Graph Nodes</div>
            <div className="text-xl font-bold text-[#171717]">{data?.stats.total_nodes ?? 0}</div>
          </div>
          <div className="p-3 rounded-xl bg-[#F8F7F2] border border-[#E3E1DC]">
            <div className="text-[11px] font-bold uppercase text-[#646464]">Semantic Edges</div>
            <div className="text-xl font-bold text-[#171717]">{data?.stats.total_edges ?? 0}</div>
          </div>
          <div className="p-3 rounded-xl bg-[#FEF2F2] border border-[#FCA5A5]">
            <div className="text-[11px] font-bold uppercase text-[#991B1B]">Cross-Source Conflicts</div>
            <div className="text-xl font-bold text-[#991B1B]">{data?.stats.open_cross_conflicts ?? 0}</div>
          </div>
          <div className="p-3 rounded-xl bg-[#EFF3FE] border border-[#BFDBFE]">
            <div className="text-[11px] font-bold uppercase text-[#1E3A8A]">Role Visibility</div>
            <div className="text-sm font-bold text-[#1E3A8A] mt-1 capitalize">{viewerRole} Scope</div>
          </div>
        </div>

        {/* GraphRAG Query Bar */}
        <form onSubmit={handleQuery} className="flex flex-wrap gap-2 mb-4">
          <input
            type="text"
            value={queryText}
            onChange={(e) => setQueryText(e.target.value)}
            placeholder="Ask GraphRAG (e.g., What are the exclusions or launch deadline?)"
            className="flex-1 min-w-[220px] rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] px-3.5 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={queryLoading || !queryText.trim()}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#4565EF] hover:bg-[#171717] text-white text-xs font-bold cursor-pointer disabled:opacity-50"
          >
            {queryLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Search className="w-3.5 h-3.5" />}
            Query GraphRAG
          </button>
        </form>

        {queryResult && (
          <div className="mb-4 p-4 rounded-xl bg-[#F0F7FF] border border-[#BFDBFE] space-y-2">
            <div className="text-xs font-bold uppercase text-[#1E3A8A]">
              GraphRAG Retrieved Entities ({queryResult.nodes.length}) &amp; Evidence Paths ({queryResult.evidence_paths.length})
            </div>
            {queryResult.nodes.length === 0 ? (
              <p className="text-xs text-[#646464]">No matching authorized entities found for that query.</p>
            ) : (
              <div className="space-y-1.5">
                {queryResult.nodes.slice(0, 6).map((gn) => (
                  <div key={gn.id} className="text-xs bg-white p-2 rounded-lg border border-[#DBEAFE]">
                    <span className="font-bold text-[#171717]">[{gn.node_type}] {gn.label}</span>
                    <span className="ml-2 text-[#4565EF] font-semibold">score {gn.score.toFixed(2)}</span>
                    {gn.source_quote && <div className="text-[#646464] italic mt-0.5">&ldquo;{gn.source_quote}&rdquo;</div>}
                  </div>
                ))}
                {queryResult.evidence_paths.slice(0, 4).map((ep, idx) => (
                  <div key={idx} className="text-[11px] text-[#334155] flex items-center gap-1.5">
                    <GitBranch className="w-3 h-3 text-[#4565EF] shrink-0" />
                    <span>{ep.from}</span>
                    <span className="px-1.5 py-0.5 rounded bg-white border border-[#CBD5E1] font-mono text-[10px]">{ep.relation}</span>
                    <span>{ep.to}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Cross-Document Contradictions */}
        {(data?.cross_conflicts.length || 0) > 0 && (
          <div className="mb-4 space-y-2">
            <h4 className="text-xs font-bold uppercase text-[#991B1B] flex items-center gap-1.5">
              <AlertTriangle className="w-4 h-4" /> Cross-Source Contradictions Detected
            </h4>
            {data!.cross_conflicts.map((cf) => (
              <div key={cf.id} className="p-3.5 rounded-xl bg-[#FEF2F2] border border-[#FCA5A5] space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm font-bold text-[#171717]">{cf.title}</span>
                  <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-white border border-[#FCA5A5] uppercase">
                    {cf.status}
                  </span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs">
                  <div className="p-2 rounded-lg bg-white border border-[#FEE2E2]">
                    <div className="font-bold text-[#646464]">{cf.source_a_ref}</div>
                    <div>&ldquo;{cf.statement_a}&rdquo;</div>
                  </div>
                  <div className="p-2 rounded-lg bg-white border border-[#FEE2E2]">
                    <div className="font-bold text-[#646464]">{cf.source_b_ref}</div>
                    <div>&ldquo;{cf.statement_b}&rdquo;</div>
                  </div>
                </div>
                {cf.status === 'open' ? (
                  <div className="flex flex-wrap gap-2 pt-1">
                    <input
                      type="text"
                      value={conflictNotes[cf.id] || ''}
                      onChange={(e) => setConflictNotes((p) => ({ ...p, [cf.id]: e.target.value }))}
                      placeholder="Resolution note..."
                      className="flex-1 min-w-[180px] rounded-lg border border-[#E3E1DC] bg-white px-2.5 py-1.5 text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => handleResolveConflict(cf.id, 'resolve')}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-full bg-[#14532D] text-white text-xs font-bold cursor-pointer"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Resolve
                    </button>
                    <button
                      type="button"
                      onClick={() => handleResolveConflict(cf.id, 'dismiss')}
                      className="px-3 py-1.5 rounded-full bg-white border border-[#171717] text-xs font-bold cursor-pointer"
                    >
                      Dismiss
                    </button>
                  </div>
                ) : (
                  cf.resolution_note && <div className="text-xs text-[#14532D] font-medium">Note: {cf.resolution_note}</div>
                )}
              </div>
            ))}
          </div>
        )}

        {/* Filterable Entity Nodes */}
        <div className="flex flex-wrap items-center gap-1.5 mb-3">
          <button
            type="button"
            onClick={() => setTypeFilter('all')}
            className={`px-3 py-1 rounded-full text-xs font-bold cursor-pointer ${
              typeFilter === 'all' ? 'bg-[#171717] text-white' : 'bg-[#F8F7F2] text-[#646464]'
            }`}
          >
            All ({data?.nodes.length ?? 0})
          </button>
          {nodeTypes.map((nt) => (
            <button
              key={nt}
              type="button"
              onClick={() => setTypeFilter(nt)}
              className={`px-3 py-1 rounded-full text-xs font-bold cursor-pointer ${
                typeFilter === nt ? 'bg-[#4565EF] text-white' : 'bg-[#F8F7F2] text-[#646464]'
              }`}
            >
              {nt.replace('_', ' ')} ({data?.stats.nodes_by_type[nt] ?? 0})
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 max-h-[380px] overflow-y-auto pr-1">
          {visibleNodes.map((node) => (
            <div key={node.id} className="p-3 rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] text-xs">
              <div className="flex items-center justify-between gap-2 mb-1">
                <span className="px-2 py-0.5 rounded bg-white border border-[#E3E1DC] font-mono text-[10px] font-bold uppercase text-[#4565EF]">
                  {node.node_type}
                </span>
                <span className="text-[11px] font-semibold text-[#646464]">{node.status}</span>
              </div>
              <div className="font-bold text-[#171717]">{node.label}</div>
              {node.source_quote && (
                <div className="text-[#646464] italic mt-1 line-clamp-2">&ldquo;{node.source_quote}&rdquo;</div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
