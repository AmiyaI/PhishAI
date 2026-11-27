// Doubles for the focus timer's store (src/focus/store.ts): storage whose writes can be refused,
// a clock tests move, and a Web Lock manager whose grants a test orders. With them a test forces
// the interleavings two tabs can have, instead of running them one after the other.
import type { Env } from '../focus/store.ts'

export type FakeStorage = Pick<Storage, 'getItem' | 'setItem'> & {
  /** Refuse every write (quota), and/or every read (blocked). */
  failWrites: boolean
  failReads: boolean
  removeItem: (key: string) => void
  clear: () => void
  keys: () => string[]
  data: Map<string, string>
}

export function fakeStorage(): FakeStorage {
  const data = new Map<string, string>()
  const storage: FakeStorage = {
    failWrites: false,
    failReads: false,
    data,
    getItem: (key) => {
      if (storage.failReads) throw new DOMException('blocked', 'SecurityError')
      return data.get(key) ?? null
    },
    setItem: (key, value) => {
      if (storage.failWrites) throw new DOMException('full', 'QuotaExceededError')
      data.set(key, value)
    },
    removeItem: (key) => {
      data.delete(key)
    },
    clear: () => {
      data.clear()
    },
    keys: () => [...data.keys()],
  }
  return storage
}

type Waiting = { name: string; run: () => Promise<void>; abort: () => void }

/**
 * Web Locks as a browser has them: one holder at a time per name, the rest wait. With `held` set,
 * nothing is granted until the test grants it (`grant(index)`, from the queue in arrival order), so
 * a test decides which tab's transaction runs first, and what happens between a request and its grant.
 */
export class FakeLocks {
  held = false
  queue: Waiting[] = []
  busy = false

  request = <T>(name: string, options: { signal?: AbortSignal }, callback: () => T | Promise<T>): Promise<T> =>
    new Promise<T>((resolve, reject) => {
      const waiting: Waiting = {
        name,
        run: async () => {
          try {
            resolve(await callback())
          } catch (error) {
            reject(error instanceof Error ? error : new Error(String(error)))
          }
        },
        abort: () => {
          reject(new DOMException('The request was aborted.', 'AbortError'))
        },
      }
      options.signal?.addEventListener('abort', () => {
        const at = this.queue.indexOf(waiting)
        if (at >= 0) {
          this.queue.splice(at, 1)
          waiting.abort()
        }
      })
      this.queue.push(waiting)
      if (!this.held) void this.drain()
    })

  /** Grants the queued request at `index` (default: the first), and waits for it to finish. */
  async grant(index = 0): Promise<void> {
    const [waiting] = this.queue.splice(index, 1)
    if (waiting) await waiting.run()
  }

  /** Grants everything queued, in arrival order, and stops holding. */
  async release(): Promise<void> {
    this.held = false
    await this.drain()
  }

  private async drain(): Promise<void> {
    if (this.busy) return
    this.busy = true
    try {
      while (this.queue.length > 0 && !this.held) await this.grant(0)
    } finally {
      this.busy = false
    }
  }
}

export type Clock = { t: number }

/** An Env for one tab: the browser's shared pieces are passed in, so two tabs can share them. */
export function tabEnv(options: { tab: string; clock: Clock; locks: FakeLocks | null; local: FakeStorage; session?: FakeStorage }): Env {
  return {
    locks: options.locks,
    local: options.local,
    session: options.session ?? fakeStorage(),
    now: () => options.clock.t,
    tab: options.tab,
  }
}
