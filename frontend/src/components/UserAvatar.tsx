import { useState } from 'react'
import { API_BASE_URL } from '../lib/api'

export type UserAvatarSize = 'xs' | 'sm' | 'md' | 'lg' | 'xl'

interface UserAvatarProps {
  fullName?: string | null
  email?: string | null
  avatarUrl?: string | null
  size?: UserAvatarSize
  className?: string
}

const SIZE_CLASSES: Record<UserAvatarSize, string> = {
  xs: 'h-8 w-8 text-xs',
  sm: 'h-10 w-10 text-sm',
  md: 'h-11 w-11 text-sm',
  lg: 'h-14 w-14 text-lg',
  xl: 'h-24 w-24 text-3xl sm:h-28 sm:w-28 sm:text-4xl',
}

const AVATAR_GRADIENTS = [
  'from-[#5B21B6] via-[#6D28D9] to-[#00E5FF]',
  'from-[#D91468] via-[#7C3AED] to-[#5B21B6]',
  'from-[#4338CA] via-[#5B21B6] to-[#06B6D4]',
  'from-[#5B21B6] via-[#9333EA] to-[#FF2A85]',
  'from-[#3730A3] via-[#4F46E5] to-[#00E5FF]',
] as const

function getAvatarInitial(fullName?: string | null, email?: string | null): string {
  const trimmedName = (fullName ?? '').trim()
  if (trimmedName.length > 0) {
    return trimmedName[0].toUpperCase()
  }
  const trimmedEmail = (email ?? '').trim()
  if (trimmedEmail.length > 0) {
    return trimmedEmail[0].toUpperCase()
  }
  return 'U'
}

function getGradientForSeed(seed: string): string {
  let hash = 0
  for (let i = 0; i < seed.length; i += 1) {
    hash = (hash * 31 + seed.charCodeAt(i)) >>> 0
  }
  return AVATAR_GRADIENTS[hash % AVATAR_GRADIENTS.length]
}

function resolveAvatarSrc(avatarUrl?: string | null): string | null {
  const raw = (avatarUrl ?? '').trim()
  if (!raw) return null
  if (raw.startsWith('http://') || raw.startsWith('https://') || raw.startsWith('data:')) {
    return raw
  }
  return `${API_BASE_URL}${raw.startsWith('/') ? raw : `/${raw}`}`
}

export function UserAvatar({
  fullName,
  email,
  avatarUrl,
  size = 'md',
  className = '',
}: UserAvatarProps) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null)
  const resolvedSrc = resolveAvatarSrc(avatarUrl)
  const imgFailed = failedSrc !== null && failedSrc === resolvedSrc

  const initial = getAvatarInitial(fullName, email)
  const gradient = getGradientForSeed((fullName || email || 'synaphex').trim().toLowerCase())
  const sizeClass = SIZE_CLASSES[size]
  const altLabel = (fullName ?? '').trim() || (email ?? '').trim() || 'User avatar'

  if (resolvedSrc && !imgFailed) {
    return (
      <span
        className={`relative inline-flex shrink-0 overflow-hidden rounded-full bg-[#EDE9FE] ring-2 ring-white/90 shadow-[0_12px_22px_-6px_rgba(91,33,182,0.38),inset_2px_2px_5px_rgba(255,255,255,0.6)] ${sizeClass} ${className}`}
      >
        <img
          src={resolvedSrc}
          alt={altLabel}
          onError={() => setFailedSrc(resolvedSrc)}
          className="h-full w-full object-cover"
        />
      </span>
    )
  }

  return (
    <span
      role="img"
      aria-label={altLabel}
      className={`inline-flex shrink-0 select-none items-center justify-center rounded-full bg-gradient-to-br ${gradient} font-[var(--font-display)] font-extrabold text-white ring-2 ring-white/80 shadow-[0_12px_22px_-6px_rgba(91,33,182,0.42),inset_3px_3px_6px_rgba(255,255,255,0.45),inset_-3px_-3px_8px_rgba(17,24,39,0.22)] ${sizeClass} ${className}`}
    >
      {initial}
    </span>
  )
}
