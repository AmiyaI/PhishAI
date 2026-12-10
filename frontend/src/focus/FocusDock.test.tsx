import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createFakeAuth, TEST_USER } from '../test/fakeAuth.ts'
import { keepSoundSettingsOf } from '../reward/sound/soundStore.ts'
import { renderApp } from '../test/render.tsx'
import { focusKeys } from './storage.ts'
import { titled } from './useFocusTitle.ts'

const keys = focusKeys(TEST_USER.userId)

afterEach(() => {
  vi.useRealTimers()
})

async function openTimer(path = '/app/analyze') {
  renderApp(path, { auth: createFakeAuth({ signedIn: true }) })
  const nav = await screen.findByRole('navigation', { name: 'App' })
  const dock = await within(nav).findByRole('button', { name: /^Focus timer/ })
  const user = userEvent.setup()
  await user.click(dock)
  const panel = await screen.findByRole('region', { name: 'Focus timer' })
  return { user, nav, dock, panel }
}

describe('the focus timer in the header', () => {
  it('is a quiet control in the bar of every signed in page, closed until pressed, and not on public pages', async () => {
    renderApp('/app/analyze', { auth: createFakeAuth({ signedIn: true }) })
    const nav = await screen.findByRole('navigation', { name: 'App' })
    const dock = await within(nav).findByRole('button', { name: /^Focus timer, Focus ready, 25:00$/ })
    expect(dock).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('region', { name: 'Focus timer' })).toBeNull()
  })

  it('is not in the public header', async () => {
    renderApp('/', { auth: createFakeAuth() })
    await screen.findByRole('navigation', { name: 'Main' })
    expect(screen.queryByRole('button', { name: /^Focus timer/ })).toBeNull()
  })

  it('opens a plain region, never a dialog, and takes nothing from the page', async () => {
    const { dock, panel } = await openTimer()
    expect(dock).toHaveAttribute('aria-expanded', 'true')
    expect(dock).toHaveAttribute('aria-controls', panel.id)
    expect(screen.queryByRole('dialog', { name: 'Focus timer' })).toBeNull()
    expect(screen.getByRole('main').closest('[inert]')).toBeNull()
    expect(within(panel).getByRole('timer', { name: 'Time left' })).toHaveTextContent('25:00')
    expect(within(panel).getByText('Focus block', { selector: 'p' })).toBeInTheDocument()
    expect(within(panel).getByText('Block 1 of 4')).toBeInTheDocument()
  })

  it('closes on Escape and gives focus back to its control, and on a press outside', async () => {
    const { user, dock, panel } = await openTimer()
    await user.keyboard('{Escape}')
    expect(panel).not.toBeInTheDocument()
    expect(dock).toHaveFocus()
    await user.click(dock)
    const again = await screen.findByRole('region', { name: 'Focus timer' })
    await user.click(screen.getByRole('main'))
    expect(again).not.toBeInTheDocument()
  })

  it('starts, shows the time in the bar and the tab title, pauses and resumes', async () => {
    const { user, dock, panel } = await openTimer()
    await user.click(within(panel).getByRole('button', { name: 'Start' }))
    await waitFor(() => {
      expect(dock).toHaveAccessibleName(/^Focus timer, Focus, \d\d:\d\d left$/)
    })
    expect(dock).toHaveAttribute('data-focus-dock', 'running')
    await waitFor(() => {
      expect(document.title).toMatch(/^\d\d:\d\d Focus · /)
    })
    await user.click(within(panel).getByRole('button', { name: 'Pause' }))
    expect(dock).toHaveAccessibleName(/^Focus timer, Focus paused, \d\d:\d\d left$/)
    await waitFor(() => {
      expect(document.title).toMatch(/^\d\d:\d\d Focus \(paused\) · /)
    })
    await user.click(within(panel).getByRole('button', { name: 'Resume' }))
    expect(dock).toHaveAttribute('data-focus-dock', 'running')
    await user.click(within(panel).getByRole('button', { name: 'Reset the timer to the first focus block' }))
    expect(dock).toHaveAccessibleName(/^Focus timer, Focus ready, 25:00$/)
    await waitFor(() => {
      expect(document.title).not.toMatch(/^\d\d:\d\d/)
    })
  })

  it('keeps going across pages and keeps the tab title on whichever page it is', async () => {
    const { user, panel, nav } = await openTimer()
    await user.click(within(panel).getByRole('button', { name: 'Start' }))
    await user.click(within(nav).getByRole('link', { name: 'Progress' }))
    await screen.findByRole('heading', { level: 1, name: 'Progress' })
    await waitFor(() => {
      expect(document.title).toMatch(/^\d\d:\d\d Focus · Progress · PhishAI$/)
    })
  })

  it('never takes focus or announces by itself while it runs, and names its controls and state', async () => {
    const { user, panel } = await openTimer()
    await user.click(within(panel).getByRole('button', { name: 'Start' }))
    const region = document.querySelector('[data-focus-status]')
    expect(region).toHaveAttribute('aria-live', 'polite')
    expect(region).toHaveTextContent('')
    expect(within(panel).getByRole('button', { name: 'Skip to the next phase' })).toBeInTheDocument()
    // On by default (the owner's decision of 2026-12-10).
    const sound = within(panel).getByRole('switch', { name: 'Focus sound' })
    expect(sound).toHaveAttribute('aria-checked', 'true')
  })

  it('says where skip leads, through the live region', async () => {
    const { user, panel } = await openTimer()
    await user.click(within(panel).getByRole('button', { name: 'Skip to the next phase' }))
    await waitFor(() => {
      expect(document.querySelector('[data-focus-status]')).toHaveTextContent('Short break is ready, 5 minutes.')
    })
    expect(within(panel).getByText('Short break', { selector: 'p' })).toBeInTheDocument()
  })

  it('takes lengths within bounds and says the bounds when they are missed', async () => {
    const { user, panel } = await openTimer()
    await user.click(within(panel).getByText('Lengths'))
    const focus = within(panel).getByLabelText('Focus')
    await user.clear(focus)
    await user.type(focus, '3')
    expect(focus).toHaveAttribute('aria-invalid', 'true')
    expect(within(panel).getByText('Use 5 to 90.')).toBeInTheDocument()
    await user.tab()
    // Not accepted: it goes back to what it was.
    expect(focus).toHaveValue(25)
    await user.clear(focus)
    await user.type(focus, '50')
    await user.tab()
    expect(within(panel).getByRole('timer', { name: 'Time left' })).toHaveTextContent('50:00')
    expect(window.localStorage.getItem(keys.length.focus)).toBe('50')
    expect(window.localStorage.getItem(keys.length.short)).toBeNull()
  })

  it('keeps a length being edited when another tab stores one meanwhile, and takes the stored value once it is not being edited', async () => {
    const { user, panel } = await openTimer()
    await user.click(within(panel).getByText('Lengths'))
    const focus = within(panel).getByLabelText('Focus')
    await user.clear(focus)
    await user.type(focus, '45')
    // Another tab stores 35; this tab looks again while the draft is still in the field.
    window.localStorage.setItem(keys.length.focus, '35')
    act(() => {
      window.dispatchEvent(new Event('focus'))
    })
    expect(focus).toHaveValue(45)
    // A field not being edited follows what is stored.
    const short = within(panel).getByLabelText('Short break')
    window.localStorage.setItem(keys.length.short, '7')
    act(() => {
      window.dispatchEvent(new Event('focus'))
    })
    await waitFor(() => {
      expect(short).toHaveValue(7)
    })
    // Leaving the field commits the draft the learner typed.
    await user.tab()
    expect(window.localStorage.getItem(keys.length.focus)).toBe('45')
    expect(focus).toHaveValue(45)
  })

  it('takes a length stored elsewhere into a field that is not being edited', async () => {
    const { user, panel } = await openTimer()
    await user.click(within(panel).getByText('Lengths'))
    const focus = within(panel).getByLabelText('Focus')
    window.localStorage.setItem(keys.length.focus, '35')
    act(() => {
      window.dispatchEvent(new Event('focus'))
    })
    await waitFor(() => {
      expect(focus).toHaveValue(35)
    })
  })

  it('has its sound on by default, keeps an off per learner, and says when it could not', async () => {
    const { user, panel } = await openTimer()
    // Nothing stored: on by default.
    expect(window.localStorage.getItem(keys.ambient)).toBeNull()
    const sound = within(panel).getByRole('switch', { name: 'Focus sound' })
    expect(sound).toHaveAttribute('aria-checked', 'true')
    expect(within(panel).getByRole('radio', { name: 'Brown noise' })).toBeChecked()
    await user.click(within(panel).getByRole('radio', { name: 'Soft rain' }))
    expect(window.localStorage.getItem(keys.kind)).toBe('rain')
    const volume = within(panel).getByRole('slider', { name: /Volume/ })
    expect(volume).toHaveAttribute('aria-valuetext', '60 percent')
    await user.click(sound)
    expect(sound).toHaveAttribute('aria-checked', 'false')
    // The off is a value of its own, not an absence.
    expect(window.localStorage.getItem(keys.ambient)).toBe('off')
    await user.click(sound)
    expect(window.localStorage.getItem(keys.ambient)).toBe('on')
  })

  it('stays off in this page, with a plain line, when an off cannot be saved', async () => {
    const { user, panel } = await openTimer()
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    const sound = within(panel).getByRole('switch', { name: 'Focus sound' })
    await user.click(sound)
    expect(sound).toHaveAttribute('aria-checked', 'false')
    expect(within(panel).getByText('This browser could not save that the focus sound is off, so it is off in this page only.')).toBeInTheDocument()
  })

  it('follows a turn off made in another tab', async () => {
    const { panel } = await openTimer()
    const sound = within(panel).getByRole('switch', { name: 'Focus sound' })
    expect(sound).toHaveAttribute('aria-checked', 'true')
    window.localStorage.setItem(keys.ambient, 'off')
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: keys.ambient }))
    })
    await waitFor(() => {
      expect(sound).toHaveAttribute('aria-checked', 'false')
    })
  })

  it('says plainly that this timer runs in this tab, and keeps it in this tab’s storage only', async () => {
    const { user, panel } = await openTimer()
    expect(within(panel).getByText(/This timer runs in this tab\./)).toBeInTheDocument()
    await user.click(within(panel).getByRole('button', { name: 'Start' }))
    expect(window.sessionStorage.getItem(keys.timer)).not.toBeNull()
    expect(window.localStorage.getItem(keys.timer)).toBeNull()
  })

  it('names, for the length fields, what a new length does: now for a phase not started, the next phase otherwise', async () => {
    const { user, panel } = await openTimer()
    await user.click(within(panel).getByText('Lengths'))
    expect(within(panel).getByText(/takes effect now for a phase that has not started, and from the next phase for one that has/)).toBeInTheDocument()
  })

  it('says why a length was not kept, beside the field, and keeps the bounds', async () => {
    const { user, panel } = await openTimer()
    await user.click(within(panel).getByText('Lengths'))
    const focus = within(panel).getByLabelText('Focus')
    await user.clear(focus)
    await user.type(focus, '3')
    await user.tab()
    expect(focus).toHaveValue(25)
    const notice = within(panel).getByText('3 was not kept. Use 5 to 90 minutes.')
    expect(focus.getAttribute('aria-describedby')).toContain(notice.id)
    expect(within(panel).getAllByText('5 to 90 minutes').length).toBeGreaterThan(0)
    // Said once through the polite region, with the field's name (the notice itself is not a live region).
    const region = document.querySelector('[data-focus-status]')
    expect(region?.textContent.trim()).toBe('Focus: 3 was not kept. Use 5 to 90 minutes.')
    expect(notice.closest('[aria-live]')).toBeNull()
    expect(notice).not.toHaveAttribute('role')
    // Gone with the next edit.
    await user.type(focus, '0')
    expect(within(panel).queryByText(/was not kept/)).toBeNull()
    await user.clear(focus)
    await user.tab()
    expect(within(panel).getByText('Nothing was kept. Use 5 to 90 minutes.')).toBeInTheDocument()
  })

  it('follows a length another tab stores as it is stored, without waiting for a look, and keeps a draft being edited', async () => {
    const { user, panel } = await openTimer()
    await user.click(within(panel).getByText('Lengths'))
    const short = within(panel).getByLabelText('Short break')
    window.localStorage.setItem(keys.length.short, '8')
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: keys.length.short }))
    })
    await waitFor(() => {
      expect(short).toHaveValue(8)
    })
    // The timer itself is not read from storage events: only preferences.
    expect(within(panel).getByRole('timer', { name: 'Time left' })).toHaveTextContent('25:00')
    const focus = within(panel).getByLabelText('Focus')
    await user.clear(focus)
    await user.type(focus, '45')
    window.localStorage.setItem(keys.length.focus, '35')
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: keys.length.focus }))
    })
    expect(focus).toHaveValue(45)
  })

  it('says nothing while a bad draft is being typed (only when it is not kept), and once per rejection', async () => {
    const { user, panel } = await openTimer()
    await user.click(within(panel).getByText('Lengths'))
    const region = () => document.querySelector('[data-focus-status]')?.textContent.trim()
    const focus = within(panel).getByLabelText('Focus')
    await user.clear(focus)
    await user.type(focus, '3')
    expect(region()).toBe('')
    await user.tab()
    expect(region()).toBe('Focus: 3 was not kept. Use 5 to 90 minutes.')
    const short = within(panel).getByLabelText('Short break')
    await user.clear(short)
    await user.type(short, '99')
    await user.tab()
    expect(region()).toBe('Short break: 99 was not kept. Use 1 to 30 minutes.')
  })

  it('stops following the preferences after the sign out cleanup, with the writers', async () => {
    const { user, panel } = await openTimer()
    await user.click(within(panel).getByText('Lengths'))
    const short = within(panel).getByLabelText('Short break')
    keepSoundSettingsOf(null)
    window.localStorage.setItem(keys.length.short, '8')
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: keys.length.short }))
    })
    expect(short).toHaveValue(5)
  })

  it('says the focus sound and the chime are silent only when the header’s Sound is off, and where to turn it on', async () => {
    const { user, nav, dock, panel } = await openTimer()
    const muted = /^Sound is off, so the focus sound and the chime/
    expect(within(panel).queryByText(muted)).toBeNull()
    // A press outside the panel closes it; the dock opens it again.
    await user.click(within(nav).getByRole('button', { name: 'Sound on, turn off' }))
    await user.click(dock)
    const again = await screen.findByRole('region', { name: 'Focus timer' })
    expect(within(again).getByText(muted)).toBeInTheDocument()
    // The focus sound's own switch is untouched by the master.
    expect(within(again).getByRole('switch', { name: 'Focus sound' })).toHaveAttribute('aria-checked', 'true')
    await user.click(within(nav).getByRole('button', { name: 'Sound off, turn on' }))
    await user.click(dock)
    expect(within(await screen.findByRole('region', { name: 'Focus timer' })).queryByText(muted)).toBeNull()
  })

  it('says it keeps no history and counts for nothing, and offers no score', async () => {
    const { panel } = await openTimer()
    expect(within(panel).getByText(/keeps no history and counts for nothing in your progress/)).toBeInTheDocument()
    expect(within(panel).queryByText(/XP/)).toBeNull()
  })

  it('removes its tab title prefix without touching the page title', () => {
    expect(titled('24:12 Focus · Home · PhishAI', null)).toBe('Home · PhishAI')
    expect(titled('Home · PhishAI', '24:12 Focus')).toBe('24:12 Focus · Home · PhishAI')
    expect(titled('24:12 Focus · Home · PhishAI', '24:11 Focus')).toBe('24:11 Focus · Home · PhishAI')
    expect(titled('24:12 Short break (paused) · Home', null)).toBe('Home')
  })
})
