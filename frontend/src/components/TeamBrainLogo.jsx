export default function TeamBrainLogo({ size = 28, compact = false, className = "" }) {
  return (
    <span className={`tb-logo ${className}`.trim()}>
      <svg
        width={size}
        height={size}
        viewBox="0 0 36 36"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="tb-logo-mark"
      >
        <defs>
          <linearGradient id="tbLogoGrad" x1="4" y1="4" x2="32" y2="32" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#D95B96" />
            <stop offset="100%" stopColor="#F3ADC9" />
          </linearGradient>
        </defs>
        <rect x="2" y="2" width="32" height="32" rx="10" fill="#270D20" stroke="url(#tbLogoGrad)" strokeWidth="1.5" />
        {/* Interconnected neural edges */}
        <path
          d="M11 12.5L18 9L25 12.5M11 12.5L18 18M25 12.5L18 18M11 23.5L18 18M25 23.5L18 18M11 23.5L18 27L25 23.5M11 12.5V23.5M25 12.5V23.5"
          stroke="url(#tbLogoGrad)"
          strokeWidth="1.4"
          strokeLinecap="round"
          strokeLinejoin="round"
          opacity="0.92"
        />
        {/* Peripheral nodes */}
        <circle cx="18" cy="9" r="2" fill="#F3ADC9" />
        <circle cx="11" cy="12.5" r="2" fill="#D95B96" />
        <circle cx="25" cy="12.5" r="2" fill="#F3ADC9" />
        <circle cx="11" cy="23.5" r="2" fill="#D95B96" />
        <circle cx="25" cy="23.5" r="2" fill="#FFF0F6" />
        <circle cx="18" cy="27" r="2" fill="#D95B96" />
        {/* Central collective intelligence core */}
        <circle cx="18" cy="18" r="3.4" fill="#FFFFFF" stroke="#D95B96" strokeWidth="0.9" />
        <circle cx="18" cy="18" r="1.6" fill="#7B2857" />
      </svg>
      {!compact && (
        <span className="tb-logo-wordmark">
          Team<span className="tb-logo-accent">Brain</span>
        </span>
      )}
    </span>
  );
}
