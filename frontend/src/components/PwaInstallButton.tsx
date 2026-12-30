import { Download, Share, X } from 'lucide-react'
import { usePwaInstall } from '../hooks/usePwaInstall'

interface PwaInstallButtonProps {
  compact?: boolean
  showIosBanner?: boolean
}

export function PwaInstallButton({
  compact = false,
  showIosBanner = true,
}: PwaInstallButtonProps) {
  const { canInstall, showIosTip, promptInstall, dismissIosTip } =
    usePwaInstall()

  if (canInstall) {
    return (
      <button
        type="button"
        onClick={() => void promptInstall()}
        className={`clay-button-secondary cursor-pointer ${
          compact ? '!py-2 !px-3.5 text-xs' : '!py-2.5 !px-4 text-xs'
        }`}
      >
        <Download className="h-3.5 w-3.5 text-[#5B21B6]" />
        <span>Install App</span>
      </button>
    )
  }

  if (showIosTip && showIosBanner) {
    return (
      <div
        role="region"
        aria-label="Install Synaphex on iOS"
        className="clay-pill flex items-center gap-2.5 bg-white !py-2 !px-3.5 text-xs text-[#111827]"
      >
        <Share className="h-3.5 w-3.5 shrink-0 text-[#5B21B6]" />
        <span className="leading-snug">
          Tap the <strong>Share</strong> icon →{' '}
          <strong>Add to Home Screen</strong>
        </span>
        <button
          type="button"
          onClick={dismissIosTip}
          aria-label="Dismiss install tip"
          className="ml-1 inline-flex h-5 w-5 items-center justify-center rounded-full text-[#4B5563] hover:bg-[#F3F0FF] hover:text-[#111827] cursor-pointer"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
    )
  }

  return null
}
