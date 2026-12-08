import React from 'react';

export function BriefReadyLogo({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" fill="none" aria-hidden="true">
      <rect x="3" y="4" width="26" height="32" rx="8" fill="#171717" />
      <rect x="9" y="11" width="12" height="3" rx="1.5" fill="#F8F7F2" />
      <rect x="9" y="17" width="9" height="3" rx="1.5" fill="#FFC83D" />
      <circle cx="29" cy="27" r="9" fill="#5AC484" stroke="#F8F7F2" strokeWidth="2.5" />
      <path d="M25.5 27.2L27.9 29.5L32.8 24.5" stroke="#171717" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="31" cy="9" r="4.5" fill="#FF793E" />
    </svg>
  );
}

/**
 * Original abstract geometric hero composition inspired by editorial modernism + playful collaboration:
 * Messy Conversation -> Requirement Intelligence -> Verified Brief -> Shared Collaboration.
 */
export function HeroGeometricComposition() {
  return (
    <svg
      viewBox="0 0 540 470"
      className="w-full h-auto max-w-[540px] mx-auto select-none"
      role="img"
      aria-label="Abstract geometric illustration showing unstructured client messages transforming into a verified project brief and shared deliverables"
    >
      {/* Subtle warm geometric backdrops */}
      <circle cx="425" cy="92" r="66" fill="#FFC83D" opacity="0.92" />
      <path d="M40 355 A90 90 0 0 1 220 355 Z" fill="#C287D8" opacity="0.88" />
      <circle cx="458" cy="368" r="52" fill="#FF793E" />
      <circle cx="92" cy="88" r="24" fill="#5AC484" />

      {/* Connecting curved path: Message -> Intelligence -> Verified Brief */}
      <path
        d="M175 112 C230 112, 222 190, 275 190"
        stroke="#171717"
        strokeWidth="2.6"
        strokeDasharray="6 6"
        fill="none"
      />
      <path
        d="M368 248 C410 265, 390 315, 340 335"
        stroke="#171717"
        strokeWidth="2.6"
        fill="none"
      />
      <polygon points="334,337 346,328 345,341" fill="#171717" />

      {/* Card 1: Unstructured client speech bubble (Top Left) */}
      <g transform="translate(26, 42)">
        <rect width="206" height="114" rx="22" fill="#FFFFFF" stroke="#171717" strokeWidth="2.5" />
        <path d="M26 114 L18 134 L46 114 Z" fill="#FFFFFF" stroke="#171717" strokeWidth="2.5" strokeLinejoin="round" />
        <rect x="20" y="20" width="64" height="18" rx="9" fill="#FFF0E8" />
        <text x="52" y="33" textAnchor="middle" fontSize="10" fontWeight="700" fill="#B54708" fontFamily="Space Grotesk, sans-serif">
          CLIENT CHAT
        </text>
        <rect x="20" y="50" width="160" height="8" rx="4" fill="#171717" />
        <rect x="20" y="67" width="128" height="8" rx="4" fill="#FF793E" />
        <rect x="20" y="84" width="96" height="8" rx="4" fill="#FFC83D" />
      </g>

      {/* Playful black arrow accent */}
      <g transform="translate(244, 62)">
        <path d="M6 26 Q32 4 58 22" stroke="#171717" strokeWidth="3" strokeLinecap="round" fill="none" />
        <path d="M51 11 L61 23 L46 26" stroke="#171717" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" fill="none" />
      </g>

      {/* Card 2: Verified Project Brief (Center Right) */}
      <g transform="translate(240, 126)">
        <rect x="8" y="8" width="250" height="222" rx="26" fill="#4565EF" />
        <rect width="250" height="222" rx="26" fill="#FFFFFF" stroke="#171717" strokeWidth="2.5" />
        <rect x="22" y="22" width="110" height="22" rx="11" fill="#EBF9F0" stroke="#5AC484" strokeWidth="1.5" />
        <text x="77" y="37" textAnchor="middle" fontSize="10.5" fontWeight="700" fill="#14532D" fontFamily="Space Grotesk, sans-serif">
          EVIDENCETRACE
        </text>
        <circle cx="218" cy="33" r="11" fill="#5AC484" />
        <path d="M213.5 33.2 L216.6 36.2 L222.5 30.2" stroke="#171717" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />

        {/* Verified confirmed rows */}
        <rect x="22" y="62" width="206" height="36" rx="12" fill="#F8F7F2" stroke="#E3E1DC" />
        <circle cx="38" cy="80" r="6" fill="#5AC484" />
        <rect x="54" y="75" width="112" height="9" rx="4.5" fill="#171717" />

        <rect x="22" y="108" width="206" height="36" rx="12" fill="#FEF9E7" stroke="#FFC83D" />
        <circle cx="38" cy="126" r="6" fill="#FF793E" />
        <rect x="54" y="121" width="134" height="9" rx="4.5" fill="#78350F" />

        <rect x="22" y="154" width="206" height="44" rx="12" fill="#EEF2FF" stroke="#4565EF" />
        <text x="36" y="173" fontSize="10" fontWeight="700" fill="#1E3A8A" fontFamily="Space Grotesk, sans-serif">
          CONFIRMED CHECKLIST
        </text>
        <rect x="36" y="182" width="142" height="6" rx="3" fill="#4565EF" />
      </g>

      {/* Card 3: Illustrative Workflow Status Pill (Bottom Left) */}
      <g transform="translate(52, 270)">
        <rect width="196" height="122" rx="24" fill="#171717" />
        <text x="22" y="32" fontSize="10" fontWeight="700" fill="#FFC83D" fontFamily="Space Grotesk, sans-serif">
          BRIEFSYNC WORKFLOW
        </text>
        <text x="22" y="60" fontSize="18" fontWeight="700" fill="#FFFFFF" fontFamily="Space Grotesk, sans-serif">
          Source-Linked
        </text>
        <text x="22" y="77" fontSize="10" fill="#D4D4D4" fontFamily="DM Sans, sans-serif">
          Illustrative workflow preview
        </text>
        <rect x="22" y="92" width="152" height="11" rx="5.5" fill="#2E2E2E" />
        <rect x="22" y="92" width="112" height="11" rx="5.5" fill="#5AC484" />
      </g>

      {/* Geometric Star Spark */}
      <path
        d="M498 168 L504 182 L518 188 L504 194 L498 208 L492 194 L478 188 L492 182 Z"
        fill="#171717"
      />
      <circle cx="294" cy="406" r="14" fill="#4565EF" />
      <rect x="320" y="394" width="64" height="24" rx="12" fill="#5AC484" stroke="#171717" strokeWidth="2" />
    </svg>
  );
}

export function FeatureGeoBadge({ variant }: { variant: 'evidence' | 'clarity' | 'sync' }) {
  if (variant === 'evidence') {
    return (
      <svg width="56" height="56" viewBox="0 0 56 56" fill="none" aria-hidden="true">
        <rect x="4" y="4" width="48" height="48" rx="16" fill="#EBF9F0" stroke="#171717" strokeWidth="2" />
        <circle cx="26" cy="26" r="11" fill="#5AC484" stroke="#171717" strokeWidth="2" />
        <path d="M34 34 L43 43" stroke="#171717" strokeWidth="3.2" strokeLinecap="round" />
        <path d="M22 26 L25 29 L31 23" stroke="#171717" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  }
  if (variant === 'clarity') {
    return (
      <svg width="56" height="56" viewBox="0 0 56 56" fill="none" aria-hidden="true">
        <rect x="4" y="4" width="48" height="48" rx="16" fill="#FFF4E6" stroke="#171717" strokeWidth="2" />
        <path d="M14 34 A14 14 0 0 1 42 34 Z" fill="#FF793E" stroke="#171717" strokeWidth="2" />
        <circle cx="28" cy="18" r="6" fill="#FFC83D" stroke="#171717" strokeWidth="2" />
      </svg>
    );
  }
  return (
    <svg width="56" height="56" viewBox="0 0 56 56" fill="none" aria-hidden="true">
      <rect x="4" y="4" width="48" height="48" rx="16" fill="#EEF2FF" stroke="#171717" strokeWidth="2" />
      <circle cx="21" cy="28" r="10" fill="#4565EF" stroke="#171717" strokeWidth="2" />
      <circle cx="35" cy="28" r="10" fill="#C287D8" stroke="#171717" strokeWidth="2" opacity="0.92" />
    </svg>
  );
}
