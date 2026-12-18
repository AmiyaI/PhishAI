/**
 * The keys a page has already acted on once (a moment played, a line announced), newest last,
 * holding at most `limit`: the oldest goes first. A page open for a long session (round after
 * round) keeps its memory bounded, while every key that can still be shown again is kept, as long
 * as the limit is well above what one screen shows.
 */
export class RecentKeys {
  readonly #keys = new Set<string>()
  readonly #limit: number

  constructor(limit: number) {
    this.#limit = limit
  }

  has(key: string): boolean {
    return this.#keys.has(key)
  }

  /** Adds the key as the newest (again, if it was there), and forgets the oldest past the limit. */
  add(key: string): void {
    this.#keys.delete(key)
    this.#keys.add(key)
    for (const oldest of this.#keys) {
      if (this.#keys.size <= this.#limit) break
      this.#keys.delete(oldest)
    }
  }

  get size(): number {
    return this.#keys.size
  }
}
