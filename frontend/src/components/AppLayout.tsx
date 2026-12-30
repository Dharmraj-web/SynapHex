import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import {
  FolderOpen,
  GitCompare,
  History,
  LayoutDashboard,
  LogOut,
  Sparkles,
  User as UserIcon,
} from 'lucide-react'
import { useAuth } from '../context/auth-context'
import { NotificationCenter } from './NotificationCenter'
import { PwaInstallButton } from './PwaInstallButton'
import { SynaphexHexIcon, SynaphexLogo } from './SynaphexLogo'
import { UserAvatar } from './UserAvatar'

const DESKTOP_NAV_ITEMS = [
  {
    label: 'Dashboard',
    to: '/dashboard',
    icon: LayoutDashboard,
    accent: 'bg-[#5B21B6]/12 text-[#5B21B6]',
  },
  {
    label: 'Research Workspace',
    to: '/workspace',
    icon: Sparkles,
    accent: 'bg-[#00E5FF]/25 text-[#111827]',
  },
  {
    label: 'Document Library',
    to: '/documents',
    icon: FolderOpen,
    accent: 'bg-[#FFD600]/35 text-[#111827]',
  },
  {
    label: 'Research History',
    to: '/history',
    icon: History,
    accent: 'bg-[#C4B5FD]/45 text-[#111827]',
  },
  {
    label: 'Compare Reports',
    to: '/compare',
    icon: GitCompare,
    accent: 'bg-[#FF2A85]/15 text-[#D91468]',
  },
  {
    label: 'Profile',
    to: '/profile',
    icon: UserIcon,
    accent: 'bg-[#5B21B6]/12 text-[#5B21B6]',
  },
] as const

interface AppLayoutProps {
  children?: ReactNode
}

export function AppLayout({ children }: AppLayoutProps) {
  const { user, logout } = useAuth()
  const [profileOpen, setProfileOpen] = useState(false)
  const headerMenuRef = useRef<HTMLDivElement | null>(null)

  const displayName = user?.full_name?.trim() || user?.email || 'Researcher'
  const secondaryEmail = user?.full_name?.trim() ? user.email : null

  useEffect(() => {
    const handleOutside = (event: MouseEvent) => {
      if (
        headerMenuRef.current &&
        !headerMenuRef.current.contains(event.target as Node)
      ) {
        setProfileOpen(false)
      }
    }
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setProfileOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('mousedown', handleOutside)
      document.removeEventListener('keydown', handleKey)
    }
  }, [])

  return (
    <div className="min-h-screen overflow-x-hidden text-[#111827]">
      {/* Unified Clay Top Header */}
      <header className="glass-nav">
        <div className="mx-auto flex max-w-[1440px] items-center justify-between px-4 py-3 sm:px-6 lg:px-8">
          <Link
            to="/dashboard"
            className="clay-interactive rounded-2xl focus:outline-none"
          >
            <SynaphexLogo
              size="sm"
              showSubtitle
              subtitle="Research Studio"
            />
          </Link>

          <div ref={headerMenuRef} className="relative flex items-center gap-2.5 sm:gap-3">
            <PwaInstallButton compact />

            {/* Database-Backed 3D Claymorphism Notification Center */}
            <NotificationCenter onBeforeOpen={() => setProfileOpen(false)} />

            {/* Puffy 3D Circular Profile Avatar */}
            <button
              type="button"
              onClick={() => setProfileOpen((prev) => !prev)}
              aria-label="Open profile menu"
              aria-expanded={profileOpen}
              className="clay-interactive rounded-full cursor-pointer focus:outline-none"
            >
              <UserAvatar
                fullName={user?.full_name}
                email={user?.email}
                avatarUrl={user?.avatar_url}
                size="md"
              />
            </button>

            {/* Profile Clay Popover */}
            {profileOpen && (
              <div className="clay-card absolute top-14 right-0 z-50 w-68 p-4">
                <Link
                  to="/profile"
                  onClick={() => setProfileOpen(false)}
                  className="flex items-center gap-3 rounded-2xl bg-[#F3F0FF] p-3 transition-colors hover:bg-[#EDE9FE]"
                >
                  <UserAvatar
                    fullName={user?.full_name}
                    email={user?.email}
                    avatarUrl={user?.avatar_url}
                    size="sm"
                  />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-bold text-[#111827]">
                      {displayName}
                    </p>
                    {secondaryEmail && (
                      <p className="truncate font-mono text-[11px] text-[#4B5563]">
                        {secondaryEmail}
                      </p>
                    )}
                  </div>
                </Link>

                <Link
                  to="/profile"
                  onClick={() => setProfileOpen(false)}
                  className="clay-button-primary mt-3 w-full justify-center !py-2.5 text-xs"
                >
                  <UserIcon className="h-3.5 w-3.5" />
                  Manage Profile
                </Link>

                <button
                  type="button"
                  onClick={() => {
                    setProfileOpen(false)
                    logout()
                  }}
                  className="clay-button-secondary mt-2 w-full justify-center !py-2.5 text-xs"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  Sign Out
                </button>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Main Desktop Clay Shell */}
      <div className="mx-auto flex max-w-[1440px] gap-6 px-4 pt-6 pb-28 sm:px-6 lg:px-8 lg:pb-10">
        <aside className="hidden w-72 shrink-0 lg:block">
          <div className="clay-card sticky top-24 flex h-[calc(100vh-7.5rem)] flex-col justify-between p-5">
            <div>
              <p className="px-3 pb-2 font-mono text-[10px] font-bold uppercase tracking-widest text-[#5B21B6]">
                Navigation Dock
              </p>
              <nav aria-label="Workspace navigation" className="space-y-2.5">
                {DESKTOP_NAV_ITEMS.map((item) => {
                  const Icon = item.icon
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      className={({ isActive }) =>
                        [
                          'clay-interactive flex items-center gap-3 rounded-2xl px-3.5 py-2.5 text-sm font-bold transition-all',
                          isActive
                            ? 'bg-gradient-to-r from-[#5B21B6] to-[#6D28D9] text-white shadow-[0_14px_26px_-8px_rgba(91,33,182,0.42),inset_4px_4px_8px_rgba(255,255,255,0.28),inset_-4px_-4px_8px_rgba(17,24,39,0.22)]'
                            : 'bg-white/75 text-[#111827] shadow-[0_6px_14px_-6px_rgba(91,33,182,0.1),inset_3px_3px_6px_rgba(255,255,255,0.9),inset_-3px_-3px_6px_rgba(17,24,39,0.05)] hover:bg-white',
                        ].join(' ')
                      }
                    >
                      {({ isActive }) => (
                        <>
                          <span
                            className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl shadow-[inset_2px_2px_4px_rgba(255,255,255,0.65)] ${
                              isActive ? 'bg-white/20 text-white' : item.accent
                            }`}
                          >
                            <Icon className="h-4 w-4" />
                          </span>
                          <span className="truncate">{item.label}</span>
                        </>
                      )}
                    </NavLink>
                  )
                })}
              </nav>
            </div>

            <div className="mt-6 space-y-3 border-t border-[#EDE9FE] pt-4">
              <Link
                to="/profile"
                className="flex items-center gap-3 rounded-2xl bg-[#F3F0FF] p-3 shadow-[inset_3px_3px_6px_rgba(255,255,255,0.85),inset_-3px_-3px_6px_rgba(91,33,182,0.08)] transition-colors hover:bg-[#EDE9FE]"
              >
                <UserAvatar
                  fullName={user?.full_name}
                  email={user?.email}
                  avatarUrl={user?.avatar_url}
                  size="sm"
                />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-bold text-[#111827]">
                    {displayName}
                  </p>
                  {secondaryEmail && (
                    <p className="truncate font-mono text-[10px] text-[#4B5563]">
                      {secondaryEmail}
                    </p>
                  )}
                </div>
              </Link>

              <button
                type="button"
                onClick={logout}
                className="clay-button-secondary w-full justify-center !py-2.5 text-xs"
              >
                <LogOut className="h-3.5 w-3.5" />
                Sign Out
              </button>
            </div>
          </div>
        </aside>

        <main className="min-w-0 flex-1 py-1">
          {children ?? <Outlet />}
        </main>
      </div>

      {/* Mobile Floating Puffy White Capsule Dock with Raised Central Synaphex Hexagon */}
      <nav
        aria-label="Mobile navigation dock"
        className="fixed inset-x-4 bottom-4 z-40 mx-auto max-w-md lg:hidden"
      >
        <div className="clay-dock flex items-center justify-around px-2 py-2">
          <NavLink
            to="/dashboard"
            aria-label="Dashboard"
            className={({ isActive }) =>
              `clay-interactive flex flex-col items-center gap-0.5 rounded-2xl px-2.5 py-1.5 text-[10px] font-bold ${
                isActive ? 'text-[#5B21B6]' : 'text-[#4B5563]'
              }`
            }
          >
            <LayoutDashboard className="h-5 w-5" />
            <span>Home</span>
          </NavLink>

          <NavLink
            to="/documents"
            aria-label="Document Library"
            className={({ isActive }) =>
              `clay-interactive flex flex-col items-center gap-0.5 rounded-2xl px-2.5 py-1.5 text-[10px] font-bold ${
                isActive ? 'text-[#5B21B6]' : 'text-[#4B5563]'
              }`
            }
          >
            <FolderOpen className="h-5 w-5" />
            <span>Docs</span>
          </NavLink>

          {/* Raised Central Synaphex Hexagon Action Button */}
          <NavLink
            to="/workspace"
            aria-label="Open Research Workspace"
            className="clay-interactive -mt-7 flex h-16 w-16 items-center justify-center rounded-full bg-gradient-to-br from-[#FFFFFF] to-[#F3F0FF] p-2 shadow-[0_18px_32px_-6px_rgba(91,33,182,0.42),inset_4px_4px_8px_rgba(255,255,255,0.95),inset_-4px_-4px_10px_rgba(91,33,182,0.16)] ring-4 ring-[#F3F0FF]"
          >
            <SynaphexHexIcon size={42} />
          </NavLink>

          <NavLink
            to="/history"
            aria-label="Research History"
            className={({ isActive }) =>
              `clay-interactive flex flex-col items-center gap-0.5 rounded-2xl px-2.5 py-1.5 text-[10px] font-bold ${
                isActive ? 'text-[#5B21B6]' : 'text-[#4B5563]'
              }`
            }
          >
            <History className="h-5 w-5" />
            <span>History</span>
          </NavLink>

          <NavLink
            to="/profile"
            aria-label="Profile"
            className={({ isActive }) =>
              `clay-interactive flex flex-col items-center gap-0.5 rounded-2xl px-2.5 py-1.5 text-[10px] font-bold ${
                isActive ? 'text-[#5B21B6]' : 'text-[#4B5563]'
              }`
            }
          >
            <UserAvatar
              fullName={user?.full_name}
              email={user?.email}
              avatarUrl={user?.avatar_url}
              size="xs"
            />
            <span>Profile</span>
          </NavLink>
        </div>
      </nav>
    </div>
  )
}
