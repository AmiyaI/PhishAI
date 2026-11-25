/**
 * The one time note that progress starts fresh with rounds. The site cannot tell whether a
 * learner used the old single scenario trainer without calling its retired endpoint, so the
 * note is worded for anyone and shown once per browser.
 */
const KEY = 'phishai-rounds-note'

export function readNoteSeen(): boolean {
  try {
    return window.localStorage.getItem(KEY) === 'seen'
  } catch {
    // Storage can be blocked; the note then shows on each visit until dismissed.
    return false
  }
}

export function storeNoteSeen(): void {
  try {
    window.localStorage.setItem(KEY, 'seen')
  } catch {
    // The note still hides for this visit.
  }
}
