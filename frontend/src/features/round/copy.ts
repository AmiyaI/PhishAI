import type { ErrorCopy } from '../../api/errorMessage.ts'
import { ROUND_ANSWER_UNCONFIRMED } from '../../progression/copy.ts'

export const ANSWER_ERRORS: ErrorCopy = {
  status: {
    404: 'This message is no longer part of your round. Reload the page to see where your round stands.',
    409: 'This round has closed, so this answer was not recorded.',
  },
  // Any other failure may come after the answer was recorded (a 5xx, a gateway's own
  // answer), so it says the outcome is unknown; a repeat returns the recorded answer.
  fallback: ROUND_ANSWER_UNCONFIRMED,
}

export const COMPLETE_ERRORS: ErrorCopy = {
  status: { 404: 'This round could not be found. Your answers are saved; go back to Home to see your progress.' },
  fallback: 'Your results did not load. Your answers are saved, so try again.',
}
