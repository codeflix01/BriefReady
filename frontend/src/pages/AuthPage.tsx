import React, { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Loader2, Sparkles } from 'lucide-react';
import { Navbar } from '../components/Navbar';
import { BriefReadyLogo } from '../components/GeometricArt';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';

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
  const [demoLoading, setDemoLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const { setSession } = useAuth();
  const navigate = useNavigate();

  const handleLaunchJudgeDemo = async () => {
    setError(null);
    setDemoLoading(true);
    try {
      const res = await api.launchJudgeDemo();
      setSession({ access_token: res.access_token, token_type: 'bearer', expires_at: res.expires_at, user: res.user });
      navigate(res.workspace_path, { state: { judgeDemoCustomer: res.customer_demo_credentials } });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to launch isolated Judge Demo workspace.');
    } finally {
      setDemoLoading(false);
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
                    placeholder="e.g. Alex Rivera"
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
                    placeholder="e.g. Studio North"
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
              disabled={loading || demoLoading}
              className="w-full py-3 rounded-full bg-[#4565EF] hover:bg-[#3251DB] text-white font-bold text-sm flex items-center justify-center gap-2 disabled:opacity-60 cursor-pointer"
            >
              {loading && <Loader2 className="w-4 h-4 animate-spin" />}
              {mode === 'register' ? 'Create Account' : 'Sign In'}
            </button>
          </form>

          <div className="mt-5 pt-5 border-t border-[#E3E1DC] space-y-2">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[#646464]">
              Evaluation / Judge Access
            </div>
            <button
              type="button"
              disabled={loading || demoLoading}
              onClick={handleLaunchJudgeDemo}
              className="w-full py-2.5 px-4 rounded-full bg-[#FFC83D] hover:bg-[#F5BA26] border-2 border-[#171717] text-[#171717] font-bold text-xs flex items-center justify-center gap-2 cursor-pointer disabled:opacity-60"
            >
              {demoLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
              Launch Isolated Judge Demo Workspace (1-Click)
            </button>
            <p className="text-[11px] text-[#646464] leading-snug">
              Creates a private seeded demo project with BriefDNA Graph, Scope Simulator, and DoneProof acceptance criteria ready to inspect.
            </p>
          </div>
        </div>
      </main>
    </div>
  );
}
export default AuthPage;
