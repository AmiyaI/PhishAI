// Turns a Retry-After value into words: seconds until a daily quota resets, or
// how long to wait before retrying when the service is busy.

type Options = {
  /** The moment the response arrived. */
  now: Date
  /** IANA time zone for the clock time. Undefined uses the browser's own zone. */
  timeZone?: string | undefined
}

function plural(count: number, unit: string): string {
  return `${count} ${unit}${count === 1 ? '' : 's'}`
}

/** "3 hours and 12 minutes", "1 hour", "45 minutes" or "less than a minute". */
export function formatDuration(seconds: number): string {
  if (seconds < 60) return 'less than a minute'
  const minutes = Math.ceil(seconds / 60)
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  if (hours === 0) return plural(rest, 'minute')
  if (rest === 0) return plural(hours, 'hour')
  return `${plural(hours, 'hour')} and ${plural(rest, 'minute')}`
}

function dayKey(date: Date, timeZone: string | undefined): string {
  return new Intl.DateTimeFormat('en-US', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' }).format(date)
}

/** "It resets in 3 hours and 12 minutes, at 7:00 PM." with "tomorrow" when the reset falls on the next local day. */
export function describeReset(seconds: number, { now, timeZone }: Options): string {
  const reset = new Date(now.getTime() + seconds * 1000)
  const clock = new Intl.DateTimeFormat('en-US', { timeZone, hour: 'numeric', minute: '2-digit' }).format(reset)
  const day = dayKey(reset, timeZone) === dayKey(now, timeZone) ? '' : ' tomorrow'
  return `It resets in ${formatDuration(seconds)}, at ${clock}${day}.`
}

/** "Try again in 2 seconds." Short waits are counted in seconds, longer ones in minutes. */
export function describeWait(seconds: number): string {
  const wait = seconds < 60 ? plural(seconds, 'second') : plural(Math.ceil(seconds / 60), 'minute')
  return `Try again in ${wait}.`
}

/** The next midnight UTC, when the daily limits reset, said in the learner's own time: "It resets in 3 hours and 12 minutes, at 7:00 PM." */
export function describeDailyReset(now = new Date(), timeZone?: string): string {
  const midnight = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1)
  return describeReset(Math.max(0, Math.round((midnight - now.getTime()) / 1000)), { now, timeZone })
}
