import { createContext, use } from 'react'

export type Theme = 'light' | 'dark'

/** Also read by public/theme-init.js, which applies the theme before first paint. */
export const THEME_STORAGE_KEY = 'phishai-theme'
export const LIGHT_QUERY = '(prefers-color-scheme: light)'

export function readStoredTheme(): Theme | null {
  try {
    const value = window.localStorage.getItem(THEME_STORAGE_KEY)
    return value === 'light' || value === 'dark' ? value : null
  } catch {
    // Storage can be blocked (private mode, site data disabled); the system preference still applies.
    return null
  }
}

export function storeTheme(theme: Theme): void {
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme)
  } catch {
    // The choice still applies for this visit; it just will not be remembered.
  }
}

function systemTheme(): Theme {
  return window.matchMedia(LIGHT_QUERY).matches ? 'light' : 'dark'
}

/** Dark first: a stored choice wins, then a light system preference, otherwise dark. */
export function resolveInitialTheme(): Theme {
  return readStoredTheme() ?? systemTheme()
}

/** `settled` is false until the saved theme has been read on a prerendered page, so the icons swap without animating. */
type ThemeState = { theme: Theme; toggle: () => void; settled: boolean }
export const ThemeContext = createContext<ThemeState | null>(null)

export function useTheme(): ThemeState {
  const state = use(ThemeContext)
  if (!state) throw new Error('useTheme must be used inside ThemeProvider.')
  return state
}
