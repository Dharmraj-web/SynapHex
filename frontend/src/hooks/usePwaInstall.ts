import { useCallback, useEffect, useState } from 'react'

interface BeforeInstallPromptEvent extends Event {
  readonly platforms: string[]
  readonly userChoice: Promise<{ outcome: 'accepted' | 'dismissed'; platform: string }>
  prompt: () => Promise<void>
}

const IOS_DISMISSED_KEY = 'synaphex_pwa_ios_dismissed'

function isStandaloneMode(): boolean {
  if (typeof window === 'undefined') return false
  const nav = window.navigator as Navigator & { standalone?: boolean }
  return (
    window.matchMedia('(display-mode: standalone)').matches ||
    nav.standalone === true
  )
}

function isIosSafariBrowser(): boolean {
  if (typeof window === 'undefined') return false
  const ua = window.navigator.userAgent
  const isIosDevice = /iPad|iPhone|iPod/i.test(ua)
  const isWebKit = /WebKit/i.test(ua) && !/CriOS|FxiOS|EdgiOS/i.test(ua)
  return isIosDevice && isWebKit
}

export function usePwaInstall() {
  const [deferredPrompt, setDeferredPrompt] =
    useState<BeforeInstallPromptEvent | null>(null)
  const [isInstalled, setIsInstalled] = useState<boolean>(() => isStandaloneMode())
  const [iosDismissed, setIosDismissed] = useState<boolean>(() => {
    try {
      return localStorage.getItem(IOS_DISMISSED_KEY) === '1'
    } catch {
      return false
    }
  })

  useEffect(() => {
    const handleBeforeInstallPrompt = (event: Event) => {
      event.preventDefault()
      setDeferredPrompt(event as BeforeInstallPromptEvent)
    }

    const handleAppInstalled = () => {
      setIsInstalled(true)
      setDeferredPrompt(null)
    }

    window.addEventListener('beforeinstallprompt', handleBeforeInstallPrompt)
    window.addEventListener('appinstalled', handleAppInstalled)

    return () => {
      window.removeEventListener('beforeinstallprompt', handleBeforeInstallPrompt)
      window.removeEventListener('appinstalled', handleAppInstalled)
    }
  }, [])

  const promptInstall = useCallback(async () => {
    if (!deferredPrompt) return false
    await deferredPrompt.prompt()
    const choice = await deferredPrompt.userChoice
    if (choice.outcome === 'accepted') {
      setIsInstalled(true)
    }
    setDeferredPrompt(null)
    return choice.outcome === 'accepted'
  }, [deferredPrompt])

  const dismissIosTip = useCallback(() => {
    setIosDismissed(true)
    try {
      localStorage.setItem(IOS_DISMISSED_KEY, '1')
    } catch {
      // Ignore storage error
    }
  }, [])

  const showIosTip = !isInstalled && isIosSafariBrowser() && !iosDismissed
  const canInstall = !isInstalled && deferredPrompt !== null

  return {
    canInstall,
    isInstalled,
    showIosTip,
    promptInstall,
    dismissIosTip,
  }
}
