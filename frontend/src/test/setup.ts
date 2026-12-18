import '@testing-library/jest-dom/vitest'
import { notifyManager } from '@tanstack/react-query'
import { cleanup } from '@testing-library/react'
import { afterAll, afterEach, beforeAll } from 'vitest'
import { loadLogos } from '../scenario/brand/logoStore.ts'
import { forgetStorageProbe } from '../reward/sound/soundStore.ts'
import { installStyleSheetForTests } from '../site/styleClass.ts'
import { server } from './server.ts'

// The site loads company logos in their own chunk on first use; tests start with them
// loaded, so a render draws every logo at once (logoStore.test.ts covers the loading).
await loadLogos()

// Tests have no stylesheet files: the per element styles of public pages (styleClass.ts) go into one of their own.
installStyleSheetForTests(document.head.appendChild(document.createElement('style')).sheet)

// jsdom has the dialog element but not its modal methods. The site uses the browser's own modal
// dialog (the achievement detail); here showModal and close only set and clear `open` and send
// the close event, which is all the components rely on. The real behaviour (focus kept inside,
// the page behind inert, Escape) is tested in a browser by e2e/badges.spec.ts.
if (typeof HTMLDialogElement !== 'undefined' && typeof HTMLDialogElement.prototype.showModal !== 'function') {
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    if (!this.open) return
    this.open = false
    this.dispatchEvent(new Event('close'))
  }
}

beforeAll(() => {
  server.listen({ onUnhandledFrame: 'error' })
})

afterEach(() => {
  cleanup()
  // Each test is a fresh page for focus ownership (focusHandoff.ts): what the last one did is behind a new action.
  const fresh = document.createElement('button')
  document.body.append(fresh)
  fresh.click()
  fresh.remove()
  server.resetHandlers()
  window.localStorage.clear()
  window.sessionStorage.clear()
  forgetStorageProbe()
})

// The clock as it is before any test replaces it with a fake one.
const laterForReal = globalThis.setTimeout

// The query library hands its notifications to React from a timer. One that fired after a file's window was taken away threw
// "window is not defined" from React, which fails the whole run with every test passing (firstVisit.test.tsx in CI,
// 2026-12-09). The timers are counted here, scheduled as the library schedules them, so a file can wait until none is left.
let notifying = 0
notifyManager.setScheduler((callback) => {
  notifying += 1
  setTimeout(() => {
    try {
      callback()
    } finally {
      notifying -= 1
    }
  }, 0)
})

/** How long a file waits for its last notifications: far longer than a turn of the clock, far shorter than a test. */
const NOTIFICATIONS_LIMIT_MS = 500

afterAll(async () => {
  // What the last test left queued runs now, while there is still a document: until none is left (one may queue another), and one
  // turn more for what React does with it. A test that left a fake clock in place never runs its own, which then cannot throw:
  // the limit ends the wait.
  const started = Date.now()
  do {
    await new Promise<void>((resolve) => {
      laterForReal(resolve, 0)
    })
  } while (notifying > 0 && Date.now() - started < NOTIFICATIONS_LIMIT_MS)
  server.close()
})
