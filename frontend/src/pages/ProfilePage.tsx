import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  Briefcase,
  Building2,
  Camera,
  CheckCircle2,
  FileCheck2,
  FolderOpen,
  Globe,
  Loader2,
  Lock,
  MapPin,
  Save,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  User as UserIcon,
  X,
  ZoomIn,
} from 'lucide-react'
import { UserAvatar } from '../components/UserAvatar'
import { useAuth } from '../context/auth-context'
import { API_BASE_URL, TOKEN_STORAGE_KEY, apiRequest } from '../lib/api'

interface ProfilePayload {
  id: string
  email: string
  full_name?: string | null
  bio?: string | null
  role_title?: string | null
  organization?: string | null
  location?: string | null
  website_url?: string | null
  avatar_url?: string | null
  avatar_updated_at?: string | null
  created_at?: string | null
  total_investigations: number
  saved_documents: number
  verified_claims: number
}

interface ProfileFormState {
  full_name: string
  role_title: string
  organization: string
  location: string
  website_url: string
  bio: string
}

const MAX_AVATAR_BYTES = 5 * 1024 * 1024
const ACCEPTED_MIME_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp'])
const ACCEPTED_EXTS = ['.jpg', '.jpeg', '.png', '.webp']

function formatMemberSince(isoString?: string | null): string {
  if (!isoString) return 'Active Member'
  const dt = new Date(isoString)
  if (Number.isNaN(dt.getTime())) return 'Active Member'
  return `Member since ${dt.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}`
}

function toFormState(data: {
  full_name?: string | null
  role_title?: string | null
  organization?: string | null
  location?: string | null
  website_url?: string | null
  bio?: string | null
}): ProfileFormState {
  return {
    full_name: data.full_name ?? '',
    role_title: data.role_title ?? '',
    organization: data.organization ?? '',
    location: data.location ?? '',
    website_url: data.website_url ?? '',
    bio: data.bio ?? '',
  }
}

export function ProfilePage() {
  const { user, updateUser } = useAuth()
  const fileInputRef = useRef<HTMLInputElement | null>(null)
  const previewCanvasRef = useRef<HTMLCanvasElement | null>(null)

  const [profile, setProfile] = useState<ProfilePayload | null>(null)
  const [form, setForm] = useState<ProfileFormState>(() =>
    toFormState({
      full_name: user?.full_name,
      role_title: user?.role_title,
      organization: user?.organization,
      location: user?.location,
      website_url: user?.website_url,
      bio: user?.bio,
    }),
  )
  const [initialForm, setInitialForm] = useState<ProfileFormState>(() =>
    toFormState({
      full_name: user?.full_name,
      role_title: user?.role_title,
      organization: user?.organization,
      location: user?.location,
      website_url: user?.website_url,
      bio: user?.bio,
    }),
  )

  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [isUploadingAvatar, setIsUploadingAvatar] = useState(false)
  const [isRemovingAvatar, setIsRemovingAvatar] = useState(false)
  const [isDraggingPhoto, setIsDraggingPhoto] = useState(false)

  const [formError, setFormError] = useState<string | null>(null)
  const [avatarError, setAvatarError] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)

  // Crop / Zoom modal state
  const [cropSrc, setCropSrc] = useState<string | null>(null)
  const [cropImage, setCropImage] = useState<HTMLImageElement | null>(null)
  const [cropZoom, setCropZoom] = useState<number>(1)

  useEffect(() => {
    let active = true
    apiRequest<ProfilePayload>('/api/v1/profile')
      .then((data) => {
        if (!active) return
        setProfile(data)
        const nextForm = toFormState(data)
        setForm(nextForm)
        setInitialForm(nextForm)
        updateUser({
          full_name: data.full_name,
          avatar_url: data.avatar_url,
          role_title: data.role_title,
          organization: data.organization,
          location: data.location,
          bio: data.bio,
          website_url: data.website_url,
          avatar_updated_at: data.avatar_updated_at,
          created_at: data.created_at,
        })
      })
      .catch((err) => {
        if (active) {
          setFormError(
            err instanceof Error ? err.message : 'Unable to load profile details.',
          )
        }
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })
    return () => {
      active = false
    }
  }, [updateUser])

  useEffect(() => {
    if (!toast) return
    const timer = window.setTimeout(() => setToast(null), 3500)
    return () => window.clearTimeout(timer)
  }, [toast])

  // Cleanup crop object URL on unmount or modal close
  useEffect(() => {
    return () => {
      if (cropSrc) {
        URL.revokeObjectURL(cropSrc)
      }
    }
  }, [cropSrc])

  // Close crop modal on Escape
  useEffect(() => {
    if (!cropSrc) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isUploadingAvatar) {
        setCropSrc(null)
        setCropImage(null)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [cropSrc, isUploadingAvatar])

  // Render live square preview canvas whenever cropImage or cropZoom changes
  useEffect(() => {
    const canvas = previewCanvasRef.current
    if (!canvas || !cropImage) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const size = canvas.width
    ctx.clearRect(0, 0, size, size)
    const minDim = Math.min(cropImage.naturalWidth, cropImage.naturalHeight)
    const cropDim = minDim / cropZoom
    const sx = (cropImage.naturalWidth - cropDim) / 2
    const sy = (cropImage.naturalHeight - cropDim) / 2
    ctx.drawImage(cropImage, sx, sy, cropDim, cropDim, 0, 0, size, size)
  }, [cropImage, cropZoom])

  const openCropModalForFile = useCallback((file: File) => {
    setAvatarError(null)
    const lowerName = file.name.toLowerCase()
    const validType =
      ACCEPTED_MIME_TYPES.has(file.type) ||
      ACCEPTED_EXTS.some((ext) => lowerName.endsWith(ext))
    if (!validType) {
      setAvatarError('Unsupported image format. Please choose a .jpg, .png, or .webp image.')
      return
    }
    if (file.size > MAX_AVATAR_BYTES) {
      setAvatarError('Profile picture must be 5 MB or smaller.')
      return
    }

    const objectUrl = URL.createObjectURL(file)
    const img = new Image()
    img.onload = () => {
      setCropZoom(1)
      setCropImage(img)
      setCropSrc(objectUrl)
    }
    img.onerror = () => {
      URL.revokeObjectURL(objectUrl)
      setAvatarError('Could not read the selected image file.')
    }
    img.src = objectUrl
  }, [])

  const handleSaveCroppedAvatar = async () => {
    const canvas = previewCanvasRef.current
    if (!canvas || isUploadingAvatar) return

    setIsUploadingAvatar(true)
    setAvatarError(null)

    try {
      const blob = await new Promise<Blob | null>((resolve) =>
        canvas.toBlob((b) => resolve(b), 'image/png', 0.95),
      )
      if (!blob) {
        throw new Error('Failed to encode cropped avatar image.')
      }

      const formData = new FormData()
      formData.append('file', blob, 'avatar.png')
      const token = localStorage.getItem(TOKEN_STORAGE_KEY)
      const resp = await fetch(`${API_BASE_URL}/api/v1/profile/avatar`, {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : undefined,
        body: formData,
      })

      const body = (await resp.json().catch(() => null)) as {
        avatar_url?: string
        avatar_updated_at?: string
        detail?: string
      } | null

      if (!resp.ok || !body?.avatar_url) {
        throw new Error(body?.detail || `Avatar upload failed (${resp.status}).`)
      }

      setProfile((prev) =>
        prev
          ? {
              ...prev,
              avatar_url: body.avatar_url,
              avatar_updated_at: body.avatar_updated_at ?? null,
            }
          : prev,
      )
      updateUser({
        avatar_url: body.avatar_url,
        avatar_updated_at: body.avatar_updated_at ?? null,
      })
      setCropSrc(null)
      setCropImage(null)
      setToast('Profile picture updated')
    } catch (err) {
      setAvatarError(
        err instanceof Error ? err.message : 'Unable to upload profile picture.',
      )
    } finally {
      setIsUploadingAvatar(false)
    }
  }

  const handleRemoveAvatar = async () => {
    if (isRemovingAvatar) return
    setIsRemovingAvatar(true)
    setAvatarError(null)
    try {
      await apiRequest<{ avatar_url: null }>('/api/v1/profile/avatar', {
        method: 'DELETE',
      })
      setProfile((prev) =>
        prev ? { ...prev, avatar_url: null, avatar_updated_at: null } : prev,
      )
      updateUser({ avatar_url: null, avatar_updated_at: null })
      setToast('Profile picture removed')
    } catch (err) {
      setAvatarError(
        err instanceof Error ? err.message : 'Unable to remove profile picture.',
      )
    } finally {
      setIsRemovingAvatar(false)
    }
  }

  const isDirty = useMemo(
    () =>
      form.full_name !== initialForm.full_name ||
      form.role_title !== initialForm.role_title ||
      form.organization !== initialForm.organization ||
      form.location !== initialForm.location ||
      form.website_url !== initialForm.website_url ||
      form.bio !== initialForm.bio,
    [form, initialForm],
  )

  const handleSaveProfile = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (!isDirty || isSaving) return

    setFormError(null)
    const trimmedName = form.full_name.trim()
    if (!trimmedName) {
      setFormError('Full name cannot be empty.')
      return
    }
    const trimmedUrl = form.website_url.trim()
    if (
      trimmedUrl &&
      !trimmedUrl.toLowerCase().startsWith('http://') &&
      !trimmedUrl.toLowerCase().startsWith('https://')
    ) {
      setFormError('Website URL must start with http:// or https://.')
      return
    }

    setIsSaving(true)
    try {
      const updated = await apiRequest<ProfilePayload>('/api/v1/profile', {
        method: 'PATCH',
        body: JSON.stringify({
          full_name: trimmedName,
          role_title: form.role_title.trim() || null,
          organization: form.organization.trim() || null,
          location: form.location.trim() || null,
          website_url: trimmedUrl || null,
          bio: form.bio.trim() || null,
        }),
      })
      setProfile(updated)
      const nextForm = toFormState(updated)
      setForm(nextForm)
      setInitialForm(nextForm)
      updateUser({
        full_name: updated.full_name,
        role_title: updated.role_title,
        organization: updated.organization,
        location: updated.location,
        website_url: updated.website_url,
        bio: updated.bio,
        avatar_url: updated.avatar_url,
      })
      setToast('Profile changes saved')
    } catch (err) {
      setFormError(
        err instanceof Error ? err.message : 'Unable to save profile updates.',
      )
    } finally {
      setIsSaving(false)
    }
  }

  const activeAvatarUrl = profile?.avatar_url ?? user?.avatar_url ?? null
  const activeFullName = form.full_name || profile?.full_name || user?.full_name || ''
  const activeEmail = profile?.email || user?.email || ''

  const completionPercent = useMemo(() => {
    const checks = [
      Boolean(form.full_name.trim()),
      Boolean(form.role_title.trim()),
      Boolean(form.organization.trim()),
      Boolean(form.location.trim()),
      Boolean(form.website_url.trim()),
      Boolean(form.bio.trim()),
      Boolean(activeAvatarUrl),
    ]
    const done = checks.filter(Boolean).length
    return Math.round((done / checks.length) * 100)
  }, [form, activeAvatarUrl])

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      {toast && (
        <div
          role="status"
          className="clay-pill fixed right-4 bottom-24 z-50 bg-[#111827] px-4 py-2 text-xs font-bold text-white shadow-xl lg:bottom-6"
        >
          <CheckCircle2 className="h-3.5 w-3.5 text-[#00E5FF]" />
          {toast}
        </div>
      )}

      {/* Hero Profile Card */}
      <section
        aria-label="Profile overview"
        onDragOver={(e) => {
          e.preventDefault()
          setIsDraggingPhoto(true)
        }}
        onDragLeave={() => setIsDraggingPhoto(false)}
        onDrop={(e) => {
          e.preventDefault()
          setIsDraggingPhoto(false)
          const dropped = e.dataTransfer.files?.[0]
          if (dropped) openCropModalForFile(dropped)
        }}
        className={`clay-hero p-6 transition-all sm:p-8 ${
          isDraggingPhoto ? 'ring-4 ring-[#00E5FF]' : ''
        }`}
      >
        <div className="flex flex-col items-start justify-between gap-6 md:flex-row md:items-center">
          <div className="flex flex-col items-start gap-5 sm:flex-row sm:items-center">
            <div className="relative">
              <UserAvatar
                fullName={activeFullName}
                email={activeEmail}
                avatarUrl={activeAvatarUrl}
                size="xl"
              />
              <button
                type="button"
                aria-label="Change profile picture"
                onClick={() => fileInputRef.current?.click()}
                className="clay-interactive absolute -right-1 -bottom-1 flex h-9 w-9 items-center justify-center rounded-full bg-white text-[#5B21B6] shadow-[0_8px_18px_rgba(17,24,39,0.28)] cursor-pointer"
              >
                <Camera className="h-4 w-4" />
              </button>
            </div>

            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="clay-pill bg-white/20 font-mono text-[11px] uppercase tracking-wider text-white">
                  <Sparkles className="h-3 w-3" />
                  {formatMemberSince(profile?.created_at ?? user?.created_at)}
                </span>
              </div>

              <h1 className="mt-2.5 text-2xl font-extrabold tracking-tight text-white sm:text-3xl">
                {activeFullName.trim() || activeEmail || 'Synaphex Researcher'}
              </h1>

              {(form.role_title.trim() || form.organization.trim()) && (
                <p className="mt-1 text-sm font-semibold text-white/90">
                  {[form.role_title.trim(), form.organization.trim()]
                    .filter(Boolean)
                    .join(' · ')}
                </p>
              )}

              <p className="mt-1 font-mono text-xs text-white/80">
                {activeEmail}
              </p>
            </div>
          </div>

          <div className="flex flex-col items-start gap-2 md:items-end">
            <div className="flex flex-wrap items-center gap-2.5">
              <input
                ref={fileInputRef}
                type="file"
                accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
                aria-label="Upload profile photo"
                className="hidden"
                onChange={(e) => {
                  const chosen = e.target.files?.[0]
                  e.target.value = ''
                  if (chosen) openCropModalForFile(chosen)
                }}
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="clay-button-secondary !py-2.5 !px-4 text-xs"
              >
                <Upload className="h-3.5 w-3.5" />
                {activeAvatarUrl ? 'Change Photo' : 'Upload Photo'}
              </button>

              {activeAvatarUrl && (
                <button
                  type="button"
                  disabled={isRemovingAvatar}
                  onClick={() => void handleRemoveAvatar()}
                  className="clay-interactive inline-flex items-center gap-1.5 rounded-full bg-[#FF2A85] px-4 py-2.5 text-xs font-bold text-white shadow-md hover:bg-[#D91468] disabled:opacity-65 cursor-pointer"
                >
                  {isRemovingAvatar ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Trash2 className="h-3.5 w-3.5" />
                  )}
                  Remove Photo
                </button>
              )}
            </div>

            <p className="font-mono text-[11px] text-white/80">
              Drag &amp; drop or select · .jpg, .png, .webp · Max 5 MB
            </p>
          </div>
        </div>

        {avatarError && (
          <div
            role="alert"
            className="mt-4 flex items-center gap-2 rounded-2xl bg-[#FFF1F2] px-4 py-2.5 text-xs font-bold text-[#9D174D]"
          >
            <AlertCircle className="h-4 w-4 shrink-0 text-[#D91468]" />
            <span>{avatarError}</span>
          </div>
        )}
      </section>

      {/* Bento Activity Mini Cards */}
      <section
        aria-label="Account activity metrics"
        className="grid grid-cols-2 gap-4 lg:grid-cols-4"
      >
        <Link to="/history" className="clay-magenta clay-interactive p-5">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[11px] font-bold uppercase text-white/90">
              Investigations
            </span>
            <FileCheck2 className="h-4 w-4 text-white" />
          </div>
          <p className="mt-2 font-[var(--font-display)] text-3xl font-extrabold text-white">
            {profile?.total_investigations ?? 0}
          </p>
        </Link>

        <Link to="/documents" className="clay-yellow clay-interactive p-5">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[11px] font-bold uppercase text-[#111827]/80">
              Saved Docs
            </span>
            <FolderOpen className="h-4 w-4 text-[#111827]" />
          </div>
          <p className="mt-2 font-[var(--font-display)] text-3xl font-extrabold text-[#111827]">
            {profile?.saved_documents ?? 0}
          </p>
        </Link>

        <Link to="/dashboard" className="clay-lilac clay-interactive p-5">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[11px] font-bold uppercase text-[#111827]/80">
              Verified Claims
            </span>
            <ShieldCheck className="h-4 w-4 text-[#111827]" />
          </div>
          <p className="mt-2 font-[var(--font-display)] text-3xl font-extrabold text-[#111827]">
            {profile?.verified_claims ?? 0}
          </p>
        </Link>

        <div className="clay-cyan p-5">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[11px] font-bold uppercase text-[#111827]/80">
              Profile Complete
            </span>
            <Sparkles className="h-4 w-4 text-[#111827]" />
          </div>
          <p className="mt-2 font-[var(--font-display)] text-3xl font-extrabold text-[#111827]">
            {completionPercent}%
          </p>
        </div>
      </section>

      {/* Personal & Professional Info Form */}
      <section className="clay-card p-6 sm:p-8">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-extrabold text-[#111827]">
              Personal &amp; Professional Information
            </h2>
            <p className="mt-0.5 text-xs text-[#4B5563]">
              Updating your Full Name updates your fallback avatar initial immediately when no picture is set.
            </p>
          </div>
          <span className="clay-pill bg-[#EDE9FE] font-mono text-[11px] text-[#5B21B6]">
            <Lock className="h-3 w-3" />
            Verified account
          </span>
        </div>

        {formError && (
          <div
            role="alert"
            className="mb-5 flex items-start gap-2.5 rounded-2xl bg-[#FF2A85]/12 px-4 py-3 text-xs font-semibold text-[#9D174D]"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#D91468]" />
            <span>{formError}</span>
          </div>
        )}

        {isLoading ? (
          <div className="grid gap-4 md:grid-cols-2" aria-label="Loading profile form">
            {[1, 2, 3, 4].map((k) => (
              <div key={k} className="h-14 animate-pulse rounded-2xl bg-[#F3F0FF]" />
            ))}
          </div>
        ) : (
          <form onSubmit={handleSaveProfile} className="space-y-5">
            <div className="grid gap-5 md:grid-cols-2">
              <div>
                <label
                  htmlFor="profile-full-name"
                  className="mb-1.5 flex items-center gap-1.5 font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
                >
                  <UserIcon className="h-3.5 w-3.5 text-[#5B21B6]" />
                  Full Name
                </label>
                <input
                  id="profile-full-name"
                  type="text"
                  maxLength={150}
                  value={form.full_name}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, full_name: e.target.value }))
                  }
                  placeholder="Your display name"
                  className="clay-input px-4 py-3 text-sm"
                />
              </div>

              <div>
                <label
                  htmlFor="profile-email"
                  className="mb-1.5 flex items-center gap-1.5 font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
                >
                  <Lock className="h-3.5 w-3.5 text-[#5B21B6]" />
                  Email Address (Read-only)
                </label>
                <input
                  id="profile-email"
                  type="email"
                  value={activeEmail}
                  readOnly
                  disabled
                  className="clay-input cursor-not-allowed bg-[#F3F0FF]/70 px-4 py-3 font-mono text-sm text-[#4B5563]"
                />
              </div>

              <div>
                <label
                  htmlFor="profile-role-title"
                  className="mb-1.5 flex items-center gap-1.5 font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
                >
                  <Briefcase className="h-3.5 w-3.5 text-[#5B21B6]" />
                  Role / Title
                </label>
                <input
                  id="profile-role-title"
                  type="text"
                  maxLength={80}
                  value={form.role_title}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, role_title: e.target.value }))
                  }
                  placeholder="e.g., AI Research Scientist"
                  className="clay-input px-4 py-3 text-sm"
                />
              </div>

              <div>
                <label
                  htmlFor="profile-organization"
                  className="mb-1.5 flex items-center gap-1.5 font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
                >
                  <Building2 className="h-3.5 w-3.5 text-[#5B21B6]" />
                  Organization / Company
                </label>
                <input
                  id="profile-organization"
                  type="text"
                  maxLength={100}
                  value={form.organization}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, organization: e.target.value }))
                  }
                  placeholder="e.g., Synaphex Labs"
                  className="clay-input px-4 py-3 text-sm"
                />
              </div>

              <div>
                <label
                  htmlFor="profile-location"
                  className="mb-1.5 flex items-center gap-1.5 font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
                >
                  <MapPin className="h-3.5 w-3.5 text-[#5B21B6]" />
                  Location
                </label>
                <input
                  id="profile-location"
                  type="text"
                  maxLength={100}
                  value={form.location}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, location: e.target.value }))
                  }
                  placeholder="e.g., Bengaluru, India"
                  className="clay-input px-4 py-3 text-sm"
                />
              </div>

              <div>
                <label
                  htmlFor="profile-website"
                  className="mb-1.5 flex items-center gap-1.5 font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
                >
                  <Globe className="h-3.5 w-3.5 text-[#5B21B6]" />
                  Website URL
                </label>
                <input
                  id="profile-website"
                  type="url"
                  maxLength={255}
                  value={form.website_url}
                  onChange={(e) =>
                    setForm((prev) => ({ ...prev, website_url: e.target.value }))
                  }
                  placeholder="https://example.com"
                  className="clay-input px-4 py-3 text-sm"
                />
              </div>
            </div>

            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label
                  htmlFor="profile-bio"
                  className="font-mono text-xs font-bold uppercase tracking-wide text-[#4B5563]"
                >
                  Bio
                </label>
                <span className="font-mono text-[11px] font-bold text-[#4B5563]">
                  {form.bio.length} / 300
                </span>
              </div>
              <textarea
                id="profile-bio"
                rows={3}
                maxLength={300}
                value={form.bio}
                onChange={(e) =>
                  setForm((prev) => ({ ...prev, bio: e.target.value }))
                }
                placeholder="Briefly describe your research focus or engineering domain..."
                className="clay-input resize-none px-4 py-3 text-sm leading-relaxed"
              />
            </div>

            <div className="flex justify-end pt-1">
              <button
                type="submit"
                disabled={!isDirty || isSaving}
                className="clay-button-primary disabled:cursor-not-allowed disabled:opacity-55"
              >
                {isSaving ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Saving Changes...
                  </>
                ) : (
                  <>
                    <Save className="h-4 w-4" />
                    Save Changes
                  </>
                )}
              </button>
            </div>
          </form>
        )}
      </section>

      {/* Square Preview / Zoom Crop Modal */}
      {cropSrc && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Adjust profile picture"
          onClick={() => {
            if (!isUploadingAvatar) {
              setCropSrc(null)
              setCropImage(null)
            }
          }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#111827]/50 p-4 backdrop-blur-xs"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="clay-card w-full max-w-md p-6 sm:p-7"
          >
            <div className="flex items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-extrabold text-[#111827]">
                  Preview &amp; Crop Photo
                </h3>
                <p className="mt-0.5 text-xs text-[#4B5563]">
                  Centered 1:1 square avatar optimized to 256×256 WebP.
                </p>
              </div>
              <button
                type="button"
                aria-label="Close photo preview"
                disabled={isUploadingAvatar}
                onClick={() => {
                  setCropSrc(null)
                  setCropImage(null)
                }}
                className="clay-button-secondary !h-9 !w-9 !p-0"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mt-5 flex justify-center">
              <div className="relative h-56 w-56 overflow-hidden rounded-full bg-[#F3F0FF] ring-4 ring-[#5B21B6]/20 shadow-[0_18px_36px_-10px_rgba(91,33,182,0.35)]">
                <canvas
                  ref={previewCanvasRef}
                  width={256}
                  height={256}
                  className="h-full w-full object-cover"
                />
              </div>
            </div>

            <div className="mt-5 flex items-center gap-3 rounded-2xl bg-[#F8F7FF] px-4 py-3">
              <ZoomIn className="h-4 w-4 shrink-0 text-[#5B21B6]" />
              <label htmlFor="avatar-zoom-slider" className="text-xs font-bold text-[#111827]">
                Zoom
              </label>
              <input
                id="avatar-zoom-slider"
                type="range"
                min={1}
                max={3}
                step={0.05}
                value={cropZoom}
                onChange={(e) => setCropZoom(Number(e.target.value))}
                className="flex-1 accent-[#5B21B6]"
              />
              <span className="font-mono text-xs font-bold text-[#5B21B6]">
                {cropZoom.toFixed(1)}×
              </span>
            </div>

            <div className="mt-5 flex justify-end gap-2.5">
              <button
                type="button"
                disabled={isUploadingAvatar}
                onClick={() => {
                  setCropSrc(null)
                  setCropImage(null)
                }}
                className="clay-button-secondary !py-2.5 !px-4 text-xs"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={isUploadingAvatar}
                onClick={() => void handleSaveCroppedAvatar()}
                className="clay-button-primary !py-2.5 !px-5 text-xs disabled:opacity-65"
              >
                {isUploadingAvatar ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Saving...
                  </>
                ) : (
                  'Save Photo'
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
