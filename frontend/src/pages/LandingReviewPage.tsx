import React, { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { motion } from 'framer-motion';
import {
  Sparkles,
  AlertOctagon,
  HelpCircle,
  ArrowRight,
  Loader2,
  BookmarkPlus,
  RefreshCw,
  Info,
  XCircle,
  CheckCircle2,
  Layers,
  Cpu,
} from 'lucide-react';
import { Navbar } from '../components/Navbar';
import { FeatureGeoBadge, HeroGeometricComposition } from '../components/GeometricArt';
import { EvidenceCanvas } from '../components/EvidenceCanvas';
import { ReadinessPanel } from '../components/ReadinessPanel';
import { BriefEditor } from '../components/BriefEditor';
import { StatusBadge } from '../components/StatusBadge';
import { SupportingMaterialsPanel, type StagedMaterialItem } from '../components/SupportingMaterialsPanel';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import type { AnalysisResult, CategoryOption, RequirementItem } from '../types/api';

const CAFE_EXAMPLE =
  'Hi, I need a modern website for my cafe. Customers should see the menu and reserve tables. It should work on mobile, look premium and be completed ASAP.';

export function LandingReviewPage() {
  const { user, setSession } = useAuth();
  const navigate = useNavigate();

  const [requestText, setRequestText] = useState('');
  const [guestMaterials, setGuestMaterials] = useState<StagedMaterialItem[]>([]);
  const [category, setCategory] = useState<string>('');
  const [categories, setCategories] = useState<CategoryOption[]>([]);
  const [loading, setLoading] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [clarifying, setClarifying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [selectedReqId, setSelectedReqId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'evidence' | 'missing' | 'questions' | 'brief' | 'readiness'>('evidence');
  const [answers, setAnswers] = useState<Record<string, { answer: string; answer_type: string }>>({});
  const [editableMarkdown, setEditableMarkdown] = useState('');
  const [savingProject, setSavingProject] = useState(false);

  useEffect(() => {
    api
      .categories()
      .then(setCategories)
      .catch(() => {
        setCategories([
          { slug: 'website_development', label: 'Website Development' },
          { slug: 'mobile_app_development', label: 'Mobile Application Development' },
          { slug: 'ui_ux_design', label: 'UI/UX Design' },
          { slug: 'graphic_design', label: 'Graphic Design' },
          { slug: 'logo_design', label: 'Logo Design' },
          { slug: 'video_editing', label: 'Video Editing' },
          { slug: 'content_creation', label: 'Content Creation' },
          { slug: 'digital_marketing', label: 'Digital Marketing' },
          { slug: 'software_development', label: 'Software Development' },
          { slug: 'ai_ml_projects', label: 'AI / ML Projects' },
          { slug: 'custom_projects', label: 'Custom Project' },
        ]);
      });
  }, []);

  const runAnalysis = async (textOverride?: string) => {
    const primaryText = (textOverride ?? requestText).trim();
    const extractedBlocks = guestMaterials
      .filter((m) => m.extracted?.content_text && m.extracted.content_text.trim().length > 0)
      .map((m) => `[Supporting Material — ${m.title} (${m.extracted?.source_type || m.kind})]\n${m.extracted!.content_text.trim()}`);

    const combinedText = [primaryText, ...extractedBlocks].filter(Boolean).join('\n\n').trim();
    if (!combinedText) {
      setError('Please paste a customer project request or add a supporting document/screenshot/audio/URL first.');
      return;
    }
    setError(null);
    setLoading(true);
    try {
      const res = await api.analyseGuest({
        request_text: combinedText,
        project_category: category || null,
      });
      setResult(res);
      setEditableMarkdown(res.brief.markdown);
      setSelectedReqId(res.requirements[0]?.id ?? null);
      setAnswers({});
      setActiveTab('evidence');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Analysis failed. You can retry or edit manually.');
    } finally {
      setLoading(false);
    }
  };

  const applyClarifications = async () => {
    if (!result) return;
    const items = result.clarification_questions
      .filter((q) => answers[q.id]?.answer?.trim())
      .map((q) => ({
        question_id: q.id,
        question: q.question,
        answer: answers[q.id].answer.trim(),
        answer_type: answers[q.id].answer_type || 'custom',
      }));
    if (items.length === 0) return;

    setClarifying(true);
    setError(null);
    try {
      const updated = await api.clarifyGuest({
        original_request: result.original_request,
        project_category: category || result.project_category,
        clarifications: items,
      });
      setResult(updated);
      setEditableMarkdown(updated.brief.markdown);
      setActiveTab('readiness');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not apply clarifications.');
    } finally {
      setClarifying(false);
    }
  };

  const handleLocalReqStatus = (req: RequirementItem, newStatus: 'confirmed' | 'unclear' | 'rejected') => {
    if (!result) return;
    const updatedReqs = result.requirements.map((r) =>
      r.id === req.id ? { ...r, status: newStatus, human_corrected: true } : r
    );
    setResult({
      ...result,
      requirements: updatedReqs,
      confirmed_requirements: updatedReqs.filter((r) => r.status === 'confirmed'),
      unclear_requirements: updatedReqs.filter((r) => r.status === 'unclear'),
    });
  };

  const handleSaveAsProject = async () => {
    if (!result) return;
    if (!user) {
      sessionStorage.setItem(
        'briefready_pending_project',
        JSON.stringify({
          title: result.brief.project_title.replace(' — Project Brief', ''),
          category: result.project_category,
          initial_request: result.original_request,
        })
      );
      navigate('/auth?mode=register&from=instant');
      return;
    }
    setSavingProject(true);
    try {
      const created = await api.createProject({
        title: result.brief.project_title.replace(' — Project Brief', ''),
        customer_name: 'Client',
        category: result.project_category,
        initial_request: result.original_request,
        analyse_immediately: true,
      });
      navigate(`/projects/${created.project.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save project.');
    } finally {
      setSavingProject(false);
    }
  };

  const modeLabel =
    result?.metadata.processing_mode === 'llm_enhanced'
      ? 'LLM-enhanced analysis'
      : result?.metadata.processing_mode === 'local_model'
      ? 'Local model analysis'
      : 'Deterministic fallback';

  return (
    <div className="min-h-screen flex flex-col warm-ambient text-[#171717]">
      <Navbar />

      {/* Editorial Hero Section */}
      <section className="max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 pt-10 pb-14 lg:pt-16 lg:pb-20">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-8 items-center">
          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35 }}
            className="lg:col-span-7 space-y-6"
          >
            <div className="inline-flex items-center gap-2 px-4 py-1.5 rounded-full bg-white border border-[#E3E1DC] text-xs font-bold text-[#171717]">
              <span className="w-2.5 h-2.5 rounded-full bg-[#5AC484]" />
              No account required for instant analysis
            </div>

            <h1 className="text-5xl sm:text-7xl lg:text-[82px] font-bold tracking-tight leading-[0.98] text-[#171717]">
              Clear briefs.
              <br />
              <span className="inline-flex items-center gap-3 flex-wrap">
                Better projects.
              </span>
              <br />
              <span className="text-[#4565EF]">Together.</span>
            </h1>

            <p className="text-base sm:text-lg text-[#646464] max-w-xl leading-relaxed">
              Turn unclear customer requests into verified project briefs, actionable deliverables and shared project
              decisions — without ever inventing what your client did not ask for.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <a
                href="#instant-review"
                className="inline-flex items-center gap-2 px-7 py-3.5 rounded-full bg-[#171717] hover:bg-[#4565EF] text-white font-semibold text-[15px] transition-colors shadow-sm"
              >
                <Sparkles className="w-4 h-4 text-[#FFC83D]" />
                Try BriefReady — Instant Brief Analysis
              </a>
              <Link
                to={user ? '/dashboard' : '/auth?mode=register'}
                className="inline-flex items-center gap-2 px-7 py-3.5 rounded-full bg-white hover:bg-[#F0EFEA] border-2 border-[#171717] text-[#171717] font-semibold text-[15px] transition-colors"
              >
                {user ? 'Open workspace' : 'Create a workspace'}
                <ArrowRight className="w-4 h-4" />
              </Link>
              <button
                type="button"
                disabled={demoLoading}
                onClick={async () => {
                  setDemoLoading(true);
                  try {
                    const res = await api.launchJudgeDemo();
                    setSession({ access_token: res.access_token, token_type: 'bearer', expires_at: res.expires_at, user: res.user });
                    navigate(res.workspace_path, { state: { judgeDemoCustomer: res.customer_demo_credentials } });
                  } catch (err) {
                    setError(err instanceof Error ? err.message : 'Unable to launch demo workspace.');
                  } finally {
                    setDemoLoading(false);
                  }
                }}
                className="inline-flex items-center gap-2 px-5 py-3.5 rounded-full bg-[#FFC83D] hover:bg-[#F5BA26] border-2 border-[#171717] text-[#171717] font-bold text-sm transition-colors cursor-pointer disabled:opacity-60"
              >
                {demoLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Cpu className="w-4 h-4" />}
                Launch Interactive Judge Demo
              </button>
            </div>
          </motion.div>

          <motion.div
            initial={{ opacity: 0, scale: 0.97 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 0.4 }}
            className="lg:col-span-5"
          >
            <HeroGeometricComposition />
          </motion.div>
        </div>
      </section>

      {/* Instant Review Studio — Core P0 Workflow A */}
      <main id="instant-review" className="max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 pb-16">
        <div className="bg-white rounded-[2rem] border-2 border-[#171717] shadow-[6px_6px_0px_#171717] p-6 sm:p-8">
          <div className="flex flex-wrap items-center justify-between gap-4 mb-5">
            <div>
              <span className="text-xs font-bold uppercase tracking-wider text-[#FF793E]">
                Instant Review Studio · Workflow A
              </span>
              <h2 className="text-2xl sm:text-3xl font-bold text-[#171717] mt-0.5">
                Paste any client request. Get verified clarity.
              </h2>
            </div>
            <button
              type="button"
              onClick={() => {
                setRequestText(CAFE_EXAMPLE);
                setCategory('website_development');
              }}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-full border-2 border-[#171717] bg-[#FFC83D] hover:bg-[#FFB800] text-[#171717] text-xs font-bold transition-colors cursor-pointer"
            >
              <Sparkles className="w-3.5 h-3.5" />
              Load Editable Cafe Example
            </button>
          </div>

          <div className="space-y-4">
            <div>
              <label htmlFor="project-request-input" className="block text-xs font-bold uppercase tracking-wider text-[#646464] mb-1.5">
                Customer Project Request (original wording is never silently altered)
              </label>
              <textarea
                id="project-request-input"
                value={requestText}
                onChange={(e) => setRequestText(e.target.value)}
                rows={4}
                placeholder="Paste a WhatsApp message, email, or DM from your client here..."
                className="w-full rounded-2xl border-2 border-[#E3E1DC] focus:border-[#171717] p-4 text-[15px] text-[#171717] placeholder:text-[#8A8A8A] bg-[#F8F7F2] focus:bg-white transition-colors"
              />
            </div>

            <SupportingMaterialsPanel
              mode="guest"
              stagedItems={guestMaterials}
              onStagedChange={setGuestMaterials}
              compact
            />

            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex flex-wrap items-center gap-3">
                <label htmlFor="category-select" className="text-xs font-bold text-[#404040]">
                  Project Category:
                </label>
                <select
                  id="category-select"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="rounded-full border border-[#E3E1DC] bg-[#F8F7F2] px-4 py-2 text-sm font-medium text-[#171717]"
                >
                  <option value="">Auto-detect category</option>
                  {categories.map((c) => (
                    <option key={c.slug} value={c.slug}>
                      {c.label}
                    </option>
                  ))}
                </select>
                <span className="text-xs text-[#646464] font-mono">
                  {requestText.length.toLocaleString()} / 25,000 chars
                </span>
              </div>

              <button
                type="button"
                disabled={loading}
                onClick={() => runAnalysis()}
                className="inline-flex items-center gap-2 px-7 py-3 rounded-full bg-[#4565EF] hover:bg-[#3251DB] disabled:opacity-60 text-white text-sm font-bold shadow-sm transition-colors cursor-pointer"
              >
                {loading ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    Verifying with Neural NLI &amp; EvidenceTrace...
                  </>
                ) : (
                  <>
                    <Sparkles className="w-4 h-4" />
                    Analyse Request
                  </>
                )}
              </button>
            </div>
          </div>

          <p className="mt-3 text-xs text-[#646464] flex items-center gap-1.5">
            <Info className="w-3.5 h-3.5 text-[#4565EF] shrink-0" />
            Guest requests are analysed transiently without permanent storage unless you choose to save a workspace.
          </p>

          {error && (
            <div role="alert" className="mt-4 p-4 rounded-2xl bg-[#FEF2F2] border border-[#FCA5A5] text-sm text-[#991B1B] flex items-center justify-between gap-3">
              <span>{error}</span>
              <button
                type="button"
                onClick={() => runAnalysis()}
                className="px-4 py-1.5 rounded-full bg-[#DC2626] text-white text-xs font-bold cursor-pointer"
              >
                Retry
              </button>
            </div>
          )}
        </div>

        {/* Live Analysis Results */}
        {result && (
          <div className="mt-8 space-y-6">
            {/* Summary & Neural Processing Mode Ribbon */}
            <div className="editorial-card p-5 flex flex-wrap items-center justify-between gap-4">
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="inline-flex items-center gap-1.5 px-3.5 py-1 rounded-full bg-[#EEF2FF] text-[#1E3A8A] border border-[#4565EF]/40 text-xs font-bold capitalize">
                  <Layers className="w-3.5 h-3.5" />
                  {result.project_category.replace(/_/g, ' ')}
                </span>
                <StatusBadge status="confirmed" />
                <span className="text-xs font-bold">{result.confirmed_requirements.length}</span>
                <StatusBadge status="unclear" />
                <span className="text-xs font-bold">{result.unclear_requirements.length}</span>
                <StatusBadge status="missing" />
                <span className="text-xs font-bold">{result.missing_decisions.length}</span>
                <span className="text-xs font-bold px-3 py-1 rounded-full bg-[#171717] text-[#FFC83D]">
                  Readiness: {result.readiness.score}%
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2.5">
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1 rounded-full bg-[#F8F7F2] border border-[#E3E1DC] text-[#404040]">
                  <Cpu className="w-3.5 h-3.5 text-[#4565EF]" />
                  {modeLabel} · {result.metadata.latency_ms}ms
                </span>
                <button
                  type="button"
                  disabled={savingProject}
                  onClick={handleSaveAsProject}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#171717] hover:bg-[#4565EF] text-white text-xs font-bold transition-colors cursor-pointer"
                >
                  <BookmarkPlus className="w-4 h-4" />
                  {savingProject ? 'Saving...' : 'Save as Project Workspace'}
                </button>
              </div>
            </div>

            {result.metadata.stage_modes && Object.keys(result.metadata.stage_modes).length > 0 && (
              <div className="flex flex-wrap items-center gap-2 text-[11px]">
                <span className="font-bold text-[#646464] uppercase tracking-wider">Stage Modes:</span>
                {Object.entries(result.metadata.stage_modes).map(([stageKey, modeVal]) => {
                  const isLive = modeVal.startsWith('live_') || modeVal.startsWith('neural:');
                  return (
                    <span
                      key={stageKey}
                      className={`px-2.5 py-0.5 rounded-full font-mono font-semibold border ${
                        isLive
                          ? 'bg-[#EBF9F0] text-[#14532D] border-[#5AC484]'
                          : 'bg-[#FEF9E7] text-[#78350F] border-[#FFC83D]'
                      }`}
                    >
                      {stageKey}: {modeVal}
                    </span>
                  );
                })}
              </div>
            )}

            {result.metadata.what_changed && result.metadata.what_changed.length > 0 && (
              <div className="rounded-2xl bg-[#EBF9F0] border border-[#5AC484] px-4 py-3 text-xs text-[#14532D] space-y-1">
                <div className="font-bold uppercase tracking-wider">What Changed After Clarification</div>
                <ul className="list-disc list-inside space-y-0.5">
                  {result.metadata.what_changed.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>
            )}

            {result.metadata.fallback_notice && (
              <div className="rounded-2xl bg-[#FEF9E7] border border-[#FFC83D] px-4 py-3 text-xs text-[#78350F] flex items-start gap-2">
                <Info className="w-4 h-4 text-[#B45309] mt-0.5 shrink-0" />
                <span>{result.metadata.fallback_notice}</span>
              </div>
            )}

            {result.metadata.prompt_injection_warnings.length > 0 && (
              <div className="rounded-2xl bg-[#FEF2F2] border border-[#FCA5A5] px-4 py-3 text-xs text-[#991B1B] flex items-start gap-2">
                <AlertOctagon className="w-4 h-4 text-[#DC2626] mt-0.5 shrink-0" />
                <div>
                  <span className="font-bold">Prompt Defense Active: </span>
                  {result.metadata.prompt_injection_warnings.join(' · ')}
                </div>
              </div>
            )}

            {result.conflicts.length > 0 && (
              <div className="rounded-3xl bg-[#FEF2F2] border-2 border-[#DC2626] p-5 space-y-3">
                <h3 className="text-sm font-bold text-[#991B1B] flex items-center gap-2">
                  <AlertOctagon className="w-4 h-4 text-[#DC2626]" />
                  Contradiction &amp; Conflict Warnings ({result.conflicts.length})
                </h3>
                {result.conflicts.map((c) => (
                  <div key={c.id} className="bg-white rounded-2xl border border-[#FCA5A5] p-4 text-sm">
                    <div className="font-bold text-[#991B1B]">{c.title}</div>
                    <p className="text-[#404040] mt-1">{c.description}</p>
                    <p className="text-xs font-bold text-[#4565EF] mt-2">
                      Resolution needed: {c.resolution_question}
                    </p>
                  </div>
                ))}
              </div>
            )}

            {/* Studio Tabs */}
            <div className="flex flex-wrap gap-2">
              {[
                { id: 'evidence', label: `EvidenceTrace (${result.requirements.length})` },
                { id: 'missing', label: `Missing Decisions (${result.missing_decisions.length})` },
                { id: 'questions', label: `Clarification Questions (${result.clarification_questions.length})` },
                { id: 'brief', label: 'Editable Brief & Checklist' },
                { id: 'readiness', label: `Readiness (${result.readiness.score}%)` },
              ].map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id as typeof activeTab)}
                  className={`px-4 py-2.5 rounded-full text-sm font-bold transition-colors cursor-pointer ${
                    activeTab === tab.id
                      ? 'bg-[#171717] text-white'
                      : 'bg-white border border-[#E3E1DC] text-[#404040] hover:border-[#171717]'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {activeTab === 'evidence' && (
              <EvidenceCanvas
                originalRequest={result.original_request}
                requirements={result.requirements}
                selectedReqId={selectedReqId}
                onSelectReq={setSelectedReqId}
                onUpdateStatus={handleLocalReqStatus}
              />
            )}

            {activeTab === 'missing' && (
              <div className="editorial-card p-6 space-y-3">
                <h3 className="text-lg font-bold text-[#171717] flex items-center gap-2">
                  <XCircle className="w-5 h-5 text-[#DC2626]" />
                  Missing Project Decisions ({result.missing_decisions.length})
                </h3>
                <p className="text-xs text-[#646464]">
                  Retrieved via Hybrid BM25 + Neural Embeddings RAG for {result.project_category.replace(/_/g, ' ')}. None are assumed confirmed.
                </p>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2">
                  {result.missing_decisions.map((m) => (
                    <div key={m.id} className="p-4 rounded-2xl border border-[#FCA5A5] bg-[#FEF2F2]/60">
                      <div className="flex items-start justify-between gap-2">
                        <h4 className="font-bold text-[#171717] text-sm">{m.title}</h4>
                        <StatusBadge status="missing" />
                      </div>
                      <p className="text-xs text-[#646464] mt-1.5">{m.description}</p>
                      <div className="mt-2 flex items-center gap-2 text-[11px] font-semibold text-[#646464]">
                        <span className="uppercase">{m.dimension.replace(/_/g, ' ')}</span>
                        {m.is_critical && (
                          <span className="px-2 py-0.5 rounded-full bg-[#DC2626] text-white font-bold">Critical</span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {activeTab === 'questions' && (
              <div className="editorial-card p-6 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <h3 className="text-lg font-bold text-[#171717] flex items-center gap-2">
                      <HelpCircle className="w-5 h-5 text-[#FF793E]" />
                      ClarityEngine Prioritised Questions ({result.clarification_questions.length})
                    </h3>
                    <p className="text-xs text-[#646464]">
                      Answer any question below and re-analyse to immediately recalculate readiness and brief sections.
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={clarifying || Object.values(answers).every((a) => !a.answer?.trim())}
                    onClick={applyClarifications}
                    className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-full bg-[#5AC484] hover:bg-[#44B06E] disabled:opacity-50 text-[#171717] text-xs font-bold cursor-pointer"
                  >
                    {clarifying ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />}
                    Update Analysis with Answers
                  </button>
                </div>

                <div className="space-y-4">
                  {result.clarification_questions.map((q) => (
                    <div key={q.id} className="p-4 rounded-2xl border border-[#E3E1DC] bg-[#F8F7F2] space-y-2.5">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <span className="text-xs font-mono font-bold text-[#4565EF] mr-2">{q.question_code}</span>
                          <span className="font-bold text-[15px] text-[#171717]">{q.question}</span>
                        </div>
                        <span
                          className={`text-[11px] font-bold uppercase px-2.5 py-0.5 rounded-full ${
                            q.priority === 'high'
                              ? 'bg-[#FEF2F2] text-[#991B1B] border border-[#FCA5A5]'
                              : 'bg-[#FEF9E7] text-[#78350F] border border-[#FFC83D]'
                          }`}
                        >
                          {q.priority} priority
                        </span>
                      </div>
                      <p className="text-xs text-[#646464]">
                        <strong>Why it matters:</strong> {q.reason}
                      </p>
                      {q.priority_justification && (
                        <p className="text-[11px] text-[#4565EF] font-medium">
                          <strong>Priority rationale:</strong> {q.priority_justification}
                        </p>
                      )}
                      {q.affected_deliverables && q.affected_deliverables.length > 0 && (
                        <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-[#404040]">
                          <span className="font-bold">Affects:</span>
                          {q.affected_deliverables.map((d, di) => (
                            <span key={di} className="px-2 py-0.5 rounded-md bg-white border border-[#E3E1DC] font-medium">
                              {d}
                            </span>
                          ))}
                        </div>
                      )}

                      {q.suggested_options?.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {q.suggested_options
                            .filter((opt) => !/^not sure|^decide later/i.test(opt.trim()))
                            .map((opt) => (
                              <button
                                key={opt}
                                type="button"
                                aria-pressed={answers[q.id]?.answer === opt}
                                onClick={() =>
                                  setAnswers((prev) => ({ ...prev, [q.id]: { answer: opt, answer_type: 'custom' } }))
                                }
                                className={`text-xs px-3 py-1 rounded-full border font-medium transition-colors cursor-pointer ${
                                  answers[q.id]?.answer === opt
                                    ? 'bg-[#171717] text-white border-[#171717]'
                                    : 'bg-white text-[#171717] border-[#E3E1DC] hover:border-[#171717]'
                                }`}
                              >
                                {answers[q.id]?.answer === opt ? '✓ ' : ''}
                                {opt}
                              </button>
                            ))}
                          <button
                            type="button"
                            aria-pressed={answers[q.id]?.answer_type === 'not_sure'}
                            onClick={() =>
                              setAnswers((prev) => ({
                                ...prev,
                                [q.id]: { answer: 'Not sure — needs clarification', answer_type: 'not_sure' },
                              }))
                            }
                            className={`text-xs px-3 py-1 rounded-full border font-medium cursor-pointer ${
                              answers[q.id]?.answer_type === 'not_sure'
                                ? 'bg-[#FFC83D] text-[#171717] border-[#171717]'
                                : 'bg-white text-[#78350F] border-[#FFC83D]'
                            }`}
                          >
                            Not sure
                          </button>
                          <button
                            type="button"
                            aria-pressed={answers[q.id]?.answer_type === 'decide_later'}
                            onClick={() =>
                              setAnswers((prev) => ({
                                ...prev,
                                [q.id]: { answer: 'Decide later', answer_type: 'decide_later' },
                              }))
                            }
                            className={`text-xs px-3 py-1 rounded-full border font-medium cursor-pointer ${
                              answers[q.id]?.answer_type === 'decide_later'
                                ? 'bg-[#171717] text-white border-[#171717]'
                                : 'bg-white text-[#404040] border-[#E3E1DC]'
                            }`}
                          >
                            Decide later
                          </button>
                        </div>
                      )}

                      <input
                        type="text"
                        value={answers[q.id]?.answer || ''}
                        onChange={(e) =>
                          setAnswers((prev) => ({ ...prev, [q.id]: { answer: e.target.value, answer_type: 'custom' } }))
                        }
                        placeholder="Type your clarification answer..."
                        className="w-full rounded-xl border border-[#E3E1DC] bg-white px-3.5 py-2 text-sm text-[#171717]"
                      />
                    </div>
                  ))}
                </div>
              </div>
            )}

            {activeTab === 'brief' && (
              <BriefEditor
                brief={result.brief}
                questions={result.clarification_questions}
                markdownValue={editableMarkdown}
                onMarkdownChange={setEditableMarkdown}
              />
            )}

            {activeTab === 'readiness' && <ReadinessPanel readiness={result.readiness} />}

            {/* Collapsible Developer Processing Trace */}
            <details className="editorial-card p-4 text-xs text-[#646464]">
              <summary className="font-bold text-[#171717] cursor-pointer flex items-center gap-2 flex-wrap">
                <CheckCircle2 className="w-4 h-4 text-[#5AC484]" />
                <span>
                  Inspect Agentic Pipeline Trace ({result.metadata.stage_logs.length} stages · Embeddings:{' '}
                  {result.metadata.embedding_model || 'BGE-small'} · NLI: {result.metadata.nli_model || 'DeBERTa-v3'})
                </span>
              </summary>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-[#E3E1DC] text-[#646464]">
                      <th className="py-1.5 pr-3">Agent / Stage</th>
                      <th className="py-1.5 pr-3">Status</th>
                      <th className="py-1.5 pr-3">Duration</th>
                      <th className="py-1.5">Details</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.metadata.stage_logs.map((st, idx) => (
                      <tr key={idx} className="border-b border-[#F0EFEA]">
                        <td className="py-1.5 pr-3 font-mono text-[#171717]">{st.stage}</td>
                        <td className="py-1.5 pr-3">{st.status}</td>
                        <td className="py-1.5 pr-3 font-mono">{st.duration_ms}ms</td>
                        <td className="py-1.5">{st.detail}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </div>
        )}
      </main>

      {/* Product Features Section (3 Distinct Geometric Identities) */}
      <section id="features" className="max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-14 border-t border-[#E3E1DC]">
        <div className="max-w-2xl mb-10">
          <span className="text-xs font-bold uppercase tracking-wider text-[#4565EF]">Three Core Innovations</span>
          <h2 className="text-3xl sm:text-5xl font-bold text-[#171717] mt-1">
            Built for clarity, not guesswork.
          </h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          {[
            {
              variant: 'evidence' as const,
              name: 'EvidenceTrace',
              subtitle: 'Know what was actually requested.',
              desc: 'Every confirmed and unclear item is anchored to an exact verbatim quote, verified character offsets, and pretrained DeBERTa NLI entailment + negation checks.',
              accent: 'bg-[#EBF9F0]',
            },
            {
              variant: 'clarity' as const,
              name: 'ClarityEngine',
              subtitle: 'Ask the questions that matter.',
              desc: 'Dynamic context-aware question generation and priority scoring identify project-specific gaps, respect explicit exclusions, and adapt to every clarification answer.',
              accent: 'bg-[#FFF4E6]',
            },
            {
              variant: 'sync' as const,
              name: 'BriefSync',
              subtitle: 'Build and collaborate together.',
              desc: 'Invite existing clients through single-use hashed project links to answer questions, approve immutable brief versions, and watch real task progress.',
              accent: 'bg-[#EEF2FF]',
            },
          ].map((feat) => (
            <div key={feat.name} className="editorial-card p-7 flex flex-col justify-between space-y-5">
              <div className="space-y-4">
                <FeatureGeoBadge variant={feat.variant} />
                <div>
                  <span className={`inline-block text-xs font-bold uppercase tracking-wider px-3 py-1 rounded-full ${feat.accent} text-[#171717]`}>
                    {feat.name}
                  </span>
                  <h3 className="text-2xl font-bold text-[#171717] mt-3">{feat.subtitle}</h3>
                  <p className="text-[15px] text-[#646464] mt-2 leading-relaxed">{feat.desc}</p>
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* How It Works — 4-Step Editorial Process */}
      <section id="how-it-works" className="max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-14 border-t border-[#E3E1DC]">
        <div className="max-w-2xl mb-10">
          <span className="text-xs font-bold uppercase tracking-wider text-[#FF793E]">How BriefReady Works</span>
          <h2 className="text-3xl sm:text-5xl font-bold text-[#171717] mt-1">
            From messy messages to meaningful projects.
          </h2>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
          {[
            { num: '01', title: 'Paste the request', desc: 'Drop in an email, WhatsApp chat, PDF, DOCX, or screenshot without altering a word.', bg: 'bg-[#FFC83D]' },
            { num: '02', title: 'Understand requirements', desc: 'Separate confirmed deliverables, explicit exclusions, vague terms, and missing decisions.', bg: 'bg-[#5AC484]' },
            { num: '03', title: 'Clarify missing details', desc: 'Share plain-language questions via BriefSync so clients resolve gaps in minutes.', bg: 'bg-[#FF793E]' },
            { num: '04', title: 'Build together', desc: 'Approve a versioned brief baseline, track real task progress, and review scope changes cleanly.', bg: 'bg-[#4565EF] text-white' },
          ].map((step) => (
            <div key={step.num} className="editorial-card p-6 space-y-4">
              <div className={`w-11 h-11 rounded-2xl ${step.bg} border-2 border-[#171717] flex items-center justify-center font-extrabold text-sm`} style={{ fontFamily: 'var(--font-display)' }}>
                {step.num}
              </div>
              <h3 className="text-xl font-bold text-[#171717]">{step.title}</h3>
              <p className="text-sm text-[#646464] leading-relaxed">{step.desc}</p>
            </div>
          ))}
        </div>
      </section>

      <footer className="bg-white border-t border-[#E3E1DC] py-8 mt-auto">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-wrap items-center justify-between gap-4 text-xs text-[#646464]">
          <div className="font-semibold text-[#171717]">
            BriefReady · AI Requirement Intelligence &amp; Project Assurance
          </div>
          <div>Clear briefs. Better projects. Together.</div>
        </div>
      </footer>
    </div>
  );
}
