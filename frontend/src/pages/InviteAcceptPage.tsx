import React, { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { ShieldCheck, AlertTriangle, Loader2, Lock, Mail } from 'lucide-react';
import { Navbar } from '../components/Navbar';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';

export function InviteAcceptPage() {
  const { token: rawTokenParam } = useParams<{ token: string }>();
  const token = rawTokenParam ? rawTokenParam.trim() : undefined;
  const navigate = useNavigate();
  const { user: currentUser, setSession } = useAuth();

  const [loading, setLoading] = useState(true);
  const [inviteInfo, setInviteInfo] = useState<{
    project_id: string;
    project_title: string;
    project_category: string;
    freelancer_name: string;
    recipient_email_required: boolean;
    recipient_email_hint?: string | null;
    recipient_name?: string | null;
    expires_at: string;
    passcode_required?: boolean;
    email_otp_enabled?: boolean;
    email_otp_required?: boolean;
  } | null>(null);
  const [inspectError, setInspectError] = useState<string | null>(null);

  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [passcode, setPasscode] = useState('');
  const [otpCode, setOtpCode] = useState('');
  const [otpNotice, setOtpNotice] = useState<string | null>(null);
  const [otpRequested, setOtpRequested] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    api
      .inspectInvitation(token)
      .then((info) => {
        setInviteInfo(info);
        if (info.recipient_name) setFullName(info.recipient_name);
      })
      .catch((err) => {
        setInspectError(err instanceof Error ? err.message : 'Invitation link is invalid or expired.');
      })
      .finally(() => setLoading(false));
  }, [token]);

  useEffect(() => {
    if (currentUser && !email) {
      setEmail(currentUser.email);
      if (!fullName) setFullName(currentUser.full_name);
    }
  }, [currentUser]);

  const matchesSignedInUser = Boolean(
    currentUser && email.trim() && currentUser.email.toLowerCase() === email.trim().toLowerCase()
  );

  const handleRequestOtp = async () => {
    if (!token || !email.trim()) return;
    setSubmitError(null);
    try {
      const res = await api.requestInvitationOtp(token, email.trim());
      setOtpRequested(true);
      setOtpNotice(res.message);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Could not send verification code.');
    }
  };

  const handleAccept = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setSubmitError(null);
    setSubmitting(true);
    try {
      const res = await api.acceptInvitation(token, {
        email,
        full_name: fullName,
        password: password || undefined,
        otp_code: otpCode.trim() || undefined,
        passcode: passcode.trim() || undefined,
      });
      // Store in-memory tab token (zero persistent Web Storage JWT) alongside backend HttpOnly session cookie
      setSession(res.auth, { tabOnly: true });
      navigate(`/portal/${res.project_id}`);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Could not verify invitation.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col warm-ambient">
      <Navbar />
      <main className="flex-1 flex items-center justify-center p-4">
        <div className="w-full max-w-lg bg-white rounded-3xl border-2 border-[#171717] shadow-[5px_5px_0px_#171717] p-8">
          {loading ? (
            <div className="py-12 text-center text-[#646464] flex flex-col items-center gap-3">
              <Loader2 className="w-6 h-6 animate-spin text-[#4565EF]" />
              <span className="text-sm font-medium">Verifying secure BriefSync invitation...</span>
            </div>
          ) : inspectError ? (
            <div className="text-center py-6 space-y-3">
              <AlertTriangle className="w-10 h-10 text-[#DC2626] mx-auto" />
              <h1 className="text-xl font-bold text-[#171717]">Invitation Unavailable</h1>
              <p className="text-sm text-[#646464]">{inspectError}</p>
            </div>
          ) : (
            inviteInfo && (
              <div className="space-y-6">
                <div className="flex items-start gap-3">
                  <span className="w-12 h-12 rounded-2xl bg-[#EBF9F0] border-2 border-[#5AC484] text-[#14532D] flex items-center justify-center shrink-0">
                    <ShieldCheck className="w-6 h-6" />
                  </span>
                  <div>
                    <span className="text-xs font-bold uppercase tracking-wider text-[#15803D]">
                      BriefSync Project Invitation
                    </span>
                    <h1 className="text-2xl font-bold text-[#171717] mt-0.5">{inviteInfo.project_title}</h1>
                    <p className="text-sm text-[#646464] mt-1">
                      <strong>{inviteInfo.freelancer_name}</strong> invited you to review project requirements, answer a
                      few quick questions, and track real progress.
                    </p>
                  </div>
                </div>

                {inviteInfo.recipient_email_required && (
                  <div className="rounded-2xl bg-[#EEF2FF] border border-[#4565EF]/40 px-4 py-3 text-xs text-[#1E3A8A] flex items-center gap-2">
                    <Lock className="w-4 h-4 shrink-0" />
                    <span>
                      Restricted to recipient <strong>{inviteInfo.recipient_email_hint}</strong>.
                    </span>
                  </div>
                )}

                {otpNotice && (
                  <div className="p-3 rounded-xl bg-[#FEF9E7] border border-[#FFC83D] text-xs text-[#78350F]">
                    {otpNotice}
                  </div>
                )}

                {submitError && (
                  <div role="alert" className="p-3 rounded-xl bg-[#FEF2F2] border border-[#FCA5A5] text-xs text-[#991B1B]">
                    {submitError}
                  </div>
                )}

                <form onSubmit={handleAccept} className="space-y-4">
                  <div>
                    <label htmlFor="inv-name" className="block text-xs font-bold text-[#404040] mb-1">
                      Your Name
                    </label>
                    <input
                      id="inv-name"
                      type="text"
                      required
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="inv-email" className="block text-xs font-bold text-[#404040] mb-1">
                      Your Email Address
                    </label>
                    <div className="flex gap-2">
                      <input
                        id="inv-email"
                        type="email"
                        required
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        placeholder="Enter your email"
                        className="flex-1 rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm"
                      />
                      {(inviteInfo.email_otp_enabled || inviteInfo.email_otp_required) && (
                        <button
                          type="button"
                          disabled={!email.trim()}
                          onClick={handleRequestOtp}
                          className="inline-flex items-center gap-1 px-3.5 py-2 rounded-xl border border-[#171717] bg-white hover:bg-[#F8F7F2] text-xs font-bold text-[#171717] disabled:opacity-40 cursor-pointer"
                          title="Send 6-digit Email OTP verification code"
                        >
                          <Mail className="w-3.5 h-3.5" />
                          Send Code
                        </button>
                      )}
                    </div>
                  </div>

                  {(otpRequested || inviteInfo.email_otp_required) && (
                    <div>
                      <label htmlFor="inv-otp" className="block text-xs font-bold text-[#404040] mb-1">
                        {inviteInfo.email_otp_required
                          ? '6-Digit Email Verification Code (required)'
                          : '6-Digit Email Verification Code'}
                      </label>
                      <input
                        id="inv-otp"
                        type="text"
                        required={Boolean(inviteInfo.email_otp_required)}
                        value={otpCode}
                        onChange={(e) => setOtpCode(e.target.value)}
                        placeholder="Enter 6-digit code from your email"
                        className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm font-mono"
                      />
                    </div>
                  )}

                  {inviteInfo.passcode_required && (
                    <div>
                      <label htmlFor="inv-passcode" className="block text-xs font-bold text-[#404040] mb-1">
                        Invitation Passcode (shared by freelancer)
                      </label>
                      <input
                        id="inv-passcode"
                        type="password"
                        required
                        minLength={4}
                        value={passcode}
                        onChange={(e) => setPasscode(e.target.value)}
                        placeholder="Enter invitation passcode"
                        className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm font-mono"
                      />
                    </div>
                  )}

                  <div>
                    <label htmlFor="inv-password" className="block text-xs font-bold text-[#404040] mb-1">
                      {matchesSignedInUser
                        ? `Signed in as ${currentUser?.email} (password not required)`
                        : 'Create Portal Password (or enter existing account password)'}
                    </label>
                    <input
                      id="inv-password"
                      type="password"
                      required={!matchesSignedInUser}
                      minLength={matchesSignedInUser ? undefined : 8}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder={matchesSignedInUser ? 'Optional (verified via active session)' : 'Minimum 8 characters'}
                      className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3.5 py-2.5 text-sm"
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={submitting}
                    className="w-full py-3 rounded-full bg-[#4565EF] hover:bg-[#3251DB] text-white font-bold text-sm flex items-center justify-center gap-2 disabled:opacity-60 cursor-pointer"
                  >
                    {submitting && <Loader2 className="w-4 h-4 animate-spin" />}
                    Verify &amp; Enter Project Portal
                  </button>
                </form>
              </div>
            )
          )}
        </div>
      </main>
    </div>
  );
}
export default InviteAcceptPage;
