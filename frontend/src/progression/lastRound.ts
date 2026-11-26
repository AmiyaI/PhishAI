// The round just completed in this tab, so a reload can draw its summary again: the page asks
// the API for the completion once more, which returns the summary recorded when the round
// closed (api/openapi.yaml, completeRound: safe to retry). It is kept before the completion is
// sent (claimCompletion), so a reload while the request is on its way still finds the summary
// the server recorded. Only the round id is kept, in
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

/** Drops every remembered round, and every celebration claim, but those of `userId`: all of them when it is null (signed out). */
export function keepRememberedRoundOf(userId: string | null): void {
  keepClaimsOf(userId)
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

// Which page may celebrate a round's completion. Completion is safe to repeat and the summary is
// the same every time (completeRound), so a response proves nothing about who closed the round.
// The page that asks first claims it, on this device, before its request is sent: the claim is
// kept in local storage, shared by every tab, with the id of the tab that made it (in that tab's
// session storage, which a reload keeps). Only that tab celebrates, once: the claim is marked
// played when its moment starts. Another tab completing the same round, a repeated request, or
// a reload after the moment played shows the summary calmly; a reload before it played (the
// response was lost on the way) celebrates once the summary is read back. Without storage the
// claim lives in this page only. A round closed from another device is not known here: that
// needs the API to say which request closed it (a tracked follow-up).
const CLAIM_PREFIX = 'phishai-round-celebration:'
const TAB_KEY = 'phishai-tab'

type Claim = { roundId: string; tab: string; played: boolean }

/** This page's claims, and its tab id, for when storage is blocked. */
const pageClaims = new Map<string, Claim>()
/** Accounts whose claim local storage refused to take (full): this page's own copy stands. */
const refused = new Set<string>()
let pageTab: string | null = null

/** The site is served over https (or localhost), where randomUUID always exists. */
function tabId(): string {
  try {
    const known = window.sessionStorage.getItem(TAB_KEY)
    if (known) return known
    const made = crypto.randomUUID()
    window.sessionStorage.setItem(TAB_KEY, made)
    return made
  } catch {
    // Session storage blocked: this page's own id.
    pageTab ??= crypto.randomUUID()
    return pageTab
  }
}

function isClaim(value: unknown): value is Claim {
  if (typeof value !== 'object' || value === null) return false
  const claim = value as Partial<Claim>
  return typeof claim.roundId === 'string' && typeof claim.tab === 'string' && typeof claim.played === 'boolean'
}

function readClaim(userId: string): Claim | null {
  try {
    const device = deviceStorage()
    if (!device) return pageClaims.get(userId) ?? null
    const raw = device.getItem(`${CLAIM_PREFIX}${userId}`)
    // Storage that refused this page's last write (full) holds an older claim: this page's own is the one.
    if (refused.has(userId)) return pageClaims.get(userId) ?? null
    if (raw === null) return null
    const parsed: unknown = JSON.parse(raw)
    return isClaim(parsed) ? parsed : null
  } catch {
    return pageClaims.get(userId) ?? null
  }
}

function writeClaim(userId: string, claim: Claim): void {
  pageClaims.set(userId, claim)
  try {
    deviceStorage()?.setItem(`${CLAIM_PREFIX}${userId}`, JSON.stringify(claim))
    refused.delete(userId)
  } catch {
    // This page keeps it.
    refused.add(userId)
  }
}

/**
 * Before a completion is sent: remember the round, so a reload while the request is on its way
 * can read its summary back, and claim its celebration for this tab unless another tab did first.
 */
export function claimCompletion(userId: string, roundId: string): void {
  rememberCompletedRound(userId, roundId)
  if (readClaim(userId)?.roundId === roundId) return
  writeClaim(userId, { roundId, tab: tabId(), played: false })
}

/** Whether this tab closed the round (it claimed it first) and its celebration has not played yet. */
export function celebratesHere(userId: string, roundId: string): boolean {
  const claim = readClaim(userId)
  return claim !== null && claim.roundId === roundId && claim.tab === tabId() && !claim.played
}

/** The completion failed: this tab's claim goes, so a retry here or in another tab may celebrate (nobody saw it). */
export function releaseCompletion(userId: string, roundId: string): void {
  const claim = readClaim(userId)
  if (claim?.roundId !== roundId || claim.tab !== tabId() || claim.played) return
  pageClaims.delete(userId)
  refused.delete(userId)
  try {
    deviceStorage()?.removeItem(`${CLAIM_PREFIX}${userId}`)
  } catch {
    // Nothing to release.
  }
}

/** The round's celebration started: never again, in any tab. */
export function markCelebrated(userId: string, roundId: string): void {
  const claim = readClaim(userId)
  if (claim?.roundId === roundId && !claim.played) writeClaim(userId, { ...claim, played: true })
}

/** Drops every claim but the one of `userId`: all of them when it is null (signed out). */
function keepClaimsOf(userId: string | null): void {
  for (const key of pageClaims.keys()) if (key !== userId) pageClaims.delete(key)
  for (const key of refused) if (key !== userId) refused.delete(key)
  try {
    const device = deviceStorage()
    if (!device) return
    const kept = userId === null ? null : `${CLAIM_PREFIX}${userId}`
    for (const key of Object.keys(device)) if (key.startsWith(CLAIM_PREFIX) && key !== kept) device.removeItem(key)
  } catch {
    // Nothing to forget.
  }
}
