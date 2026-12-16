import { useState, type ReactNode } from 'react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import {
  FolderOpen,
  GitCompare,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Sparkles,
  User,
  Waypoints,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'

const NAV_ITEMS = [
  {
    label: 'Dashboard',
    to: '/dashboard',
    icon: LayoutDashboard,
  },
  {
    label: 'Research Workspace',
    to: '/workspace',
    icon: Sparkles,
  },
  {
    label: 'Document Library',
    to: '/documents',
    icon: FolderOpen,
  },
  {
    label: 'Research History',
    to: '/history',
    icon: History,
  },
  {
    label: 'Compare Reports',
    to: '/compare',
    icon: GitCompare,
  },
] as const

interface AppLayoutProps {
  children?: ReactNode
}

export function AppLayout({ children }: AppLayoutProps) {
  const { user, logout } = useAuth()
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false)

  const displayName = user?.full_name?.trim() || user?.email || 'Researcher'
  const secondaryEmail = user?.full_name?.trim() ? user.email : null

  const renderSidebarContent = (onNavigate?: () => void) => (
    <div className="flex h-full flex-col justify-between">
      <div>
        {/* Brand Mark */}
        <Link
          to="/dashboard"
          onClick={onNavigate}
          className="flex items-center gap-3 px-2 py-1 focus:outline-none"
        >
          <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-gradient-to-br from-[#4C6EF5] to-[#3B5BDB] text-white shadow-[0_8px_18px_-4px_rgba(59,91,219,0.42),inset_0_2px_3px_rgba(255,255,255,0.3)]">
            <Waypoints className="h-5 w-5" />
          </div>
          <div>
            <span className="font-[var(--font-display)] text-lg font-bold tracking-tight text-[#1A202C]">
              Synaphex
            </span>
            <p className="text-[11px] font-medium text-[#4A5568]">
              Research Studio
            </p>
          </div>
        </Link>

        {/* Navigation Links */}
        <nav aria-label="Workspace navigation" className="mt-8 space-y-2">
          <p className="px-3 pb-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-[#4A5568]">
            Workspace
          </p>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={onNavigate}
                className={({ isActive }) =>
                  [
                    'flex items-center gap-3 rounded-2xl px-3.5 py-2.5 text-sm font-medium transition-all',
                    isActive
                      ? 'bg-gradient-to-br from-white to-[#F8FAFC] font-semibold text-[#3B5BDB] shadow-[0_8px_18px_-6px_rgba(59,91,219,0.2),inset_2px_2px_5px_rgba(255,255,255,0.95),inset_-2px_-2px_6px_rgba(203,213,225,0.35)] border border-[#E2E8F0]/90'
                      : 'text-[#4A5568] hover:bg-white/60 hover:text-[#1A202C]',
                  ].join(' ')
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </NavLink>
            )
          })}
        </nav>
      </div>

      {/* Bottom User & Sign Out */}
      <div className="mt-6 border-t border-white/80 pt-4">
        <div className="mb-3 flex items-center gap-3 rounded-2xl border border-white/80 bg-white/75 px-3 py-2.5 shadow-sm">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#3B5BDB]/10 text-[#3B5BDB]">
            <User className="h-4 w-4" />
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-semibold text-[#1A202C]">
              {displayName}
            </p>
            {secondaryEmail && (
              <p className="truncate font-mono text-[11px] text-[#4A5568]">
                {secondaryEmail}
              </p>
            )}
          </div>
        </div>

        <button
          type="button"
          onClick={() => {
            onNavigate?.()
            logout()
          }}
          className="clay-button-secondary w-full justify-center !py-2.5 text-xs"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign Out
        </button>
      </div>
    </div>
  )

  return (
    <div className="min-h-screen text-[#1A202C]">
      {/* Mobile Top Bar */}
      <header className="glass-nav lg:hidden">
        <div className="flex items-center justify-between px-5 py-3.5">
          <Link to="/dashboard" className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#4C6EF5] to-[#3B5BDB] text-white shadow-sm">
              <Waypoints className="h-4 w-4" />
            </div>
            <span className="font-[var(--font-display)] text-base font-bold text-[#1A202C]">
              Synaphex
            </span>
          </Link>

          <button
            type="button"
            onClick={() => setMobileDrawerOpen((prev) => !prev)}
            aria-label={
              mobileDrawerOpen ? 'Close workspace menu' : 'Open workspace menu'
            }
            aria-expanded={mobileDrawerOpen}
            className="clay-button-secondary !p-2.5"
          >
            {mobileDrawerOpen ? (
              <X className="h-5 w-5" />
            ) : (
              <Menu className="h-5 w-5" />
            )}
          </button>
        </div>
      </header>

      {/* Mobile Slide-Over Drawer */}
      {mobileDrawerOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <button
            type="button"
            aria-label="Close navigation overlay"
            onClick={() => setMobileDrawerOpen(false)}
            className="fixed inset-0 bg-[#1A202C]/25 backdrop-blur-xs"
          />
          <aside className="glass-panel relative z-10 m-3 flex w-72 max-w-[82vw] flex-col p-5">
            <div className="mb-2 flex justify-end">
              <button
                type="button"
                onClick={() => setMobileDrawerOpen(false)}
                aria-label="Close menu"
                className="rounded-xl p-1.5 text-[#4A5568] hover:bg-white/70"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {renderSidebarContent(() => setMobileDrawerOpen(false))}
          </aside>
        </div>
      )}

      {/* Desktop Persistent Shell */}
      <div className="mx-auto flex max-w-[1440px] gap-6 px-4 py-6 sm:px-6 lg:px-8">
        <aside className="hidden w-68 shrink-0 lg:block">
          <div className="glass-panel sticky top-6 flex h-[calc(100vh-3rem)] flex-col p-5">
            {renderSidebarContent()}
          </div>
        </aside>

        <main className="min-w-0 flex-1 py-1">
          {children ?? <Outlet />}
        </main>
      </div>
    </div>
  )
}
