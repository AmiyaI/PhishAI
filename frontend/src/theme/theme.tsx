import { MoonIcon, SunIcon } from '@phosphor-icons/react'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useBrowserReady, useClientState } from '../site/hydration.ts'
import { LIGHT_QUERY, ThemeContext, readStoredTheme, resolveInitialTheme, storeTheme, useTheme, type Theme } from './themeStore.ts'

export function ThemeProvider({ children }: { children: ReactNode }) {
  // Dark is what the prerendered pages say (src/site/hydration.ts); theme-init.js has already set the real theme on the page.
  const [theme, setTheme, themeRead] = useClientState<Theme>(resolveInitialTheme, 'dark')
  const [chosen, setChosen] = useClientState(() => readStoredTheme() !== null, false)

  useEffect(() => {
    // Not before the saved theme is read: the page already shows it (theme-init.js).
    if (!themeRead) return
    const root = document.documentElement
    root.dataset['theme'] = theme
    root.style.colorScheme = theme
  }, [theme, themeRead])

  useEffect(() => {
    if (chosen) return
    const query = window.matchMedia(LIGHT_QUERY)
    const onChange = (event: MediaQueryListEvent) => {
      setTheme(event.matches ? 'light' : 'dark')
    }
    query.addEventListener('change', onChange)
    return () => {
      query.removeEventListener('change', onChange)
    }
  }, [chosen, setTheme])

  const toggle = useCallback(() => {
    setTheme((current) => {
      const next = current === 'dark' ? 'light' : 'dark'
      storeTheme(next)
      return next
    })
    setChosen(true)
  }, [setTheme, setChosen])

  // One frame after the saved theme is read, so the icons that swap to it do not animate (they animate for a visitor's own toggle).
  const [settled, setSettled] = useState(false)
  useEffect(() => {
    if (!themeRead) return
    const frame = requestAnimationFrame(() => {
      setSettled(true)
    })
    return () => {
      cancelAnimationFrame(frame)
    }
  }, [themeRead])

  const value = useMemo(() => ({ theme, toggle, settled }), [theme, toggle, settled])
  return <ThemeContext value={value}>{children}</ThemeContext>
}

export function ThemeToggle() {
  const { theme, toggle, settled } = useTheme()
  const ready = useBrowserReady()
  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <button type="button" onClick={toggle} className="icon-button" aria-label={ready ? `Switch to ${next} theme` : 'Switch theme'}>
      <span className="theme-icon" data-active={theme === 'dark'} data-settled={settled}>
        <MoonIcon aria-hidden size={20} weight="bold" />
      </span>
      <span className="theme-icon" data-active={theme === 'light'} data-settled={settled}>
        <SunIcon aria-hidden size={20} weight="bold" />
      </span>
    </button>
  )
}
