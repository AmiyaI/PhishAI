import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mockMatchMedia } from '../test/media.ts'
import { ThemeProvider, ThemeToggle } from './theme.tsx'
import { THEME_STORAGE_KEY, resolveInitialTheme } from './themeStore.ts'

const LIGHT_QUERY = '(prefers-color-scheme: light)'

beforeEach(() => {
  delete document.documentElement.dataset['theme']
})

describe('resolveInitialTheme', () => {
  it('defaults to dark when the system has no light preference', () => {
    mockMatchMedia({ [LIGHT_QUERY]: false })
    expect(resolveInitialTheme()).toBe('dark')
  })

  it('follows a light system preference', () => {
    mockMatchMedia({ [LIGHT_QUERY]: true })
    expect(resolveInitialTheme()).toBe('light')
  })

  it('prefers a stored choice over the system', () => {
    mockMatchMedia({ [LIGHT_QUERY]: true })
    window.localStorage.setItem(THEME_STORAGE_KEY, 'dark')
    expect(resolveInitialTheme()).toBe('dark')
  })

  it('ignores an invalid stored value', () => {
    mockMatchMedia({ [LIGHT_QUERY]: true })
    window.localStorage.setItem(THEME_STORAGE_KEY, 'sepia')
    expect(resolveInitialTheme()).toBe('light')
  })

  it('still works when storage is blocked', () => {
    mockMatchMedia({ [LIGHT_QUERY]: false })
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('Blocked', 'SecurityError')
    })
    expect(resolveInitialTheme()).toBe('dark')
  })
})

describe('ThemeToggle', () => {
  it('switches theme, applies it to the document and remembers it', async () => {
    mockMatchMedia({ [LIGHT_QUERY]: false })
    render(<ThemeProvider><ThemeToggle /></ThemeProvider>)
    expect(document.documentElement.dataset['theme']).toBe('dark')

    await userEvent.click(screen.getByRole('button', { name: 'Switch to light theme' }))

    expect(document.documentElement.dataset['theme']).toBe('light')
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('light')
    expect(screen.getByRole('button', { name: 'Switch to dark theme' })).toBeInTheDocument()
  })

  it('follows system changes until the visitor picks a theme', async () => {
    const media = mockMatchMedia({ [LIGHT_QUERY]: false })
    render(<ThemeProvider><ThemeToggle /></ThemeProvider>)

    act(() => {
      media.set(LIGHT_QUERY, true)
    })
    expect(document.documentElement.dataset['theme']).toBe('light')

    await userEvent.click(screen.getByRole('button', { name: 'Switch to dark theme' }))
    act(() => {
      media.set(LIGHT_QUERY, true)
    })
    expect(document.documentElement.dataset['theme']).toBe('dark')
  })

  it('keeps working when storage cannot be written', async () => {
    mockMatchMedia({ [LIGHT_QUERY]: false })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('Full', 'QuotaExceededError')
    })
    render(<ThemeProvider><ThemeToggle /></ThemeProvider>)
    await userEvent.click(screen.getByRole('button', { name: 'Switch to light theme' }))
    expect(document.documentElement.dataset['theme']).toBe('light')
  })
})
