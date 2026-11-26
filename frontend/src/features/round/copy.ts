import type { ErrorCopy } from '../../api/errorMessage.ts'

export const ANSWER_ERRORS: ErrorCopy = {
  status: {
    404: 'This message is no longer part of your round. Reload the page to see where your round stands.',
    409: 'This round has closed, so this answer was not recorded.',
  },
  fallback: 'Your answer was not recorded. Try again.',
}

export const COMPLETE_ERRORS: ErrorCopy = {
  status: { 404: 'This round could not be found. Your answers are saved; go back to Home to see your progress.' },
  fallback: 'Your results did not load. Your answers are saved, so try again.',
}
