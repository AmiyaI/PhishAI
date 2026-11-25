import { describe, expect, it, vi } from 'vitest'
import { createFakeAuth } from '../test/fakeAuth.ts'
import { AuthError } from './errors.ts'
import { lazyAuthService } from './lazyAuth.ts'

describe('lazyAuthService', () => {
  it('fetches the implementation only when first asked, and once', async () => {
    const real = createFakeAuth()
    const load = vi.fn(() => Promise.resolve(real))
    const auth = lazyAuthService(load)
    expect(load).not.toHaveBeenCalled()
    await Promise.all([auth.getCurrentUser(), auth.getCurrentUser()])
    await auth.signOut()
    expect(load).toHaveBeenCalledTimes(1)
  })

  it('passes every call and its result through to the implementation', async () => {
    const real = createFakeAuth()
    const signIn = vi.spyOn(real, 'signIn')
    const auth = lazyAuthService(() => Promise.resolve(real))
    await auth.signIn('dana@example.com', 'correct horse battery')
    expect(signIn).toHaveBeenCalledWith('dana@example.com', 'correct horse battery')
  })

  it('reports a failed fetch as load-failed, not a network error, and does not ask the same address again', async () => {
    const real = createFakeAuth()
    const load = vi.fn<() => Promise<typeof real>>().mockRejectedValueOnce(new TypeError('Failed to fetch dynamically imported module')).mockResolvedValue(real)
    const auth = lazyAuthService(load)
    const failure = await auth.getAccessToken().catch((error: unknown) => error)
    expect(failure).toBeInstanceOf(AuthError)
    expect((failure as AuthError).code).toBe('load-failed')
    const again = await auth.getCurrentUser().catch((error: unknown) => error)
    expect((again as AuthError).code).toBe('load-failed')
    expect(load).toHaveBeenCalledTimes(1)
  })

  it('knows the social providers without fetching Amplify, and passes the redirect calls through', async () => {
    const real = createFakeAuth({ socialProviders: ['google'] })
    const load = vi.fn(() => Promise.resolve(real))
    const auth = lazyAuthService(load, ['google'])
    expect(auth.socialProviders).toEqual(['google'])
    expect(load).not.toHaveBeenCalled()
    await auth.signInWithProvider('google', '/app/progress')
    expect(real.signInWithProvider).toHaveBeenCalledWith('google', '/app/progress')
    await expect(auth.completeSignInRedirect()).resolves.toEqual({ status: 'none' })
    expect(load).toHaveBeenCalledTimes(1)
  })

  it('offers no social provider unless told', () => {
    expect(lazyAuthService(() => Promise.resolve(createFakeAuth())).socialProviders).toEqual([])
  })
})
