import { useId } from 'react'

interface SynaphexHexIconProps {
  size?: number
  className?: string
}

export function SynaphexHexIcon({
  size = 40,
  className = '',
}: SynaphexHexIconProps) {
  const uid = useId().replace(/:/g, '')
  const clipId = `synaphex-hex-${uid}`
  const cyanId = `synaphex-cyan-${uid}`
  const violetId = `synaphex-violet-${uid}`
  const yellowId = `synaphex-yellow-${uid}`
  const magentaId = `synaphex-magenta-${uid}`

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 100 100"
      fill="none"
      aria-hidden="true"
      className={`shrink-0 drop-shadow-[0_6px_12px_rgba(91,33,182,0.22)] ${className}`}
    >
      <defs>
        <clipPath id={clipId}>
          <path d="M45.5 6.6a9 9 0 0 1 9 0l31 17.9a9 9 0 0 1 4.5 7.8v35.4a9 9 0 0 1-4.5 7.8l-31 17.9a9 9 0 0 1-9 0l-31-17.9A9 9 0 0 1 10 67.7V32.3a9 9 0 0 1 4.5-7.8l31-17.9Z" />
        </clipPath>
        <linearGradient
          id={cyanId}
          x1="10"
          y1="6"
          x2="78"
          y2="52"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stopColor="#38F2FF" />
          <stop offset="100%" stopColor="#00B8D9" />
        </linearGradient>
        <linearGradient
          id={violetId}
          x1="36"
          y1="24"
          x2="90"
          y2="48"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stopColor="#7C3AED" />
          <stop offset="100%" stopColor="#5B21B6" />
        </linearGradient>
        <linearGradient
          id={yellowId}
          x1="10"
          y1="54"
          x2="64"
          y2="70"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stopColor="#FFE44D" />
          <stop offset="100%" stopColor="#F59E0B" />
        </linearGradient>
        <linearGradient
          id={magentaId}
          x1="22"
          y1="50"
          x2="90"
          y2="96"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0%" stopColor="#FF2A85" />
          <stop offset="100%" stopColor="#DB2777" />
        </linearGradient>
      </defs>

      {/* Soft clay inner base so negative-space "S" stands out crisply */}
      <path
        d="M45.5 6.6a9 9 0 0 1 9 0l31 17.9a9 9 0 0 1 4.5 7.8v35.4a9 9 0 0 1-4.5 7.8l-31 17.9a9 9 0 0 1-9 0l-31-17.9A9 9 0 0 1 10 67.7V32.3a9 9 0 0 1 4.5-7.8l31-17.9Z"
        fill="#F8F7FF"
      />

      <g clipPath={`url(#${clipId})`}>
        {/* Cyan top & upper-left interlocking ribbon */}
        <path
          d="M8 2H82L71 22H32C28.7 22 26 24.7 26 28V48L8 56V2Z"
          fill={`url(#${cyanId})`}
        />
        {/* Ultraviolet upper-right & upper inner tongue */}
        <path
          d="M92 22H78V32C78 33.7 76.7 35 75 35H38V44.5H92V22Z"
          fill={`url(#${violetId})`}
        />
        <path
          d="M84 18L94 24V44.5H75V31.5L84 18Z"
          fill={`url(#${violetId})`}
        />
        {/* Solar Yellow lower-left & lower inner tongue */}
        <path
          d="M8 55.5H62V65H25C23.3 65 22 66.3 22 68V78H8V55.5Z"
          fill={`url(#${yellowId})`}
        />
        {/* Neon Magenta bottom & lower-right interlocking ribbon */}
        <path
          d="M92 44L74 52V72C74 75.3 71.3 78 68 78H29L18 98H92V44Z"
          fill={`url(#${magentaId})`}
        />
        {/* 3D Clay ribbon specular highlights */}
        <path
          d="M12 29L50 7L79 23.5"
          stroke="rgba(255,255,255,0.48)"
          strokeWidth="2.2"
          strokeLinecap="round"
        />
        <path
          d="M38 36.5H74"
          stroke="rgba(255,255,255,0.28)"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
        <path
          d="M26 57.5H60"
          stroke="rgba(255,255,255,0.45)"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
      </g>
    </svg>
  )
}

interface SynaphexLogoProps {
  variant?: 'full' | 'icon'
  size?: 'sm' | 'md' | 'lg'
  showSubtitle?: boolean
  subtitle?: string
  className?: string
}

const SIZE_MAP = {
  sm: { icon: 34, text: 'text-base', sub: 'text-[10px]' },
  md: { icon: 42, text: 'text-xl', sub: 'text-[11px]' },
  lg: { icon: 50, text: 'text-2xl', sub: 'text-xs' },
} as const

export function SynaphexLogo({
  variant = 'full',
  size = 'md',
  showSubtitle = false,
  subtitle = 'Research Intelligence',
  className = '',
}: SynaphexLogoProps) {
  const dims = SIZE_MAP[size]

  if (variant === 'icon') {
    return <SynaphexHexIcon size={dims.icon} className={className} />
  }

  return (
    <div className={`inline-flex items-center gap-2.5 ${className}`}>
      <div className="flex items-center justify-center rounded-2xl bg-white p-1 shadow-[0_10px_22px_-6px_rgba(91,33,182,0.24),inset_3px_3px_6px_rgba(255,255,255,0.85),inset_-3px_-3px_8px_rgba(17,24,39,0.08)]">
        <SynaphexHexIcon size={dims.icon - 4} />
      </div>
      <div className="flex flex-col leading-none">
        <span
          className={`font-[var(--font-display)] font-extrabold tracking-[0.04em] text-[#111827] ${dims.text}`}
        >
          SYNAPHEX
        </span>
        {showSubtitle && (
          <span
            className={`mt-1 font-medium tracking-wide text-[#4B5563] ${dims.sub}`}
          >
            {subtitle}
          </span>
        )}
      </div>
    </div>
  )
}
