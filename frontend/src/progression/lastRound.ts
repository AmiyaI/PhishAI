// The round just completed in this tab, so a reload can draw its summary again: the page asks
// the API for the completion once more, which returns the summary recorded when the round
// closed (api/openapi.yaml, completeRound: safe to retry). Only the round id is kept, in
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

/** Drops every remembered round but the one of `userId`: all of them when it is null (signed out). */
export function keepRememberedRoundOf(userId: string | null): void {
  try {
    const store = storage()
    if (!store) return
    const kept = userId === null ? null : `${PREFIX}${userId}`
    for (const key of Object.keys(store)) if (key.startsWith(PREFIX) && key !== kept) store.removeItem(key)
  } catch {
    // Nothing to forget.
  }
}
