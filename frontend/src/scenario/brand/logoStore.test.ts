// The logos load on demand. The test setup loads them up front for every other test, so
// these import a fresh copy of the store to see it start empty.
import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

type Store = typeof import('./logoStore.ts')

async function freshStore(): Promise<Store> {
  vi.resetModules()
  return import('./logoStore.ts')
}

afterEach(() => {
  vi.doUnmock('./logos.ts')
  vi.resetModules()
})

describe('logo store', () => {
  it('starts empty, loads the logos when a slug is asked for, then draws them', async () => {
    const { useLogo } = await freshStore()
    const { result } = renderHook(() => useLogo('paypal'))
    expect(result.current).toBeNull()
    await waitFor(() => {
      expect(result.current?.slug).toBe('paypal')
    })
  })

  it('loads nothing for a company without a logo', async () => {
    const { useLogo } = await freshStore()
    const { result } = renderHook(() => useLogo(null))
    expect(result.current).toBeNull()
  })

  it('answers null for a slug this build has no logo for', async () => {
    const { loadLogos, useLogo } = await freshStore()
    await act(() => loadLogos())
    const { result } = renderHook(() => useLogo('notacompany'))
    expect(result.current).toBeNull()
  })

  it('tries again after the chunk failed to load', async () => {
    vi.resetModules()
    vi.doMock('./logos.ts', () => {
      throw new Error('chunk failed')
    })
    const { loadLogos, useLogo } = await import('./logoStore.ts')
    await expect(loadLogos()).resolves.toBeUndefined()
    const { result, rerender } = renderHook(() => useLogo('apple'))
    expect(result.current).toBeNull()
    // A second call starts a new load rather than reusing the failed one.
    vi.doUnmock('./logos.ts')
    await act(() => loadLogos())
    rerender()
    expect(result.current?.slug).toBe('apple')
  })
})
