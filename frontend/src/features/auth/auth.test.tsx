import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { AuthError } from '../../auth/errors.ts'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { renderApp } from '../../test/render.tsx'

describe('when Cognito is not configured', () => {
  it.each(['/sign-in', '/sign-up', '/confirm', '/forgot-password'])('%s says sign in is not available', async (path) => {
    renderApp(path, { auth: null })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in is not available' })).toBeInTheDocument()
    const main = screen.getByRole('main')
    expect(within(main).getByRole('link', { name: 'Try the demo' })).toHaveAttribute('href', '/#demo')
  })

  it('sends protected pages to the unavailable state instead of crashing', async () => {
    const { router } = renderApp('/app/train', { auth: null })
    expect(await screen.findByRole('heading', { name: 'Sign in is not available' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/sign-in')
  })
})

describe('protected routes', () => {
  it('redirect to sign in, then return to the page after signing in', async () => {
    const auth = createFakeAuth()
    const { router } = renderApp('/app/progress', { auth })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeInTheDocument()

    await userEvent.type(screen.getByLabelText('Email'), 'dana@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'Correct horse 1!')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))

    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app/progress')
    })
    expect(auth.signIn).toHaveBeenCalledWith('dana@example.com', 'Correct horse 1!')
  })

  it('explain an expired session', async () => {
    renderApp('/sign-in', { auth: createFakeAuth(), state: { expired: true } })
    expect(await screen.findByText('Your session ended. Sign in again to continue.')).toBeInTheDocument()
  })
})

describe('sign in', () => {
  it('validates the fields before calling Cognito', async () => {
    const auth = createFakeAuth()
    renderApp('/sign-in', { auth })
    await userEvent.click(await screen.findByRole('button', { name: 'Sign in' }))
    expect(screen.getByText('Enter your email address.')).toBeInTheDocument()
    expect(screen.getByText('Enter your password.')).toBeInTheDocument()
    expect(screen.getByLabelText('Email')).toHaveFocus()
    expect(screen.getByLabelText('Email')).toHaveAttribute('aria-invalid', 'true')

    await userEvent.type(screen.getByLabelText('Email'), 'not-an-email')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(screen.getByText('Enter an email address like name@example.com.')).toBeInTheDocument()
    expect(auth.signIn).not.toHaveBeenCalled()
  })

  it('shows a specific error when Cognito rejects the password', async () => {
    const auth = createFakeAuth()
    auth.signIn.mockRejectedValueOnce(new AuthError('invalid-credentials', 'Email or password is incorrect.'))
    renderApp('/sign-in', { auth })
    await userEvent.type(await screen.findByLabelText('Email'), 'dana@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'wrong')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Email or password is incorrect.')
  })

  it('sends an unconfirmed account to the confirmation step', async () => {
    const auth = createFakeAuth()
    auth.signIn.mockResolvedValueOnce('confirm-sign-up')
    const { router } = renderApp('/sign-in', { auth })
    await userEvent.type(await screen.findByLabelText('Email'), 'dana@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'Correct horse 1!')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/confirm')
    })
    expect(screen.getByLabelText('Email')).toHaveValue('dana@example.com')
  })

  it('redirects a signed in visitor to training', async () => {
    const { router } = renderApp('/sign-in', { auth: createFakeAuth({ signedIn: true }) })
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app/train')
    })
  })
})

describe('sign up and confirm', () => {
  it('creates an account, confirms the code and asks the visitor to sign in', async () => {
    const auth = createFakeAuth()
    const { router } = renderApp('/sign-up', { auth })

    await userEvent.type(await screen.findByLabelText('Email'), 'dana@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'Correct horse 1!')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByRole('heading', { level: 1, name: 'Check your email' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/confirm')
    expect(auth.signUp).toHaveBeenCalledWith('dana@example.com', 'Correct horse 1!')

    await userEvent.type(screen.getByLabelText('Confirmation code'), '123456')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm account' }))

    expect(await screen.findByText('Account confirmed. Sign in to start training.')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/sign-in')
    expect(screen.getByLabelText('Email')).toHaveValue('dana@example.com')
    expect(auth.confirmSignUp).toHaveBeenCalledWith('dana@example.com', '123456')
  })

  it('rejects a password the user pool policy would refuse before calling Cognito', async () => {
    const auth = createFakeAuth()
    renderApp('/sign-up', { auth })
    await userEvent.type(await screen.findByLabelText('Email'), 'dana@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'short')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(screen.getByText('Use at least 12 characters.')).toBeInTheDocument()
    expect(auth.signUp).not.toHaveBeenCalled()
  })

  it('shows an existing account error', async () => {
    const auth = createFakeAuth()
    auth.signUp.mockRejectedValueOnce(
      new AuthError('account-exists', 'An account with this email already exists. Sign in instead.'),
    )
    renderApp('/sign-up', { auth })
    await userEvent.type(await screen.findByLabelText('Email'), 'dana@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'Correct horse 1!')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('An account with this email already exists.')
  })

  it('resends the code and reports a wrong code', async () => {
    const auth = createFakeAuth()
    auth.confirmSignUp.mockRejectedValueOnce(
      new AuthError('wrong-code', 'That code is not correct. Check the email and try again.'),
    )
    renderApp('/confirm', { auth, state: { email: 'dana@example.com' } })

    await userEvent.click(await screen.findByRole('button', { name: 'Send a new code' }))
    expect(await screen.findByText('We sent a new code to dana@example.com.')).toBeInTheDocument()
    expect(auth.resendSignUpCode).toHaveBeenCalledWith('dana@example.com')

    await userEvent.type(screen.getByLabelText('Confirmation code'), '000000')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm account' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('That code is not correct.')
  })

  it('checks the code format', async () => {
    renderApp('/confirm', { auth: createFakeAuth(), state: { email: 'dana@example.com' } })
    await userEvent.type(await screen.findByLabelText('Confirmation code'), '12ab')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm account' }))
    expect(screen.getByText('The code is the 6 digits in the email.')).toBeInTheDocument()
  })
})

describe('forgot password', () => {
  it('sends a code, sets a new password and returns to sign in', async () => {
    const auth = createFakeAuth()
    const { router } = renderApp('/forgot-password', { auth })

    await userEvent.type(await screen.findByLabelText('Email'), 'dana@example.com')
    await userEvent.click(screen.getByRole('button', { name: 'Send reset code' }))
    expect(await screen.findByText(/We sent a code to dana@example.com/)).toBeInTheDocument()
    expect(auth.resetPassword).toHaveBeenCalledWith('dana@example.com')

    await userEvent.type(screen.getByLabelText('Reset code'), '654321')
    await userEvent.type(screen.getByLabelText('New password'), 'New horse 2!')
    await userEvent.click(screen.getByRole('button', { name: 'Set new password' }))

    expect(await screen.findByText('Password changed. Sign in with your new password.')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/sign-in')
    expect(auth.confirmResetPassword).toHaveBeenCalledWith('dana@example.com', '654321', 'New horse 2!')
  })

  it('shows an error when the reset code has expired', async () => {
    const auth = createFakeAuth()
    auth.confirmResetPassword.mockRejectedValueOnce(new AuthError('expired-code', 'That code has expired. Request a new one.'))
    renderApp('/forgot-password', { auth })
    await userEvent.type(await screen.findByLabelText('Email'), 'dana@example.com')
    await userEvent.click(screen.getByRole('button', { name: 'Send reset code' }))
    await userEvent.type(await screen.findByLabelText('Reset code'), '654321')
    await userEvent.type(screen.getByLabelText('New password'), 'New horse 2!')
    await userEvent.click(screen.getByRole('button', { name: 'Set new password' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('That code has expired.')
  })
})

describe('sign out', () => {
  it('signs out from the app and returns home', async () => {
    const auth = createFakeAuth({ signedIn: true })
    const { router } = renderApp('/app/progress', { auth })
    const nav = await screen.findByRole('navigation', { name: 'App' })
    await userEvent.click(within(nav).getByRole('button', { name: 'Sign out' }))
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/')
    })
    expect(auth.signOut).toHaveBeenCalledOnce()
    expect(await screen.findAllByRole('link', { name: 'Sign in' })).not.toHaveLength(0)
  })
})

// An account created before signup_mode switched to waitlist may still be unconfirmed.
// Waitlist mode closes only SignUp (AllowAdminCreateUserOnly); the site must leave every
// other step of such an account working. Against real Cognito this is unverified here
// (the pages are tested against the fake, the pool only by its Terraform attribute).
describe('in waitlist mode, an account created before the switch', () => {
  it('signs in to the confirmation step, resends the code and confirms', async () => {
    const auth = createFakeAuth()
    auth.signIn.mockResolvedValueOnce('confirm-sign-up')
    const { router } = renderApp('/sign-in', { auth, signupMode: 'waitlist' })
    await userEvent.type(await screen.findByLabelText('Email'), 'dana@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'Correct horse 1!')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Check your email' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/confirm')

    await userEvent.click(screen.getByRole('button', { name: 'Send a new code' }))
    expect(await screen.findByText('We sent a new code to dana@example.com.')).toBeInTheDocument()
    expect(auth.resendSignUpCode).toHaveBeenCalledWith('dana@example.com')

    await userEvent.type(screen.getByLabelText('Confirmation code'), '123456')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm account' }))
    expect(await screen.findByText('Account confirmed. Sign in to start training.')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/sign-in')
    expect(auth.confirmSignUp).toHaveBeenCalledWith('dana@example.com', '123456')
    expect(auth.signUp).not.toHaveBeenCalled()
  })

  it('opens the confirmation page directly', async () => {
    const auth = createFakeAuth()
    renderApp('/confirm', { auth, signupMode: 'waitlist', state: { email: 'dana@example.com' } })
    await userEvent.type(await screen.findByLabelText('Confirmation code'), '123456')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm account' }))
    expect(await screen.findByText('Account confirmed. Sign in to start training.')).toBeInTheDocument()
  })

  it('resets its password', async () => {
    const auth = createFakeAuth()
    const { router } = renderApp('/forgot-password', { auth, signupMode: 'waitlist' })
    await userEvent.type(await screen.findByLabelText('Email'), 'dana@example.com')
    await userEvent.click(screen.getByRole('button', { name: 'Send reset code' }))
    expect(await screen.findByText(/We sent a code to dana@example.com/)).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Reset code'), '654321')
    await userEvent.type(screen.getByLabelText('New password'), 'New horse 2!')
    await userEvent.click(screen.getByRole('button', { name: 'Set new password' }))
    expect(await screen.findByText('Password changed. Sign in with your new password.')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/sign-in')
    expect(auth.resetPassword).toHaveBeenCalledWith('dana@example.com')
    expect(auth.confirmResetPassword).toHaveBeenCalledWith('dana@example.com', '654321', 'New horse 2!')
  })
})
