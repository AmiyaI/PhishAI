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
  it('starts loading, loads the logos when a slug is asked for, then has its path', async () => {
    const { useLogoPath } = await freshStore()
    const { result } = renderHook(() => useLogoPath('paypal'))
    expect(result.current).toEqual({ status: 'loading' })
    await waitFor(() => {
      expect(result.current.status).toBe('ready')
    })
  })

  it('loads nothing for a company without a logo', async () => {
    const { useLogoPath } = await freshStore()
    const { result } = renderHook(() => useLogoPath(null))
    expect(result.current).toEqual({ status: 'missing' })
  })

  it('answers missing for a slug this build has no logo for', async () => {
    const { loadLogos, useLogoPath } = await freshStore()
    await act(() => loadLogos())
    const { result } = renderHook(() => useLogoPath('notacompany'))
    expect(result.current).toEqual({ status: 'missing' })
  })

  it('answers missing after the chunk failed to load, and tries again for the next scenario', async () => {
    vi.resetModules()
    vi.doMock('./logos.ts', () => {
      throw new Error('chunk failed')
    })
    const { loadLogos, useLogoPath } = await import('./logoStore.ts')
    await expect(loadLogos()).resolves.toBeUndefined()
    const first = renderHook(() => useLogoPath('apple'))
    // Mounting retries once; while the mock keeps failing it ends missing.
    await waitFor(() => {
      expect(first.result.current).toEqual({ status: 'missing' })
    })
    first.unmount()
    // The next scenario that needs a logo starts a new load rather than reusing the failed one.
    vi.doUnmock('./logos.ts')
    const next = renderHook(() => useLogoPath('apple'))
    await waitFor(() => {
      expect(next.result.current.status).toBe('ready')
    })
  })
})
