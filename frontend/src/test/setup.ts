import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterAll, afterEach, beforeAll } from 'vitest'
import { loadLogos } from '../scenario/brand/logoStore.ts'
import { server } from './server.ts'

// The site loads company logos in their own chunk on first use; tests start with them
// loaded, so a render draws every logo at once (logoStore.test.ts covers the loading).
await loadLogos()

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
})

afterAll(() => {
  server.close()
})
