const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export function emailError(value: string): string | null {
  const email = value.trim()
  if (!email) return 'Enter your email address.'
  return EMAIL.test(email) ? null : 'Enter an email address like name@example.com.'
}

export function requiredError(value: string, label: string): string | null {
  return value ? null : `Enter your ${label}.`
}

export const PASSWORD_HINT = 'Use at least 8 characters with a mix of letters, numbers and symbols.'

export function newPasswordError(value: string): string | null {
  if (!value) return 'Choose a password.'
  return value.length >= 8 ? null : 'Use at least 8 characters.'
}

export function codeError(value: string): string | null {
  const code = value.trim()
  if (!code) return 'Enter the code from the email.'
  return /^\d{6}$/.test(code) ? null : 'The code is the 6 digits in the email.'
}
