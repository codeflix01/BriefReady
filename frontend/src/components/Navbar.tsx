import React, { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { LayoutDashboard, LogOut, Menu, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { BriefReadyLogo } from './GeometricArt';

import type { DemoCredentialsPair } from '../types/api';

export function Navbar() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [showDemoCreds, setShowDemoCreds] = useState(false);

  const demoCreds: DemoCredentialsPair | null = (() => {
    if (!user?.is_demo) return null;
    try {
      const raw = sessionStorage.getItem('briefready_demo_creds');
      return raw ? (JSON.parse(raw) as DemoCredentialsPair) : null;
    } catch {
      return null;
    }
  })();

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
              {user.is_demo && demoCreds && (
                <div className="relative">
                  <button
                    type="button"
                    onClick={() => setShowDemoCreds((s) => !s)}
                    className="px-3 py-1.5 rounded-full bg-[#FEF9E7] border border-[#FFC83D] text-[#78350F] text-xs font-bold cursor-pointer"
                  >
                    Demo Creds
                  </button>
                  {showDemoCreds && (
                    <div className="absolute right-0 mt-2 w-80 p-3.5 rounded-2xl bg-white border-2 border-[#171717] shadow-lg text-[11px] space-y-2 z-50">
                      <div className="flex items-center justify-between font-bold text-[#171717]">
                        <span>Paired Demo Credentials</span>
                        <button type="button" onClick={() => setShowDemoCreds(false)} className="text-[#646464] cursor-pointer">✕</button>
                      </div>
                      <div className="p-2 rounded-xl bg-[#EEF2FF] text-[#1E3A8A] break-all font-mono">
                        <div><strong>Freelancer:</strong> {demoCreds.freelancer_credentials.email}</div>
                        <div><strong>Password:</strong> {demoCreds.freelancer_credentials.password}</div>
                      </div>
                      <div className="p-2 rounded-xl bg-[#EBF9F0] text-[#14532D] break-all font-mono">
                        <div><strong>Customer:</strong> {demoCreds.customer_credentials.email}</div>
                        <div><strong>Password:</strong> {demoCreds.customer_credentials.password}</div>
                      </div>
                    </div>
                  )}
                </div>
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
    </header>
  );
}
