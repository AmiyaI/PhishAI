import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { renderApp } from '../../test/render.tsx'
import { SAMPLES, checkPage } from './content.ts'

const field = () => screen.findByLabelText<HTMLTextAreaElement>(checkPage.field)
const submit = () => screen.getByRole('button', { name: checkPage.submit })
const answer = (container: HTMLElement) => container.querySelector<HTMLElement>('[data-outcome]')

const fetched = vi.spyOn(globalThis, 'fetch')
beforeEach(() => {
  fetched.mockClear()
})
afterEach(() => {
  expect(fetched, 'the checker sent a request').not.toHaveBeenCalled()
})

describe('the link checker', () => {
  it('marks the domain that counts, says why, and moves the focus to the answer', async () => {
    const { container } = renderApp('/check')
    await userEvent.type(await field(), 'https://www.paypal.com.account-check.example/signin')
    await userEvent.click(submit())
    await waitFor(() => {
      expect(answer(container)).not.toBeNull()
    })
    expect(answer(container)).toHaveAttribute('data-outcome', 'warning')
    expect(container.querySelector('[data-outcome] mark')).toHaveTextContent('account-check.example')
    expect(container.querySelector('[data-outcome] h2')).toHaveFocus()
    expect(screen.getByRole('heading', { name: checkPage.stepsTitle })).toBeInTheDocument()
  })

  it('answers a paste into the empty box at once, tells a screen reader, and leaves the focus alone', async () => {
    const { container } = renderApp('/check')
    const box = await field()
    await userEvent.click(box)
    await userEvent.paste('  https://www.chase.com/ ')
    await waitFor(() => {
      expect(answer(container)).toHaveAttribute('data-outcome', 'known')
    })
    expect(box).toHaveValue('https://www.chase.com/')
    expect(box).toHaveFocus()
    const heading = container.querySelector('[data-outcome] h2')?.textContent ?? 'none'
    expect(screen.getAllByRole('status').some((status) => status.textContent.includes(heading))).toBe(true)
  })

  it('offers the next check, and not the same one again, once an answer is there', async () => {
    renderApp('/check')
    await userEvent.type(await field(), 'https://www.chase.com/{Enter}')
    expect(await screen.findByRole('button', { name: checkPage.clear })).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: checkPage.submit })).toBeNull()
    })
    await userEvent.type(await field(), 'x')
    expect(submit()).toBeInTheDocument()
  })

  it('says what to do about the address in the header of the answer', async () => {
    const { container } = renderApp('/check')
    await userEvent.type(await field(), 'https://paypal-security-verify.com/{Enter}')
    await waitFor(() => {
      expect(answer(container)?.querySelector('.scan-verdict')).toHaveTextContent('Do not open it, and do not type anything on the page it leads to.')
    })
  })

  it('does not say that a mailbox service controls the message, and points at the name its user picked', async () => {
    const { container } = renderApp('/check')
    await userEvent.type(await field(), 'PayPal Support <paypal.support@gmail.com>{Enter}')
    await waitFor(() => {
      expect(answer(container)).toHaveAttribute('data-outcome', 'warning')
    })
    expect(answer(container)).toHaveTextContent(checkPage.mailboxNote)
    expect(answer(container)).not.toHaveTextContent(checkPage.domainNote)
    expect(container.querySelector('.scan-borrowed')).toHaveTextContent('paypal')
    expect(container.querySelector('[data-outcome] mark')).toHaveClass('scan-nobodys')
  })

  describe('the paste button', () => {
    const read = vi.fn<() => Promise<string>>()
    beforeEach(() => {
      userEvent.setup()
      vi.spyOn(navigator.clipboard, 'readText').mockImplementation(read)
      read.mockReset()
    })

    it('reads the clipboard when it is pressed, not before, and answers', async () => {
      read.mockResolvedValue(' https://www.chase.com/ ')
      const { container } = renderApp('/check')
      const paste = await screen.findByRole('button', { name: checkPage.paste })
      expect(read).not.toHaveBeenCalled()
      await userEvent.click(paste)
      await waitFor(() => {
        expect(answer(container)).toHaveAttribute('data-outcome', 'known')
      })
      expect(await field()).toHaveValue('https://www.chase.com/')
    })

    it.each([
      ['refused', () => read.mockRejectedValue(new DOMException('no', 'NotAllowedError')), checkPage.pasteRefused],
      ['empty', () => read.mockResolvedValue('  '), checkPage.pasteEmpty],
    ])('says what to do when the clipboard is %s', async (_, prepare, message) => {
      prepare()
      renderApp('/check')
      await userEvent.click(await screen.findByRole('button', { name: checkPage.paste }))
      expect(await screen.findByRole('alert')).toHaveTextContent(message)
      expect(await field()).toHaveFocus()
    })
  })

  it('leads with the worst address of a message and lists the others', async () => {
    const { container } = renderApp('/check')
    await userEvent.click(await field())
    await userEvent.paste('Your account is limited. Help: https://www.paypal.com/help Restore it at https://paypa1-secure.com/login')
    await waitFor(() => {
      expect(answer(container)).toHaveAttribute('data-outcome', 'warning')
    })
    expect(container.querySelector('[data-outcome] mark')).toHaveTextContent('paypa1-secure.com')
    expect(answer(container)).toHaveTextContent(checkPage.ofSeveral(2))
    const others = within(answer(container) ?? container).getByRole('heading', { name: checkPage.othersTitle }).parentElement
    expect(others?.querySelectorAll('li')).toHaveLength(1)
    expect(others).toHaveTextContent('paypal.com')
  })

  it('takes the answer away as soon as the address changes', async () => {
    const { container } = renderApp('/check')
    await userEvent.type(await field(), 'https://www.chase.com/{Enter}')
    await waitFor(() => {
      expect(answer(container)).not.toBeNull()
    })
    await userEvent.type(await field(), 'x')
    expect(answer(container)).toBeNull()
  })

  it.each([
    ['nothing', '', checkPage.emptyError],
    ['something with no address in it', 'hello there', 'address'],
  ])('says what is missing after %s', async (_, text, message) => {
    renderApp('/check')
    if (text) await userEvent.type(await field(), text)
    await field()
    await userEvent.click(submit())
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(await field()).toHaveAttribute('aria-invalid', 'true')
  })

  it.each(SAMPLES)('has an example to try: $label', async ({ label, value }) => {
    const { container } = renderApp('/check')
    await userEvent.click(await screen.findByRole('button', { name: new RegExp(`^${label}`) }))
    await waitFor(() => {
      expect(answer(container)).not.toBeNull()
    })
    expect(await field()).toHaveValue(value)
    await userEvent.click(screen.getByRole('button', { name: checkPage.clear }))
    expect(answer(container)).toBeNull()
    expect(await field()).toHaveFocus()
  })

  it('never turns the address into a link or puts it in the address bar', async () => {
    const { container, router } = renderApp('/check')
    await userEvent.type(await field(), 'https://evil.example/x{Enter}')
    await waitFor(() => {
      expect(answer(container)).not.toBeNull()
    })
    for (const link of within(container).getAllByRole('link')) expect(link.getAttribute('href')).not.toContain('evil')
    expect(router.state.location).toMatchObject({ pathname: '/check', search: '', hash: '' })
    for (const store of [localStorage, sessionStorage]) expect(JSON.stringify(Object.entries(store))).not.toContain('evil')
    await act(async () => Promise.resolve())
  })

  it('never says that an address is safe', async () => {
    const { container } = renderApp('/check')
    for (const value of ['https://www.chase.com/', 'https://unknown-shop.example/']) {
      const box = await field()
      await userEvent.clear(box)
      await userEvent.type(box, `${value}{Enter}`)
      await waitFor(() => {
        expect(answer(container)).not.toBeNull()
      })
      expect(answer(container)?.textContent).not.toMatch(/\b(is|looks|seems) safe\b/i)
    }
  })
})
