import type { Location } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ENTRY_NAME, forgetEntryName, scrollKey } from './scrollKey.ts'

const at = (key: string): Location => ({ pathname: '/privacy', search: '', hash: '', state: null, key, unstable_mask: undefined }) as unknown as Location

afterEach(() => {
  vi.restoreAllMocks()
  forgetEntryName()
  window.history.replaceState(null, '')
})

describe('scrollKey', () => {
  it('keeps the key of an entry made by navigating inside the app', () => {
    window.history.replaceState({ idx: 3 }, '')
    expect(scrollKey(at('abc123'))).toBe('abc123')
    // Nothing is written for an entry that has a key of its own.
    expect(window.history.state).toEqual({ idx: 3 })
  })

  it('names the entry a document was loaded at, in its history state, beside what the router keeps there', () => {
    window.history.replaceState({ idx: 0, usr: null }, '')
    const name = scrollKey(at('default'))
    expect(name).toMatch(/^entry:\d/)
    expect(window.history.state).toEqual({ idx: 0, usr: null, [ENTRY_NAME]: name })
    // The same name every time it is asked for, written once.
    const write = vi.spyOn(window.history, 'replaceState')
    expect(scrollKey(at('default'))).toBe(name)
    expect(write).not.toHaveBeenCalled()
  })

  it('finds the name again after a reload or a return: the document is new, the entry and its state are not', () => {
    window.history.replaceState({ idx: 0, [ENTRY_NAME]: 'entry:earlier' }, '')
    const write = vi.spyOn(window.history, 'replaceState')
    expect(scrollKey(at('default'))).toBe('entry:earlier')
    expect(write).not.toHaveBeenCalled()
  })

  it('gives a page opened by its address a name no earlier page had', () => {
    window.history.replaceState({ idx: 0, [ENTRY_NAME]: 'entry:earlier' }, '')
    expect(scrollKey(at('default'))).toBe('entry:earlier')
    // The next document in the tab, opened by its address: a new entry, with no state.
    forgetEntryName()
    window.history.replaceState(null, '')
    expect(scrollKey(at('default'))).not.toBe('entry:earlier')
  })

  it('names the entry for this document alone when the history cannot be written, and does not throw', () => {
    window.history.replaceState(null, '')
    vi.spyOn(window.history, 'replaceState').mockImplementation(() => {
      throw new DOMException('The operation is insecure.', 'SecurityError')
    })
    const name = scrollKey(at('default'))
    expect(name).toMatch(/^entry:\d/)
    expect(scrollKey(at('default'))).toBe(name)
  })

  it('writes an object where the state held something else', () => {
    window.history.replaceState('a string', '')
    const name = scrollKey(at('default'))
    expect(window.history.state).toEqual({ [ENTRY_NAME]: name })
  })
})
