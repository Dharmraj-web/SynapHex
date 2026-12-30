import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  Bell,
  CheckCheck,
  CheckCircle2,
  FileCheck2,
  FileWarning,
  Info,
  RefreshCw,
  StopCircle,
  Trash2,
  X,
} from 'lucide-react'
import { apiRequest } from '../lib/api'

export type NotificationType =
  | 'research_completed'
  | 'research_failed'
  | 'research_cancelled'
  | 'document_ready'
  | 'document_failed'
  | 'system'

export interface NotificationItem {
  id: string
  type: NotificationType | string
  title: string
  message: string
  link_url?: string | null
  is_read: boolean
  created_at: string
}

interface NotificationListResponse {
  items: NotificationItem[]
  unread_count: number
  total_count: number
}

interface NotificationCenterProps {
  onBeforeOpen?: () => void
}

function formatRelativeTime(isoString: string): string {
  const ts = new Date(isoString).getTime()
  if (Number.isNaN(ts)) return ''
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000))
  if (diffSec < 60) return 'Just now'
  const diffMin = Math.floor(diffSec / 60)
  if (diffMin < 60) return `${diffMin}m ago`
  const diffHr = Math.floor(diffMin / 60)
  if (diffHr < 24) return `${diffHr}h ago`
  const diffDay = Math.floor(diffHr / 24)
  return `${diffDay}d ago`
}

function getCategoryStyle(type: string) {
  switch (type) {
    case 'research_completed':
      return {
        icon: CheckCircle2,
        chipClass: 'bg-gradient-to-br from-[#00E5FF] to-[#06B6D4] text-[#111827]',
      }
    case 'document_ready':
      return {
        icon: FileCheck2,
        chipClass: 'bg-gradient-to-br from-[#00E5FF] to-[#34D399] text-[#111827]',
      }
    case 'research_failed':
    case 'document_failed':
      return {
        icon: FileWarning,
        chipClass: 'bg-gradient-to-br from-[#FF2A85] to-[#D91468] text-white',
      }
    case 'research_cancelled':
      return {
        icon: StopCircle,
        chipClass: 'bg-gradient-to-br from-[#FFD600] to-[#F59E0B] text-[#111827]',
      }
    default:
      return {
        icon: Info,
        chipClass: 'bg-gradient-to-br from-[#5B21B6] to-[#7C3AED] text-white',
      }
  }
}

export function NotificationCenter({ onBeforeOpen }: NotificationCenterProps) {
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [filterTab, setFilterTab] = useState<'all' | 'unread'>('all')
  const [items, setItems] = useState<NotificationItem[]>([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [isLoading, setIsLoading] = useState(false)
  const [hasLoadedOnce, setHasLoadedOnce] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [confirmClearOpen, setConfirmClearOpen] = useState(false)
  const [isClearing, setIsClearing] = useState(false)
  const [isMarkingAll, setIsMarkingAll] = useState(false)
  const [toastMessage, setToastMessage] = useState<string | null>(null)
  const [liveAnnouncement, setLiveAnnouncement] = useState<string>('')

  const containerRef = useRef<HTMLDivElement | null>(null)
  const bellButtonRef = useRef<HTMLButtonElement | null>(null)

  const fetchNotifications = useCallback(async (showSpinner = false) => {
    if (showSpinner) setIsLoading(true)
    setError(null)
    try {
      const data = await apiRequest<NotificationListResponse>(
        '/api/v1/notifications?limit=30&unread_only=false',
      )
      setItems(Array.isArray(data.items) ? data.items : [])
      setUnreadCount(Math.max(0, Number(data.unread_count ?? 0)))
      setHasLoadedOnce(true)
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to load notifications.',
      )
    } finally {
      setIsLoading(false)
    }
  }, [])

  // Initial fetch + visibility-aware 30s polling + in-app event sync
  useEffect(() => {
    let active = true
    const syncNotifications = async () => {
      try {
        const data = await apiRequest<NotificationListResponse>(
          '/api/v1/notifications?limit=30&unread_only=false',
        )
        if (!active) return
        setError(null)
        setItems(Array.isArray(data.items) ? data.items : [])
        setUnreadCount(Math.max(0, Number(data.unread_count ?? 0)))
        setHasLoadedOnce(true)
      } catch (err) {
        if (!active) return
        setError(
          err instanceof Error
            ? err.message
            : 'Unable to load notifications.',
        )
      }
    }

    void syncNotifications()

    const intervalId = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void syncNotifications()
      }
    }, 30_000)

    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        void syncNotifications()
      }
    }
    const handleRefreshEvent = () => {
      void syncNotifications()
    }

    document.addEventListener('visibilitychange', handleVisibility)
    window.addEventListener('synaphex:notifications-refresh', handleRefreshEvent)
    return () => {
      active = false
      window.clearInterval(intervalId)
      document.removeEventListener('visibilitychange', handleVisibility)
      window.removeEventListener('synaphex:notifications-refresh', handleRefreshEvent)
    }
  }, [])

  const closePanel = useCallback((restoreFocus = false) => {
    setOpen(false)
    setConfirmClearOpen(false)
    if (restoreFocus) {
      bellButtonRef.current?.focus()
    }
  }, [])

  useEffect(() => {
    if (!open) return
    const handleOutside = (event: MouseEvent) => {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        closePanel(false)
      }
    }
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        closePanel(true)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('mousedown', handleOutside)
      document.removeEventListener('keydown', handleKey)
    }
  }, [open, closePanel])

  useEffect(() => {
    if (!toastMessage) return
    const timer = window.setTimeout(() => setToastMessage(null), 3500)
    return () => window.clearTimeout(timer)
  }, [toastMessage])

  const handleToggleOpen = () => {
    if (!open) {
      onBeforeOpen?.()
      setOpen(true)
      setConfirmClearOpen(false)
      void fetchNotifications(!hasLoadedOnce)
    } else {
      closePanel(false)
    }
  }

  const handleItemClick = async (item: NotificationItem) => {
    if (!item.is_read) {
      setItems((prev) =>
        prev.map((n) => (n.id === item.id ? { ...n, is_read: true } : n)),
      )
      setUnreadCount((prev) => Math.max(0, prev - 1))
      try {
        const res = await apiRequest<{ unread_count: number }>(
          `/api/v1/notifications/${encodeURIComponent(item.id)}/read`,
          { method: 'PATCH' },
        )
        setUnreadCount(res.unread_count)
      } catch {
        // Re-sync silently on next poll if offline
      }
    }
    closePanel(false)
    if (item.link_url) {
      navigate(item.link_url)
    }
  }

  const handleDismissItem = async (
    event: React.MouseEvent<HTMLButtonElement>,
    item: NotificationItem,
  ) => {
    event.stopPropagation()
    const prevItems = items
    const prevUnread = unreadCount
    setItems((cur) => cur.filter((n) => n.id !== item.id))
    if (!item.is_read) {
      setUnreadCount((cur) => Math.max(0, cur - 1))
    }
    try {
      const res = await apiRequest<{ unread_count: number }>(
        `/api/v1/notifications/${encodeURIComponent(item.id)}`,
        { method: 'DELETE' },
      )
      setUnreadCount(res.unread_count)
      setLiveAnnouncement(`Dismissed notification: ${item.title}`)
    } catch {
      setItems(prevItems)
      setUnreadCount(prevUnread)
      setError('Could not dismiss notification. Please try again.')
    }
  }

  const handleMarkAllRead = async () => {
    if (unreadCount === 0 || isMarkingAll) return
    setIsMarkingAll(true)
    try {
      await apiRequest<{ updated_count: number; unread_count: number }>(
        '/api/v1/notifications/read-all',
        { method: 'POST' },
      )
      setItems((prev) => prev.map((n) => ({ ...n, is_read: true })))
      setUnreadCount(0)
      setLiveAnnouncement('All notifications marked as read.')
    } catch {
      setError('Unable to mark all notifications as read.')
    } finally {
      setIsMarkingAll(false)
    }
  }

  const handleConfirmClearAll = async () => {
    if (isClearing) return
    setIsClearing(true)
    try {
      const res = await apiRequest<{ deleted_count: number; unread_count: number }>(
        '/api/v1/notifications',
        { method: 'DELETE' },
      )
      const clearedCount = Number(res.deleted_count ?? items.length)
      setItems([])
      setUnreadCount(0)
      setConfirmClearOpen(false)
      const msg = `Cleared ${clearedCount} notification${clearedCount === 1 ? '' : 's'}`
      setToastMessage(msg)
      setLiveAnnouncement(msg)
    } catch {
      setError('Unable to clear notifications. Please try again.')
      setConfirmClearOpen(false)
    } finally {
      setIsClearing(false)
    }
  }

  const visibleItems =
    filterTab === 'unread' ? items.filter((n) => !n.is_read) : items
  const badgeText = unreadCount > 99 ? '99+' : String(unreadCount)

  return (
    <div ref={containerRef} className="relative">
      <button
        ref={bellButtonRef}
        type="button"
        onClick={handleToggleOpen}
        aria-label={
          unreadCount > 0
            ? `Open notifications (${unreadCount} unread)`
            : 'Open notifications'
        }
        aria-expanded={open}
        aria-haspopup="dialog"
        className="clay-button-secondary relative !h-11 !w-11 !p-0"
      >
        <Bell className="h-4.5 w-4.5 text-[#111827]" />
        {unreadCount > 0 && (
          <span
            data-testid="notification-unread-badge"
            className="absolute -top-1 -right-1 flex min-h-5 min-w-5 items-center justify-center rounded-full bg-[#FF2A85] px-1.5 font-mono text-[10px] font-extrabold text-white ring-2 ring-white shadow-[0_4px_12px_rgba(255,42,133,0.6)]"
          >
            {badgeText}
          </span>
        )}
      </button>

      {/* Screen-reader polite status announcement */}
      <span className="sr-only" aria-live="polite">
        {liveAnnouncement}
      </span>

      {/* Brief floating confirmation toast */}
      {toastMessage && (
        <div
          role="status"
          className="clay-pill fixed right-4 bottom-24 z-50 bg-[#111827] px-4 py-2 text-xs font-bold text-white shadow-xl lg:bottom-6"
        >
          <CheckCircle2 className="h-3.5 w-3.5 text-[#00E5FF]" />
          {toastMessage}
        </div>
      )}

      {/* Responsive 3D Claymorphism Notification Center Panel */}
      {open && (
        <div
          role="dialog"
          aria-label="Notification center"
          className="clay-card fixed inset-x-3 top-18 z-50 flex max-h-[78vh] flex-col overflow-hidden !rounded-[26px] border border-white/80 bg-[#FAF9FF]/98 p-4 shadow-[0_24px_54px_-14px_rgba(91,33,182,0.34)] backdrop-blur-md sm:absolute sm:inset-x-auto sm:top-14 sm:right-0 sm:w-[25rem]"
        >
          {/* Panel Header */}
          <div className="flex items-center justify-between gap-2 pb-3">
            <div className="flex items-center gap-2">
              <h2 className="font-[var(--font-display)] text-sm font-extrabold text-[#111827]">
                Notifications
              </h2>
              {unreadCount > 0 && (
                <span className="clay-pill bg-[#FF2A85]/14 !px-2.5 !py-0.5 font-mono text-[10px] font-extrabold text-[#D91468]">
                  {unreadCount} unread
                </span>
              )}
            </div>

            <button
              type="button"
              onClick={() => closePanel(true)}
              aria-label="Close notifications"
              className="flex h-8 w-8 items-center justify-center rounded-full bg-white text-[#4B5563] shadow-xs hover:text-[#111827] cursor-pointer"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {/* Filter Pills & Action Bar */}
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-[#EDE9FE] pb-3">
            <div
              role="tablist"
              aria-label="Filter notifications"
              className="inline-flex rounded-full bg-white p-1 shadow-[inset_2px_2px_5px_rgba(17,24,39,0.06)]"
            >
              {(
                [
                  { id: 'all', label: `All (${items.length})` },
                  { id: 'unread', label: `Unread (${unreadCount})` },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={filterTab === tab.id}
                  onClick={() => setFilterTab(tab.id)}
                  className={`rounded-full px-3 py-1 text-[11px] font-bold transition-colors cursor-pointer ${
                    filterTab === tab.id
                      ? 'bg-[#5B21B6] text-white shadow-xs'
                      : 'text-[#4B5563] hover:text-[#111827]'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {confirmClearOpen ? (
              <div className="flex items-center gap-1.5 rounded-full bg-[#FFF1F2] px-2.5 py-1 ring-1 ring-[#FF2A85]/25">
                <span className="text-[11px] font-extrabold text-[#9D174D]">
                  Clear all?
                </span>
                <button
                  type="button"
                  onClick={() => setConfirmClearOpen(false)}
                  className="rounded-full bg-white px-2.5 py-0.5 text-[10px] font-bold text-[#4B5563] hover:text-[#111827] cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={isClearing}
                  onClick={() => void handleConfirmClearAll()}
                  className="rounded-full bg-[#FF2A85] px-2.5 py-0.5 text-[10px] font-extrabold text-white hover:bg-[#D91468] disabled:opacity-60 cursor-pointer"
                >
                  {isClearing ? 'Clearing...' : 'Confirm'}
                </button>
              </div>
            ) : (
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={unreadCount === 0 || isMarkingAll}
                  onClick={() => void handleMarkAllRead()}
                  className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-[11px] font-bold text-[#5B21B6] shadow-xs transition-opacity hover:bg-[#F3F0FF] disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
                >
                  <CheckCheck className="h-3 w-3" />
                  Mark all read
                </button>
                <button
                  type="button"
                  disabled={items.length === 0}
                  onClick={() => setConfirmClearOpen(true)}
                  className="inline-flex items-center gap-1 rounded-full bg-[#FF2A85]/12 px-2.5 py-1 text-[11px] font-bold text-[#D91468] transition-colors hover:bg-[#FF2A85]/20 disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
                >
                  <Trash2 className="h-3 w-3" />
                  Clear all
                </button>
              </div>
            )}
          </div>

          {/* Body */}
          <div className="flex-1 overflow-y-auto pr-0.5">
            {isLoading && !hasLoadedOnce ? (
              <div className="space-y-2.5" aria-label="Loading notifications">
                {[1, 2, 3].map((row) => (
                  <div
                    key={row}
                    className="h-18 animate-pulse rounded-2xl bg-[#F3F0FF]"
                  />
                ))}
              </div>
            ) : error ? (
              <div
                role="alert"
                className="rounded-2xl bg-[#FFF1F2] p-4 text-center shadow-[inset_2px_2px_5px_rgba(255,255,255,0.85)]"
              >
                <AlertCircle className="mx-auto h-5 w-5 text-[#D91468]" />
                <p className="mt-1.5 text-xs font-bold text-[#9D174D]">{error}</p>
                <button
                  type="button"
                  onClick={() => void fetchNotifications(true)}
                  className="clay-button-secondary mt-3 !py-1.5 !px-3.5 text-xs"
                >
                  <RefreshCw className="h-3 w-3" />
                  Retry
                </button>
              </div>
            ) : visibleItems.length === 0 ? (
              <div className="rounded-3xl bg-[#F3F0FF]/75 px-4 py-8 text-center shadow-[inset_3px_3px_7px_rgba(91,33,182,0.06),inset_-3px_-3px_7px_rgba(255,255,255,0.9)]">
                <div className="mx-auto mb-2.5 flex h-10 w-10 items-center justify-center rounded-2xl bg-white text-[#5B21B6] shadow-xs">
                  <Bell className="h-4.5 w-4.5" />
                </div>
                <p className="text-xs font-bold text-[#111827]">
                  {filterTab === 'unread' ? 'No unread notifications' : "You're all caught up"}
                </p>
                <p className="mt-1 text-[11px] leading-relaxed text-[#4B5563]">
                  Finished investigations and document updates will appear here.
                </p>
              </div>
            ) : (
              <ul className="space-y-2">
                {visibleItems.map((item) => {
                  const style = getCategoryStyle(item.type)
                  const Icon = style.icon
                  return (
                    <li key={item.id}>
                      <div
                        role="button"
                        tabIndex={0}
                        onClick={() => void handleItemClick(item)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault()
                            void handleItemClick(item)
                          }
                        }}
                        className={`group relative flex cursor-pointer items-start gap-3 rounded-2xl p-3 transition-all ${
                          item.is_read
                            ? 'bg-white/80 hover:bg-[#F3F0FF]/70'
                            : 'bg-[#F3F0FF] shadow-[0_6px_16px_-6px_rgba(91,33,182,0.22),inset_2px_2px_5px_rgba(255,255,255,0.9)] hover:bg-[#EDE9FE]'
                        }`}
                      >
                        <div
                          className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-2xl shadow-[inset_2px_2px_4px_rgba(255,255,255,0.5)] ${style.chipClass}`}
                        >
                          <Icon className="h-4 w-4" />
                        </div>

                        <div className="min-w-0 flex-1 pr-5">
                          <div className="flex items-center gap-1.5">
                            {!item.is_read && (
                              <span
                                aria-hidden="true"
                                className="h-2 w-2 shrink-0 rounded-full bg-[#FF2A85]"
                              />
                            )}
                            <p className="truncate text-xs font-extrabold text-[#111827]">
                              {item.title}
                            </p>
                          </div>
                          <p className="mt-0.5 line-clamp-2 text-[11px] leading-snug text-[#4B5563]">
                            {item.message}
                          </p>
                          <p className="mt-1 font-mono text-[10px] font-semibold text-[#6B7280]">
                            {formatRelativeTime(item.created_at)}
                          </p>
                        </div>

                        <button
                          type="button"
                          aria-label={`Dismiss notification: ${item.title}`}
                          onClick={(e) => void handleDismissItem(e, item)}
                          className="absolute top-2.5 right-2.5 flex h-6 w-6 items-center justify-center rounded-full text-[#6B7280] opacity-75 transition-colors hover:bg-white hover:text-[#D91468] hover:opacity-100 cursor-pointer"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
