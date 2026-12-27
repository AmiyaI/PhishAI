import { beforeEach, describe, expect, it, vi } from 'vitest'
import { forgetInvitation, invitationUrl, pendingInvitation, rememberInvitation } from './invitationLink.ts'

const TOKEN = `${'a1'.repeat(16)}${'B_-9'.repeat(10)}xyz`

function opened(address: string) {
  const url = new URL(address, 'https://phishai.test')
  const replaceState = vi.fn()
  rememberInvitation({ location: url as unknown as Location, history: { state: { idx: 0 }, replaceState } as unknown as History })
  return replaceState
}

beforeEach(() => {
  forgetInvitation()
  window.sessionStorage.clear()
})

describe('an invitation link', () => {
  it('puts the secret after the #, which a browser never sends to a server', () => {
    const url = new URL(invitationUrl('https://phishai.test', TOKEN))
    expect(url.pathname + url.search).toBe('/app/join')
    expect(url.hash).toBe(`#${TOKEN}`)
  })

  it('is remembered for this tab and taken out of the address', () => {
    const replaceState = opened(invitationUrl('https://phishai.test', TOKEN))
    expect(replaceState).toHaveBeenCalledExactlyOnceWith({ idx: 0 }, '', '/app/join')
    expect(pendingInvitation()).toBe(TOKEN)
    expect(window.localStorage.length).toBe(0)
  })

  it('is forgotten when it was answered', () => {
    opened(invitationUrl('https://phishai.test', TOKEN))
    forgetInvitation()
    expect(pendingInvitation()).toBeNull()
    expect(window.sessionStorage.length).toBe(0)
  })

  it('leaves every other address alone', () => {
    for (const address of ['/app/team#people', '/#demo', '/app/join']) expect(opened(address)).not.toHaveBeenCalled()
    expect(pendingInvitation()).toBeNull()
  })

  it('takes a broken link for no link, and never falls back to an earlier one', () => {
    opened(invitationUrl('https://phishai.test', TOKEN))
    expect(opened('/app/join#cut-short')).toHaveBeenCalledOnce()
    expect(pendingInvitation()).toBeNull()
  })

  it('still works in a tab that refuses storage', () => {
    const refused = () => {
      throw new DOMException('blocked', 'SecurityError')
    }
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(refused)
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(refused)
    opened(invitationUrl('https://phishai.test', TOKEN))
    expect(pendingInvitation()).toBe(TOKEN)
    vi.restoreAllMocks()
  })
})
