// The round just completed in this tab, so a reload can draw its summary again: the page asks
// the API for the completion once more, which returns the summary recorded when the round
// closed (api/openapi.yaml, completeRound: safe to retry). It is kept before the completion is
// sent, and kept when the request fails (a failure does not prove the server did not close the
// round), so a reload while the request is on its way, or after an uncertain failure, still
// finds the summary the server recorded. Only the round id is kept, in
// session storage (a reload keeps it, closing the tab drops it), per account. Whenever a
// session is read (also the first read after a reload) only the signed in account's entry is
// kept, and none once signed out (AuthProvider).
const PREFIX = 'phishai-last-round:'

function storage(): Storage | null {
  try {
    return window.sessionStorage
  } catch {
    return null
  }
}

export function rememberCompletedRound(userId: string, roundId: string): void {
  try {
    storage()?.setItem(`${PREFIX}${userId}`, roundId)
  } catch {
    // Storage full or blocked: the summary is just not redrawn after a reload.
  }
}

export function recallCompletedRound(userId: string): string | null {
  try {
    return storage()?.getItem(`${PREFIX}${userId}`) ?? null
  } catch {
    return null
  }
}

export function forgetCompletedRound(userId: string): void {
  try {
    storage()?.removeItem(`${PREFIX}${userId}`)
  } catch {
    // Nothing to forget.
  }
}

/** Drops every remembered round, and every celebration record, but those of `userId`: all of them when it is null (signed out). */
export function keepRememberedRoundOf(userId: string | null): void {
  keepCelebrationsOf(userId)
  try {
    const store = storage()
    if (!store) return
    const kept = userId === null ? null : `${PREFIX}${userId}`
    for (const key of Object.keys(store)) if (key.startsWith(PREFIX) && key !== kept) store.removeItem(key)
  } catch {
    // Nothing to forget.
  }
}

function deviceStorage(): Storage | null {
  try {
    return window.localStorage
  } catch {
    return null
  }
}

// Which page celebrates a round's completion: at most one, once, per account on this device.
//
// Completion is safe to repeat and the summary is the same every time (completeRound), so a
// response proves nothing about who closed the round. Any page that completed the round, or
// restored its summary after a reload, is only a candidate. The celebration is decided when its
// moment would start (the page settled and in view), by an atomic arbitration over a ledger of
// the round ids already celebrated on this device, kept per account in local storage (the
// newest LEDGER_LIMIT, so an old round can never celebrate again from a stale tab):
//
// - With the Web Locks API (every current browser), the ledger is read and written under one
//   exclusive lock for the account: the first page to ask records the round and celebrates;
//   every other page, tab or reload finds it recorded and shows the summary calmly.
// - Without locks, a claim is written with a random value and read back after a pause: only the
//   page whose value is still there, and found no record, celebrates. Two pages racing at once
//   both lose rather than both win.
// - A page that cannot record anything (storage blocked) cannot coordinate with other pages, so
//   it decides on its own facts alone and errs on the side of not celebrating twice: only a
//   round its own request closed in this page, never one restored, and, where locks work, only
//   while no other page holds that round's lock (held for this page's life). In the ordinary
//   single-tab case, a private window included, that still celebrates.
//
// A round closed from another device is not known here: that needs the API to say which
// request closed it (a tracked follow-up). A failed completion changes nothing here, since no
// page has celebrated it: whichever page shows its summary first may.
const LEDGER_PREFIX = 'phishai-celebrated:'
const CLAIM_PREFIX = 'phishai-celebration-claim:'
const LOCK_PREFIX = 'phishai-celebration:'
/** How many celebrated rounds the ledger keeps per account. */
export const LEDGER_LIMIT = 64
/** Without locks: how long a page waits before reading its claim back (ms). */
export const CLAIM_SETTLE_MS = 80

/** What this page decided, per account and round, so it never asks twice. */
const decided = new Map<string, boolean>()
/** The rounds this page's own completion request closed (not a restored summary). */
const ownCompletions = new Set<string>()

const keyOf = (userId: string, roundId: string) => `${userId}\n${roundId}`

function readLedger(store: Storage, userId: string): string[] {
  const raw = store.getItem(`${LEDGER_PREFIX}${userId}`)
  if (raw === null) return []
  try {
    const parsed: unknown = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed.filter((id): id is string => typeof id === 'string') : []
  } catch {
    return []
  }
}

/** Records the round as celebrated. Throws when storage refuses (full or blocked): the caller then cannot coordinate. */
function record(store: Storage, userId: string, roundId: string): void {
  const kept = readLedger(store, userId).filter((id) => id !== roundId)
  store.setItem(`${LEDGER_PREFIX}${userId}`, JSON.stringify([...kept, roundId].slice(-LEDGER_LIMIT)))
  if (!readLedger(store, userId).includes(roundId)) throw new Error('not recorded')
}

/** Local storage that takes a write, or null. */
function writableStorage(): Storage | null {
  const store = deviceStorage()
  if (!store) return null
  try {
    const probe = `${CLAIM_PREFIX}probe`
    store.setItem(probe, '1')
    store.removeItem(probe)
    return store
  } catch {
    return null
  }
}

function lockManager(): LockManager | null {
  const locks = (navigator as Partial<Navigator>).locks
  return locks && typeof locks.request === 'function' ? locks : null
}

const pause = (ms: number) =>
  new Promise<void>((resolve) => {
    setTimeout(resolve, ms)
  })

/** Without locks: a claim written and read back after a pause; only the page whose claim survived, and found no record, wins. */
async function claimByStorage(store: Storage, userId: string, roundId: string): Promise<boolean> {
  const claimKey = `${CLAIM_PREFIX}${userId}:${roundId}`
  if (readLedger(store, userId).includes(roundId) || store.getItem(claimKey) !== null) return false
  const mine = crypto.randomUUID()
  store.setItem(claimKey, mine)
  await pause(CLAIM_SETTLE_MS)
  try {
    if (store.getItem(claimKey) !== mine || readLedger(store, userId).includes(roundId)) return false
    record(store, userId, roundId)
    return true
  } finally {
    if (store.getItem(claimKey) === mine) store.removeItem(claimKey)
  }
}

/** Nothing can be recorded: only this page's own completion, and, where locks work, only while no other page holds the round. */
function decideAlone(userId: string, roundId: string, locks: LockManager | null): Promise<boolean> {
  if (!ownCompletions.has(keyOf(userId, roundId))) return Promise.resolve(false)
  if (!locks) return Promise.resolve(true)
  return new Promise((resolve) => {
    locks
      .request(`${LOCK_PREFIX}${userId}:${roundId}`, { ifAvailable: true }, (lock) => {
        resolve(lock !== null)
        // Held for this page's life: a second page asking about the same round finds it taken.
        return lock ? new Promise<void>(() => undefined) : undefined
      })
      .catch(() => {
        // Locks refused too (storage access denied): this page's own facts alone.
        resolve(true)
      })
  })
}

async function arbitrate(userId: string, roundId: string): Promise<boolean> {
  const store = writableStorage()
  const locks = lockManager()
  if (store && locks) {
    try {
      return await locks.request(`${LOCK_PREFIX}${userId}`, { mode: 'exclusive' }, () => {
        if (readLedger(store, userId).includes(roundId)) return false
        record(store, userId, roundId)
        return true
      })
    } catch {
      // Locks or storage refused in the middle: nothing could be recorded.
      return decideAlone(userId, roundId, null)
    }
  }
  if (store) {
    try {
      return await claimByStorage(store, userId, roundId)
    } catch {
      return decideAlone(userId, roundId, null)
    }
  }
  return decideAlone(userId, roundId, locks)
}

/** Before a completion is sent: remember the round, so a reload while the request is on its way, or after an uncertain failure, can read its summary back. */
export function prepareCompletion(userId: string, roundId: string): void {
  rememberCompletedRound(userId, roundId)
}

/** This page's own completion request closed the round (its answer arrived here). */
export function noteOwnCompletion(userId: string, roundId: string): void {
  ownCompletions.add(keyOf(userId, roundId))
}

/**
 * Whether this page may still celebrate the round, as far as it can tell at once: not decided
 * here already, not in the ledger, and, when nothing can be recorded, its own completion. A
 * candidate still has to win `consumeCelebration` when its moment starts.
 */
export function mayCelebrate(userId: string, roundId: string): boolean {
  if (decided.has(keyOf(userId, roundId))) return false
  const store = writableStorage()
  if (!store) return ownCompletions.has(keyOf(userId, roundId))
  try {
    return !readLedger(store, userId).includes(roundId)
  } catch {
    return false
  }
}

/**
 * The arbitration, when the round's celebration would start: true for exactly one page on this
 * device (this one, if it asked first), false for every other and for any later ask, here too.
 * Never rejects.
 */
export async function consumeCelebration(userId: string, roundId: string): Promise<boolean> {
  const key = keyOf(userId, roundId)
  if (decided.has(key)) return false
  // Decided here at once, so a second ask from this page, even while this one waits, loses.
  decided.set(key, false)
  const won = await arbitrate(userId, roundId).catch(() => false)
  decided.set(key, won)
  return won
}

/** Drops every celebration record but those of `userId`: all of them when it is null (signed out). */
function keepCelebrationsOf(userId: string | null): void {
  for (const key of [...decided.keys(), ...ownCompletions]) {
    if (userId === null || !key.startsWith(`${userId}\n`)) {
      decided.delete(key)
      ownCompletions.delete(key)
    }
  }
  try {
    const device = deviceStorage()
    if (!device) return
    for (const key of Object.keys(device)) {
      if (!key.startsWith(LEDGER_PREFIX) && !key.startsWith(CLAIM_PREFIX)) continue
      const owner = key.startsWith(LEDGER_PREFIX) ? key.slice(LEDGER_PREFIX.length) : key.slice(CLAIM_PREFIX.length).split(':')[0]
      if (userId === null || owner !== userId) device.removeItem(key)
    }
  } catch {
    // Nothing to forget.
  }
}

/** For tests: forget what this page decided, as a new page would. */
export function resetCelebrationsForTests(): void {
  decided.clear()
  ownCompletions.clear()
}
