# Progression

XP, levels, the daily streak, the hidden skill estimate, rounds,
achievements and certificate assessments. Approved by the owner on
2026-11-23: XP and 20 levels are the visible progression, a hidden skill
estimate chooses difficulty only, there are no leaderboards, and certificates
are assessment based, valid 12 months with a refresh reminder at 6.

The rules are pure functions in `backend/src/phishai/domain/progression/`
(one module per section below), with every number in a frozen rules object
next to the reason for it. They do no I/O and take the clock, the time zone
and the random number generator as arguments, so the same inputs always give
the same answer. Nothing here is wired into storage, the API or the site yet;
the last section lists what that needs.

## Principles

- Reward telling phishing from legitimate messages, never the number of
  "phishing" verdicts or speed. Phishing and legitimate items pay the same,
  and nothing pays unless the learner's recent answers show they can tell the
  two apart.
- Never take anything away. Wrong answers earn nothing; XP never decreases.
- Short, frequent, low stakes practice, which is what the evidence supports;
  a soft daily cap so a binge does not outpace steady practice, and a hard one
  so nothing can farm without limit.
- Every reward is computed by the server from the recorded attempt. The
  client sends a verdict, nothing else. The client also says which time zone
  it is in, so every rule that uses the zone must hold up against a client
  that changes it at will.
- An item counts once. Practice feedback reveals the answer, so an item the
  learner has been served before, by scenario or by template, is not fresh:
  it earns no XP, moves no rating and advances no achievement.

## Time (`days.py`)

Two kinds of question, never mixed:

- **A duration** (a time limit, a grace period, a retake wait, a round's
  expiry) is arithmetic on UTC instants. Python adds a `timedelta` to an aware
  datetime on its wall clock, so "30 minutes after 01:50" on the night clocks
  go back used to be 90 elapsed minutes. Every instant is converted to UTC
  first: `days.utc`, and the `Instant` type that every model field uses.
- **A calendar question** (which local day, which ISO week, a date months
  later) is answered on the local date of an instant in the learner's IANA
  zone. A gap between days is a count of local dates, never elapsed hours
  divided by 24.

**The learner's day.** The streak, the daily XP caps, the first round bonus
and the review and analysis limits all ask one question, answered by
`days.day_step(mark, instant, zone)`: is this a new day for the learner? The
current day is a `DayMark`: its local date and the instant that date ended
in the zone where it was counted. An instant starts a new day when its local
date in the zone given now is later than the counted date and later than
every local date in this zone that the counted day overlapped. So:

- In one zone it is the calendar: a new date is a new day, 23:59 and 00:01
  are two days, the 23 and 25 hour days of a clock change are one day each,
  and a date the zone skipped (Samoa skipped 30 December 2011) was not
  missed.
- A new day always begins after the previous one ended in real time, so no
  choice of zone can start a second day while the first is still running
  anywhere, and a date label is never counted twice.
- Missed days are the existing local dates of the current zone strictly
  between the counted day and this one.

The cost is on travelers: flying east, a round can fall on a date the
previous day still overlapped and not count as a new day (the streak does
not break, it is delayed by a day); after a long trip west and back, a day
can take the weekly freeze. A round played in a zone to the west never
stretches the counted day, because otherwise two rounds every other day,
with a zone change between them, would keep a daily streak.

**Bounds that do not depend on the client's zone.** Consecutive days are
disjoint local days. In the zone database every local date from 2025 to 2037
is 22 to 26 hours long (Antarctica/Troll moves its clocks by two hours;
pinned by `test_days.py`). An accounting day is opened by an instant inside
its own local date, so it begins at most 26 hours before it opens, and
consecutive days begin at least 22 hours apart. Hence:

- At most 3 days open in any 24 elapsed hours, so at most 4 days earn in any
  24 hours: at most 4 x 300 = 1,200 XP, whatever the zones (in one zone at
  most 3 days, and 2 except around a clock change).
- At most 34 days open in any 30 days (in one zone 30 or 31), so at most 35
  days earn in 30 days: 10,500 XP at most, against 9,300 for someone who
  plays every day at the cap in one zone.

`test_xp.py` checks both against adversarial play that reports, every few
minutes to hours, whichever zone would open a new day soonest (it reaches 2
days in 24 hours and 31 in 30 days: hopping gains nothing over playing
across a clock change in one zone).

## Rounds (`rounds.py`)

**Composition** (`compose_round`).

- 8 items. The number of legitimate items is drawn from 3 to 5: half on
  average, never a fixed split a learner could count on.
- Only practice items the learner has never been served, by scenario or by
  template, and at most one item of a template.
- About half of each class (rounded up) carries the learner's weakest red
  flag categories, taken in turn from the weakest. For legitimate items the
  categories are the warning signs they resemble without being one.
- Items are at the tier the skill estimate prefers for their channel
  (`skill.preferred_tiers`), or the nearest the pool has; a weak category slot
  takes the nearest item with that category, which can be a tier away.
- A short pool gives a smaller plan, never a crash, and reports each class
  that fell short. A plan with fewer than 3 items of a class makes a round
  that does not count, so the caller should generate items instead of
  serving it.
- Deterministic: the same pool order, inputs and seed give the same plan.

**Playing.** A `Round` is the declared list of served items, each marked
fresh or not, with the time it opened and its expiry (30 elapsed minutes
later). `close_round` records every declared item, answered or not. Starting
a new round while one is open closes the open one first (`start_round`), so
a learner cannot keep rounds open and answer only the easy items.

| A closed round | When | Earns |
|---|---|---|
| `counts` | every item answered before it expired, and its fresh items alone hold at least 3 of each class | everything |
| `too_few_fresh` | finished, but fewer than 3 fresh items of a class | the streak day only |
| `too_small` | fewer than 3 items of a class | nothing |
| `abandoned` | not every item answered before it expired, or closed by a new round | nothing; its unanswered fresh items count as misses for the skill estimate, achievements and recent calls |

## XP (`xp.py`)

A round's XP is settled when it closes (`round_xp`), so the site shows it as
a count up at the end of the round. Only a round that counts earns.

| Source | XP | Conditions |
|---|---|---|
| Correct call | 10 x tier multiplier: 10, 15, 20 for tiers 1, 2, 3 | A fresh item, right, at a plausible speed, by a learner who shows discrimination (below). Same for phishing and legitimate |
| Daily soft cap | Past 150 XP in a day, item and completion XP pay a quarter, rounded down per item (2, 3, 5) | And only for a balanced round. An item that straddles 150 pays full up to 150 and a quarter of the rest |
| Round completion | 10 | A balanced round: more than half the fresh items right in both classes |
| First round of the day | 10 | The first round of the day that earns |
| Review of a past miss | 5, at most 3 a day | Answered correctly, at a plausible speed, by a learner who shows discrimination |
| Analyzing a real message | 10, at most 2 a day | Each analysis is a model call under the analyzer's own quota |
| Daily hard cap | 300 from every source | About 2 rounds at full rate and 8 more at a quarter |

Tiers fold the scenario difficulty (1 to 5) into three: 1 and 2 are tier 1, 3
is tier 2, 4 and 5 are tier 3 (`items.tier_for_difficulty`).

**Discrimination.** Nothing pays unless the learner's recent answers tell
the classes apart: balanced accuracy (the mean of the share of phishing items
caught and the share of legitimate items cleared) of at least 65 percent over
their last 50 fresh phishing and 50 fresh legitimate items, the closing round
included (`RecentCalls`, kept with the profile). Until there are 10 of each
(about three rounds), the round itself must be balanced. A responder who does
not discriminate has an expected balanced accuracy of exactly 50 percent,
whatever their bias:

| Responder, full windows | Clears the bar |
|---|---|
| Always phishing, always legitimate | never |
| Random | 0.18 percent of rounds (P(Bin(100, 1/2) >= 65)) |
| Right 65 percent of the time | 55 percent |
| Right 70 percent | 88 percent |
| Right 80 percent | 99.985 percent |

The bar needs many calls, not one round: a random responder gets a single 8
item round balanced about one time in five, and with only the last 20 of
each class it would still clear the bar 4 rounds in 100, which a bot playing
all day turns into about 120 XP a day.

**Implausibly fast answers** earn nothing and count as not credited
everywhere. The time required is the content length at 100 characters a
second (about 1,000 words a minute: four times the average adult silent
reading speed of about 240 and beyond skimming, so no one who read the item
is caught), at least 2 seconds and at most 8 (`items.AnswerTimeRules`). The
server measures it, from serving the item to receiving the answer. A
negative, infinite or NaN time is refused when the answer is recorded
(`Seconds`), never paid.

### Anti-farming, in numbers

XP over 30 days from a new account, tier 1 rounds of 8 fresh items with the
composer's split, at a plausible speed; means over many seeded runs (one run
per volume is pinned exactly in `test_strategies.py`).

| Strategy | 1 round a day | 4 a day | 10 a day | 100 a day |
|---|---|---|---|---|
| Perfect | 3,000 | 5,820 | 9,000 | 9,000 |
| Accurate, 85 percent | 2,562 | 5,418 | 7,931 | 9,000 |
| Beginner, 70 percent | 1,784 | 4,522 | 6,104 | 9,000 |
| Random | 59 | 64 | 87 | 416 |
| Alternating | 56 | 51 | 107 | 348 |
| Always phishing | 0 | 0 | 0 | 0 |
| Always legitimate | 0 | 0 | 0 | 0 |

Per day once the windows are full (days 21 to 30): accurate play 85, 182,
266 and 300; random 0, 0, 2.5 and 5; alternating 0, 0.4, 2 and 9. What a
random responder earns comes almost all from its first three rounds, before
its calls are known. At 100 rounds a day (800 fresh items a day, more than
the pool can serve for long) it earns 1.7 percent of accurate play per day
once known. Over a longer horizon a responder without discrimination earns
nothing more, while an accurate learner moves up to tiers 2 and 3 (15 and 20
XP an item).

## Levels (`levels.py`)

From level n to n + 1 takes 80 + 20(n - 1) XP, a linear progression: early
levels come within the first few rounds, later ones about every two weeks.
Past level 20 the level stays 20 and total XP keeps counting. A title belongs
to a band of levels and is the highest one reached.

| Level | Starts at XP | Step to next | Title |
|---|---|---|---|
| 1 | 0 | 80 | Trainee |
| 2 | 80 | 100 | Trainee |
| 3 | 180 | 120 | Observer |
| 4 | 300 | 140 | Observer |
| 5 | 440 | 160 | Analyst |
| 6 | 600 | 180 | Analyst |
| 7 | 780 | 200 | Analyst |
| 8 | 980 | 220 | Investigator |
| 9 | 1,200 | 240 | Investigator |
| 10 | 1,440 | 260 | Investigator |
| 11 | 1,700 | 280 | Specialist |
| 12 | 1,980 | 300 | Specialist |
| 13 | 2,280 | 320 | Specialist |
| 14 | 2,600 | 340 | Hunter |
| 15 | 2,940 | 360 | Hunter |
| 16 | 3,300 | 380 | Hunter |
| 17 | 3,680 | 400 | Sentinel |
| 18 | 4,080 | 420 | Sentinel |
| 19 | 4,500 | 440 | Sentinel |
| 20 | 4,940 | | Guardian |

Pacing at one typical round a day (6 of 8 right at tier 1, balanced, plus
both bonuses: 80 XP, computed through the XP rules in `test_levels.py`):
level 2 on day 1, level 5 on day 6, level 10 on day 18, level 20 on day 62.

## Daily streak (`streak.py`)

- A streak day is a learner day (`days.day_step`) on which they finished a
  round that is big enough (`counts` or `too_few_fresh`). An abandoned round,
  or one with fewer than 3 items of a class, never extends a streak.
- One free freeze per ISO week (the ISO year and week of the missed date)
  covers a single missed date, automatically. It is recorded
  (`lastFreezeDay`, and `frozenDay` on the update) so it can be shown. The
  frozen date keeps the streak alive without adding to it.
- Two or more missed dates, or a missed date in a week whose freeze is used,
  start the streak again at 1. The longest streak is kept.
- Milestones at 3, 7, 30 and 100 days are reported on the completion that
  reaches them.
- Outcomes of a completion: extended, freeze used, reset, already counted
  (not a new day), not counted (the round did not count).

Property tests (`test_streak.py`) check, at sampled clock changes of every
IANA zone on the machine (always including offsets of 30 and 45 minutes, the
date line, daylight saving in both hemispheres, changes at midnight and at
00:01, and the zones that skipped a day): consecutive local dates extend by
exactly one, skipping one date uses the freeze, skipping two resets, and no
sequence counts a date twice.

## Hidden skill estimate (`skill.py`)

Used only to choose difficulty, never shown. Only fresh answers move it, and
the unanswered items of a closed round count as misses (`record_round`), so
repeating items, abandoning rounds or skipping hard items can never raise it.

| Quantity | Rule | Default |
|---|---|---|
| Rating per channel | Elo style, starts at 1,000 | |
| Tier difficulty ratings | fixed | 800, 1,000, 1,200 |
| Expected success | P = 1 / (1 + 10^((d - r) / 400)) | new learner: 0.76, 0.50, 0.24 |
| Update | r' = r + K (o - P), o = 1 if correct and not too fast | |
| Step size | K = 16 + 48 (u - 60) / 290 | 64 new, 16 settled |
| Uncertainty, playing | u' = max(60, 0.95 u) | 350 to 60 in 35 answers |
| Uncertainty, inactivity | u = min(350, sqrt(u^2 + c^2 t)), c^2 = (350^2 - 60^2) / 180 | back to 350 after 180 days |
| Tier choice | the tier whose P is closest to the target; the easier on a tie | target 0.80 |

A new learner starts on tier 1 and moves to tier 2 at a rating of about
1,160 and tier 3 at about 1,360. Six months to full uncertainty follows the
finding that training gains are gone by about six months (Reinheimer et al.,
SOUPS 2020).

**Target 0.80.** Wilson et al. (2019, "The Eighty Five Percent Rule for
optimal learning") find learning fastest near 85 percent accuracy. The
earlier proposal of 60 to 75 percent has learners wrong one time in three,
which reads as failure in a short voluntary round. 0.80 is the middle of the
0.75 to 0.85 band, so an estimate a few points off either way still lands in
it.

## Achievements (`achievements.py`)

Earned once, kept for good. Rounds are recorded when they close
(`record_round`, finished or not); only fresh items count, a fresh item left
unanswered counts as a miss, and the round achievements need a round that
counts. `award` marks new ones earned inside the stats, so awarding again
earns nothing.

| Achievement | Criterion | Hidden |
|---|---|---|
| First catch | Identify a phishing message correctly | |
| Clean round | Every item of a full round (8) right | |
| Steady | Keep a 3 day streak | |
| Week | Keep a 7 day streak | |
| Month | Keep a 30 day streak | |
| Level head | 5 hard (tier 3) legitimate items in a row correct; other items neither count nor break the run | |
| No overreach | A round with at least 3 legitimate items (every round that counts has them), no false alarm, and more than half the phishing caught | |
| Triple channel | 5 correct calls in each of email, voice and web | |
| Domain eye | Mastery of lookalike domains | |
| Cool under pressure | Mastery of urgency or threats | |
| Credential guard | Mastery of credential requests | |
| Sender check | Mastery of sender mismatches | |
| Comeback | Mastery of a category that was once weak | yes |
| Reporter | 5 real messages checked with the analyzer | |
| Certificate earned | A certificate assessment passed | |

**Category mastery**: the category's window (whether each of the last 10
fresh phishing items carrying that red flag was caught, correctly and at a
plausible speed) holds at least 8 answers with at least 90 percent caught,
and the legitimate window (the last 10 fresh legitimate items) holds at
least 8 with at least 80 percent cleared. A guesser meets the category bar on
a given window with probability at most 1 in 93, and answering "phishing" to
everything masters nothing. "Once weak" (for Comeback): the window held at
least 5 answers with half or more missed. Comeback is hidden because showing
it before it is earned would tell a learner they were weak.

## Certificate assessments (`certificates.py`)

Assessment-based certificates: a record that a learner passed a PhishAI
assessment. Product copy never calls one a certification, which implies an
accredited certification body (ISO/IEC 17024); the only use of the word is
the disclaimer saying it is not one. Every certificate shows:

> This certificate recognizes completion of a PhishAI assessment. It is not
> an accredited certification, does not carry CPE/CEU credit, and does not
> satisfy any regulatory training requirement.

| | Phishing Spotter | Phishing Defender |
|---|---|---|
| Items | 15 phishing, 15 legitimate | 20 phishing, 20 legitimate |
| Tier mix per class | 5 / 6 / 4 | 2 / 8 / 10 |
| Each channel, per class | at least 3 | at least 4 |
| Pass | at least 12 caught and at most 3 legitimate flagged | at least 17 caught and at most 3 legitimate flagged |
| Time limit | 30 minutes (60 s an item) | 45 minutes (about 67 s an item) |

Both bars must be met. An unanswered item counts against the learner (a miss
or a false alarm), so skipping never helps. Answers arriving within 30
seconds after the limit still count (network delay). The limit, the grace
and the retake wait are elapsed time, checked at every clock change of every
zone.

Exact pass probabilities (`pass_probability`, pinned in the tests; unchanged
by this revision), for a responder who says "phishing" to each phishing item
with the hit rate and to each legitimate item with the false alarm rate:

| Responder | Spotter | Defender |
|---|---|---|
| Pure guesser | 81 / 262,144 = 0.031 percent | 1,825,201 / 2^40 = 0.00017 percent (about 1 in 600,000) |
| Always phishing | 0 | 0 |
| Always legitimate | 0 | 0 |
| Right on 95 percent of each class | 99 percent | 97 percent |
| Right on 90 percent | 89 percent | 75 percent |
| Right on 85 percent | 68 percent | 42 percent |
| Right on 75 percent | 21 percent | 5 percent |

**Defender bar.** 85 percent each way (17 of 20 caught, at most 3 of 20
flagged) on mostly hard items, against Spotter's 80 percent on mostly easy
ones. Symmetric because both errors matter: a missed phish costs an account,
a false alarm costs trust in real messages. A stricter false alarm bar (at
most 2) would drop a 90 percent learner's pass chance from 75 to 59 percent
while guessers are already at 1 in 600,000, so it would only make a single
slip decisive. Near the bar the uncertainty is wide (12 of 15 is consistent
with a true rate from about 52 to 96 percent), so a pass means "likely
competent" on these items, nothing more.

**The assessment pool is separate from practice.** Forms draw only on items
marked `use: assessment`, which practice never serves. The alternative, letting
practice items return to forms after some days or attempts, would score
memory: practice feedback reveals every answer, and a learner who practices
daily meets hundreds of items a month, so the returned items would be the
ones they know. With a separate pool, a learner is excluded only from the
assessment items and templates of their own earlier attempts, at most one
form per attempt with attempts at least 24 hours apart, so exclusion grows
slowly and practice volume never starves forms. A form holds at most one
item of a template.

**Forms** have the exact tier quotas and channel minimums per class. The
allocation of items to channel and tier is a minimum cost flow (unseen items
are free, an item that would have to be generated costs 1, channel minimums
are met first), so a form is refused only when no valid form exists, and
`FormUnavailableError.missing` lists the fewest items, by class, channel and
tier, whose generation makes one possible. Tests check both against brute
force over random pools. No feedback until the end.

**Retakes.** 24 elapsed hours after a failed attempt. A form left open fails
when it expires, so opening forms to see items and abandoning them waits as
long as failing. While a form is open no other can start. After a pass, no
retake until the refresh is due; then a new assessment renews it.

**Validity**, on the learner's local dates: issued on the local date of the
pass, refresh due on the same day 6 months later, expired from the same day
12 months later (a short month clamps the day, so 31 August refreshes on 28
or 29 February). Revocation is stored with the certificate, not computed.

## Invariants the tests enforce

- Durations: a form expires exactly its time limit after issue, answers
  count for exactly 30 seconds more, a retake opens exactly 24 elapsed hours
  after a fail, a round expires exactly 30 minutes after it opens, in every
  zone and across clock changes.
- Days: in one zone, consecutive local dates extend the streak by exactly
  one, one skipped date uses the freeze, two reset, and no sequence counts a
  date twice; across zones a new day never begins before the last one ended.
- XP: at most 300 a day from every source; at most 1,200 in any 24 elapsed
  hours and 35 days' worth in any 30 days whatever the zones; never negative,
  never more than an item's value, nothing for an item that is not fresh,
  right and plausible, nothing for a round that does not count, nothing
  without discrimination.
- Always answering one verdict earns no XP at all; random and alternating
  answers earn on average under 5 percent of accurate play at every volume
  (one seeded run per volume pinned).
- Items seen before move no rating and advance no achievement; unanswered
  items of a closed round count as misses.
- Forms exist exactly when brute force says they can, and the missing items
  reported are the fewest that make one.

## Differences from the first draft of the design

The first draft (`gamification-design-draft.md`, before the owner's
feedback) and the XP research proposal differ from what is built here:

- **Visible progression**: the draft's visible skill rating and rating band
  titles (Observer, Checker, Analyst, Examiner, Sentinel) became XP and 20
  levels with the hidden rating choosing difficulty only, as approved.
- **Level 20 title**: the approved list ended with Defender, which collides
  with the Phishing Defender certificate. The title is now Guardian; the
  certificate names are as approved.
- **Legitimate share**: the draft asked for 30 to 40 percent legitimate items.
  Rounds draw 3 to 5 of 8 (37.5 to 62.5 percent, half on average), because a
  fixed or mostly phishing mix lets "phishing" to everything look accurate
  and lets a learner count the split to work out the last answers.
- **No +5 XP for naming the red flag**: the research proposal paid 5 for
  identifying the red flags. Rounds ask only for a verdict, so there is
  nothing to grade yet; it can come back as its own rule with a step that
  asks for the red flag.
- **Difficulty target 0.80**, between the draft's 85 percent and the
  research's 60 to 75 percent (reasons above).
- **XP needs discrimination**: the research's anti-farming (balanced
  accuracy for the round bonus, a quarter rate past 150 a day) let always
  "phishing" earn about half of accurate play and blind grinding earn
  without limit (922 XP in a day). Added: the bar on recent calls, the
  balanced round past the soft cap, the hard cap of 300, and the first round
  bonus now needing discrimination too (the draft paid it whatever the
  accuracy; showing up is what the streak rewards).
- **Fresh items only**: the research's "a template already answered
  correctly pays 0" became "an item or template ever served counts nowhere":
  no XP, rating or achievement progress.
- **XP at round end**: the research showed "+10" per answer; XP is now
  settled when the round closes, so it is shown as a count up at the end.
- **Review XP** needs discrimination too; analysis XP does not (it is a model
  call under its own quota).
- **Achievements**: "Certified" is "Certificate earned" (product copy never
  says certified or certification). Steady reads "Keep a 3 day streak"
  because it follows the streak, freeze included. No overreach adds "more
  than half the phishing caught", or answering "legitimate" to everything
  would earn it every round. Clean round needs a full round of fresh items.
- **Certificate tiers**: the draft's Foundation (20 items, at least 85
  percent, at most 15 percent false alarms) and Practitioner (40 items, at
  least 90 percent, rating at least 1,500, every category at least 70
  percent) became Spotter (30 items) and Defender (40), each with separate
  bars for hits and false alarms so neither one-verdict strategy can pass. No
  rating gate, because the rating is hidden and not a credential; no
  per-category gate, because a form holds too few items per category to
  measure one.
- **Exam pool**: the draft's "rotated pool" is a separate assessment pool
  (reasons above).
- **Wording**: the draft's footer "Issued by PhishAI. Not an accredited
  qualification." became the approved disclaimer above.

## Claims

From the evidence review (UCSD Health, ETH Zurich and other large studies:
training barely changes real click rates; gains fade within about six months).

We may say:
- "Practice telling phishing from real messages, with instant feedback."
- "Covers email, voice calls and web pages, including real messages that look
  suspicious."
- "Earn a certificate showing you passed a PhishAI assessment."
- That a certificate records a result on our assessment items, on a date,
  valid for 12 months.

We may not say:
- That PhishAI reduces click rates, breaches or risk, or changes behavior.
- That a certificate is a certification, accredited, or carries CPE/CEU
  credit, or that it satisfies HIPAA, SOC 2, ISO 27001, PCI DSS or any other
  requirement; say nothing about compliance at all.
- That passing proves competence beyond "likely competent" on our items, or
  that skill lasts.
- Anything about other learners' results (there are no leaderboards).

## What the wiring needs

The follow-up pull request connects these functions to storage, the API and
the site. Contract first (`api/openapi.yaml`).

**The time zone.** The site sends the learner's IANA zone; validate it with
`zoneinfo` (unknown zone: 400) and store it on the profile. Rate limit
changes: accept a different zone at most once in any 24 elapsed hours and
otherwise keep using the stored one (a traveler changes zone a few times a
trip; anything more often is a client trying zones). The pure rules already
bound what a changing zone can gain (above); the rate limit keeps that from
being probed at all. Pass the stored zone, as a `ZoneInfo`, to every function
that takes one.

**Stored per learner** (in the versioned profile item or beside it, written
in the same transaction as the event so retries cannot inflate anything):
- `totalXp`; level and title are derived from it, never stored.
- `DayLedger` (`day`, `xp`, `firstRoundPaid`, `reviews`, `analyses`): pass it
  to `round_xp`, `review_xp` and `analysis_xp` and store what they return.
  Never key daily limits on the UTC quota day or on a local date computed
  elsewhere.
- `RecentCalls` (the last 50 fresh calls of each class).
- `StreakState` (`current`, `longest`, `day`, `lastFreezeDay`). The existing
  `currentStreak` in the profile is a run of correct answers, not this
  streak; show it as a run or retire it.
- `SkillEstimate`: ratings are floats, which the DynamoDB serializer rejects;
  store them as `Decimal` (or rounded to two places).
- `AchievementStats`, including `earned`.
- Every scenario id and template id the learner has been served, in practice
  and in assessments, forever: an item is fresh exactly when neither is in
  them. Mark items as served when they are served, not when answered. This
  grows by about 8 ids a round, so keep it in its own item or table per
  learner, not in the profile item.
- The open round: id, served items with `fresh` and `contentChars`, opened
  and expiry times, when each item was served (the answer time is measured by
  the server), answers so far. At most one per learner.
- Per assessment attempt: form id, tier, items, issued and expiry times,
  responses, submitted time, score. Per certificate: random credential id,
  tier, issued and expiry dates (local dates), status (active or revoked),
  opt-in display name, scores, form id, version.

**Pool.** Rounds and forms draw from a shared pre-generated pool (approved:
generated once, served to many), since eight model calls a round would
exceed the per learner quota. Each pool item needs its id, template id,
tier, channel, answer, categories and use (practice or assessment);
legitimate items need the categories of the warning signs they resemble,
which the generation plan does not produce yet. Keep the assessment pool
separate from the start. When `compose_round` reports a shortfall that
leaves fewer than 3 of a class, or `build_form` raises
`FormUnavailableError`, generate the items it names (`missing`) instead of
serving a round that does not count or failing the learner.

**API shapes** (to be designed in the contract):
- Start a round: `start_round` with the open round, if any; record the round
  it closed (below) first, then return the new round's id and item views.
- Answer a round item: store the `Answer` (verdict and server measured time)
  and return the existing grade result. No XP yet.
- Finish a round (all items answered), or find it expired on the next
  request: `close_round`, then record it (below) and return `RoundXp`, the
  `StreakUpdate`, new achievements and levels.
- Progress: `LevelProgress`, `StreakView` (`streak_status`), the achievement
  catalog with earned ones marked and hidden unearned ones left out.
- Review a past miss, and the analyzer response: their XP.
- Assessments: start (refused with the `Eligibility` reason and
  `availableAt` when not allowed), submit (returns `AssessmentScore`), and a
  public verification page per credential id.

**Events, in this order, each in one transaction:**
1. A closed round (finished, abandoned or superseded): `round_xp` (stores the
   new `DayLedger` and `RecentCalls`), `skill.record_round`,
   `achievements.record_round`, `streak.record_completion`,
   `achievements.record_streak` with the new current streak, `award`,
   `levels_gained`.
2. Review: `review_xp`. Analysis: `analysis_xp`, `record_analysis`, `award`.
3. Assessment passed: issue the certificate on
   `days.local_date(submitted_at, zone)`, `record_certificate`, `award`.

**Check before relying on it:** that the Lambda Python 3.14 runtime ships the
IANA time zone database that `zoneinfo` reads; if not, add the `tzdata`
package. The tests fail, rather than pass on nothing, when the database is
missing.
