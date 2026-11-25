// The round just completed in this tab, so a reload can draw its summary again: the page asks
// the API for the completion once more, which returns the summary recorded when the round
// closed (api/openapi.yaml, completeRound: safe to retry). Only the round id is kept, in
// session storage (a reload keeps it, closing the tab drops it), per account, and all of it
// is dropped when the account changes or the session ends (AuthProvider).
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

/** Every account's remembered round: for a sign out or an account switch. */
export function forgetAllCompletedRounds(): void {
  try {
    const store = storage()
    if (!store) return
    for (const key of Object.keys(store)) if (key.startsWith(PREFIX)) store.removeItem(key)
  } catch {
    // Nothing to forget.
  }
}
