import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { ArrowRight, Menu, X } from 'lucide-react'
import { useAuth } from '../context/auth-context'
import { PwaInstallButton } from './PwaInstallButton'
import { SynaphexLogo } from './SynaphexLogo'

const NAV_LINKS = [
  { label: 'How It Works', href: '#how-it-works' },
  { label: 'Agents', href: '#agents' },
  { label: 'Architecture', href: '#architecture' },
] as const

export function Navbar() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const location = useLocation()
  const navigate = useNavigate()
  const { isAuthenticated } = useAuth()

  const handleAnchorClick = (
    e: React.MouseEvent<HTMLAnchorElement>,
    href: string,
  ) => {
    setMobileOpen(false)
    if (location.pathname !== '/') {
      e.preventDefault()
      navigate(`/${href}`)
      setTimeout(() => {
        const target = document.querySelector(href)
        target?.scrollIntoView({ behavior: 'smooth' })
      }, 60)
    }
  }

  return (
    <header className="glass-nav">
      <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
        <Link
          to="/"
          onClick={() => setMobileOpen(false)}
          className="clay-interactive rounded-2xl focus:outline-none"
        >
          <SynaphexLogo size="sm" showSubtitle subtitle="Research Intelligence" />
        </Link>

        <nav
          aria-label="Primary navigation"
          className="hidden items-center gap-2 rounded-full bg-white/80 px-3 py-1.5 shadow-[0_8px_20px_-8px_rgba(91,33,182,0.16),inset_3px_3px_6px_rgba(255,255,255,0.9),inset_-3px_-3px_6px_rgba(17,24,39,0.05)] md:flex"
        >
          {NAV_LINKS.map((item) => (
            <a
              key={item.href}
              href={item.href}
              onClick={(e) => handleAnchorClick(e, item.href)}
              className="rounded-full px-4 py-1.5 text-sm font-bold text-[#111827] transition-colors hover:bg-[#EDE9FE] hover:text-[#5B21B6]"
            >
              {item.label}
            </a>
          ))}
        </nav>

        <div className="hidden items-center gap-3 md:flex">
          <PwaInstallButton compact showIosBanner={false} />
          {isAuthenticated ? (
            <Link to="/dashboard" className="clay-button-primary !py-2.5 !px-5">
              Open Studio
              <ArrowRight className="h-4 w-4" />
            </Link>
          ) : (
            <>
              <Link to="/login" className="clay-button-secondary !py-2.5 !px-5">
                Sign In
              </Link>
              <Link to="/register" className="clay-button-primary !py-2.5 !px-5">
                Start Research
              </Link>
            </>
          )}
        </div>

        <button
          type="button"
          onClick={() => setMobileOpen((prev) => !prev)}
          aria-label={mobileOpen ? 'Close navigation menu' : 'Open navigation menu'}
          aria-expanded={mobileOpen}
          className="clay-button-secondary !h-11 !w-11 !p-0 md:hidden"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {mobileOpen && (
        <div className="border-t border-white/80 bg-[#F3F0FF]/95 px-5 py-5 backdrop-blur-md md:hidden">
          <nav className="flex flex-col gap-2">
            {NAV_LINKS.map((item) => (
              <a
                key={item.href}
                href={item.href}
                onClick={(e) => handleAnchorClick(e, item.href)}
                className="clay-card px-4 py-3 text-sm font-bold text-[#111827] transition-colors hover:text-[#5B21B6]"
              >
                {item.label}
              </a>
            ))}
          </nav>
          <div className="mt-4 flex flex-col gap-2.5 border-t border-white/80 pt-4">
            <PwaInstallButton />
            {isAuthenticated ? (
              <Link
                to="/dashboard"
                onClick={() => setMobileOpen(false)}
                className="clay-button-primary w-full justify-center"
              >
                Open Studio
                <ArrowRight className="h-4 w-4" />
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  onClick={() => setMobileOpen(false)}
                  className="clay-button-secondary w-full justify-center"
                >
                  Sign In
                </Link>
                <Link
                  to="/register"
                  onClick={() => setMobileOpen(false)}
                  className="clay-button-primary w-full justify-center"
                >
                  Start Research
                </Link>
              </>
            )}
          </div>
        </div>
      )}
    </header>
  )
}
