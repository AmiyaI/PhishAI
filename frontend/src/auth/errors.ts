export type AuthErrorCode =
  | 'invalid-credentials'
  | 'account-exists'
  | 'signup-closed'
  | 'invalid-password'
  | 'invalid-input'
  | 'wrong-code'
  | 'expired-code'
  | 'too-many-attempts'
  | 'unsupported-step'
  | 'signed-out'
  | 'network'
  | 'load-failed'
  | 'unknown'

/** The message for a sign in service that cannot be reached, or whose code did not load. */
export const NETWORK_MESSAGE = 'Could not reach the sign in service. Check your connection and try again.'

/**
 * The message when the sign in code itself could not be fetched (a deploy removed its
 * file, or the browser kept the failed fetch). Waiting does not fix this; reloading does.
 */
export const LOAD_FAILED_MESSAGE = 'The sign in code could not be loaded. Reload the page to try again.'

/**
 * Sign up refused because the user pool takes no new accounts (signup_mode waitlist): the
 * site learns the live mode from it (src/site/signupMode.ts) and leads to the waitlist.
 */
export const SIGNUP_CLOSED_MESSAGE = 'Sign up is closed right now. Join the waitlist instead.'

/** A provider this environment does not offer; no page shows its button, so only a mistake reaches it. */
export const PROVIDER_NOT_OFFERED = 'That sign-in option is not available here.'

export class AuthError extends Error {
  override name = 'AuthError'
  readonly code: AuthErrorCode

  constructor(code: AuthErrorCode, message: string, options?: ErrorOptions) {
    super(message, options)
    this.code = code
  }
}

const MESSAGES: Record<string, [AuthErrorCode, string]> = {
  NotAuthorizedException: ['invalid-credentials', 'Email or password is incorrect.'],
  UserNotFoundException: ['invalid-credentials', 'Email or password is incorrect.'],
  UsernameExistsException: ['account-exists', 'An account with this email already exists. Sign in instead.'],
  CodeMismatchException: ['wrong-code', 'That code is not correct. Check the email and try again.'],
  ExpiredCodeException: ['expired-code', 'That code has expired. Request a new one.'],
  LimitExceededException: ['too-many-attempts', 'Too many attempts. Wait a few minutes, then try again.'],
  TooManyRequestsException: ['too-many-attempts', 'Too many attempts. Wait a few minutes, then try again.'],
  TooManyFailedAttemptsException: ['too-many-attempts', 'Too many attempts. Wait a few minutes, then try again.'],
  InvalidParameterException: ['invalid-input', 'Check the email and password, then try again.'],
  NetworkError: ['network', NETWORK_MESSAGE],
}

function errorName(error: unknown): string | undefined {
  return error instanceof Error ? error.name : undefined
}

/** Cognito explains which password rule failed after this prefix. */
const PASSWORD_POLICY_PREFIX = /^Password did not conform with policy:\s*/

function passwordMessage(error: unknown): string {
  const raw = error instanceof Error ? error.message.replace(PASSWORD_POLICY_PREFIX, '').trim() : ''
  if (!raw) return 'That password does not meet the requirements.'
  return raw.endsWith('.') ? raw : `${raw}.`
}

/** Turns an Amplify or Cognito error into an AuthError with a message fit to show. */
export function toAuthError(error: unknown): AuthError {
  if (error instanceof AuthError) return error
  const name = errorName(error)
  if (name === 'InvalidPasswordException') {
    return new AuthError('invalid-password', passwordMessage(error), { cause: error })
  }
  const known = name ? MESSAGES[name] : undefined
  if (known) return new AuthError(known[0], known[1], { cause: error })
  return new AuthError('unknown', 'Something went wrong with sign in. Try again in a moment.', { cause: error })
}

export function isCognitoError(error: unknown, name: string): boolean {
  return errorName(error) === name
}

/** Failures that waiting can fix. Any other failure to read a token means the session is over. */
const TRANSIENT_CODES: ReadonlySet<AuthErrorCode> = new Set(['network', 'too-many-attempts', 'load-failed'])

export const SESSION_ENDED_MESSAGE = 'Your session has ended. Sign in again.'

/**
 * Classifies a failure to read the access token. A network failure or
 * throttling keeps the session (the next call may succeed); anything else,
 * such as a refresh token Cognito no longer accepts, ends it. Unknown errors
 * end it too: the app fails closed rather than looking signed in with no
 * usable token.
 */
export function toTokenError(error: unknown): AuthError {
  const mapped = toAuthError(error)
  if (mapped.code === 'signed-out' || TRANSIENT_CODES.has(mapped.code)) return mapped
  return new AuthError('signed-out', SESSION_ENDED_MESSAGE, { cause: error })
}

/** True when an error from reading the token means the visitor must sign in again. */
export function isSessionEnded(error: unknown): boolean {
  return error instanceof AuthError && error.code === 'signed-out'
}
