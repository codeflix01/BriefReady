import React, { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { Navbar } from '../components/Navbar';
import { BriefReadyLogo } from '../components/GeometricArt';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import type { DemoCredentialsPair } from '../types/api';

export function AuthPage() {
  const [params] = useSearchParams();
  const initialMode = params.get('mode') === 'register' ? 'register' : 'login';
  const fromInstant = params.get('from') === 'instant';

  const [mode, setMode] = useState<'login' | 'register'>(initialMode);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [organization, setOrganization] = useState('');
  const [loading, setLoading] = useState(false);
  const [demoLoading, setDemoLoading] = useState<'freelancer' | 'customer' | 'creds' | null>(null);
  const [demoCreds, setDemoCreds] = useState<DemoCredentialsPair | null>(() => {
    try {
      const raw = sessionStorage.getItem('briefready_demo_creds');
      return raw ? (JSON.parse(raw) as DemoCredentialsPair) : null;
    } catch {
      return null;
    }
  });
  const [error, setError] = useState<string | null>(null);

  const { setSession } = useAuth();
  const navigate = useNavigate();

  const handleDemoAction = async (role: 'freelancer' | 'customer', login = true) => {
    setError(null);
    setDemoLoading(login ? role : 'creds');
    try {
      const res = await api.launchJudgeDemo(role, login);
      const pair: DemoCredentialsPair = {
        freelancer_credentials: res.freelancer_credentials,
        customer_credentials: res.customer_credentials,
        project_id: res.project_id,
        secondary_project_id: res.secondary_project_id,
      };
      setDemoCreds(pair);
      sessionStorage.setItem('briefready_demo_creds', JSON.stringify(pair));
      if (login && res.auth) {
        setSession(res.auth);
        navigate(res.workspace_url);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not provision demo credentials.');
    } finally {
      setDemoLoading(null);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const auth =
        mode === 'register'
          ? await api.register({
              email,
              password,
              full_name: fullName,
              role: 'freelancer',
              organization: organization || undefined,
            })
          : await api.login({ email, password });

      setSession(auth);

      const pendingRaw = sessionStorage.getItem('briefready_pending_project');
      if (fromInstant && pendingRaw) {
        sessionStorage.removeItem('briefready_pending_project');
        try {
          const pending = JSON.parse(pendingRaw);
          const created = await api.createProject({
            title: pending.title || 'New Project',
            customer_name: 'Client',
            category: pending.category || 'website_development',
            initial_request: pending.initial_request,
            analyse_immediately: true,
          });
          navigate(`/projects/${created.project.id}`);
          return;
        } catch {
          // fallback to dashboard
        }
      }
      navigate('/dashboard');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col warm-ambient">
      <Navbar />
      <main className="flex-1 flex items-center justify-center p-4">
        <div className="w-full max-w-md bg-white rounded-3xl border-2 border-[#171717] shadow-[5px_5px_0px_#171717] p-8">
          <div className="flex items-center gap-3 mb-6">
            <BriefReadyLogo size={40} />
            <div>
              <h1 className="text-2xl font-bold text-[#171717]">
                {mode === 'register' ? 'Create Workspace' : 'Sign in to BriefReady'}
              </h1>
              <p className="text-xs text-[#646464]">
                Save projects, invite clients via BriefSync, and track real progress.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-1 p-1 rounded-full bg-[#F8F7F2] border border-[#E3E1DC] mb-6 text-sm font-bold">
            <button
              type="button"
              onClick={() => setMode('login')}
              className={`py-2 rounded-full transition-colors cursor-pointer ${
                mode === 'login' ? 'bg-[#171717] text-white' : 'text-[#646464]'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => setMode('register')}
              className={`py-2 rounded-full transition-colors cursor-pointer ${
                mode === 'register' ? 'bg-[#171717] text-white' : 'text-[#646464]'
              }`}
            >
              Register
            </button>
          </div>

          {error && (
            <div role="alert" className="mb-4 p-3 rounded-xl bg-[#FEF2F2] border border-[#FCA5A5] text-xs text-[#991B1B]">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === 'register' && (
              <>
                <div>
                  <label htmlFor="auth-name" className="block text-xs font-bold text-[#404040] mb-1">
                    Full Name
                  </label>
                  <input
                    id="auth-name"
                    type="text"
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="e.g. Jordan Taylor"
                    className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="auth-org" className="block text-xs font-bold text-[#404040] mb-1">
                    Studio / Organization (optional)
                  </label>
                  <input
                    id="auth-org"
                    type="text"
                    value={organization}
                    onChange={(e) => setOrganization(e.target.value)}
                    placeholder="e.g. Northstar Studio"
                    className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm"
                  />
                </div>
              </>
            )}

            <div>
              <label htmlFor="auth-email" className="block text-xs font-bold text-[#404040] mb-1">
                Email Address
              </label>
              <input
                id="auth-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@studio.com"
                className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm"
              />
            </div>

            <div>
              <label htmlFor="auth-password" className="block text-xs font-bold text-[#404040] mb-1">
                Password {mode === 'register' && <span className="text-[#646464] font-normal">(min 8 chars)</span>}
              </label>
              <input
                id="auth-password"
                type="password"
                required
                minLength={mode === 'register' ? 8 : 1}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm"
              />
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full py-3 rounded-full bg-[#4565EF] hover:bg-[#3251DB] text-white font-bold text-sm flex items-center justify-center gap-2 disabled:opacity-60 cursor-pointer"
            >
              {loading && <Loader2 className="w-4 h-4 animate-spin" />}
              {mode === 'register' ? 'Create Account' : 'Sign In'}
            </button>
          </form>

          {/* Judge Demo Access */}
          <div className="mt-6 pt-5 border-t border-[#E3E1DC] space-y-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold uppercase tracking-wider text-[#171717]">
                Judge Demo Access
              </span>
              <button
                type="button"
                disabled={demoLoading !== null}
                onClick={() => void handleDemoAction('freelancer', false)}
                className="text-[11px] font-bold text-[#4565EF] hover:underline cursor-pointer disabled:opacity-60"
              >
                {demoLoading === 'creds' ? 'Generating...' : demoCreds ? 'New Isolated Pair' : 'Generate Demo Credentials'}
              </button>
            </div>
            <p className="text-[11px] text-[#646464]">
              One-click isolated sessions with connected Freelancer &amp; Customer lifecycle projects.
            </p>
            <div className="grid grid-cols-2 gap-2.5">
              <button
                type="button"
                disabled={demoLoading !== null}
                onClick={() => void handleDemoAction('freelancer', true)}
                className="py-2.5 px-3 rounded-full bg-[#EEF2FF] hover:bg-[#4565EF] hover:text-white border border-[#4565EF]/50 text-[#1E3A8A] text-xs font-bold flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:opacity-60"
              >
                {demoLoading === 'freelancer' && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                Try Freelancer Demo
              </button>
              <button
                type="button"
                disabled={demoLoading !== null}
                onClick={() => void handleDemoAction('customer', true)}
                className="py-2.5 px-3 rounded-full bg-[#EBF9F0] hover:bg-[#15803D] hover:text-white border border-[#5AC484] text-[#14532D] text-xs font-bold flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:opacity-60"
              >
                {demoLoading === 'customer' && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                Try Customer Demo
              </button>
            </div>

            {demoCreds && (
              <div className="p-3 rounded-2xl bg-[#F8F7F2] border border-[#E3E1DC] space-y-2 text-[11px]">
                <div className="font-bold text-[#171717]">Dedicated Session Credentials (Connected Pair)</div>
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <span className="font-semibold text-[#1E3A8A]">Freelancer:</span>
                    <button
                      type="button"
                      onClick={() => {
                        setMode('login');
                        setEmail(demoCreds.freelancer_credentials.email);
                        setPassword(demoCreds.freelancer_credentials.password);
                      }}
                      className="text-[#4565EF] font-bold hover:underline cursor-pointer"
                    >
                      Fill Sign-In
                    </button>
                  </div>
                  <div className="font-mono text-[10px] break-all text-[#404040]">
                    {demoCreds.freelancer_credentials.email} · Pass: <strong>{demoCreds.freelancer_credentials.password}</strong>
                  </div>
                </div>
                <div className="space-y-1 pt-1 border-t border-[#E3E1DC]">
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <span className="font-semibold text-[#14532D]">Customer:</span>
                    <button
                      type="button"
                      onClick={() => {
                        setMode('login');
                        setEmail(demoCreds.customer_credentials.email);
                        setPassword(demoCreds.customer_credentials.password);
                      }}
                      className="text-[#15803D] font-bold hover:underline cursor-pointer"
                    >
                      Fill Sign-In
                    </button>
                  </div>
                  <div className="font-mono text-[10px] break-all text-[#404040]">
                    {demoCreds.customer_credentials.email} · Pass: <strong>{demoCreds.customer_credentials.password}</strong>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
export default AuthPage;
