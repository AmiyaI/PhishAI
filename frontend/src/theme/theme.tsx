import { MoonIcon, SunIcon } from '@phosphor-icons/react'
import { useCallback, useEffect, useMemo, type ReactNode } from 'react'
import { useClientState } from '../site/clientState.ts'
import { LIGHT_QUERY, ThemeContext, readStoredTheme, resolveInitialTheme, storeTheme, useTheme, type Theme } from './themeStore.ts'

export function ThemeProvider({ children }: { children: ReactNode }) {
  // Dark is what the build's render says (src/site/clientState.ts); in a browser the real theme is read at once.
  const [theme, setTheme] = useClientState<Theme>(resolveInitialTheme, 'dark')
  const [chosen, setChosen] = useClientState(() => readStoredTheme() !== null, false)

  useEffect(() => {
    const root = document.documentElement
    root.dataset['theme'] = theme
    root.style.colorScheme = theme
  }, [theme])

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

  const value = useMemo(() => ({ theme, toggle }), [theme, toggle])
  return <ThemeContext value={value}>{children}</ThemeContext>
}

export function ThemeToggle() {
  const { theme, toggle } = useTheme()
  const next = theme === 'dark' ? 'light' : 'dark'
  return (
    <button type="button" onClick={toggle} className="icon-button" aria-label={`Switch to ${next} theme`}>
      <span className="theme-icon" data-active={theme === 'dark'}>
        <MoonIcon aria-hidden size={20} weight="bold" />
      </span>
      <span className="theme-icon" data-active={theme === 'light'}>
        <SunIcon aria-hidden size={20} weight="bold" />
      </span>
    </button>
  )
}
