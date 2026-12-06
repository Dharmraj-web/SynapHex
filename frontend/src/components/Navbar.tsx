import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Menu, Waypoints, X } from 'lucide-react'

const NAV_LINKS = [
  { label: 'How It Works', href: '#how-it-works' },
  { label: 'Agents', href: '#agents' },
  { label: 'Architecture', href: '#architecture' },
] as const

export function Navbar() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const location = useLocation()
  const navigate = useNavigate()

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
      <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-3.5">
        {/* Left: Brand Mark */}
        <Link
          to="/"
          onClick={() => setMobileOpen(false)}
          className="flex items-center gap-3 focus:outline-none"
        >
          <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-gradient-to-br from-[#4C6EF5] to-[#3B5BDB] text-white shadow-[0_8px_18px_-4px_rgba(59,91,219,0.42),inset_0_2px_3px_rgba(255,255,255,0.3)]">
            <Waypoints className="h-5 w-5" />
          </div>
          <div className="flex flex-col">
            <span className="font-[var(--font-display)] text-lg font-bold tracking-tight text-[#1A202C]">
              Synaphex
            </span>
            <span className="hidden text-[11px] font-medium tracking-wide text-[#4A5568] sm:block">
              Research Intelligence
            </span>
          </div>
        </Link>

        {/* Center: Smooth Scroll Anchors */}
        <nav
          aria-label="Primary navigation"
          className="hidden items-center gap-8 md:flex"
        >
          {NAV_LINKS.map((item) => (
            <a
              key={item.href}
              href={item.href}
              onClick={(e) => handleAnchorClick(e, item.href)}
              className="text-sm font-medium text-[#4A5568] transition-colors hover:text-[#3B5BDB]"
            >
              {item.label}
            </a>
          ))}
        </nav>

        {/* Right: Auth Actions */}
        <div className="hidden items-center gap-3 md:flex">
          <Link to="/login" className="clay-button-secondary !py-2 !px-4">
            Sign In
          </Link>
          <Link to="/register" className="clay-button-primary !py-2 !px-4">
            Start Research
          </Link>
        </div>

        {/* Mobile Menu Toggle */}
        <button
          type="button"
          onClick={() => setMobileOpen((prev) => !prev)}
          aria-label={mobileOpen ? 'Close navigation menu' : 'Open navigation menu'}
          aria-expanded={mobileOpen}
          className="clay-button-secondary !p-2.5 md:hidden"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {/* Mobile Dropdown */}
      {mobileOpen && (
        <div className="border-t border-white/80 bg-[#F4F6FA]/95 px-6 py-5 backdrop-blur-md md:hidden">
          <nav className="flex flex-col gap-3">
            {NAV_LINKS.map((item) => (
              <a
                key={item.href}
                href={item.href}
                onClick={(e) => handleAnchorClick(e, item.href)}
                className="rounded-xl px-3 py-2 text-sm font-medium text-[#1A202C] transition-colors hover:bg-white/70 hover:text-[#3B5BDB]"
              >
                {item.label}
              </a>
            ))}
          </nav>
          <div className="mt-4 flex flex-col gap-2.5 border-t border-[#E2E8F0] pt-4">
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
          </div>
        </div>
      )}
    </header>
  )
}
