import React, { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowLeftRight, LayoutDashboard, Loader2, LogOut, Menu, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { BriefReadyLogo } from './GeometricArt';
import { api } from '../services/api';

export function Navbar() {
  const { user, setSession, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [switchingRole, setSwitchingRole] = useState(false);

  const projectMatch = location.pathname.match(/^\/(?:projects|portal)\/([^/]+)/);
  const activeProjectId = projectMatch ? projectMatch[1] : undefined;
  const targetSwitchRole: 'freelancer' | 'customer' = user?.role === 'freelancer' ? 'customer' : 'freelancer';

  const handleSwitchDemoRole = async () => {
    if (!user?.is_demo || switchingRole) return;
    setSwitchingRole(true);
    try {
      const res = await api.switchDemoRole(targetSwitchRole, activeProjectId);
      if (res.auth) {
        setSession(res.auth);
        setOpen(false);
        navigate(res.workspace_url);
      }
    } finally {
      setSwitchingRole(false);
    }
  };

  const handleLogout = async () => {
    await logout();
    navigate('/');
  };

  const isLanding = location.pathname === '/';

  return (
    <header className="sticky top-0 z-40 bg-[#F8F7F2]/90 backdrop-blur-md border-b border-[#E3E1DC]">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-18 py-3 flex items-center justify-between">
        <Link to="/" className="flex items-center gap-2.5 font-bold text-xl text-[#171717] tracking-tight">
          <BriefReadyLogo size={34} />
          <span style={{ fontFamily: 'var(--font-display)' }}>BriefReady</span>
        </Link>

        {/* Center nav */}
        <nav aria-label="Main Navigation" className="hidden md:flex items-center gap-7 text-[15px] font-medium text-[#404040]">
          {isLanding ? (
            <>
              <a href="#instant-review" className="hover:text-[#171717] transition-colors">
                Product
              </a>
              <a href="#how-it-works" className="hover:text-[#171717] transition-colors">
                How it works
              </a>
              <a href="#features" className="hover:text-[#171717] transition-colors">
                Features
              </a>
            </>
          ) : (
            <>
              <Link to="/" className="hover:text-[#171717] transition-colors">
                Instant Review
              </Link>
              <Link to="/#features" className="hover:text-[#171717] transition-colors">
                Features
              </Link>
            </>
          )}
          {user && (
            <Link
              to="/dashboard"
              className={`inline-flex items-center gap-1.5 font-semibold transition-colors ${
                location.pathname.startsWith('/dashboard') || location.pathname.startsWith('/projects')
                  ? 'text-[#4565EF]'
                  : 'text-[#171717] hover:text-[#4565EF]'
              }`}
            >
              <LayoutDashboard className="w-4 h-4" />
              Workspace
            </Link>
          )}
        </nav>

        {/* Right actions */}
        <div className="hidden md:flex items-center gap-3 relative">
          {user ? (
            <>
              {user.is_demo && (
                <button
                  type="button"
                  disabled={switchingRole}
                  onClick={() => void handleSwitchDemoRole()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#FEF9E7] hover:bg-[#FFC83D] border border-[#FFC83D] text-[#78350F] text-xs font-bold cursor-pointer transition-colors disabled:opacity-60"
                  title="Switch roles inside this connected isolated demo workspace"
                >
                  {switchingRole ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <ArrowLeftRight className="w-3.5 h-3.5" />
                  )}
                  Switch to {targetSwitchRole === 'customer' ? 'Customer' : 'Freelancer'} Demo
                </button>
              )}
              <span className="text-sm text-[#404040] font-medium">
                {user.full_name}
                <span className="ml-2 text-[11px] uppercase font-bold px-2.5 py-0.5 rounded-full bg-[#EEF2FF] text-[#1E3A8A] border border-[#4565EF]/30">
                  {user.role}
                </span>
              </span>
              <Link
                to="/dashboard"
                className="px-4 py-2 rounded-full bg-[#171717] hover:bg-[#333333] text-white text-sm font-semibold transition-colors"
              >
                Open Dashboard
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                className="p-2 rounded-full text-[#646464] hover:bg-[#E3E1DC]/60 hover:text-[#171717] transition-colors cursor-pointer"
                aria-label="Sign out"
                title="Sign out"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </>
          ) : (
            <>
              <Link
                to="/auth?mode=login"
                className="px-4 py-2 rounded-full text-sm font-semibold text-[#171717] hover:bg-[#E3E1DC]/60 transition-colors"
              >
                Sign in
              </Link>
              <Link
                to="/auth?mode=register"
                className="px-5 py-2.5 rounded-full bg-[#171717] hover:bg-[#4565EF] text-white text-sm font-semibold transition-colors"
              >
                Get started
              </Link>
            </>
          )}
        </div>

        <button
          type="button"
          className="md:hidden p-2 rounded-xl border border-[#E3E1DC] bg-white text-[#171717]"
          onClick={() => setOpen((v) => !v)}
          aria-label="Toggle navigation menu"
        >
          {open ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
        </button>
      </div>

      {open && (
        <div className="md:hidden px-5 pb-5 pt-3 border-t border-[#E3E1DC] bg-white text-[#171717] space-y-2.5">
          <Link to="/" onClick={() => setOpen(false)} className="block py-1.5 text-sm font-semibold">
            Product &amp; Instant Review
          </Link>
          {isLanding && (
            <>
              <a href="#how-it-works" onClick={() => setOpen(false)} className="block py-1.5 text-sm font-medium text-[#646464]">
                How it works
              </a>
              <a href="#features" onClick={() => setOpen(false)} className="block py-1.5 text-sm font-medium text-[#646464]">
                Features
              </a>
            </>
          )}
          {user ? (
            <>
              <Link to="/dashboard" onClick={() => setOpen(false)} className="block py-1.5 text-sm font-semibold text-[#4565EF]">
                Workspace Dashboard
              </Link>
              {user.is_demo && (
                <button
                  type="button"
                  disabled={switchingRole}
                  onClick={() => void handleSwitchDemoRole()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#FEF9E7] border border-[#FFC83D] text-[#78350F] text-xs font-bold"
                >
                  <ArrowLeftRight className="w-3.5 h-3.5" />
                  Switch to {targetSwitchRole === 'customer' ? 'Customer' : 'Freelancer'} Demo
                </button>
              )}
              <button type="button" onClick={handleLogout} className="block py-1.5 text-sm font-semibold text-[#DC2626]">
                Sign out
              </button>
            </>
          ) : (
            <div className="flex gap-2 pt-2">
              <Link
                to="/auth?mode=login"
                onClick={() => setOpen(false)}
                className="flex-1 text-center py-2 rounded-full border border-[#171717] text-sm font-semibold"
              >
                Sign in
              </Link>
              <Link
                to="/auth?mode=register"
                onClick={() => setOpen(false)}
                className="flex-1 text-center py-2 rounded-full bg-[#171717] text-white text-sm font-semibold"
              >
                Get started
              </Link>
            </div>
          )}
        </div>
      )}

      {user?.is_demo && /^\/(?:projects|portal|dashboard)/.test(location.pathname) && (
        <div className="bg-[#FEF9E7]/85 border-t border-[#FFC83D]/60 px-4 py-1.5 text-[11px] text-[#78350F]">
          <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-2">
            <span>
              <strong>Connected Judge Demo ({user.role === 'freelancer' ? 'Freelancer' : 'Customer'}):</strong>{' '}
              Explore <strong>BriefDNA</strong> (Requirements/Questions), <strong>Scope Simulator</strong> (Alignment/Approve Brief), and <strong>DoneProof</strong> (Execution/Progress &amp; Feedback).
            </span>
          </div>
        </div>
      )}
    </header>
  );
}
