import { describe, expect, it, vi } from 'vitest'
import { CHUNK_RELOAD_KEY, installChunkReload } from './chunkReload.ts'

function setup(storage?: Pick<Storage, 'getItem' | 'setItem'>) {
  const target = new EventTarget()
  const reload = vi.fn()
  installChunkReload({ target, storage, reload })
  const fire = () => {
    const event = new Event('vite:preloadError', { cancelable: true })
    target.dispatchEvent(event)
    return event
  }
  return { fire, reload }
}

function memory(initial: Record<string, string> = {}) {
  const map = new Map(Object.entries(initial))
  return { getItem: (k: string) => map.get(k) ?? null, setItem: (k: string, v: string) => void map.set(k, v) }
}

describe('installChunkReload', () => {
  it('reloads once, and not again for the same tab session', () => {
    const { fire, reload } = setup(memory())
    const first = fire()
    expect(reload).toHaveBeenCalledTimes(1)
    expect(first.defaultPrevented).toBe(true)
    const second = fire()
    expect(reload).toHaveBeenCalledTimes(1)
    expect(second.defaultPrevented).toBe(false)
  })

  it('does not reload when this tab already did', () => {
    const { fire, reload } = setup(memory({ [CHUNK_RELOAD_KEY]: '1' }))
    fire()
    expect(reload).not.toHaveBeenCalled()
  })

  it('never reloads by itself without usable storage', () => {
    const broken = { getItem: () => { throw new Error('denied') }, setItem: () => undefined }
    const { fire, reload } = setup(broken)
    expect(fire().defaultPrevented).toBe(false)
    expect(reload).not.toHaveBeenCalled()
  })
})
