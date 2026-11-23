# Progression

XP, levels, the daily streak, the hidden skill estimate, round composition,
achievements and certificate assessments. Approved by the owner on
2026-11-23: XP and 20 levels are the visible progression, a hidden skill
estimate chooses difficulty only, there are no leaderboards, and certificates
are assessment based, valid 12 months with a refresh reminder at 6.

The rules are pure functions in `backend/src/phishai/domain/progression/`
(one module per section below), with every number in a frozen rules object
next to the reason for it. They do no I/O and take the clock and the random
number generator as arguments, so the same inputs always give the same
answer. Nothing here is wired into storage, the API or the site yet; the last
section lists what that needs.

## Principles

- Reward correct calls, never the number of "phishing" verdicts or speed.
  Phishing and legitimate items pay the same, and the bonuses need accuracy
  on both.
- Never take anything away. Wrong answers earn nothing; XP never decreases.
- Short, frequent, low stakes practice, which is what the evidence supports;
  a soft daily cap so a binge does not outpace steady practice.
- Every reward is computed by the server from the recorded attempt. The
  client sends a verdict, nothing else.

## XP (`xp.py`)

| Source | XP | Conditions |
|---|---|---|
| Correct call | 10 x tier multiplier: 10, 15, 20 for tiers 1, 2, 3 | Same for phishing and legitimate. Nothing if wrong, if the learner was already rewarded for this scenario or its template, or if answered faster than reading allows |
| Daily soft cap | Item and round completion XP past 150 in a local day pay a quarter, rounded down (2, 3, 5) | An item that straddles 150 pays full up to 150 and a quarter of the rest |
| Round completion | 10 | Balanced accuracy: more than half right in both classes, with at least 2 items of each class |
| First round of the day | 10 | Any finished round, whatever the accuracy |
| Review of a past miss | 5, at most 3 a day | Only for answering it correctly this time |
| Analyzing a real message | 10, at most 2 a day | |

Tiers fold the scenario difficulty (1 to 5) into three: 1 and 2 are tier 1, 3
is tier 2, 4 and 5 are tier 3 (`items.tier_for_difficulty`).

**Implausibly fast answers** earn nothing. The time required is the content
length at 100 characters a second (about 1,000 words a minute: four times the
average adult silent reading speed of about 240 and beyond skimming, so no
one who read the item is caught), at least 2 seconds and at most 8 (an expert
can spot a lookalike sender without reading a long body). It is a parameter.
The server measures it, from serving the item to receiving the answer.

**Balanced accuracy.** A round earns its completion bonus only if more than
half the phishing items and more than half the legitimate items were answered
correctly at a plausible speed. Rounds normally hold 3 to 5 of each class. A
round with fewer than 2 items of a class (only when the pool is short) cannot
show balance, because one lucky guess would decide it, and earns no
completion bonus; the result says so (`too_few_of_a_class`).

**Why the first round bonus ignores accuracy.** It rewards showing up, as the
streak does, and it can only happen once a day. It is the main reason a
guesser earns more than 40 percent of an accurate learner.

### Anti-farming, in numbers

Expected XP of one tier 1 round with the composer's split (3, 4 or 5
legitimate items of 8, equally likely), under the daily cap. Pinned by
`tests/unit/progression/test_strategies.py` and `test_xp.py`, which also
simulate thousands of rounds.

| Strategy | First round of the day | Later rounds | Share of accurate play |
|---|---|---|---|
| Perfect | 100 | 90 | |
| Accurate, 85 percent | 86.7 | 76.7 | 100 percent |
| Random | 52.0 | 42.0 | 60 / 55 percent |
| Always phishing | 50.0 | 40.0 | 58 / 52 percent |
| Always legitimate | 50.0 | 40.0 | 58 / 52 percent |

In practice the gap is wider: the skill estimate moves an accurate learner to
tiers 2 and 3 (15 and 20 XP an item) and keeps a guesser on tier 1. Other
defences: an answered scenario or template never pays twice; answers too fast
to have been read pay nothing and do not count toward balance; the daily cap
makes ten rounds in a day worth about a third of ten days of one round (302
against 1,000 XP for a perfect learner).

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
| 20 | 4,940 | | Defender |

Pacing at one typical round a day (6 of 8 right at tier 1 with balanced
accuracy, plus both bonuses: 80 XP): level 2 on day 1, level 5 on day 6,
level 10 on day 18, level 20 on day 62.

## Daily streak (`streak.py`)

- A streak day is a local calendar date in the learner's IANA time zone on
  which they finished at least one round. Daylight saving changes are handled
  by the calendar: a day is 23 or 25 hours long when the clocks change, and
  23:59 and 00:01 are two days.
- One free freeze per ISO week (the week of the missed day) covers a single
  missed day, automatically. It is recorded (`lastFreezeDay`, and
  `frozenDay` on the update) so it can be shown. The frozen day keeps the
  streak alive without adding to it.
- A longer gap, or a missed day when the week's freeze is used, starts the
  streak again at 1. The longest streak is kept.
- Milestones at 3, 7, 30 and 100 days are reported on the completion that
  reaches them.
- Outcomes of a completion: extended, freeze used, reset, already counted
  (same local day), kept (an earlier local day than the last counted one,
  after moving west: nothing changes).

**Zone changes.** Missed days are counted two ways and the smaller count is
used: calendar days from the last counted day to the completion's date in the
current zone, and whole 24 hour periods since the last counted day ended in
the zone where it was counted (extended to the end of the local day of any
completion that did not count). So a completion extends the streak only when
it is a new day both ways: moving east never counts a day early, moving west
never counts the same day twice. And a day is missed only when it was missed
both ways: moving east never skips a day the learner had. Two completions at
most 24 hours apart never break a streak, whatever the zones (a property
test checks this over random journeys). The cost is that a round trip can
delay growth by a day. In one zone the two counts only differ in the first
hour after the clocks go forward, and only toward keeping the streak.

## Hidden skill estimate (`skill.py`)

Used only to choose difficulty, never shown.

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
it. The mix of phishing and legitimate items is fixed by round composition
and assessment forms, which apply the chosen tier to both classes.

## Round composition (`rounds.py`)

- 8 items. The number of legitimate items is drawn from 3 to 5 (never fewer
  than 3 of either class): half on average, but not a fixed split a learner
  could count on to work out the last answers.
- About half of each class (rounded up) carries the learner's weakest red
  flag categories, taken in turn from the weakest. For legitimate items the
  categories are the warning signs they resemble without being one.
- Items are at the tier chosen for their channel, or the nearest the pool
  has; a weak category slot takes the nearest item with that category, which
  can be a tier away. Recently seen items are never used; no item appears
  twice; the order is shuffled.
- A short pool gives a smaller round, never a crash: a short class uses what
  there is, the other may take up the slack up to 5, and each class that fell
  short is reported with what was wanted and what was available.
- Deterministic: the same pool order, inputs and seed give the same round.

## Achievements (`achievements.py`)

Earned once, kept for good. `award` marks new ones earned inside the stats,
so awarding again earns nothing, and a learner who already meets a criterion
when one is introduced gets it at their next event.

| Achievement | Criterion | Hidden |
|---|---|---|
| First catch | Identify a phishing message correctly | |
| Clean round | Every item of a full round (8) right | |
| Steady | A 3 day streak | |
| Week | A 7 day streak | |
| Month | A 30 day streak | |
| Level head | 5 hard (tier 3) legitimate items in a row correct; other items neither count nor break the run | |
| No overreach | A round with at least 3 legitimate items, no false alarm, and more than half the phishing caught | |
| Triple channel | 5 correct calls in each of email, voice and web | |
| Domain eye | Mastery of lookalike domains | |
| Cool under pressure | Mastery of urgency or threats | |
| Credential guard | Mastery of credential requests | |
| Sender check | Mastery of sender mismatches | |
| Comeback | Mastery of a category that was once weak | yes |
| Reporter | 5 real messages checked with the analyzer | |
| Certified | A certificate assessment passed | |

**Category mastery**, from per answer data the system has: the category's
window (whether each of the last 10 phishing items carrying that red flag was
caught, correctly and at a plausible speed) holds at least 8 answers with at
least 90 percent caught, and the legitimate window (the last 10 legitimate
items) holds at least 8 with at least 80 percent cleared.

- A recency window, so mastery reflects current skill and does not depend on
  how often someone plays.
- At least 8 answers, so one lucky run cannot decide it: a guesser meets the
  category bar on a given window with probability at most 1 in 93.
- The legitimate condition means answering "phishing" to everything, which
  catches every phishing item, masters nothing.
- "Once weak" (for Comeback): the window held at least 5 answers with half or
  more missed. Comeback is hidden because showing it before it is earned
  would tell a learner they were weak.

No overreach adds "more than half the phishing caught" to the approved
"no false alarms and at least 3 legitimate", because otherwise answering
"legitimate" to everything earns it every round.

## Certificate assessments (`certificates.py`)

Assessment-based certificates: a record that a learner passed a PhishAI
assessment. Never "certification", which implies an accredited certification
body (ISO/IEC 17024). Every certificate shows:

> This certificate recognises completion of a PhishAI assessment. It is not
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
seconds after the limit still count (network delay).

Exact pass probabilities (`pass_probability`, pinned in the tests), for a
responder who says "phishing" to each phishing item with the hit rate and to
each legitimate item with the false alarm rate:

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

**Forms.** Built from items the learner has never seen, in practice or in an
earlier attempt, with the exact tier quotas and channel minimums per class.
The allocation of items to channel and tier is a small max flow, so a form is
refused (`FormUnavailableError`, naming the class) only when no valid form
exists; a test checks this against brute force over random pools. No
feedback until the end.

**Retakes.** 24 hours after a failed attempt. A form left open fails when it
expires, so opening forms to see items and abandoning them waits as long as
failing. While a form is open no other can start. After a pass, no retake
until the refresh reminder is due; then a new assessment renews it.

**Validity.** 12 calendar months from issue, refresh reminder from 6, expired
after 12 (a short month clamps the day, so 31 August refreshes on 28 or 29
February). Revocation is stored with the certificate, not computed.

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

**Stored per learner** (in the versioned profile item or beside it, written
in the same transaction as the attempt so retries cannot inflate anything):
- `totalXp`; level and title are derived from it, never stored.
- Daily counters for the learner's local day: the day, XP earned, rounds
  finished (the first round bonus), reviews rewarded, analyses rewarded. Use
  `streak.local_day` for the day, not the UTC quota day.
- `StreakState` (`current`, `longest`, `lastDay`, `dayEndsAt`,
  `lastFreezeDay`) and the learner's IANA zone, sent by the site and
  validated with `zoneinfo` (unknown zone: 400). The existing
  `currentStreak` in the profile is a run of correct answers, not this
  streak; show it as a run or retire it.
- `SkillEstimate`: ratings are floats, which the DynamoDB serializer rejects;
  store them as `Decimal` (or rounded to two places).
- `AchievementStats`, including `earned`.
- Ids of scenarios and templates already rewarded, and the recently seen ids
  the round composer excludes (the profile's last 20 attempts are too few for
  a shared pool; keep a longer window, for example 30 days).
- Per round: id, item ids, when each item was served (the answer time is
  measured by the server), answers so far, completed or not.
- Per assessment attempt: form id, tier, items, issued and expiry times,
  responses, submitted time, score. Per certificate: random credential id,
  tier, issued and expiry dates, status (active or revoked), opt-in display
  name, scores, form id, version.

**Pool.** Rounds and forms draw from a shared pre-generated pool (approved:
generated once, served to many), since eight model calls a round would
exceed the per learner quota. Each pool item needs its tier, channel, answer,
categories and a template id; legitimate items need the categories of the
warning signs they resemble, which the generation plan does not produce yet.
Forms need enough unseen items of every tier and channel; a
`FormUnavailableError` should trigger generation, not reach the learner as a
failure.

**API shapes** (to be designed in the contract):
- Start a round: returns the round id and its item views. Answer a round
  item: the existing grade result plus `ItemXp`, the total, and
  `levels_gained`. Finish a round: `RoundXp`, the `StreakUpdate`, new
  achievements and levels.
- Progress: `LevelProgress`, `StreakView` (`streak_status`), the achievement
  catalogue with earned ones marked and hidden unearned ones left out.
- Review a past miss, and the analyzer response: their XP.
- Assessments: start (refused with the `Eligibility` reason and
  `availableAt` when not allowed), submit (returns `AssessmentScore`), and a
  public verification page per credential id.

**Events, in this order, each in one transaction:**
1. Answer: `item_xp` with the day's XP, `skill.record_answer`,
   `achievements.record_answer`, `award`, `levels_gained`.
2. Finish a round: `round_xp`, `streak.record_completion`,
   `achievements.record_round` and `record_streak`, `award`,
   `levels_gained`.
3. Review: `review_xp`; analysis: `analysis_xp`, `record_analysis`, `award`.
4. Assessment passed: issue the certificate, `record_certificate`, `award`.

**Check before relying on it:** that the Lambda Python 3.14 runtime ships the
IANA time zone database that `zoneinfo` reads; if not, add the `tzdata`
package.
