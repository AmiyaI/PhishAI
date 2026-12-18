import type { ErrorCopy } from '../../api/errorMessage.ts'
import { waitlistErrors } from './content.ts'

/**
 * How the form describes a failed join. Only the refusals joinWaitlist's contract makes
 * before anything is stored (400, 409, 429 with their codes) are described as refusals;
 * everything else is an unknown outcome (errorMessage.ts, unknownOutcome).
 */
export const WAITLIST_ERRORS: ErrorCopy = {
  fallback: waitlistErrors.unknown,
  code: {
    validation_error: waitlistErrors.invalid,
    waitlist_full: waitlistErrors.full,
    signup_open: waitlistErrors.signupOpen,
  },
  // The waitlist counts requests per network address and for everyone; the reset time
  // from Retry-After is appended (errorMessage.ts).
  quota: { user: waitlistErrors.networkLimit, global: waitlistErrors.everyoneLimit },
  unknownOutcome: {
    message: waitlistErrors.unknown,
    refusals: [
      { status: 400, codes: ['validation_error'] },
      { status: 409, codes: ['waitlist_full', 'signup_open'] },
      { status: 429, codes: ['quota_exceeded'] },
    ],
  },
}
