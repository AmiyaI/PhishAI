import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthError } from '../../auth/errors.ts'
import type { RedirectResult, SocialProvider } from '../../auth/redirect.ts'
import { TEST_USER, createFakeAuth } from '../../test/fakeAuth.ts'
import { renderApp } from '../../test/render.tsx'
import { INVITATION_TOKEN } from '../../test/team.ts'
import { teamFeature } from '../team/feature.ts'
import { forgetInvitation } from '../team/invitationLink.ts'
import { returnPath } from './returnPath.ts'

const BOTH: readonly SocialProvider[] = ['google', 'apple']
const RETURN_KEY = 'phishai-sign-in-return'
const INVITATION_KEY = 'phishai-team-invitation'

afterEach(() => {
  forgetInvitation()
  window.sessionStorage.clear()
  window.history.replaceState(null, '', '/')
})

describe('Continue with Google and Apple', () => {
  it.each(['/sign-in', '/sign-up'])('%s says nothing of a provider when the environment offers none', async (path) => {
    renderApp(path, { auth: createFakeAuth() })
    expect(await screen.findByRole('heading', { level: 1 })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Continue with/ })).not.toBeInTheDocument()
    expect(document.body).not.toHaveTextContent(/Google|or use your email/)
  })

  it.each(['/sign-in', '/sign-up'])('%s shows each offered provider, Google first, above the email form, and what a new person agrees to', async (path) => {
    renderApp(path, { auth: createFakeAuth(), social: BOTH })
    const buttons = await screen.findAllByRole('button', { name: /^Continue with/ })
    expect(buttons.map((button) => button.textContent)).toEqual(['Continue with Google', 'Continue with Apple'])
    // The logos are decoration: the button's name is its text.
    for (const button of buttons) expect(within(button).queryByRole('img')).not.toBeInTheDocument()
    const email = screen.getByLabelText('Email')
    expect((buttons[0]?.compareDocumentPosition(email) ?? 0) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.getByText(/this creates your account and you agree to the/)).toBeInTheDocument()
  })

  it('in waitlist mode says it is for people who have an account, and promises no new one', async () => {
    renderApp('/sign-in', { auth: createFakeAuth(), social: ['google'], signupMode: 'waitlist' })
    expect(await screen.findByRole('button', { name: 'Continue with Google' })).toBeInTheDocument()
    expect(screen.getByText('Google works here if you already have an account.')).toBeInTheDocument()
    expect(screen.queryByText(/creates your account/)).not.toBeInTheDocument()
  })

  it('shows only the providers the environment offers', async () => {
    renderApp('/sign-in', { auth: createFakeAuth(), social: ['google'] })
    expect(await screen.findByRole('button', { name: 'Continue with Google' })).toBeInTheDocument()
    expect(document.body).not.toHaveTextContent(/Apple/)
  })

  it('keeps the page the person was going to in this tab, and tells the provider sign-in nothing of it', async () => {
    const auth = createFakeAuth()
    renderApp('/sign-in', { auth, social: BOTH, state: { from: '/app/progress' } })
    await userEvent.click(await screen.findByRole('button', { name: 'Continue with Google' }))
    expect(auth.signInWithProvider.mock.calls).toEqual([['google']])
    expect(returnPath()).toBe('/app/progress')
    // Busy until the browser leaves; neither button can start a second redirect.
    expect(screen.getByRole('button', { name: 'Continue with Google' })).toHaveAttribute('aria-busy', 'true')
    expect(screen.getByRole('button', { name: 'Continue with Apple' })).toBeDisabled()
  })

  it('is ready again when the Back button brings the page back as it was left', async () => {
    renderApp('/sign-in', { auth: createFakeAuth(), social: ['google'] })
    const button = await screen.findByRole('button', { name: 'Continue with Google' })
    await userEvent.click(button)
    expect(button).toBeDisabled()
    act(() => {
      window.dispatchEvent(Object.assign(new Event('pageshow'), { persisted: true }))
    })
    expect(button).toBeEnabled()
    expect(button).toHaveAttribute('aria-busy', 'false')
  })

  it('says so when the redirect cannot start, and lets the person try again', async () => {
    const auth = createFakeAuth()
    auth.signInWithProvider.mockRejectedValueOnce(new AuthError('network', 'Check your connection and try again.'))
    renderApp('/sign-up', { auth, social: ['google'] })
    await userEvent.click(await screen.findByRole('button', { name: 'Continue with Google' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Check your connection and try again.')
    expect(screen.getByRole('button', { name: 'Continue with Google' })).toBeEnabled()
  })

  it('leaves the email and password sign in as it was', async () => {
    const auth = createFakeAuth()
    const { router } = renderApp('/sign-in', { auth, social: BOTH })
    await userEvent.type(await screen.findByLabelText('Email'), TEST_USER.email ?? '')
    await userEvent.type(screen.getByLabelText('Password'), 'Correct horse 1!')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app')
    })
    expect(auth.signInWithProvider).not.toHaveBeenCalled()
  })
})

type CallbackOptions = Omit<NonNullable<Parameters<typeof renderApp>[1]>, 'auth'> & { signedIn?: boolean }

function callbackWith(result: RedirectResult, { signedIn = true, ...options }: CallbackOptions = {}) {
  const auth = createFakeAuth()
  auth.completeSignInRedirect.mockImplementation(() => {
    // Amplify stores the session as it finishes; the page reads it next.
    if (result.status === 'signed-in' && signedIn) auth.switchUser(TEST_USER)
    return Promise.resolve(result)
  })
  return { auth, ...renderApp('/app/auth/callback', { auth, social: BOTH, ...options }) }
}

describe('the sign-in callback', () => {
  it('waits without showing the signed out pages, then opens the page the person was going to and forgets it', async () => {
    window.sessionStorage.setItem(RETURN_KEY, '/app/progress')
    const { router } = callbackWith({ status: 'signed-in' })
    expect(screen.getByRole('status', { name: 'Signing you in' })).toBeInTheDocument()
    expect(document.title).toBe('Signing you in · PhishAI')
    expect(screen.queryByRole('heading', { name: 'Sign in' })).not.toBeInTheDocument()
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app/progress')
    })
    expect(returnPath()).toBeNull()
  })

  it('opens Home when there was nowhere else to go', async () => {
    const { router } = callbackWith({ status: 'signed-in' })
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app')
    })
  })

  it('is never listed', async () => {
    callbackWith({ status: 'failed', reason: 'cancelled' })
    await screen.findByRole('heading', { level: 1 })
    expect(document.head.querySelector('meta[name="robots"]')).toHaveAttribute('content', 'noindex, nofollow')
  })

  it('says plainly that a cancelled sign-in changed nothing, and offers every way back in', async () => {
    window.sessionStorage.setItem(RETURN_KEY, '/app/progress')
    const { auth, router } = callbackWith({ status: 'failed', reason: 'cancelled' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in was cancelled' })).toBeInTheDocument()
    expect(document.title).toBe('Sign in was cancelled · PhishAI')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    // Both ways on still lead to where the person was going.
    await userEvent.click(screen.getByRole('button', { name: 'Continue with Google' }))
    expect(auth.signInWithProvider).toHaveBeenCalledWith('google')
    expect(returnPath()).toBe('/app/progress')
    await userEvent.click(screen.getByRole('link', { name: 'Sign in with email' }))
    expect(router.state.location).toMatchObject({ pathname: '/sign-in', state: { from: '/app/progress' } })
  })

  it('takes Cognito’s answer, which can name the person’s Google identifier, out of the address', async () => {
    window.history.replaceState(null, '', '/app/auth/callback?error=invalid_request&error_description=Already+found+an+entry+for+username+Google_123')
    callbackWith({ status: 'failed', reason: 'linked' })
    await screen.findByRole('heading', { level: 1, name: 'One more step' })
    expect(window.location.href).toBe(`${window.location.origin}/app/auth/callback`)
  })

  it('sends an email that already has a password account to the password sign in, without a provider retry', async () => {
    callbackWith({ status: 'failed', reason: 'password-account' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in with your password' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('already has a PhishAI account that signs in with a password')
    expect(screen.queryByRole('button', { name: /Continue with/ })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Sign in with email' })).toHaveAttribute('href', '/sign-in')
  })

  it.each(['waitlist', 'open'] as const)('says that new accounts are closed and leads to the waitlist, in a page built for %s mode', async (signupMode) => {
    callbackWith({ status: 'failed', reason: 'signup-closed' }, { signupMode })
    expect(await screen.findByRole('heading', { level: 1, name: 'Accounts are not open yet' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('new accounts are closed right now')
    // The page follows the pool's answer, as after a refused password sign up (signupMode.ts): nothing here offers an account.
    for (const link of screen.getAllByRole('link', { name: 'Join the waitlist' })) expect(link).toHaveAttribute('href', '/waitlist')
    expect(screen.queryByRole('link', { name: 'Create an account' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Sign in with email' })).toBeInTheDocument()
  })

  it('asks for a confirmed address when the provider vouches for none', async () => {
    callbackWith({ status: 'failed', reason: 'email-not-verified' }, { social: ['google'] })
    expect(await screen.findByRole('heading', { level: 1, name: 'We need a checked email address' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Google did not confirm the email address of that account.')
  })

  it('after linking, asks for one more continue and says the progress is kept', async () => {
    callbackWith({ status: 'failed', reason: 'linked' })
    expect(await screen.findByRole('heading', { level: 1, name: 'One more step' })).toBeInTheDocument()
    expect(screen.getByText(/now connected to your PhishAI account/).closest('[role="status"]')).not.toBeNull()
    expect(screen.getByText('Your progress stays on your existing account.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Continue with Apple' })).toBeInTheDocument()
  })

  it('reports a provider error without guessing at it', async () => {
    callbackWith({ status: 'failed', reason: 'failed' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in did not finish' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Signing in that way did not work')
  })

  it('reports a sign-in Amplify accepted but whose session cannot be read, instead of waiting for ever', async () => {
    callbackWith({ status: 'signed-in' }, { signedIn: false })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in did not finish' })).toBeInTheDocument()
  })

  it('reports a callback that could not be finished at all', async () => {
    const auth = createFakeAuth()
    auth.completeSignInRedirect.mockRejectedValueOnce(new Error('boom'))
    const error = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    renderApp('/app/auth/callback', { auth, social: ['google'] })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in did not finish' })).toBeInTheDocument()
    expect(error).toHaveBeenCalled()
  })

  it('opened with nothing to finish, goes to sign in, or into the app when already signed in', async () => {
    const first = renderApp('/app/auth/callback', { auth: createFakeAuth(), social: BOTH })
    await waitFor(() => {
      expect(first.router.state.location.pathname).toBe('/sign-in')
    })
    first.unmount()
    const signedIn = renderApp('/app/auth/callback', { auth: createFakeAuth({ signedIn: true }), social: BOTH })
    await waitFor(() => {
      expect(signedIn.router.state.location.pathname).toBe('/app')
    })
  })

  it('says sign in is not available without Cognito, and is no page at all where no provider is offered', async () => {
    const first = renderApp('/app/auth/callback', { auth: null, social: BOTH })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in is not available' })).toBeInTheDocument()
    first.unmount()
    renderApp('/app/auth/callback', { auth: createFakeAuth() })
    expect(await screen.findByRole('heading', { level: 1, name: 'This link leads nowhere' })).toBeInTheDocument()
  })
})

describe('an invitation to a team opened before signing in', () => {
  const invited = () => {
    window.sessionStorage.setItem(INVITATION_KEY, INVITATION_TOKEN)
  }

  it('is where a new person lands, though sign up knew no page to go back to', async () => {
    invited()
    const { router } = callbackWith({ status: 'signed-in' }, { team: teamFeature })
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app/join')
    })
  })

  it('does not take the place of a page the person asked for since', async () => {
    invited()
    window.sessionStorage.setItem(RETURN_KEY, '/app/progress')
    const { router } = callbackWith({ status: 'signed-in' }, { team: teamFeature })
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app/progress')
    })
  })

  it.each(['cancelled', 'failed', 'linked', 'password-account'] as const)('is still ahead after a sign-in that ended as %s', async (reason) => {
    invited()
    const { router } = callbackWith({ status: 'failed', reason }, { team: teamFeature })
    await userEvent.click(await screen.findByRole('link', { name: 'Sign in with email' }))
    expect(router.state.location).toMatchObject({ pathname: '/sign-in', state: { from: '/app/join' } })
    expect(await screen.findByText(/You are invited to a team/)).toBeInTheDocument()
  })

  it('is not looked for where the environment has no teams', async () => {
    invited()
    const { router } = callbackWith({ status: 'signed-in' })
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app')
    })
  })
})

describe('the privacy page and the terms', () => {
  it('say nothing of Google or Apple where neither is offered', async () => {
    const first = renderApp('/privacy', { auth: createFakeAuth() })
    await screen.findByRole('heading', { level: 1, name: 'Privacy' })
    expect(document.body).not.toHaveTextContent(/Google|Apple/)
    first.unmount()
    renderApp('/terms', { auth: createFakeAuth() })
    await screen.findByRole('heading', { level: 1, name: 'Terms' })
    expect(document.body).not.toHaveTextContent(/Google|Apple/)
  })

  it('say what Google sends, right after what is said of the account, beside the part on teams', async () => {
    renderApp('/privacy', { auth: createFakeAuth(), social: ['google'], team: teamFeature })
    const headings = (await screen.findAllByRole('heading', { level: 2 })).map((heading) => heading.textContent)
    const at = headings.indexOf('Your account')
    expect(headings.slice(at, at + 4)).toEqual(['Your account', 'Continue with Google', 'Teams', 'The waitlist'])
    const section = screen.getByRole('heading', { level: 2, name: 'Continue with Google' }).closest('section')
    expect(section).toHaveTextContent('your email address, whether Google has checked that it is yours, and an identifier')
    expect(section).toHaveTextContent('does not ask for your name, your picture or your contacts')
    expect(section).toHaveTextContent('this tab’s session storage keeps the page to return to')
    expect(document.body).not.toHaveTextContent(/Apple/)
  })

  it('add one sentence to the account rules of the terms, and keep the teams’ section', async () => {
    renderApp('/terms', { auth: createFakeAuth(), social: BOTH, team: teamFeature })
    const account = (await screen.findByRole('heading', { level: 2, name: 'Your account' })).closest('section')
    expect(account).toHaveTextContent('If you sign in with Google or Apple, keep your Google or Apple account safe too')
    expect(screen.getByRole('heading', { level: 2, name: 'Teams' })).toBeInTheDocument()
  })
})
