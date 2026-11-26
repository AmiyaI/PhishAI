import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const ANA = 'sub-ana'
const BOB = 'sub-bob'

type LastRound = typeof import('./lastRound.ts')

/**
 * A page of the site: its own copy of the module (what it decided, what its own requests
 * closed), sharing the device's local storage, its session storage as given (a duplicated tab
 * copies it) and the origin's locks, as tabs do.
 */
async function page(): Promise<LastRound> {
  vi.resetModules()
  return import('./lastRound.ts')
}

/**
 * The Web Locks API as a browser keeps it for an origin, shared by every page: an exclusive
 * request waits its turn; `ifAvailable` gets null while the name is held.
 */
function fakeLocks() {
  const queue = new Map<string, Promise<void>>()
  const held = new Set<string>()
  type Callback = (lock: { name: string } | null) => unknown
  const request = async (name: string, optionsOrCallback: LockOptions | Callback, maybeCallback?: Callback) => {
    const options = typeof optionsOrCallback === 'function' ? {} : optionsOrCallback
    const callback = typeof optionsOrCallback === 'function' ? optionsOrCallback : maybeCallback
    if (!callback) throw new TypeError('No callback')
    if (options.ifAvailable) {
      if (held.has(name)) return callback(null)
      held.add(name)
      try {
        return await callback({ name })
      } finally {
        held.delete(name)
      }
    }
    const before = queue.get(name) ?? Promise.resolve()
    let release: () => void = () => undefined
    const mine = new Promise<void>((resolve) => {
      release = resolve
    })
    queue.set(
      name,
      before.then(() => mine),
    )
    await before
    held.add(name)
    try {
      return await callback({ name })
    } finally {
      held.delete(name)
      release()
    }
  }
  return { request, query: () => Promise.resolve({ held: [], pending: [] }) }
}

function withLocks() {
  Object.defineProperty(navigator, 'locks', { configurable: true, value: fakeLocks() })
}

function blockStorage() {
  for (const method of ['getItem', 'setItem', 'removeItem'] as const) {
    vi.spyOn(Storage.prototype, method).mockImplementation(() => {
      throw new Error('blocked')
    })
  }
}

beforeEach(() => {
  withLocks()
})

afterEach(() => {
  vi.restoreAllMocks()
  Reflect.deleteProperty(navigator, 'locks')
})

describe('who celebrates a completed round', () => {
  it('in the ordinary single tab: the page that completed the round celebrates it once, and never again after a reload', async () => {
    const tab = await page()
    tab.prepareCompletion(ANA, 'round-1')
    expect(tab.recallCompletedRound(ANA)).toBe('round-1')
    tab.noteOwnCompletion(ANA, 'round-1')
    expect(tab.mayCelebrate(ANA, 'round-1')).toBe(true)
    expect(await tab.consumeCelebration(ANA, 'round-1')).toBe(true)
    // Asked again (the summary mounted again): never twice.
    expect(tab.mayCelebrate(ANA, 'round-1')).toBe(false)
    expect(await tab.consumeCelebration(ANA, 'round-1')).toBe(false)
    const reloaded = await page()
    expect(reloaded.mayCelebrate(ANA, 'round-1')).toBe(false)
    expect(await reloaded.consumeCelebration(ANA, 'round-1')).toBe(false)
  })

  it('celebrates a summary restored after a reload that came before the completion’s answer, once', async () => {
    const tab = await page()
    tab.prepareCompletion(ANA, 'round-1')
    const reloaded = await page()
    // Restored, not completed by this page: still a candidate, since no page celebrated it.
    expect(reloaded.mayCelebrate(ANA, 'round-1')).toBe(true)
    expect(await reloaded.consumeCelebration(ANA, 'round-1')).toBe(true)
    expect(await (await page()).consumeCelebration(ANA, 'round-1')).toBe(false)
  })

  it('lets exactly one of two pages celebrate when both ask at once, a duplicated tab included (it shares the session storage) (Codex’s review of #32)', async () => {
    const first = await page()
    first.noteOwnCompletion(ANA, 'round-1')
    // A duplicated tab: the same session storage, so the same remembered round and anything else the first kept there.
    const duplicate = await page()
    duplicate.noteOwnCompletion(ANA, 'round-1')
    const decisions = await Promise.all([first.consumeCelebration(ANA, 'round-1'), duplicate.consumeCelebration(ANA, 'round-1')])
    expect(decisions.filter(Boolean)).toHaveLength(1)
  })

  it('never lets an older round celebrate again after a newer one, from a stale tab (Codex’s review of #32)', async () => {
    const a = await page()
    a.noteOwnCompletion(ANA, 'round-1')
    expect(await a.consumeCelebration(ANA, 'round-1')).toBe(true)
    a.noteOwnCompletion(ANA, 'round-2')
    expect(await a.consumeCelebration(ANA, 'round-2')).toBe(true)
    // Tab B still shows round 1's "See your results", and completes it now (safe to repeat).
    const b = await page()
    b.noteOwnCompletion(ANA, 'round-1')
    expect(b.mayCelebrate(ANA, 'round-1')).toBe(false)
    expect(await b.consumeCelebration(ANA, 'round-1')).toBe(false)
  })

  it('keeps the newest celebrated rounds, a bounded list', async () => {
    const tab = await page()
    for (let index = 0; index < tab.LEDGER_LIMIT + 5; index++) expect(await tab.consumeCelebration(ANA, `round-${String(index)}`)).toBe(true)
    const stored = JSON.parse(window.localStorage.getItem(`phishai-celebrated:${ANA}`) ?? '[]') as string[]
    expect(stored).toHaveLength(tab.LEDGER_LIMIT)
    expect(stored.at(-1)).toBe(`round-${String(tab.LEDGER_LIMIT + 4)}`)
    // The newest are all still refused to any other page.
    const other = await page()
    expect(await other.consumeCelebration(ANA, `round-${String(tab.LEDGER_LIMIT + 4)}`)).toBe(false)
  })

  it('without locks, still lets at most one of two pages racing at once celebrate, through a claim read back after a pause', async () => {
    Reflect.deleteProperty(navigator, 'locks')
    const first = await page()
    const second = await page()
    const decisions = await Promise.all([first.consumeCelebration(ANA, 'round-1'), second.consumeCelebration(ANA, 'round-1')])
    expect(decisions.filter(Boolean).length).toBeLessThanOrEqual(1)
    // And a page asking afterwards finds the round recorded, or (both lost) claimable once.
    const later = await page()
    const third = await later.consumeCelebration(ANA, 'round-1')
    expect([...decisions, third].filter(Boolean)).toHaveLength(1)
    // No claim is left behind.
    expect(Object.keys(window.localStorage).filter((key) => key.startsWith('phishai-celebration-claim:'))).toEqual([])
  })

  it('with storage blocked, celebrates only a round this page’s own request closed, and only one page of several, where locks work (Codex’s review of #32)', async () => {
    blockStorage()
    const first = await page()
    const second = await page()
    // The ordinary private-window case: a single tab still celebrates its own completion.
    first.noteOwnCompletion(ANA, 'round-1')
    second.noteOwnCompletion(ANA, 'round-1')
    expect(first.mayCelebrate(ANA, 'round-1')).toBe(true)
    const decisions = await Promise.all([first.consumeCelebration(ANA, 'round-1'), second.consumeCelebration(ANA, 'round-1')])
    expect(decisions.filter(Boolean)).toHaveLength(1)
    // A summary it did not complete itself (restored, or completed elsewhere) is never celebrated.
    const third = await page()
    expect(third.mayCelebrate(ANA, 'round-1')).toBe(false)
    expect(await third.consumeCelebration(ANA, 'round-1')).toBe(false)
  })

  it('with storage blocked and no locks, still celebrates the ordinary single tab’s own completion, once, and nothing it did not close', async () => {
    blockStorage()
    Reflect.deleteProperty(navigator, 'locks')
    const tab = await page()
    tab.noteOwnCompletion(ANA, 'round-1')
    expect(await tab.consumeCelebration(ANA, 'round-1')).toBe(true)
    expect(await tab.consumeCelebration(ANA, 'round-1')).toBe(false)
    expect(await tab.consumeCelebration(ANA, 'round-2')).toBe(false)
  })

  it('falls back to deciding alone when storage refuses the write (full), never celebrating a round it did not close', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    const tab = await page()
    expect(await tab.consumeCelebration(ANA, 'round-4')).toBe(false)
    tab.noteOwnCompletion(ANA, 'round-5')
    expect(await tab.consumeCelebration(ANA, 'round-5')).toBe(true)
  })

  it('keeps the remembered round when a completion fails, so the summary and its celebration survive a retry or a reload (Codex’s review of #32)', async () => {
    const tab = await page()
    tab.prepareCompletion(ANA, 'round-1')
    // The request failed: nothing is released, and no page has celebrated it.
    expect(tab.recallCompletedRound(ANA)).toBe('round-1')
    const reloaded = await page()
    expect(reloaded.mayCelebrate(ANA, 'round-1')).toBe(true)
  })

  it('ignores a ledger it cannot read', async () => {
    window.localStorage.setItem(`phishai-celebrated:${ANA}`, '{not json')
    const tab = await page()
    expect(await tab.consumeCelebration(ANA, 'round-1')).toBe(true)
  })

  it('keeps only the signed in account’s records, and none once signed out', async () => {
    const tab = await page()
    await tab.consumeCelebration(ANA, 'round-1')
    await tab.consumeCelebration(BOB, 'round-2')
    tab.keepRememberedRoundOf(BOB)
    expect(Object.keys(window.localStorage).filter((key) => key.includes(ANA))).toEqual([])
    expect(Object.keys(window.localStorage).filter((key) => key.includes(BOB))).toHaveLength(1)
    tab.keepRememberedRoundOf(null)
    expect(Object.keys(window.localStorage).filter((key) => key.startsWith('phishai-celebrat'))).toEqual([])
  })
})
