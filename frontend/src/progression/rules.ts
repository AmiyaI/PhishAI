// The numbers of the progression rules that the screens state in words. The rules live in
// the API (docs/progression.md); scripts/progression-rules.test.ts holds every value here to
// that document, so changing a rule there fails until the site follows. Screens take these
// through the copy helpers in copy.ts and never type the numbers themselves.

/** XP for a right review, while the day's review allowance lasts. */
export const REVIEW_XP = 5
// The daily limits (3 reviews and 2 analyses a day) and the analysis award are not here: the
// screens show what the API reports (`today.reviewXpLeft`, `today.analysisXpLeft`, the analysis
// `progression.xpAwarded`), and the guard holds the fixtures their tests use to the document.
/** Items in a round. */
export const ROUND_ITEMS = 8
/** A round closes this long after it opens, whatever has been answered. */
export const ROUND_MINUTES = 30
/** How long playing a round takes, as the screens say it ("about 3 minutes"). Not a rule: a promise to keep honest in usability. */
export const ROUND_ABOUT_MINUTES = 3
/**
 * The lowest scenario difficulty (1 to 5) in the hardest tier: tier 3 holds difficulties 4 and 5.
 * The round shows a "Hard" tag on these items once they are answered, never before, and a right
 * answer on one is a hard catch (src/reward/moments.ts). The answer tells the difficulty
 * (contract 1.8.0; an API before it sent it on the item); the tier is the rule.
 */
export const HARD_DIFFICULTY = 4
