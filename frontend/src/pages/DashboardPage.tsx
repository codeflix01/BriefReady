import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  LayoutDashboard,
  FolderKanban,
  PlusCircle,
  Settings,
  Bell,
  Loader2,
  ArrowRight,
  Sparkles,
  CheckCircle2,
  Clock,
  FileText,
  Trash2,
} from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Legend } from 'recharts';
import { Navbar } from '../components/Navbar';
import { StatusBadge } from '../components/StatusBadge';
import { SupportingMaterialsPanel, type StagedMaterialItem } from '../components/SupportingMaterialsPanel';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import type { CategoryOption, DashboardOverview, NotificationItem } from '../types/api';

const CAFE_SAMPLE =
  'Hi, I need a modern website for my cafe. Customers should see the menu and reserve tables. It should work on mobile, look premium and be completed ASAP.';

export function DashboardPage() {
  const { user, loading: authLoading, refreshUser } = useAuth();
  const navigate = useNavigate();
  const isCustomer = user?.role === 'customer';

  const [section, setSection] = useState<'overview' | 'projects' | 'create' | 'settings'>('overview');

  useEffect(() => {
    if (isCustomer && section === 'create') {
      setSection('overview');
    }
  }, [isCustomer, section]);
  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [categories, setCategories] = useState<CategoryOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState('');
  const [customerName, setCustomerName] = useState('');
  const [customerEmail, setCustomerEmail] = useState('');
  const [category, setCategory] = useState('auto');
  const [initialRequest, setInitialRequest] = useState('');
  const [stagedMaterials, setStagedMaterials] = useState<StagedMaterialItem[]>([]);
  const [expectedDelivery, setExpectedDelivery] = useState('');
  const [creating, setCreating] = useState(false);
  const [createProgress, setCreateProgress] = useState<string | null>(null);

  const [profileName, setProfileName] = useState('');
  const [profileOrg, setProfileOrg] = useState('');
  const [savedProfile, setSavedProfile] = useState(false);
  const loadSeqRef = useRef(0);

  const loadData = async () => {
    const seq = ++loadSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const [ov, notifs, cats] = await Promise.all([api.overview(), api.notifications(), api.categories()]);
      if (seq !== loadSeqRef.current) return;
      setOverview(ov);
      setNotifications(notifs);
      setCategories(cats);
    } catch (err) {
      if (seq !== loadSeqRef.current) return;
      setError(err instanceof Error ? err.message : 'Failed to load workspace.');
    } finally {
      if (seq === loadSeqRef.current) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    if (!authLoading && !user) {
      loadSeqRef.current += 1;
      setOverview(null);
      setNotifications([]);
      navigate('/auth?mode=login');
      return;
    }
    if (user) {
      setOverview(null);
      setNotifications([]);
      setProfileName(user.full_name);
      setProfileOrg(user.organization || '');
      void loadData();
    }
  }, [user?.id, user?.role, authLoading]);

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    setCreateProgress(
      stagedMaterials.length > 0
        ? `Creating project and uploading ${stagedMaterials.length} supporting material(s)...`
        : 'Creating project and running AI analysis...'
    );
    try {
      const hasSupporting = stagedMaterials.length > 0;
      const created = await api.createProject({
        title,
        customer_name: customerName,
        customer_email: customerEmail || undefined,
        category,
        initial_request: initialRequest,
        analyse_immediately: !hasSupporting,
        expected_delivery: expectedDelivery || undefined,
      });

      if (hasSupporting) {
        const failedNames: string[] = [];
        for (let i = 0; i < stagedMaterials.length; i++) {
          const item = stagedMaterials[i];
          setCreateProgress(
            `Uploading & extracting supporting material ${i + 1} of ${stagedMaterials.length}: ${item.title}...`
          );
          const fd = new FormData();
          fd.append('title', item.title);
          fd.append('source_kind', item.kind);
          fd.append('visibility', 'shared');
          if (item.file) {
            fd.append('file', item.file);
            if (item.kind === 'audio' && item.audioConsent) {
              fd.append('audio_consent', 'true');
            }
          } else if (item.url) {
            fd.append('source_url', item.url);
          } else if (item.text) {
            fd.append('content_text', item.text);
          }
          try {
            await api.addSource(created.project.id, fd);
          } catch {
            failedNames.push(item.title);
          }
        }
        setCreateProgress('Running EvidenceTrace + Neural NLI analysis across all uploaded sources...');
        try {
          await api.analyseProject(created.project.id);
        } catch {
          // Project & uploaded sources are saved; user can retry analysis inside workspace
        }
        setStagedMaterials([]);
        if (failedNames.length > 0) {
          sessionStorage.setItem(
            `briefready_upload_notice_${created.project.id}`,
            `Project created, but ${failedNames.join(', ')} could not be extracted. You can review or retry in Requirements → Supporting Documents.`
          );
        }
      }

      navigate(`/projects/${created.project.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create project.');
    } finally {
      setCreating(false);
      setCreateProgress(null);
    }
  };

  const handleDeleteProject = async (projId: string) => {
    if (!window.confirm('Delete this project and all its associated records permanently?')) return;
    setError(null);
    try {
      await api.deleteProject(projId);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete project.');
    }
  };

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.updateMe({ full_name: profileName, organization: profileOrg });
      await refreshUser();
      setSavedProfile(true);
      setTimeout(() => setSavedProfile(false), 2500);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not update profile.');
    }
  };

  if (authLoading || loading) {
    return (
      <div className="min-h-screen bg-[#F8F7F2] flex flex-col">
        <Navbar />
        <div className="flex-1 flex items-center justify-center text-[#646464] gap-2">
          <Loader2 className="w-5 h-5 animate-spin text-[#4565EF]" />
          Loading your workspace...
        </div>
      </div>
    );
  }

  const stats = overview?.stats;
  const projects = (overview?.projects || []).filter((p) => !isCustomer || p.my_role === 'customer');
  const chartData = projects.slice(0, 8).map((p) => ({
    name: p.title.length > 16 ? p.title.slice(0, 14) + '…' : p.title,
    Readiness: Math.round(p.readiness_score),
    Progress: Math.round(p.execution_progress_pct),
  }));

  return (
    <div className="min-h-screen flex flex-col bg-[#F8F7F2]">
      <Navbar />
      <div className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-7 grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Sidebar */}
        <aside className="lg:col-span-3 space-y-4">
          <div className="editorial-card p-3 space-y-1">
            {[
              { id: 'overview', label: 'Overview', icon: <LayoutDashboard className="w-4 h-4" /> },
              { id: 'projects', label: `My projects (${projects.length})`, icon: <FolderKanban className="w-4 h-4" /> },
              ...(!isCustomer ? [{ id: 'create', label: 'Create project', icon: <PlusCircle className="w-4 h-4" /> }] : []),
              { id: 'settings', label: 'Settings', icon: <Settings className="w-4 h-4" /> },
            ].map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setSection(item.id as typeof section)}
                className={`w-full flex items-center gap-2.5 px-4 py-2.5 rounded-2xl text-sm font-bold transition-colors cursor-pointer ${
                  section === item.id
                    ? 'bg-[#171717] text-white'
                    : 'text-[#404040] hover:bg-[#F8F7F2]'
                }`}
              >
                {item.icon}
                <span>{item.label}</span>
              </button>
            ))}
          </div>

          <div className="editorial-card p-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-[#646464] flex items-center gap-1.5 mb-3">
              <Bell className="w-3.5 h-3.5 text-[#FF793E]" />
              Notifications ({notifications.filter((n) => !n.is_read).length} unread)
            </h3>
            {notifications.length === 0 ? (
              <p className="text-xs text-[#646464]">No notifications yet.</p>
            ) : (
              <div className="space-y-2.5 max-h-64 overflow-y-auto">
                {notifications.slice(0, 6).map((n) => (
                  <div
                    key={n.id}
                    className={`p-3 rounded-xl border text-xs ${
                      n.is_read ? 'bg-[#F8F7F2] border-[#E3E1DC] text-[#646464]' : 'bg-[#EEF2FF] border-[#4565EF]/40 text-[#171717]'
                    }`}
                  >
                    <div className="font-bold">{n.title}</div>
                    <p className="mt-0.5 text-[11px]">{n.message}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </aside>

        {/* Main Workspace Panel */}
        <section className="lg:col-span-9 space-y-6">
          {error && (
            <div className="p-4 rounded-2xl bg-[#FEF2F2] border border-[#FCA5A5] text-sm text-[#991B1B]">{error}</div>
          )}

          {section === 'overview' && stats && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h1 className="text-3xl font-bold text-[#171717]">Workspace Overview</h1>
                  <p className="text-sm text-[#646464]">
                    Welcome back, {user?.full_name}. All metrics reflect real persisted project state.
                  </p>
                </div>
                {!isCustomer && (
                  <button
                    type="button"
                    onClick={() => setSection('create')}
                    className="inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-[#4565EF] hover:bg-[#3251DB] text-white text-sm font-bold cursor-pointer"
                  >
                    <PlusCircle className="w-4 h-4" />
                    New Project
                  </button>
                )}
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                {[
                  { label: 'Total Projects', value: stats.total_projects, accent: 'bg-[#EEF2FF] text-[#4565EF]', icon: <FileText className="w-4 h-4" /> },
                  { label: 'Awaiting Clarification', value: stats.awaiting_clarification, accent: 'bg-[#FEF9E7] text-[#B45309]', icon: <Clock className="w-4 h-4" /> },
                  { label: 'Approved / Active', value: stats.approved_projects + stats.active_projects, accent: 'bg-[#EBF9F0] text-[#15803D]', icon: <CheckCircle2 className="w-4 h-4" /> },
                  { label: 'Open Decisions', value: stats.pending_customer_responses, accent: 'bg-[#FFF0E8] text-[#C2410C]', icon: <Bell className="w-4 h-4" /> },
                ].map((card) => (
                  <div key={card.label} className="editorial-card p-5">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-[#646464]">{card.label}</span>
                      <span className={`w-8 h-8 rounded-xl flex items-center justify-center ${card.accent}`}>
                        {card.icon}
                      </span>
                    </div>
                    <div className="text-3xl font-extrabold text-[#171717] mt-3" style={{ fontFamily: 'var(--font-display)' }}>
                      {card.value}
                    </div>
                  </div>
                ))}
              </div>

              {chartData.length > 0 && (
                <div className="editorial-card p-6">
                  <h2 className="text-base font-bold text-[#171717] mb-3">
                    Requirement Readiness vs Execution Progress (%)
                  </h2>
                  <div className="h-56 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={chartData}>
                        <XAxis dataKey="name" tick={{ fontSize: 12, fill: '#404040' }} />
                        <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: '#646464' }} />
                        <Tooltip />
                        <Legend />
                        <Bar dataKey="Readiness" fill="#4565EF" radius={[6, 6, 0, 0]} />
                        <Bar dataKey="Progress" fill="#5AC484" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}

              <div className="editorial-card p-6">
                <div className="flex items-center justify-between mb-4">
                  <h2 className="text-lg font-bold text-[#171717]">Recent Projects</h2>
                  <button
                    type="button"
                    onClick={() => setSection('projects')}
                    className="text-xs font-bold text-[#4565EF] hover:underline cursor-pointer"
                  >
                    View all
                  </button>
                </div>
                {projects.length === 0 ? (
                  <div className="text-center py-10 space-y-3">
                    <p className="text-sm text-[#646464]">
                      {isCustomer
                        ? 'No invited projects yet. Ask your freelancer for a secure invitation link.'
                        : 'No projects yet. Create your first project to invite a customer.'}
                    </p>
                    {!isCustomer && (
                      <button
                        type="button"
                        onClick={() => setSection('create')}
                        className="px-5 py-2.5 rounded-full bg-[#171717] text-white text-xs font-bold cursor-pointer"
                      >
                        Create First Project
                      </button>
                    )}
                  </div>
                ) : (
                  <div className="space-y-3">
                    {projects.map((p) => (
                      <div
                        key={p.id}
                        className="p-4 rounded-2xl border border-[#E3E1DC] bg-[#F8F7F2]/60 hover:border-[#171717] transition-colors flex flex-wrap items-center justify-between gap-4"
                      >
                        <div>
                          <div className="flex items-center gap-2 flex-wrap">
                            <h3 className="font-bold text-[#171717] text-[15px]">{p.title}</h3>
                            <StatusBadge status={p.status} />
                            <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-white border border-[#E3E1DC] text-[#646464] uppercase">
                              {p.my_role}
                            </span>
                          </div>
                          <p className="text-xs text-[#646464] mt-1">
                            Client: <strong>{p.customer_name || 'Unassigned'}</strong> · Brief v{p.latest_brief_version} ·
                            Readiness: <strong>{p.readiness_score}%</strong> · Execution: <strong>{p.execution_progress_pct}%</strong> ·
                            Open Qs: {p.open_questions_count}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <Link
                            to={p.my_role === 'customer' ? `/portal/${p.id}` : `/projects/${p.id}`}
                            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#171717] hover:bg-[#4565EF] text-white text-xs font-bold transition-colors"
                          >
                            {p.my_role === 'customer' ? 'Open Customer Portal' : 'Open Workspace'}
                            <ArrowRight className="w-3.5 h-3.5" />
                          </Link>
                          {p.my_role === 'freelancer' && (
                            <button
                              type="button"
                              onClick={() => handleDeleteProject(p.id)}
                              className="p-2 rounded-full text-[#646464] hover:text-[#DC2626] hover:bg-[#FEF2F2] cursor-pointer"
                              aria-label={`Delete ${p.title}`}
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}

          {section === 'projects' && (
            <div className="editorial-card p-6 space-y-4">
              <div className="flex items-center justify-between">
                <h1 className="text-2xl font-bold text-[#171717]">All Projects ({projects.length})</h1>
                {!isCustomer && (
                  <button
                    type="button"
                    onClick={() => setSection('create')}
                    className="px-4 py-2 rounded-full bg-[#4565EF] text-white text-xs font-bold cursor-pointer"
                  >
                    + Create Project
                  </button>
                )}
              </div>
              {projects.map((p) => (
                <div key={p.id} className="p-4 rounded-2xl border border-[#E3E1DC] flex flex-wrap items-center justify-between gap-4">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="font-bold text-[#171717]">{p.title}</h3>
                      <StatusBadge status={p.status} />
                    </div>
                    <p className="text-xs text-[#646464] mt-1">
                      Category: {p.category.replace(/_/g, ' ')} · Confirmed: {p.confirmed_count} · Unclear: {p.unclear_count} · Brief v{p.latest_brief_version}
                    </p>
                  </div>
                  <Link
                    to={p.my_role === 'customer' ? `/portal/${p.id}` : `/projects/${p.id}`}
                    className="px-4 py-2 rounded-full bg-[#171717] text-white text-xs font-bold"
                  >
                    Open
                  </Link>
                </div>
              ))}
            </div>
          )}

          {section === 'create' && !isCustomer && (
            <div className="editorial-card p-6 sm:p-8">
              <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
                <div>
                  <h1 className="text-2xl font-bold text-[#171717]">Create New Project</h1>
                  <p className="text-xs text-[#646464]">
                    BriefReady runs EvidenceTrace + Neural NLI + ClarityEngine immediately upon creation.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setTitle('Bean & Bloom Cafe Website');
                    setCustomerName('Aarav Mehta');
                    setCustomerEmail('aarav@beanbloom.com');
                    setCategory('website_development');
                    setInitialRequest(CAFE_SAMPLE);
                  }}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full border-2 border-[#171717] bg-[#FFC83D] text-[#171717] text-xs font-bold cursor-pointer"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  Fill Cafe Demo Example
                </button>
              </div>

              <form onSubmit={handleCreateProject} className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="proj-title" className="block text-xs font-bold text-[#404040] mb-1">
                      Project Name
                    </label>
                    <input
                      id="proj-title"
                      type="text"
                      required
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      placeholder="e.g. Bean & Bloom Cafe Website"
                      className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="proj-cat" className="block text-xs font-bold text-[#404040] mb-1">
                      Project Category
                    </label>
                    <select
                      id="proj-cat"
                      value={category}
                      onChange={(e) => setCategory(e.target.value)}
                      className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] px-3.5 py-2.5 text-sm"
                    >
                      <option value="auto">Auto-detect from request (Recommended)</option>
                      {categories.map((c) => (
                        <option key={c.slug} value={c.slug}>
                          {c.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label htmlFor="proj-cust-name" className="block text-xs font-bold text-[#404040] mb-1">
                      Customer Name
                    </label>
                    <input
                      id="proj-cust-name"
                      type="text"
                      required
                      value={customerName}
                      onChange={(e) => setCustomerName(e.target.value)}
                      placeholder="Client name"
                      className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="proj-cust-email" className="block text-xs font-bold text-[#404040] mb-1">
                      Customer Email (optional — binds invitation)
                    </label>
                    <input
                      id="proj-cust-email"
                      type="email"
                      value={customerEmail}
                      onChange={(e) => setCustomerEmail(e.target.value)}
                      placeholder="client@company.com"
                      className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm"
                    />
                  </div>
                </div>

                <div>
                  <label htmlFor="proj-req" className="block text-xs font-bold text-[#404040] mb-1">
                    Initial Customer Request (unmodified verbatim paste)
                  </label>
                  <textarea
                    id="proj-req"
                    required
                    rows={5}
                    value={initialRequest}
                    onChange={(e) => setInitialRequest(e.target.value)}
                    placeholder="Paste the client's WhatsApp/email request..."
                    className="w-full rounded-2xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white p-3.5 text-sm"
                  />
                </div>

                {/* Supporting Materials directly below Initial Customer Request */}
                <SupportingMaterialsPanel
                  mode="staged"
                  stagedItems={stagedMaterials}
                  onStagedChange={setStagedMaterials}
                />

                {createProgress && (
                  <div
                    role="status"
                    className="p-3 rounded-xl bg-[#EEF2FF] border border-[#4565EF]/40 text-xs font-semibold text-[#1E3A8A] flex items-center gap-2"
                  >
                    <Loader2 className="w-4 h-4 animate-spin shrink-0" />
                    <span>{createProgress}</span>
                  </div>
                )}

                <div>
                  <label htmlFor="proj-delivery" className="block text-xs font-bold text-[#404040] mb-1">
                    Target Delivery Date (optional)
                  </label>
                  <input
                    id="proj-delivery"
                    type="text"
                    value={expectedDelivery}
                    onChange={(e) => setExpectedDelivery(e.target.value)}
                    placeholder="e.g. May 25, 2026 (leave blank for To be confirmed)"
                    className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm"
                  />
                </div>

                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={creating}
                    className="inline-flex items-center gap-2 px-6 py-3 rounded-full bg-[#4565EF] hover:bg-[#3251DB] text-white text-sm font-bold disabled:opacity-60 cursor-pointer"
                  >
                    {creating && <Loader2 className="w-4 h-4 animate-spin" />}
                    Create Project &amp; Run AI Analysis
                  </button>
                </div>
              </form>
            </div>
          )}

          {section === 'settings' && (
            <div className="editorial-card p-6 max-w-xl">
              <h1 className="text-2xl font-bold text-[#171717] mb-4">Account Settings</h1>
              <form onSubmit={handleSaveProfile} className="space-y-4">
                <div>
                  <label htmlFor="set-name" className="block text-xs font-bold text-[#404040] mb-1">
                    Full Name
                  </label>
                  <input
                    id="set-name"
                    type="text"
                    required
                    value={profileName}
                    onChange={(e) => setProfileName(e.target.value)}
                    className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] px-3.5 py-2.5 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="set-org" className="block text-xs font-bold text-[#404040] mb-1">
                    Organization
                  </label>
                  <input
                    id="set-org"
                    type="text"
                    value={profileOrg}
                    onChange={(e) => setProfileOrg(e.target.value)}
                    className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] px-3.5 py-2.5 text-sm"
                  />
                </div>
                <button
                  type="submit"
                  className="px-6 py-2.5 rounded-full bg-[#171717] text-white text-sm font-bold cursor-pointer"
                >
                  {savedProfile ? 'Saved!' : 'Update Profile'}
                </button>
              </form>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
export default DashboardPage;
