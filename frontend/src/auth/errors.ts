export type AuthErrorCode =
  | 'invalid-credentials'
  | 'account-exists'
  | 'invalid-password'
  | 'invalid-input'
  | 'wrong-code'
  | 'expired-code'
  | 'too-many-attempts'
  | 'unsupported-step'
  | 'signed-out'
  | 'network'
  | 'unknown'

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
  NetworkError: ['network', 'Could not reach the sign in service. Check your connection and try again.'],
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
