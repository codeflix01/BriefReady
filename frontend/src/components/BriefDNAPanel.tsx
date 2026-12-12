import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  GitBranch,
  History,
  Loader2,
  Network,
  RefreshCw,
  Search,
  Send,
  Sparkles,
  Table as TableIcon,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { api } from '../services/api';
import type {
  BriefDNAEdge,
  BriefDNAGraph,
  BriefDNANode,
  BriefDNAQueryResponse,
  RequirementEvolutionResponse,
} from '../types/api';

interface BriefDNAPanelProps {
  projectId: string;
  viewerRole: 'freelancer' | 'customer';
  onGraphUpdated?: () => void;
}

const NODE_COLORS: Record<string, { fill: string; stroke: string; badge: string }> = {
  project: { fill: '#1C1B18', stroke: '#1C1B18', badge: 'bg-stone-900 text-white' },
  source_document: { fill: '#E8F0FE', stroke: '#2563EB', badge: 'bg-blue-50 text-blue-800 border-blue-200' },
  requirement: { fill: '#E8F5EF', stroke: '#2F5D50', badge: 'bg-emerald-50 text-emerald-800 border-emerald-200' },
  exclusion: { fill: '#FDECEC', stroke: '#DC2626', badge: 'bg-red-50 text-red-800 border-red-200' },
  clarification_question: { fill: '#FEF3C7', stroke: '#D97706', badge: 'bg-amber-50 text-amber-800 border-amber-200' },
  clarification_answer: { fill: '#ECFEFF', stroke: '#0891B2', badge: 'bg-cyan-50 text-cyan-800 border-cyan-200' },
  conflict: { fill: '#FEE2E2', stroke: '#B91C1C', badge: 'bg-rose-50 text-rose-800 border-rose-200' },
  brief_version: { fill: '#F3E8FF', stroke: '#7C3AED', badge: 'bg-purple-50 text-purple-800 border-purple-200' },
  milestone: { fill: '#E0E7FF', stroke: '#4F46E5', badge: 'bg-indigo-50 text-indigo-800 border-indigo-200' },
  task: { fill: '#F1F5F9', stroke: '#475569', badge: 'bg-slate-100 text-slate-800 border-slate-200' },
  acceptance_criterion: { fill: '#DCFCE7', stroke: '#15803D', badge: 'bg-green-50 text-green-800 border-green-200' },
  delivery_evidence: { fill: '#F0FDFA', stroke: '#0F766E', badge: 'bg-teal-50 text-teal-800 border-teal-200' },
  verification_result: { fill: '#ECFDF5', stroke: '#059669', badge: 'bg-emerald-50 text-emerald-900 border-emerald-300' },
};

const LAYER_ORDER: Record<string, number> = {
  source_document: 0,
  project: 1,
  requirement: 2,
  exclusion: 2,
  clarification_question: 3,
  clarification_answer: 3,
  conflict: 3,
  expectation: 3,
  resolution: 3,
  brief_version: 4,
  approval: 4,
  change_request: 4,
  milestone: 5,
  task: 5,
  acceptance_criterion: 6,
  delivery_evidence: 6,
  verification_result: 6,
};

export function BriefDNAPanel({ projectId, viewerRole, onGraphUpdated }: BriefDNAPanelProps) {
  const [graph, setGraph] = useState<BriefDNAGraph | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<'graph' | 'table'>('graph');
  const [searchText, setSearchText] = useState('');
  const [typeFilter, setTypeFilter] = useState<string>('all');
  const [conflictsOnly, setConflictsOnly] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  // GraphRAG Q&A
  const [ragQuestion, setRagQuestion] = useState('');
  const [ragBusy, setRagBusy] = useState(false);
  const [ragResult, setRagResult] = useState<BriefDNAQueryResponse | null>(null);

  // Requirement Evolution Drawer
  const [evolution, setEvolution] = useState<RequirementEvolutionResponse | null>(null);
  const [evoLoading, setEvoLoading] = useState(false);

  // Conflict Resolution
  const [resolvingId, setResolvingId] = useState<string | null>(null);

  const loadGraph = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getBriefDNA(projectId);
      setGraph(data);
      if (!selectedNodeId && data.nodes.length > 0) {
        const firstReq = data.nodes.find((n) => n.node_type === 'requirement') || data.nodes[0];
        setSelectedNodeId(firstReq.id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load BriefDNA knowledge graph.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadGraph();
  }, [projectId]);

  const handleSync = async () => {
    setSyncing(true);
    setError(null);
    try {
      await api.syncBriefDNA(projectId);
      await loadGraph();
      onGraphUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to synchronize BriefDNA graph.');
    } finally {
      setSyncing(false);
    }
  };

  const handleGraphRagQuery = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ragQuestion.trim()) return;
    setRagBusy(true);
    setError(null);
    try {
      const res = await api.queryBriefDNA(projectId, ragQuestion.trim(), 2);
      setRagResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'GraphRAG query failed.');
    } finally {
      setRagBusy(false);
    }
  };

  const handleInspectEvolution = async (reqRecordId: string) => {
    setEvoLoading(true);
    try {
      const data = await api.getRequirementEvolution(projectId, reqRecordId);
      setEvolution(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load requirement evolution.');
    } finally {
      setEvoLoading(false);
    }
  };

  const handleResolveConflict = async (
    conflictId: string,
    resolution: 'resolved_keep_original' | 'resolved_accept_new' | 'resolved_merged' | 'dismissed'
  ) => {
    setResolvingId(conflictId);
    try {
      await api.resolveBriefDNAConflict(
        projectId,
        conflictId,
        resolution,
        `Marked ${resolution} by ${viewerRole} in BriefDNA.`
      );
      await loadGraph();
      onGraphUpdated?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update conflict status.');
    } finally {
      setResolvingId(null);
    }
  };

  const filteredNodes = useMemo(() => {
    if (!graph) return [];
    const q = searchText.trim().toLowerCase();
    return graph.nodes.filter((n) => {
      if (typeFilter !== 'all' && n.node_type !== typeFilter) return false;
      if (conflictsOnly && n.node_type !== 'conflict' && n.status !== 'conflicting') {
        const hasConflictEdge = graph.edges.some(
          (e) =>
            (e.relation_type === 'CONTRADICTS' || e.relation_type === 'EXCLUDES') &&
            (e.source_node_id === n.id || e.target_node_id === n.id)
        );
        if (!hasConflictEdge) return false;
      }
      if (q && !`${n.label} ${n.summary} ${n.node_type}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [graph, searchText, typeFilter, conflictsOnly]);

  const filteredNodeIds = useMemo(() => new Set(filteredNodes.map((n) => n.id)), [filteredNodes]);

  const filteredEdges = useMemo(() => {
    if (!graph) return [];
    return graph.edges.filter(
      (e) => filteredNodeIds.has(e.source_node_id) && filteredNodeIds.has(e.target_node_id)
    );
  }, [graph, filteredNodeIds]);

  const traceNodeIds = useMemo(() => {
    const ids = new Set<string>();
    if (ragResult?.retrieval) {
      (ragResult.retrieval.seed_nodes || []).forEach((s) => ids.add(s.id));
      (ragResult.retrieval.traversed_nodes || []).forEach((t) => ids.add(t.id));
    }
    return ids;
  }, [ragResult]);

  // Layered deterministic SVG layout (no random jumping, clean left-to-right lifecycle flow)
  const layout = useMemo(() => {
    const columns = new Map<number, BriefDNANode[]>();
    for (const n of filteredNodes) {
      const col = LAYER_ORDER[n.node_type] ?? 3;
      const arr = columns.get(col) || [];
      arr.push(n);
      columns.set(col, arr);
    }
    const sortedCols = Array.from(columns.keys()).sort((a, b) => a - b);
    const positions = new Map<string, { x: number; y: number }>();
    const colWidth = 225;
    const rowHeight = 82;
    let maxRows = 1;
    sortedCols.forEach((colKey, colIdx) => {
      const colNodes = columns.get(colKey) || [];
      maxRows = Math.max(maxRows, colNodes.length);
      colNodes.forEach((node, rowIdx) => {
        positions.set(node.id, {
          x: 115 + colIdx * colWidth,
          y: 65 + rowIdx * rowHeight,
        });
      });
    });
    return {
      positions,
      width: Math.max(780, sortedCols.length * colWidth + 140),
      height: Math.max(360, maxRows * rowHeight + 110),
    };
  }, [filteredNodes]);

  const selectedNode = useMemo(
    () => graph?.nodes.find((n) => n.id === selectedNodeId) || null,
    [graph, selectedNodeId]
  );

  const connectedEdges = useMemo(() => {
    if (!graph || !selectedNode) return [];
    return graph.edges.filter(
      (e) => e.source_node_id === selectedNode.id || e.target_node_id === selectedNode.id
    );
  }, [graph, selectedNode]);

  const nodeById = useMemo(() => {
    const m = new Map<string, BriefDNANode>();
    graph?.nodes.forEach((n) => m.set(n.id, n));
    return m;
  }, [graph]);

  if (loading) {
    return (
      <div className="bg-white border border-[#E6E2D8] rounded-xl p-10 flex items-center justify-center gap-3 text-stone-600">
        <Loader2 className="w-5 h-5 animate-spin text-[#2F5D50]" />
        <span>Loading BriefDNA Living Project Knowledge Graph...</span>
      </div>
    );
  }

  const unresolvedConflicts = (graph?.conflicts || []).filter((c) => c.status === 'open');

  return (
    <div className="space-y-6" data-testid="briefdna-panel">
      {/* Header & Controls */}
      <div className="bg-white border border-[#E6E2D8] rounded-xl p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <Network className="w-5 h-5 text-[#2F5D50]" />
              <h2 className="text-lg font-semibold text-[#1C1B18]">
                BriefDNA — Living Project Knowledge Graph
              </h2>
              <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-50 text-[#2F5D50] border border-emerald-200 font-medium">
                GraphRAG Active
              </span>
            </div>
            <p className="text-sm text-stone-600 mt-1">
              Every source, requirement, exclusion, decision, brief version, task, and verification result connected in a persistent traceable graph.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setViewMode(viewMode === 'graph' ? 'table' : 'graph')}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg border border-[#E6E2D8] bg-[#F8F7F4] text-stone-700 hover:bg-stone-100"
            >
              {viewMode === 'graph' ? <TableIcon className="w-3.5 h-3.5" /> : <Network className="w-3.5 h-3.5" />}
              {viewMode === 'graph' ? 'Accessible Table View' : 'Interactive Graph View'}
            </button>
            <button
              type="button"
              onClick={handleSync}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-[#2F5D50] text-white hover:bg-[#254A40] disabled:opacity-60"
            >
              {syncing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
              Sync Graph
            </button>
          </div>
        </div>

        {/* Summary Metrics */}
        {graph && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-4">
            <div className="p-3 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8]">
              <div className="text-xs text-stone-500">Graph Nodes</div>
              <div className="text-xl font-semibold text-[#1C1B18]">{graph.stats.total_nodes}</div>
            </div>
            <div className="p-3 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8]">
              <div className="text-xs text-stone-500">Typed Relationships</div>
              <div className="text-xl font-semibold text-[#1C1B18]">{graph.stats.total_edges}</div>
            </div>
            <div className="p-3 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8]">
              <div className="text-xs text-stone-500">Entity Types</div>
              <div className="text-xl font-semibold text-[#1C1B18]">
                {Object.keys(graph.stats.type_counts || {}).length}
              </div>
            </div>
            <div className="p-3 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8]">
              <div className="text-xs text-stone-500">Cross-Doc Conflicts</div>
              <div className={`text-xl font-semibold ${unresolvedConflicts.length > 0 ? 'text-red-700' : 'text-emerald-700'}`}>
                {unresolvedConflicts.length}
              </div>
            </div>
          </div>
        )}

        {error && (
          <div className="mt-3 p-3 rounded-lg bg-red-50 border border-red-200 text-sm text-red-800">
            {error}
          </div>
        )}
      </div>

      {/* Cross-Document Conflicts Banner */}
      {graph && graph.conflicts.length > 0 && (
        <div className="bg-amber-50/70 border border-amber-300 rounded-xl p-5 space-y-3">
          <div className="flex items-center gap-2 text-amber-900 font-semibold text-sm">
            <AlertTriangle className="w-4 h-4 text-amber-700" />
            Cross-Document Conflicts Detected ({unresolvedConflicts.length} open)
          </div>
          <p className="text-xs text-amber-800">
            BriefDNA compares newly uploaded documents against earlier sources and approved requirements using Neural NLI and numeric guards. Approved scope is never silently overwritten.
          </p>
          <div className="space-y-2.5">
            {graph.conflicts.map((c) => (
              <div key={c.id} className="bg-white border border-amber-200 rounded-lg p-3.5 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="px-2 py-0.5 text-xs font-medium rounded bg-red-50 text-red-800 border border-red-200">
                      {c.conflict_type.replace(/_/g, ' ')}
                    </span>
                    <span className="text-xs font-medium uppercase text-stone-500">
                      Severity: {c.severity}
                    </span>
                    <span className={`text-xs px-2 py-0.5 rounded-full ${c.status === 'open' ? 'bg-amber-100 text-amber-900' : 'bg-emerald-100 text-emerald-800'}`}>
                      {c.status.replace(/_/g, ' ')}
                    </span>
                  </div>
                  {c.status === 'open' && (
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={resolvingId === c.id}
                        onClick={() => handleResolveConflict(c.id, 'resolved_keep_original')}
                        className="px-2.5 py-1 text-xs font-medium rounded bg-[#2F5D50] text-white hover:bg-[#254A40] disabled:opacity-60"
                      >
                        Keep Original
                      </button>
                      <button
                        type="button"
                        disabled={resolvingId === c.id}
                        onClick={() => handleResolveConflict(c.id, 'resolved_merged')}
                        className="px-2.5 py-1 text-xs font-medium rounded border border-[#2F5D50] text-[#2F5D50] hover:bg-emerald-50"
                      >
                        Mark Merged
                      </button>
                      <button
                        type="button"
                        disabled={resolvingId === c.id}
                        onClick={() => handleResolveConflict(c.id, 'dismissed')}
                        className="px-2.5 py-1 text-xs font-medium rounded border border-stone-300 text-stone-700 hover:bg-stone-50"
                      >
                        Dismiss
                      </button>
                    </div>
                  )}
                </div>
                <p className="text-stone-800 mt-1.5">{c.explanation}</p>
                {(c.original_quote || c.new_quote) && (
                  <div className="grid sm:grid-cols-2 gap-2 mt-2 text-xs">
                    {c.original_quote && (
                      <div className="p-2 rounded bg-stone-50 border border-stone-200">
                        <div className="font-medium text-stone-500 mb-0.5">Earlier Source Evidence</div>
                        <div className="italic text-stone-800">"{c.original_quote}"</div>
                      </div>
                    )}
                    {c.new_quote && (
                      <div className="p-2 rounded bg-rose-50/50 border border-rose-200">
                        <div className="font-medium text-rose-700 mb-0.5">New Conflicting Evidence</div>
                        <div className="italic text-stone-800">"{c.new_quote}"</div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* GraphRAG Query Bar */}
      <div className="bg-white border border-[#E6E2D8] rounded-xl p-5 space-y-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-[#1C1B18]">
          <Sparkles className="w-4 h-4 text-[#2F5D50]" />
          Ask BriefDNA (GraphRAG Traversal Q&A)
        </div>
        <form onSubmit={handleGraphRagQuery} className="flex flex-col sm:flex-row gap-2">
          <input
            type="text"
            value={ragQuestion}
            onChange={(e) => setRagQuestion(e.target.value)}
            placeholder="e.g., What depends on REQ-001? Why is payments excluded? Which tasks are impacted by unresolved conflicts?"
            className="flex-1 px-3.5 py-2 text-sm rounded-lg border border-[#E6E2D8] bg-[#F8F7F4] focus:bg-white focus:outline-none focus:border-[#2F5D50]"
          />
          <button
            type="submit"
            disabled={ragBusy || !ragQuestion.trim()}
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2 text-sm font-medium rounded-lg bg-[#1C1B18] text-white hover:bg-stone-800 disabled:opacity-50"
          >
            {ragBusy ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
            Traverse & Answer
          </button>
        </form>

        {ragResult && (
          <div className="p-4 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8] space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-stone-500">
              <span>
                Mode: <strong className="text-stone-800">{ragResult.processing_mode}</strong> ({ragResult.model_used})
              </span>
              <span>
                Visited <strong>{ragResult.retrieval?.traversed_nodes?.length || 0}</strong> nodes across{' '}
                <strong>{ragResult.retrieval?.traversed_edges?.length || 0}</strong> edges
              </span>
            </div>
            <div className="text-sm text-[#1C1B18] whitespace-pre-wrap leading-relaxed">{ragResult.answer}</div>
            {(ragResult.retrieval?.graph_trace || []).length > 0 && (
              <div className="pt-2 border-t border-[#E6E2D8]">
                <div className="text-xs font-semibold text-stone-600 mb-1.5 flex items-center gap-1.5">
                  <GitBranch className="w-3.5 h-3.5 text-[#2F5D50]" />
                  Inspectable GraphRAG Traversal Trace (highlighted in graph below)
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {(ragResult.retrieval.graph_trace || []).slice(0, 10).map((step, idx) => (
                    <span
                      key={idx}
                      className="text-xs px-2 py-1 rounded bg-white border border-emerald-200 text-stone-700"
                    >
                      <strong>{step.from_label || step.from}</strong> →{' '}
                      <span className="text-[#2F5D50] font-mono">{step.relation || step.edge_type}</span> →{' '}
                      <strong>{step.to_label || step.to}</strong>
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Filters */}
      <div className="bg-white border border-[#E6E2D8] rounded-xl p-4 flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-4 h-4 text-stone-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={searchText}
            onChange={(e) => setSearchText(e.target.value)}
            placeholder="Search nodes by title, code, or summary..."
            className="w-full pl-9 pr-3 py-1.5 text-sm rounded-lg border border-[#E6E2D8] bg-[#F8F7F4] focus:bg-white focus:outline-none"
          />
        </div>
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          aria-label="Filter graph node type"
          className="px-3 py-1.5 text-sm rounded-lg border border-[#E6E2D8] bg-white text-stone-700"
        >
          <option value="all">All Entity Types ({graph?.nodes.length || 0})</option>
          {Object.entries(graph?.stats.type_counts || {}).map(([t, cnt]) => (
            <option key={t} value={t}>
              {t.replace(/_/g, ' ')} ({cnt})
            </option>
          ))}
        </select>
        <label className="inline-flex items-center gap-1.5 text-xs text-stone-700 cursor-pointer">
          <input
            type="checkbox"
            checked={conflictsOnly}
            onChange={(e) => setConflictsOnly(e.target.checked)}
            className="rounded border-stone-300"
          />
          Conflicts only
        </label>
        {viewMode === 'graph' && (
          <div className="flex items-center gap-1 ml-auto">
            <button
              type="button"
              onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.15).toFixed(2)))}
              aria-label="Zoom out graph"
              className="p-1.5 rounded border border-[#E6E2D8] hover:bg-stone-50"
            >
              <ZoomOut className="w-4 h-4 text-stone-600" />
            </button>
            <span className="text-xs text-stone-500 w-10 text-center">{Math.round(zoom * 100)}%</span>
            <button
              type="button"
              onClick={() => setZoom((z) => Math.min(1.6, +(z + 0.15).toFixed(2)))}
              aria-label="Zoom in graph"
              className="p-1.5 rounded border border-[#E6E2D8] hover:bg-stone-50"
            >
              <ZoomIn className="w-4 h-4 text-stone-600" />
            </button>
          </div>
        )}
      </div>

      {/* Main Graph / Accessible Table + Inspector */}
      <div className="grid lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 bg-white border border-[#E6E2D8] rounded-xl overflow-hidden">
          {viewMode === 'graph' ? (
            <div className="overflow-auto max-h-[540px] bg-[#FAF9F6] p-3">
              {filteredNodes.length === 0 ? (
                <div className="py-16 text-center text-sm text-stone-500">
                  No nodes match your current filter. Click "Sync Graph" or clear filters.
                </div>
              ) : (
                <svg
                  width={Math.round(layout.width * zoom)}
                  height={Math.round(layout.height * zoom)}
                  viewBox={`0 0 ${layout.width} ${layout.height}`}
                  className="block"
                  role="img"
                  aria-label="BriefDNA Knowledge Graph Visualization"
                >
                  <defs>
                    <marker id="briefdna-arrow" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">
                      <polygon points="0 0, 8 3, 0 6" fill="#94A3B8" />
                    </marker>
                    <marker id="briefdna-arrow-conflict" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">
                      <polygon points="0 0, 8 3, 0 6" fill="#DC2626" />
                    </marker>
                  </defs>

                  {/* Edges */}
                  {filteredEdges.map((edge: BriefDNAEdge) => {
                    const p1 = layout.positions.get(edge.source_node_id);
                    const p2 = layout.positions.get(edge.target_node_id);
                    if (!p1 || !p2) return null;
                    const isConflict = edge.relation_type === 'CONTRADICTS' || edge.relation_type === 'EXCLUDES';
                    const isHighlighted =
                      selectedNodeId === edge.source_node_id ||
                      selectedNodeId === edge.target_node_id ||
                      (traceNodeIds.has(edge.source_node_id) && traceNodeIds.has(edge.target_node_id));
                    return (
                      <g key={edge.id}>
                        <line
                          x1={p1.x}
                          y1={p1.y}
                          x2={p2.x}
                          y2={p2.y}
                          stroke={isConflict ? '#DC2626' : isHighlighted ? '#2F5D50' : '#CBD5E1'}
                          strokeWidth={isHighlighted || isConflict ? 2.2 : 1.2}
                          strokeDasharray={isConflict ? '5 3' : undefined}
                          markerEnd={isConflict ? 'url(#briefdna-arrow-conflict)' : 'url(#briefdna-arrow)'}
                          opacity={isHighlighted || isConflict ? 0.95 : 0.65}
                        />
                        {isHighlighted && (
                          <text
                            x={(p1.x + p2.x) / 2}
                            y={(p1.y + p2.y) / 2 - 5}
                            textAnchor="middle"
                            fontSize="9"
                            fill={isConflict ? '#B91C1C' : '#2F5D50'}
                            fontWeight="600"
                          >
                            {edge.relation_type}
                          </text>
                        )}
                      </g>
                    );
                  })}

                  {/* Nodes */}
                  {filteredNodes.map((node) => {
                    const pos = layout.positions.get(node.id);
                    if (!pos) return null;
                    const palette = NODE_COLORS[node.node_type] || {
                      fill: '#FFFFFF',
                      stroke: '#64748B',
                      badge: 'bg-stone-100 text-stone-800',
                    };
                    const isSelected = selectedNodeId === node.id;
                    const inTrace = traceNodeIds.has(node.id);
                    const isDark = node.node_type === 'project';
                    return (
                      <g
                        key={node.id}
                        transform={`translate(${pos.x - 86}, ${pos.y - 24})`}
                        onClick={() => setSelectedNodeId(node.id)}
                        className="cursor-pointer"
                      >
                        <rect
                          width="172"
                          height="48"
                          rx="10"
                          fill={palette.fill}
                          stroke={isSelected ? '#1C1B18' : inTrace ? '#2F5D50' : palette.stroke}
                          strokeWidth={isSelected ? 3 : inTrace ? 2.5 : 1.4}
                        />
                        <text
                          x="10"
                          y="17"
                          fontSize="9"
                          fontWeight="700"
                          fill={isDark ? '#D6D3D1' : palette.stroke}
                        >
                          {node.node_type.replace(/_/g, ' ').toUpperCase().slice(0, 22)}
                        </text>
                        <text
                          x="10"
                          y="35"
                          fontSize="11"
                          fontWeight="600"
                          fill={isDark ? '#FFFFFF' : '#1C1B18'}
                        >
                          {node.label.length > 23 ? `${node.label.slice(0, 22)}…` : node.label}
                        </text>
                      </g>
                    );
                  })}
                </svg>
              )}
            </div>
          ) : (
            <div className="overflow-x-auto max-h-[540px]">
              <table className="w-full text-sm text-left">
                <thead className="bg-[#F8F7F4] border-b border-[#E6E2D8] text-xs uppercase text-stone-500">
                  <tr>
                    <th className="px-4 py-2.5">Type</th>
                    <th className="px-4 py-2.5">Entity</th>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5">Summary</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E6E2D8]">
                  {filteredNodes.map((n) => (
                    <tr
                      key={n.id}
                      onClick={() => setSelectedNodeId(n.id)}
                      className={`cursor-pointer hover:bg-[#F8F7F4] ${selectedNodeId === n.id ? 'bg-emerald-50/50' : ''}`}
                    >
                      <td className="px-4 py-2.5 text-xs font-medium text-stone-600">{n.node_type}</td>
                      <td className="px-4 py-2.5 font-medium text-[#1C1B18]">{n.label}</td>
                      <td className="px-4 py-2.5 text-xs">{n.status}</td>
                      <td className="px-4 py-2.5 text-xs text-stone-600 max-w-xs truncate">{n.summary}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Node Inspector Sidebar */}
        <div className="bg-white border border-[#E6E2D8] rounded-xl p-5 space-y-4">
          <div className="text-xs font-semibold uppercase tracking-wider text-stone-500">
            Entity Inspector
          </div>
          {selectedNode ? (
            <>
              <div>
                <span className="inline-block text-xs px-2 py-0.5 rounded border font-medium bg-[#F8F7F4] text-stone-700 border-[#E6E2D8]">
                  {selectedNode.node_type.replace(/_/g, ' ')}
                </span>
                <h3 className="text-base font-semibold text-[#1C1B18] mt-1.5">{selectedNode.label}</h3>
                <p className="text-sm text-stone-600 mt-1 whitespace-pre-wrap">{selectedNode.summary || 'No summary text.'}</p>
              </div>
              <div className="flex flex-wrap gap-2 text-xs">
                <span className="px-2 py-0.5 rounded bg-stone-100 text-stone-700">Status: {selectedNode.status}</span>
                <span className="px-2 py-0.5 rounded bg-stone-100 text-stone-700">Visibility: {selectedNode.visibility}</span>
              </div>

              {selectedNode.entity_ref_type === 'requirement' && selectedNode.entity_ref_id && (
                <button
                  type="button"
                  onClick={() => handleInspectEvolution(selectedNode.entity_ref_id!)}
                  disabled={evoLoading}
                  className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-medium rounded-lg border border-[#2F5D50] text-[#2F5D50] hover:bg-emerald-50"
                >
                  {evoLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <History className="w-3.5 h-3.5" />}
                  Inspect Requirement Evolution Lineage
                </button>
              )}

              <div>
                <div className="text-xs font-semibold text-stone-600 mb-2">
                  Connected Relationships ({connectedEdges.length})
                </div>
                <div className="space-y-1.5 max-h-[260px] overflow-y-auto">
                  {connectedEdges.map((edge) => {
                    const isOutgoing = edge.source_node_id === selectedNode.id;
                    const otherId = isOutgoing ? edge.target_node_id : edge.source_node_id;
                    const other = nodeById.get(otherId);
                    return (
                      <button
                        key={edge.id}
                        type="button"
                        onClick={() => setSelectedNodeId(otherId)}
                        className="w-full text-left p-2 rounded-lg bg-[#F8F7F4] hover:bg-stone-100 border border-[#E6E2D8] text-xs"
                      >
                        <div className="font-mono text-[11px] text-[#2F5D50]">
                          {isOutgoing ? `→ ${edge.relation_type}` : `← ${edge.relation_type}`}
                        </div>
                        <div className="font-medium text-[#1C1B18] mt-0.5">{other?.label || otherId}</div>
                        {edge.evidence_quote && <div className="text-stone-500 mt-0.5 italic">"{edge.evidence_quote}"</div>}
                      </button>
                    );
                  })}
                  {connectedEdges.length === 0 && (
                    <div className="text-xs text-stone-500">No direct edges for this node yet.</div>
                  )}
                </div>
              </div>
            </>
          ) : (
            <p className="text-sm text-stone-500">Click any node in the graph or table to inspect its evidence and links.</p>
          )}
        </div>
      </div>

      {/* Requirement Evolution Timeline Modal/Card */}
      {evolution && (
        <div className="bg-white border-2 border-[#2F5D50] rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <History className="w-4 h-4 text-[#2F5D50]" />
              <h3 className="font-semibold text-[#1C1B18]">
                Requirement Evolution: {evolution.requirement.req_code} — {evolution.requirement.title}
              </h3>
            </div>
            <button
              type="button"
              onClick={() => setEvolution(null)}
              className="text-xs px-2.5 py-1 rounded border border-stone-300 text-stone-600 hover:bg-stone-50"
            >
              Close
            </button>
          </div>
          <div className="space-y-2">
            {evolution.timeline.map((step, i) => (
              <div key={i} className="flex items-start gap-3 p-2.5 rounded-lg bg-[#F8F7F4] border border-[#E6E2D8] text-sm">
                <CheckCircle2 className="w-4 h-4 text-[#2F5D50] mt-0.5 shrink-0" />
                <div>
                  <div className="font-medium text-[#1C1B18]">
                    <span className="text-xs uppercase font-mono text-[#2F5D50] mr-2">[{step.stage}]</span>
                    {step.label}
                  </div>
                  <div className="text-xs text-stone-600 mt-0.5">{step.detail}</div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
