import { ApiError } from '../../api/client.ts'

/**
 * Preparing a round when the shared pool holds too few scenarios this learner has not
 * seen (409 pool_exhausted). Each fill asks the API to generate one scenario (10 to 30
 * seconds, one unit of the `pool` quota); its answer says how many are still needed.
 *
 * The decisions are a pure reducer so they can be tested exhaustively, and it can never
 * spin forever: it makes at most the fills today's limits allowed when it began
 * (`fillsAvailable`), stops on a quota refusal, an out of practice answer or a failed
 * generation, and after three busy answers in a row (each waited out for its Retry-After).
 */
export type FillStop = 'quota' | 'out-of-practice' | 'limit' | 'busy' | 'failed' | 'unread'

export type FillState = {
  status: 'filling' | 'waiting' | 'ready' | 'stopped'
  /** New scenarios still needed before a round can start, as last reported. */
  itemsNeeded: number
  /** Made by this learner's requests since preparing began. */
  made: number
  /** Fills still allowed by the budget preparing began with. */
  fillsLeft: number
  /** Busy (503) answers in a row. */
  busy: number
  /** Epoch milliseconds to try again after, while waiting. */
  retryAt: number | null
  stop: FillStop | null
  /** The error that stopped preparing, for its message. */
  error: unknown
}

export type FillEvent =
  /**
   * A scenario was written, and the progression read after it says what is still needed and how
   * many fills are left today. Never the fill's own count: after a fully wrong round it can lag
   * the read, so neither what is shown nor whether to go on is taken from it.
   */
  | { type: 'filled'; itemsNeeded: number; fillsAvailable: number }
  /** A scenario was written, but the read that says what is still needed failed: the count is not known, so preparing stops until it is read again. */
  | { type: 'unread'; error: unknown }
  /** The progression was read again after `unread`: the counts it holds now. */
  | { type: 'checked'; itemsNeeded: number; fillsAvailable: number }
  /** 409 conflict: the pool already holds a round for this learner. */
  | { type: 'pool-ready' }
  /** `error` carries what the API said with it (its `practice`, when practice returns). */
  | { type: 'out-of-practice'; error?: unknown }
  | { type: 'busy'; retryAfterSeconds: number | null; now: number }
  | { type: 'quota'; error: unknown }
  | { type: 'failed'; error: unknown }
  /** The wait after a busy answer is over. */
  | { type: 'resume' }
  /** The learner asked to try again after preparing stopped. */
  | { type: 'retry'; itemsNeeded: number; fillsAvailable: number }

export const MAX_BUSY = 3
/** How long to wait after a busy answer that did not say. */
export const DEFAULT_BUSY_SECONDS = 5

export function startFilling(itemsNeeded: number, fillsAvailable: number): FillState {
  const base = { itemsNeeded, made: 0, fillsLeft: fillsAvailable, busy: 0, retryAt: null, error: null }
  if (itemsNeeded <= 0) return { ...base, status: 'ready', stop: null }
  if (fillsAvailable <= 0) return { ...base, status: 'stopped', stop: 'limit' }
  return { ...base, status: 'filling', stop: null }
}

function stopped(state: FillState, stop: FillStop, error: unknown = null): FillState {
  return { ...state, status: 'stopped', stop, error, retryAt: null }
}

export function fillReducer(state: FillState, event: FillEvent): FillState {
  switch (event.type) {
    case 'filled': {
      const next = { ...state, made: state.made + 1, fillsLeft: Math.min(state.fillsLeft - 1, event.fillsAvailable), itemsNeeded: event.itemsNeeded, busy: 0, retryAt: null }
      if (event.itemsNeeded <= 0) return { ...next, status: 'ready' }
      return next.fillsLeft <= 0 ? stopped(next, 'limit') : { ...next, status: 'filling' }
    }
    case 'unread': {
      // The write counts once, however many times the read after it is tried again.
      const again = state.stop === 'unread'
      return stopped({ ...state, made: again ? state.made : state.made + 1, fillsLeft: again ? state.fillsLeft : state.fillsLeft - 1, busy: 0 }, 'unread', event.error)
    }
    case 'checked': {
      const next = { ...state, fillsLeft: event.fillsAvailable, itemsNeeded: event.itemsNeeded, busy: 0, retryAt: null, stop: null, error: null }
      if (event.itemsNeeded <= 0) return { ...next, status: 'ready' }
      return event.fillsAvailable <= 0 ? stopped(next, 'limit') : { ...next, status: 'filling' }
    }
    case 'pool-ready':
      return { ...state, status: 'ready', itemsNeeded: 0, retryAt: null }
    case 'out-of-practice':
      return stopped(state, 'out-of-practice', event.error ?? null)
    case 'quota':
      return stopped(state, 'quota', event.error)
    case 'failed':
      return stopped(state, 'failed', event.error)
    case 'busy': {
      const busy = state.busy + 1
      if (busy >= MAX_BUSY) return stopped({ ...state, busy }, 'busy')
      return { ...state, busy, status: 'waiting', retryAt: event.now + (event.retryAfterSeconds ?? DEFAULT_BUSY_SECONDS) * 1000 }
    }
    case 'resume':
      return state.status === 'waiting' ? { ...state, status: 'filling', retryAt: null } : state
    case 'retry':
      return { ...startFilling(event.itemsNeeded, event.fillsAvailable), made: state.made }
  }
}

/** Of the scenarios this round needed, how many are ready: made, and made plus still needed. */
export function fillProgress(state: FillState): { done: number; total: number } {
  return { done: state.made, total: state.made + Math.max(0, state.itemsNeeded) }
}

/** Reads a fill's failure as the event the reducer understands: status first, then the problem code. */
export function fillEvent(error: unknown, now: number): FillEvent {
  if (!(error instanceof ApiError)) return { type: 'failed', error }
  if (error.status === 409) {
    if (error.code === 'out_of_practice') return { type: 'out-of-practice', error }
    // conflict: the pool already holds a round at this learner's level.
    if (error.code === 'conflict') return { type: 'pool-ready' }
    return { type: 'failed', error }
  }
  if (error.status === 429) {
    // A daily quota is a stop; API Gateway's own throttling is a short wait.
    return error.code === 'quota_exceeded' ? { type: 'quota', error } : { type: 'busy', retryAfterSeconds: null, now }
  }
  if (error.status === 503) return { type: 'busy', retryAfterSeconds: error.retryAfterSeconds, now }
  return { type: 'failed', error }
}
