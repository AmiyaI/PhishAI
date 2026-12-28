import { afterEach, describe, expect, it, vi } from 'vitest'
import { INVITATION_TOKEN } from '../../test/team.ts'
import { rememberReturnPath, returnPath } from './returnPath.ts'

afterEach(() => {
  vi.restoreAllMocks()
  window.sessionStorage.clear()
})

describe('where a Google sign-in returns to', () => {
  it.each(['/app', '/app/progress', '/app/join', '/app?tab=1', '/app/team/report?month=2026-12'])('keeps %s, a page of the signed in app', (path) => {
    rememberReturnPath(path)
    expect(returnPath()).toBe(path)
  })

  it.each([
    'https://evil.example/app',
    '//evil.example/app',
    '/\\evil.example/app',
    '/app/..//evil.example',
    '/app/../sign-in',
    '/application',
    '/sign-in',
    'app/progress',
    'javascript:alert(1)',
    // The callback has nothing to finish the second time.
    '/app/auth/callback?code=x',
  ])('never keeps %s', (path) => {
    rememberReturnPath('/app/progress')
    rememberReturnPath(path)
    expect(returnPath()).toBeNull()
  })

  it('checks what it reads as well, since a page could have been written there some other way', () => {
    window.sessionStorage.setItem('phishai-sign-in-return', '//evil.example/app')
    expect(returnPath()).toBeNull()
  })

  it('drops what follows a #, where an invitation link has its secret', () => {
    rememberReturnPath(`/app/join#${INVITATION_TOKEN}`)
    expect(returnPath()).toBe('/app/join')
    expect(JSON.stringify(window.sessionStorage)).not.toContain(INVITATION_TOKEN)
  })

  it('forgets an earlier attempt’s page when the next one has none', () => {
    rememberReturnPath('/app/progress')
    rememberReturnPath(null)
    expect(returnPath()).toBeNull()
  })

  it('does without a browser that refuses storage', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('denied', 'SecurityError')
    })
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('denied', 'SecurityError')
    })
    expect(() => {
      rememberReturnPath('/app/progress')
    }).not.toThrow()
    expect(returnPath()).toBeNull()
  })
})
