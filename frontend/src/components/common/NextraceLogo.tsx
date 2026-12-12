interface NextraceLogoProps {
  size?: 'sm' | 'md' | 'lg';
  subtitle?: string;
}

const SIZE_MAP = {
  sm: { box: 'h-9 w-9', title: 'text-sm', sub: 'text-[10px]' },
  md: { box: 'h-11 w-11', title: 'text-base', sub: 'text-[11px]' },
  lg: { box: 'h-12 w-12', title: 'text-xl', sub: 'text-xs' },
} as const;

export function NextraceLogo({
  size = 'md',
  subtitle = 'CONSENT SEC-OPS',
}: NextraceLogoProps) {
  const s = SIZE_MAP[size];

  return (
    <div className="inline-flex items-center gap-3 select-none">
      <div
        className={`relative flex ${s.box} shrink-0 items-center justify-center rounded-xl border border-cyan-500/40 bg-[#0B1326] shadow-[0_0_24px_rgba(6,182,212,0.22)]`}
      >
        <svg
          viewBox="0 0 64 64"
          fill="none"
          aria-hidden="true"
          className="h-4/5 w-4/5"
        >
          <defs>
            <linearGradient
              id="nextraceShieldGrad"
              x1="10"
              y1="6"
              x2="54"
              y2="58"
              gradientUnits="userSpaceOnUse"
            >
              <stop offset="0%" stopColor="#22D3EE" />
              <stop offset="100%" stopColor="#3B82F6" />
            </linearGradient>
          </defs>
          <path
            d="M32 6L52 14.5V31C52 44 43.2 53.8 32 57.5C20.8 53.8 12 44 12 31V14.5L32 6Z"
            fill="#070D1A"
            stroke="url(#nextraceShieldGrad)"
            strokeWidth="2.8"
          />
          <circle
            cx="32"
            cy="31"
            r="11.5"
            stroke="#06B6D4"
            strokeOpacity="0.32"
            strokeWidth="1.5"
          />
          <path
            d="M22.5 39.5V22.5L36 39.5V22.5"
            stroke="url(#nextraceShieldGrad)"
            strokeWidth="3.4"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <circle cx="43" cy="24" r="2.7" fill="#22D3EE" />
        </svg>
      </div>
      <div>
        <div className="flex items-center gap-1.5">
          <span
            className={`${s.title} font-bold tracking-[0.18em] text-slate-100`}
          >
            NEX<span className="text-cyan-400">TRACE</span>
          </span>
        </div>
        <p className={`${s.sub} font-mono uppercase tracking-[0.2em] text-cyan-400/85`}>
          {subtitle}
        </p>
      </div>
    </div>
  );
}
