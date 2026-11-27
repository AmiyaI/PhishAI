import { focusKeys } from './storage.ts'
import { bounded, freshShared, later, parseShared, type Shared } from './shared.ts'

/** The part of Web Locks the store uses (an exclusive lock by name, which a signal can cancel while it waits). */
export type LockLike = { request: <T>(name: string, options: { signal?: AbortSignal }, callback: () => T | Promise<T>) => Promise<T> }

/** What the store runs on: injected by tests, which pause and order the lock's grants and fail the storage. */
export type Env = {
  /** Web Locks. Null where the browser has none: the timer is then this tab's own. */
  locks: LockLike | null
  /** Storage shared by the learner's tabs (localStorage), or null when blocked. */
  local: Pick<Storage, 'getItem' | 'setItem'> | null
  /** Storage of this tab alone (sessionStorage), used when there are no locks. */
  session: Pick<Storage, 'getItem' | 'setItem'> | null
  now: () => number
  /** This tab, among the learner's tabs: a fresh value for each page load. */
  tab: string
}

function guarded<T>(read: () => T): T | null {
  try {
    return read()
  } catch {
    return null
  }
}

export function browserEnv(): Env {
  const tab = typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : `${String(Date.now())}-${String(Math.random())}`
  return {
    locks: guarded(() => (typeof navigator === 'undefined' ? null : ((navigator as Partial<Navigator>).locks ?? null))),
    local: guarded(() => window.localStorage),
    session: guarded(() => window.sessionStorage),
    now: () => Date.now(),
    tab,
  }
}

/** How often a refused write is tried again (ms), so storage that stays refused is not hammered. */
const RETRY_MS = 5000

/**
 * The learner's focus timer, as one stored value (shared.ts) that only changes inside one Web Lock.
 *
 * `transact` is the only thing that writes. Inside the lock it reads the stored value, applies a
 * pure transition, and writes the result, so two tabs' changes are applied one after the other, each
 * to the value the last left, and nothing is lost or applied twice. A tab does not guess what another
 * did: it asks, inside the lock.
 *
 * Where the browser has no Web Locks nothing is emulated: the timer is this tab's own, kept in this
 * tab's own storage (it survives a reload, and no other tab sees it), each tab rings for its own
 * timer, and the sound is always this tab's (`shared` is false, and the panel says so).
 *
 * Lifecycle: `dispose` (unmount, signing out, another account) cancels every request still waiting
 * for the lock, and a transaction already granted checks it is still wanted before it writes, so
 * nothing is written, or rung, after the learner has gone, and an entry the sign out removed is
 * not brought back.
 */
export function createFocusStore(owner: string, env: Env = browserEnv()) {
  const key = focusKeys(owner).state
  const shared = env.locks !== null
  const storage = shared ? env.local : env.session
  const lock = `phishai-focus:${key}`
  /** The value this page holds: the later of it and what storage holds is the truth (a refused write leaves this newer). */
  let memory: Shared | null = null
  let controller = new AbortController()
  let alive = true
  const wanted = (): boolean => alive
  /** Storage has held the value: if its entry is gone while storage reads, it was removed (signing out), and it stays gone. */
  let wasStored = false
  let saved = true
  let lastTry = 0

  const raw = (): { text: string | null; readable: boolean } => {
    try {
      return { text: storage?.getItem(key) ?? null, readable: storage !== null }
    } catch {
      return { text: null, readable: false }
    }
  }
  const readStored = (): Shared | null => {
    const { text } = raw()
    if (text === null) return null
    try {
      return parseShared(JSON.parse(text))
    } catch {
      return null
    }
  }
  const write = (value: Shared): boolean => {
    try {
      if (storage === null) return false
      storage.setItem(key, JSON.stringify(value))
      return true
    } catch {
      return false
    }
  }

  /** The value as it stands: the later of this page's and storage's, or a fresh one. */
  const read = (): Shared => {
    memory = later(readStored(), memory) ?? memory ?? freshShared(env.now())
    return memory
  }

  const run = <R extends { state: Shared }>(fn: (state: Shared, now: number) => R, write_: boolean): R | null => {
    if (!alive) return null
    const now = env.now()
    const { text, readable } = raw()
    const stored = readStored()
    // Removed since this page stored it (the sign out's cleanup): not brought back, and nothing more is done here.
    if (text === null && wasStored && readable) {
      alive = false
      return null
    }
    const base = later(stored, memory) ?? freshShared(now)
    const out = fn(base, now)
    const next = out.state === base ? base : bounded({ ...out.state, rev: base.rev + 1 }, now)
    memory = next
    if (write_ && (next !== base || stored === null || stored.rev < next.rev)) {
      saved = write(next)
      lastTry = now
      if (saved) wasStored = true
    }
    return { ...out, state: next }
  }

  return {
    shared,
    tab: env.tab,
    now: env.now,
    read,
    /** This page holds a value storage does not (a refused write): worth another try, at most every few seconds. */
    unsaved: (): boolean => {
      if (memory === null || saved) return false
      return env.now() - lastTry >= RETRY_MS
    },
    /** The last write took, or none was needed. */
    saved: (): boolean => saved,
    /** Whether the sound may come from this tab: the one pressed in last, or always where the timer is this tab's own. */
    owns: (): boolean => !shared || read().owner === env.tab,
    /**
     * Applies `fn` to the value inside the lock and stores the result; resolves to what `fn`
     * returned, with the stored state. Null when the store was disposed, or the entry was removed.
     */
    transact: async <R extends { state: Shared }>(fn: (state: Shared, now: number) => R): Promise<R | null> => {
      if (!alive) return null
      if (env.locks === null) return run(fn, true)
      try {
        return await env.locks.request(lock, { signal: controller.signal }, () => run(fn, true))
      } catch {
        if (controller.signal.aborted || !wanted()) return null
        // The browser refused the lock: this page keeps its own value for now and writes nothing.
        saved = false
        return run(fn, false)
      }
    },
    /** Takes the store back into use (React runs an effect, its cleanup and the effect again in development). */
    open: () => {
      if (alive && !controller.signal.aborted) return
      alive = true
      controller = new AbortController()
    },
    /** Cancels every waiting request; nothing more is written. */
    dispose: () => {
      alive = false
      controller.abort()
    },
  }
}

export type FocusStore = ReturnType<typeof createFocusStore>
