const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export function emailError(value: string): string | null {
  const email = value.trim()
  if (!email) return 'Enter your email address.'
  return EMAIL.test(email) ? null : 'Enter an email address like name@example.com.'
}

export function requiredError(value: string, label: string): string | null {
  return value ? null : `Enter your ${label}.`
}

/**
 * The user pool's password policy (password_policy in infra/cognito.tf;
 * scripts/password-policy.test.ts fails when the two disagree). Checking it
 * here only saves a round trip: Cognito enforces it either way.
 */
type PasswordPolicy = {
  minLength: number
  requireLowercase: boolean
  requireUppercase: boolean
  requireNumbers: boolean
  requireSymbols: boolean
}

export const PASSWORD_POLICY: PasswordPolicy = {
  minLength: 12,
  requireLowercase: true,
  requireUppercase: true,
  requireNumbers: true,
  requireSymbols: true,
}

/** The characters Cognito counts as symbols (^ $ * . [ ] { } ( ) ? " ! @ # % & / \\ , > < ' : ; | _ ~ ` = + -) and a space. */
const SYMBOL = /[\^$*.[\]{}()?"!@#%&/\\,><':;|_~`=+\- ]/

const CLASSES = [
  { required: PASSWORD_POLICY.requireUppercase, name: 'an uppercase letter', pattern: /[A-Z]/ },
  { required: PASSWORD_POLICY.requireLowercase, name: 'a lowercase letter', pattern: /[a-z]/ },
  { required: PASSWORD_POLICY.requireNumbers, name: 'a number', pattern: /[0-9]/ },
  { required: PASSWORD_POLICY.requireSymbols, name: 'a symbol', pattern: SYMBOL },
]

export const PASSWORD_HINT = `Use at least ${PASSWORD_POLICY.minLength} characters, with upper and lower case letters, a number and a symbol.`

function list(items: readonly string[]): string {
  if (items.length <= 1) return items.join('')
  return `${items.slice(0, -1).join(', ')} and ${items.at(-1) ?? ''}`
}

export function newPasswordError(value: string): string | null {
  if (!value) return 'Choose a password.'
  if (value !== value.trim()) return 'Remove the space at the start or end.'
  if (value.length < PASSWORD_POLICY.minLength) return `Use at least ${PASSWORD_POLICY.minLength} characters.`
  const missing = CLASSES.filter((rule) => rule.required && !rule.pattern.test(value)).map((rule) => rule.name)
  return missing.length === 0 ? null : `Add ${list(missing)}.`
}

export function codeError(value: string): string | null {
  const code = value.trim()
  if (!code) return 'Enter the code from the email.'
  return /^\d{6}$/.test(code) ? null : 'The code is the 6 digits in the email.'
}
