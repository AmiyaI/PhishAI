// public/theme-init.js runs before the app bundle and must agree with
// resolveInitialTheme, which takes over once React mounts.
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mockMatchMedia } from '../test/media.ts'
import source from '../../public/theme-init.js?raw'
import { MOTION_STORAGE_KEY, REDUCED_MOTION_QUERY } from '../motion/motionStore.ts'
import { LIGHT_QUERY, THEME_STORAGE_KEY, resolveInitialTheme } from './themeStore.ts'

function runBootstrap(): string | undefined {
  // Indirect eval runs the file as a classic script in the page's global scope, as the browser does.
  ;(0, eval)(source)
  return document.documentElement.dataset['theme']
}

beforeEach(() => {
  delete document.documentElement.dataset['motion']
  delete document.documentElement.dataset['theme']
  document.documentElement.style.colorScheme = ''
})

describe('public/theme-init.js', () => {
  it('reads the same storage key and media query as the app', () => {
    expect(source).toContain(`'${THEME_STORAGE_KEY}'`)
    expect(source).toContain(`'${LIGHT_QUERY}'`)
  })

  it.each([
    ['no stored choice, dark system', null, false],
    ['no stored choice, light system', null, true],
    ['stored dark, light system', 'dark', true],
    ['stored light, dark system', 'light', false],
    ['invalid stored value', 'sepia', true],
  ])('matches resolveInitialTheme: %s', (_, stored, systemLight) => {
    mockMatchMedia({ [LIGHT_QUERY]: systemLight })
    if (stored !== null) window.localStorage.setItem(THEME_STORAGE_KEY, stored)
    const expected = resolveInitialTheme()
    expect(runBootstrap()).toBe(expected)
    expect(document.documentElement.style.colorScheme).toBe(expected)
  })

  it('still applies the system theme when storage is blocked', () => {
    mockMatchMedia({ [LIGHT_QUERY]: true })
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('Blocked', 'SecurityError')
    })
    expect(runBootstrap()).toBe('light')
  })

  it('applies the saved pause and the reduced motion setting before the app mounts, as MotionProvider does', () => {
    expect(source).toContain(`'${MOTION_STORAGE_KEY}'`)
    expect(source).toContain(`'${REDUCED_MOTION_QUERY}'`)
    mockMatchMedia()
    runBootstrap()
    expect(document.documentElement.dataset['motion']).toBe('auto')
    window.localStorage.setItem(MOTION_STORAGE_KEY, 'paused')
    runBootstrap()
    expect(document.documentElement.dataset['motion']).toBe('still')
    window.localStorage.clear()
    mockMatchMedia({ [REDUCED_MOTION_QUERY]: true })
    runBootstrap()
    expect(document.documentElement.dataset['motion']).toBe('still')
  })
})
