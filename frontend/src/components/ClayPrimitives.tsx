import { useId } from 'react'

interface ClaySparklineProps {
  points: number[]
  stroke?: string
  glowColor?: string
  height?: number
  className?: string
}

export function ClaySparkline({
  points,
  stroke = '#FFFFFF',
  glowColor = 'rgba(255,255,255,0.45)',
  height = 42,
  className = '',
}: ClaySparklineProps) {
  const uid = useId().replace(/:/g, '')
  const safePoints = points.length >= 2 ? points : [1, 2, 1.5, 3]
  const width = 120
  const padX = 4
  const padY = 6
  const min = Math.min(...safePoints)
  const max = Math.max(...safePoints)
  const span = max - min || 1

  const coords = safePoints.map((val, idx) => {
    const x = padX + (idx / (safePoints.length - 1)) * (width - padX * 2)
    const y =
      height - padY - ((val - min) / span) * (height - padY * 2)
    return { x, y }
  })

  const pathD = coords.reduce((acc, pt, idx, arr) => {
    if (idx === 0) return `M ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`
    const prev = arr[idx - 1]
    const cx = ((prev.x + pt.x) / 2).toFixed(1)
    return `${acc} C ${cx} ${prev.y.toFixed(1)}, ${cx} ${pt.y.toFixed(1)}, ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`
  }, '')

  const areaD = `${pathD} L ${coords[coords.length - 1].x.toFixed(1)} ${height} L ${coords[0].x.toFixed(1)} ${height} Z`

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className={`w-full overflow-visible ${className}`}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={`spark-fill-${uid}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={glowColor} stopOpacity="0.4" />
          <stop offset="100%" stopColor={glowColor} stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={areaD} fill={`url(#spark-fill-${uid})`} />
      <path
        d={pathD}
        fill="none"
        stroke={stroke}
        strokeWidth="3"
        strokeLinecap="round"
        strokeLinejoin="round"
        style={{ filter: `drop-shadow(0 3px 6px ${glowColor})` }}
      />
      <circle
        cx={coords[coords.length - 1].x}
        cy={coords[coords.length - 1].y}
        r="3.5"
        fill={stroke}
      />
    </svg>
  )
}

interface ClayProgressRingProps {
  percent: number
  size?: number
  strokeWidth?: number
  label?: string
  sublabel?: string
  trackColor?: string
  accentFrom?: string
  accentTo?: string
  textColor?: string
}

export function ClayProgressRing({
  percent,
  size = 104,
  strokeWidth = 11,
  label,
  sublabel,
  trackColor = 'rgba(255, 255, 255, 0.22)',
  accentFrom = '#00E5FF',
  accentTo = '#FFFFFF',
  textColor = '#FFFFFF',
}: ClayProgressRingProps) {
  const uid = useId().replace(/:/g, '')
  const clamped = Math.max(0, Math.min(100, percent))
  const radius = (size - strokeWidth) / 2
  const circumference = 2 * Math.PI * radius
  const dashOffset = circumference - (clamped / 100) * circumference

  return (
    <div
      className="relative inline-flex shrink-0 items-center justify-center rounded-full p-1.5 shadow-[inset_4px_4px_10px_rgba(255,255,255,0.22),inset_-4px_-4px_10px_rgba(17,24,39,0.22)]"
      style={{ width: size + 12, height: size + 12 }}
    >
      <svg width={size} height={size} className="-rotate-90">
        <defs>
          <linearGradient id={`ring-${uid}`} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor={accentFrom} />
            <stop offset="100%" stopColor={accentTo} />
          </linearGradient>
        </defs>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={trackColor}
          strokeWidth={strokeWidth}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={`url(#ring-${uid})`}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
          className="transition-all duration-500 ease-out"
          style={{ filter: 'drop-shadow(0 4px 8px rgba(0, 229, 255, 0.35))' }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
        <span
          className="font-[var(--font-display)] text-lg font-extrabold leading-none"
          style={{ color: textColor }}
        >
          {label ?? `${Math.round(clamped)}%`}
        </span>
        {sublabel && (
          <span
            className="mt-1 text-[10px] font-bold uppercase tracking-wider opacity-85"
            style={{ color: textColor }}
          >
            {sublabel}
          </span>
        )}
      </div>
    </div>
  )
}

interface ClayToggleProps {
  checked: boolean
  onChange: () => void
  ariaLabel: string
  activeColor?: string
}

export function ClayToggle({
  checked,
  onChange,
  ariaLabel,
  activeColor = 'bg-[#5B21B6]',
}: ClayToggleProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={ariaLabel}
      onClick={onChange}
      className={`relative inline-flex h-8 w-14 shrink-0 cursor-pointer items-center rounded-full p-1 transition-all duration-200 active:scale-95 ${
        checked
          ? `${activeColor} shadow-[inset_3px_3px_6px_rgba(17,24,39,0.22),0_6px_14px_-4px_rgba(91,33,182,0.45)]`
          : 'bg-[#E5E7EB] shadow-[inset_3px_3px_6px_rgba(17,24,39,0.12),inset_-3px_-3px_6px_rgba(255,255,255,0.8)]'
      }`}
    >
      <span
        className={`inline-block h-6 w-6 transform rounded-full bg-white shadow-[0_4px_10px_rgba(17,24,39,0.22),inset_2px_2px_4px_rgba(255,255,255,0.95),inset_-2px_-2px_4px_rgba(17,24,39,0.08)] transition-transform duration-200 ${
          checked ? 'translate-x-6' : 'translate-x-0'
        }`}
      />
    </button>
  )
}

interface ClayProgressStripProps {
  title: string
  subtitle?: string
  percent: number
  badgeText: string
}

export function ClayProgressStrip({
  title,
  subtitle,
  percent,
  badgeText,
}: ClayProgressStripProps) {
  const clamped = Math.max(0, Math.min(100, percent))
  return (
    <div className="clay-card p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="truncate font-[var(--font-display)] text-sm font-bold text-[#111827]">
            {title}
          </p>
          {subtitle && (
            <p className="mt-0.5 truncate text-xs text-[#4B5563]">{subtitle}</p>
          )}
        </div>
        <span className="clay-pill bg-[#EEF2FF] font-mono text-xs text-[#5B21B6]">
          {badgeText}
        </span>
      </div>
      <div className="mt-4 h-4 w-full overflow-hidden rounded-full bg-[#EDE9FE] p-1 shadow-[inset_3px_3px_6px_rgba(17,24,39,0.08),inset_-3px_-3px_6px_rgba(255,255,255,0.9)]">
        <div
          className="h-full rounded-full bg-gradient-to-r from-[#5B21B6] via-[#06B6D4] to-[#00E5FF] shadow-[0_2px_10px_rgba(0,229,255,0.45),inset_0_1px_2px_rgba(255,255,255,0.65)] transition-all duration-500 ease-out"
          style={{ width: `${clamped}%` }}
        />
      </div>
    </div>
  )
}
