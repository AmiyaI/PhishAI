// CI splits the end to end suite across machines (.github/workflows/ci.yml, job
// frontend-e2e): each runs `pnpm test:e2e` with E2E_SHARD=<current>/<total>,
// the same split as Playwright's --shard. Unset, the whole suite runs.

export type Shard = { current: number; total: number }

/** The shard named by E2E_SHARD, or null when it is unset. A malformed value throws, so a typo never runs a different split. */
export function parseShard(value: string | undefined): Shard | null {
  if (value === undefined || value === '') return null
  const match = /^([1-9]\d*)\/([1-9]\d*)$/.exec(value)
  if (!match) throw new Error(`E2E_SHARD must look like 2/4 (this shard of that many), not ${JSON.stringify(value)}`)
  const current = Number(match[1])
  const total = Number(match[2])
  // Past Number.MAX_SAFE_INTEGER digits round (or become Infinity), and the comparison below would lie.
  if (!Number.isSafeInteger(current) || !Number.isSafeInteger(total)) throw new Error(`E2E_SHARD ${value} holds a number too large to read exactly`)
  if (current > total) throw new Error(`E2E_SHARD ${value} names a shard past the last one`)
  return { current, total }
}
