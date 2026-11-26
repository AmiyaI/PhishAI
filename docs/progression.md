# Progression

XP, levels, the daily streak, the hidden skill estimate, rounds,
achievements, module scores, fix-its, the correction phase, the learner's
records and certificate assessments. Approved by the owner on 2026-11-23: XP
and 20 levels are the visible progression, a hidden skill estimate chooses
difficulty only, there are no leaderboards, and certificates are assessment
based, valid 12 months with a refresh reminder at 6. Approved on 2026-11-25
(the scoring and modules proposal, with the owner's addition of the
correction phase): a score out of 100 per module, earned by being right
recently on both kinds of message, fix-its for mistakes and an append-only
record of every answer and module decision. This release measures: XP,
levels, the streak, achievements and certificates are unchanged by it (the
next release changes how XP is earned, the one after adds the screens).

The rules are pure functions in `backend/src/phishai/domain/progression/`
(one module per section below), with every number in a frozen rules object
next to the reason for it. They do no I/O and take the clock, the time zone
and the random number generator as arguments, so the same inputs always give
the same answer. The API serves rounds, the shared pool, progression,
module scores, fix-its, reviews and the learner's records (the last
sections). The signed in site is built on rounds, progression and reviews
(`frontend/README.md`, Practice is rounds on the progression API) and does
not show modules, fix-its or records yet; certificate assessments have no
API yet.

## Principles

- XP rewards practice, plainly and predictably: right answers, finished
  rounds, showing up. Phishing and legitimate items pay the same, so the way
  to earn more is to be right more often.
- Honest learners are never penalised by anti-cheat. Training is behind sign
  in (verified email) and API rate limits, XP has no cash value and there are
  no leaderboards, so someone inflating their own XP harms no one (owner's
  decision, 2026-11-23). Integrity matters for certificates, which keep their
  own strict scoring.
- Calibration is taught by feedback and positive rewards, never by
  withholding XP: the round summary shows the hit rate, the false alarm rate
  and how the learner's verdicts lean, and achievements reward not over
  flagging.
- Never take anything away. Wrong answers earn nothing; XP never decreases.
- Every reward is computed by the server from the recorded attempt. The
  client sends a verdict, nothing else. The client also says which time zone
  it is in, so every rule that uses the zone must hold up against a client
  that changes it at will.
- An item counts once. Practice feedback reveals the answer, so an item the
  learner has been served before, by scenario or by template, is not fresh:
  it earns no XP, moves no rating and advances no achievement. This is
  correctness, not a penalty: rounds are composed of fresh items, so an
  honest learner meets a repeat only on review. The one exception is a spaced
  revisit (below): once no round of new items can be made for the learner, a
  premise met at least three weeks before may come back, at most twice, as
  another item about another company, in a round of revisits only; its first
  answer earns XP and enters the module's record, never its history or the
  new answers that 100 needs.
- Nothing a learner can see before answering says which kind an item is:
  not its channel, not whether its story is one they met, not when or where a
  returning story appears. Every round is composed so (Rounds, below).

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

**The learner's day.** The streak, the first round bonus and the review and
analysis limits all ask one question, answered by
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

- At most 3 days open in any 24 elapsed hours (in one zone 2, except around
  a clock change).
- At most 34 days open in any 30 days (in one zone 30 or 31).

So a zone changing client can never count a day twice, and gets at most 34
streak days and first round bonuses in 30 days. `test_days.py` checks both
against adversarial play that reports, every few minutes to hours, whichever
zone would open a new day soonest (it reaches 2 days in 24 hours and 31 in
30 days: hopping gains nothing over playing across a clock change in one
zone).

## Rounds (`rounds.py`)

**Composition** (`compose_round`).

- 8 items. The number of legitimate items is drawn from 3 to 5: half on
  average, never a fixed split a learner could count on.
- Only practice items the learner has never been served, by scenario or by
  template, and at most one item of a template.
- **Channel before kind** (1.9.0, the content review of PR #31 and the
  review of PR #30). The split is drawn first. Then each of the 8 places is
  given a channel (module) before any kind: channels are drawn in proportion
  to the places each offers, a place per template of its scarcer kind
  (`standing.balanced_capacity`), or the whole round once it holds 5 of each
  (a round holds at most 5 of a kind: `rounds.places_offered`). Then the
  drawn kinds are shuffled over the places, and only then are items chosen.
  So whatever kinds the split gives a channel's places, each can be filled,
  and **an item's channel never shifts the odds of its kind from the
  split's**: a channel whose genuine items the learner has used up, or that
  a content backfill has withdrawn, holds no place at all (before, its
  rounds kept the verdict balance with every one of its items phishing: 100
  seeded rounds, 161 emails, all phishing). The layout of a round (how many
  items of each channel and kind) is the same, seed for seed, for the
  learner's items and their mirror with every kind swapped
  (`test_rounds.py`, `test_revisits.py`), and an adversary who knows exactly
  how many items of each kind the learner has left in each channel guesses
  an item's kind from its channel no better than half the time.
- About half of each channel's places of a kind (rounded up) carry the
  learner's weakest red flag categories, taken in turn from the weakest. For
  legitimate items the categories are the warning signs they resemble without
  being one.
- Items are at the tier the skill estimate prefers for their channel
  (`skill.preferred_tiers`), or the nearest the pool has; a weak category slot
  takes the nearest item with that category, which can be a tier away.
- The composer chooses only from the items new to the learner
  (`standing.new_to_learner`, read with the items held for fix-it checks
  counted as seen: Fix-its below), so a round never serves a held item, a
  withdrawn or unverified one, or an alias of an entry the learner met. It
  takes them as a type only that function returns, so the type checker
  proves every caller read them through it.
- When no round of new items can be made for the learner, now or by a fill,
  a round of spaced revisits only (`rounds.compose_revisits`, Spaced
  revisits below), composed the same way.
- A pool whose channels offer fewer than 8 places gives an empty plan with
  its shortfalls, never a smaller or one-sided round: the caller generates
  what is short (`pool.fill_target` writes a cell of the cheapest way to a
  round, so a one-sided channel's other kind first). What the next round can
  be made of is one answer, `pool.practice_supply` (new items now, after
  fills, revisits now, or none), which startRound, the practice status, its
  `itemsNeeded` (the fewest new items that make 8 places: 10 from nothing,
  five of each kind in one channel) and fill admission all read.
- Deterministic: the same pool order, inputs and seed give the same plan.

**Playing.** A `Round` is the declared list of served items, each marked
fresh or not, with the time it opened and its expiry (30 elapsed minutes
later). `close_round` records every declared item, answered or not. Starting
a new round while one is open closes the open one first (`start_round`), so
a learner cannot keep rounds open and answer only the easy items.

Its answers earn as they are recorded, whatever happens to the round. The
rest needs a **real round**:

| A closed round | When | Earns beyond its answers |
|---|---|---|
| `counts` (a real round) | every item answered before it expired, and its fresh items alone hold at least 3 of each class | the round bonuses, a streak day, the round achievements |
| `too_few_fresh` | finished, but fewer than 3 fresh items of a class | nothing (replaying items already seen is not showing up for a round) |
| `too_small` | fewer than 3 items of a class | nothing |
| `abandoned` | not every item answered before it expired (a round with nothing answered is the extreme case), or closed by a new round | nothing; its unanswered fresh items count as misses for the skill estimate and achievements |

**Round summary** (`rounds.calibration`, over a round's answers or any
recent answers the caller chooses): hits, misses, false alarms, correct
rejections, the hit rate and the false alarm rate, and a plain lean:
`cautious` when the false alarm rate exceeds the miss rate by more than a
third, `trusting` the other way, otherwise `balanced` (one slip among 3 items
of a class is not a habit; two among 4 or 5 are). No lean until both classes
were answered.

## XP (`xp.py`)

| Source | XP | When |
|---|---|---|
| Right answer | 10 x tier multiplier: 10, 15, 20 for tiers 1, 2, 3 | A fresh item or a spaced revisit, phishing or legitimate alike. Paid as the answer is recorded (`answer_xp`), so the site can show "+10" at once |
| Wrong answer, or an item seen before | 0 | |
| Finishing a real round | 10 | Whatever the accuracy (`round_bonus`) |
| First real round of the day | 10 more | Once per learner day |
| Reviewing a past miss | 5, for the first 3 a day | Answered correctly (`review_xp`) |
| Analyzing a real message | 10, for the first 2 a day | (`analysis_xp`) |

Tiers fold the scenario difficulty (1 to 5) into three: 1 and 2 are tier 1, 3
is tier 2, 4 and 5 are tier 3 (`items.tier_for_difficulty`). XP is never
negative. Answer speed is not judged: a quick expert is not penalised, and
the validated `Seconds` type only refuses negative, infinite and NaN times.
The review and analysis limits are pacing, not penalties: they keep either
from becoming the quickest way to level up.

**What a round earns** (informational, pinned by exact enumeration through
`answer_xp` and `round_bonus` in `test_xp.py`): a first round of the day of 8
fresh tier 1 items, with 3, 4 or 5 legitimate ones as the composer draws them.
A later round the same day earns 10 less.

| Play | Expected XP |
|---|---|
| Perfect | 100 |
| Right 85 percent of the time | 88 |
| Right 70 percent | 76 |
| Right 60 percent | 68 |
| Random | 60 |
| Alternating | 60 |
| Always phishing | 60 |
| Always legitimate | 60 |

That is 80 p + 20 for a learner right with chance p. Always one verdict
earns half the item XP and the two bonuses, and its round summary shows it
flagged every genuine message (or missed every phish); that is acceptable,
and it never passes a certificate. A learner who improves moves up to tiers
2 and 3 and earns 15 or 20 a right answer.

**What bounds remain.** No daily XP cap. An item pays once per learner,
ever, a premise is met at most three times (twice more as spaced revisits),
and a real round needs at least 6 fresh or revisited items, so a learner's
lifetime XP is at most about 23 per meeting of a premise (20 for the item at
tier 3, plus 20 in bonuses per 6 items at most), three meetings per template,
plus 35 a day from review and analysis; how fast it can be earned is bounded only by the API rate limits.
That is acceptable because XP buys nothing, ranks no one and certifies
nothing.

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

Pacing at one round a day of 8 tier 1 items (expected XP through the real
rules in `test_levels.py`; a lower bound, since a learner who improves moves
up a tier):

| Learner | XP a day | Level 2 | Level 5 | Level 10 | Level 20 |
|---|---|---|---|---|---|
| Right 85 percent of the time | 88 | day 1 | day 5 | day 17 | day 57 |
| Right 60 percent | 68 | day 2 | day 7 | day 22 | day 73 |

These paces assume a fresh round every day. With today's library a learner
has at most 29 fresh rounds (Known limits, below); spaced revisits roughly
triple the rounds a daily learner can play (about 65 in the simulation), so
the later levels come into reach, at the revisits' pace.

## Daily streak (`streak.py`)

- A streak day is a learner day (`days.day_step`) on which they finished a
  real round (`counts`): the streak rewards showing up for a real round, so
  it asks exactly what the round bonus asks. An abandoned or small round, or
  one of items already seen (`too_few_fresh`), never extends a streak or
  feeds the streak achievements.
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
| Update | r' = r + K (o - P), o = 1 if correct | |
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
fresh phishing items carrying that red flag was caught) holds at least 8 answers with at least 90 percent caught,
and the legitimate window (the last 10 fresh legitimate items) holds at
least 8 with at least 80 percent cleared. A guesser meets the category bar on
a given window with probability at most 1 in 93, and answering "phishing" to
everything masters nothing. "Once weak" (for Comeback): the window held at
least 5 answers with half or more missed. Comeback is hidden because showing
it before it is earned would tell a learner they were weak.

## Modules (`modules.py`)

Three modules, one per channel: **Email**, **Phone calls** (voice) and
**Sign-in pages** (web). Every pool item has exactly one channel and both
answers exist in each, so a module can be scored on phishing and genuine items
alike; the red flag categories cannot (genuine items carry none) and the
thinnest skills have too few entries to fill a record. Rounds stay mixed:
modules score answers, they do not split practice.

**The record.** Per module, the learner's last 8 new phishing and last 8 new
genuine first answers in rounds, oldest first. Only an item new to the
learner counts (or a spaced revisit, Spaced revisits below, which enters the
record but never the history), and only its first answer; an item left
unanswered when its round closes counts as wrong (as for the skill estimate).
Corrections, reviews and repeats never enter it: the answer was already shown.

**The score**, in exact fractions:

| Quantity | Rule |
|---|---|
| Caught share | phishing caught / phishing in the record |
| Flagged share | genuine flagged as phishing / genuine in the record |
| Fullness | the smaller of the two counts / 8 |
| Score | floor(100 x (caught share - flagged share) x fullness), never below 0 |

Caught minus flagged is informedness (Youden's J): for a learner whose
verdict does not depend on the answer (always phishing, always genuine, a
coin) it is 0 on average whatever the split. That is a property of the
calculation before it is floored and clamped at 0: always one verdict shows
exactly 0, but a fair coin's displayed score, floored and never below 0,
averages about 9.7 on a full record (158,827 / 16,384, pinned in
`test_modules.py`), and it reaches 80 only as rarely as the next paragraph
says. Fullness makes a perfect learner climb (50, 62, 75, 87, 100) instead of
starting at 100 after a lucky handful. A slip costs about 12 points and stays
until 8 newer answers of its kind push it out.

| Rule | |
|---|---|
| Shown | once the record holds 4 of each kind (`answersToShow` says how many more) |
| 100 | also needs at least 2 right answers of tier 2 or 3 of each kind in the module (counted over the module's cycle, not the record, so a right easy answer can never push one out), the last 8 new first answers of each kind right (1.9.0, `new_answers_needed`: counted apart from the record once a spaced revisit enters it, `History.new_run`, which revisits never touch, so Mastered is always proved on material the learner had never seen) and no open fix-it in the module; until then a record that alone scores 100 shows 87 (`capped`) |
| Proficient | the score is at least the pass mark, 80. The score also needs the whole history to beat guessing: over every new item ever answered blind in the module (first answers in rounds and, from 1.9.0, the first answer of each fix-it check of new items, Fix-its below), caught share minus flagged share at least 0.5. Until it does, the score shows at most 79 (`capped`, `history_below_bar`), so 80 or more always means Proficient |
| Mastered | the module reached 100 while proficient; the status stays for the module's cycle even if a later slip lowers the number (refresh cycles arrive with the next release, so for now the cycle is the module's life, and Mastered does not expire). The number is always the live record's |
| Pending answers | Mastered, and the first time Proficient, are never granted while the learner's open round still holds items of the module that would count as wrong if it expired: the status shows Proficient with `answers_pending` until they are answered (Rounds left open, below) |
| Settled state | a permanent milestone (the first Proficient, Mastered, and any added later) is decided only on the state a transition leaves, with nothing of the module pending: a transition enters every change to the module's record and fix-its first, then decides the module once (`learner._decided`, the only place a milestone is stamped) |
| Time | the score never changes with time; nothing decays while the learner is away |
| Direction | a right first answer never lowers the displayed score or status, and a wrong one never raises them (property tests in `test_modules.py` and `test_learner_modules.py`, through the caps, the history bar, settlement and fix-it checks) |

`capReasons` lists what stands between a module and Mastered now, and
`missing` counts it per kind: answers to fill the record, mistakes still in
it, harder items needed, open fix-its, and whether the history condition is
met, and whether answers of the open round are pending. Where the proposal
could be read two ways the reading that cannot hand out score is taken:
Mastered needs the history condition too (the proposal names it for
Proficient), and the caps are applied after the score, so a clean record with
an open fix-it or too few harder answers never shows 100.

**Worked example** (pinned by `test_modules.py`). Sam's last 8 phishing
emails: 7 caught, 1 missed; 6 genuine emails so far: 5 cleared, 1 flagged.
Caught share 7/8 = 0.875, flagged share 1/6 = 0.167, difference 0.708;
fullness 6/8 = 0.75; score floor(100 x 0.708 x 0.75) = **53**, in progress.
Two more genuine emails cleared: flagged 1/8, difference 0.75, fullness 1,
**75**. Seven more phishing emails caught push the miss out: 8 of 8, so
100 x (1 - 0.125) = **87**, Proficient. Each mistake opened a fix-it; Sam saw
why (or answered the item right in the round's correction phase) and on later
days passed a fix-it check for each (a new similar email and a new email of
the other kind, both right), which closed both. Eight
more genuine emails cleared, two of them hard, push the false alarm out:
caught 8 of 8, flagged 0 of 8, harder items present, no open fix-it: **100,
Mastered**. Had a fix-it still been open, the module would show 87 with
`capReasons` `[open_fix_its]`.

**What guessing gets** (`test_modules.py`, exact or with a fixed seed). On
one full record a coin flipper scores 80 or more with probability 17 /
65,536 (1 in 3,855) and 100 with 1 / 65,536. Meeting every item of the
library once, a guesser ever shows Proficient in some module about 0.34
percent of the time (the history condition cuts it from about 1 percent) and
reaches 100 under 0.02 percent of the time, before the harder item and fix-it
conditions, which make it rarer still.

## Fix-its (`fixits.py`)

A wrong first answer to a new item in a round (a missed phish or a flagged
genuine message), or a new item left unanswered when its round closes, opens
a fix-it for that item, in its module and of its kind (its answer). One per
item. It closes in two steps:

1. **See why.** The learner acknowledges the explanation
   (`acknowledgeFixIt`), or answers the item right in the round's correction
   phase, which they can only do having been shown it. Recorded once, on the
   server.
2. **Pass a fix-it check, on a later day.** From the end of the learner day
   of the mistake, in the zone the learner had then, and at least 8 hours
   after it (so a mistake at 23:59 is not ready at 00:00), the learner can
   start a check (`startRound` with `fixItCheck`, optionally naming the
   fix-it): a round of two new items of the fix-it's module, one similar to
   the mistake and one of the other kind, in random order. The fix-it closes
   when both are answered right. Otherwise it stays, one more failed try is
   recorded, and the next check waits for the end of that day and 8 more
   hours. When a check can open is one instant (`fixits.ready_at`), fixed
   when the fix-it opens or fails, so no zone the learner sends later moves
   it, and every view of it agrees: the progress page, the fix-its list, a
   start that also changes the zone (which an independent review found could
   be refused while the progress page said ready) and the check's
   resolution.

**Why a pair.** The learner knows a fix-it's kind (it is the answer they were
shown), so a check of one similar item would be answered by that alone (an
independent review reproduced it: the old design let a known fix-it item be
picked out of its round and answered blind). A pair holds one item of each
kind in random order, and nothing says which place holds which:

- Neither answer of a check enters the module's record, its harder evidence
  or the run of right new answers 100 needs, pays XP, or moves the tallies,
  the skill estimate or achievements, and a wrong one opens no fix-it: a
  check proves its fix-it (below). From 1.9.0 its **first** answer (the item
  served first, as wrong, when the check closes with none) enters the
  module's history, the condition for 80, and only for a check of new items
  (D5 of the review of PR #30, below).
- Nothing about the check is told before both items are graded
  (`fixItCleared` is false on the first answer, whatever it was).
- So a learner who answers without reading the items clears at most half of
  their checks: the best blind play, opposite verdicts, is right exactly when
  its guess of the order is, and answering both with the fix-it's kind clears
  none (`test_progression_modules_service.py` checks both bounds through the
  service, from what the API shows alone).
- Rounds never serve a fix-it's check items, nor close a fix-it: a check is
  the only way, and nothing in a round's composition or in the API says
  which items are, or will be, check items or what kind an upcoming item is.
- A check is a round in every other way (it replaces an open round, expires
  after 30 minutes, is settled and replayed the same way), with the round
  status `too_small`: it earns no round bonus or streak day.

**Why a check counts for nothing else** (an independent review, S2). Both
items are shown at once and exactly one is phishing, so an answer in a check
is a forced choice between two items: in signal detection terms a learner
right on 75 percent of single items is right on about 83 percent of pairs.
When the first answered counted, the learner also chose which item entered
the record, answering the one they were surer of, or the kind that would
push an old mistake out. Two ways were weighed:

| Option | The learner chooses what counts | Score evidence from the pair's structure | Blind clearance |
|---|---|---|---|
| (i) check answers never enter the record | no | none | at most about half (unchanged) |
| (ii) the server fixes in advance, hidden, which item counts, no feedback until both are answered | no | yes: the counted answer is still made with the other item in view | at most about half |

Only (i) meets both, so it is built. It costs reach (each check uses two new
items of its module that no longer enter the record; Known limits, below).

**The history takes a check's first answer, not both** (1.9.0). Both items
of a check are new and answered blind, so the review of PR #30 proposed
counting both in the history (never the record, where the learner could
choose which counts). The first answer is blind; the second is not: once the
first is graded, the learner knows the second is the other kind (the
strongest blind play the bounds above already recognise), so a guesser would
put 75 percent right answers into the history, exactly the bar's 0.5.
Simulated with that guesser, on the same learners (one round a day; 200
honest learners per row, 600 guessers that remember every premise; Spaced
revisits, below):

| A check's answers in the history | Honest stuck below 80 in some module, 85 / 90% right | Guesser at 80 in some module |
|---|---|---|
| none (before 1.9.0) | 30% / 4% | 0.3% |
| the first (built) | 18% / 2% | 0.2% |
| both (the review's proposal) | 13% / 0.5% | 2% |

Both would lift honest learners a little more but raise a guesser's reach
sevenfold, so the first answer counts: it lowers stuck honest learners and
gives a guesser nothing. The history stays over the whole history (a window of
recent answers was weighed by the first review and did not help), and
revisits never enter it.

**A returning pair when no new pair is left** (1.9.0, the second review's
finding 2). A learner who has used up a module's new items of a kind had no
pair left for a fix-it there, so it waited for content for good and the
module could never show 100. Such a fix-it is held a returning pair
(`fixits.holds`, `returning`): two spaced revisits of its module
(`standing.revisits_for_learner` in any module: premises last met at least 21
days before, at companies not met for them, never on the learner's lists, so
never the premise of this or another fix-it), one similar and one of the
other kind, chosen by the same rules as a new pair, both to be answered right
on a later day. Only when no new pair is left, never one new item and one
revisit (the familiar one would be of the kind the learner used up:
`learner.start` refuses it), and rounds never serve a premise held for a
check. A returning check's answers enter nothing but its fix-it (revisits
never enter the history). A fix-it waits for content only while no new pair
is left and no returning one is due; it stays for good only once every item
of a kind in its module has been served to the learner three times.

**Holding back.** Ordinary rounds never serve the items held for open
fix-its, seen or not (`fixits.holds`): for each, oldest first, the most
similar new item and the nearest contrast, each of its own template, held
from the moment the fix-it opens. So when the learner presses "see why" (at
once, late, or from a client that acknowledges later) never decides whether
a check is left for them: an independent review found that a fix-it seen
only after the rounds had used up its items was stranded for good, its
module stuck at 87. A learner who plays the whole library in one day still
finds a check for each mistake the next day, and a learner who has used up
every round still has a way forward: practice says `out_of_practice` beside
`fixItChecksReady`, and the check starts (no full round is needed). Every
fix-it needs exactly one new template of each kind in its module, so holding
a particular pair costs ordinary rounds no more than reserving that count
would, and it keeps the most similar item for the check. The cost is real: a
round left with items unanswered holds a pair for each, and a client that
never acknowledges (every client before 1.7.0) holds them for good (Known
limits, below). Holds are computed from the state and the pool on every
read, so they never move between two reads and never point at an item that
can no longer be served.

**Similar** is a new item of the same module and kind, never of the same
template. Preferred, in order: the same ask (for phishing, the request red
flag the scenario must flag; for genuine, what it asks: nothing, use the
official app, call the number on the card), then the same story family, then
any. The **contrast** is a new item of the same module and the other kind, of
the same story family when there is one. Both are read from the template's
library entry, retired and alias entries included (`standing.library_entry`):
an entry retired, made an alias or narrowed after the learner missed its
item still says what that item asked, so its fix-it is proved by the same
rule. A template that names no library entry is similar only by module and
kind. Every pair is drawn from the items the learner may be served as new
(`standing.new_to_learner`: never a withdrawn or unverified item, nor an
alias of an entry they met; The shared pool, below), so a fix-it whose own
item was later withdrawn still has a fair way to be cleared, and never points
at an item that cannot be served. Among the most similar, the nearest to the
preferred tier, then by id.

The fix-its list shows the item with its answer and red flags (it was
graded, or closed unanswered and can never be answered for credit) and a
`state`:

| State | Meaning |
|---|---|
| `see_why` | the first step is not done |
| `waiting` | a check pair is held; the check opens at the end of the learner day of the mistake or the last failed try, and 8 hours or more after it |
| `ready` | a check can start now |
| `waiting_for_content` | seen, but no pair is left for the learner now: no new pair, and no returning pair of spaced revisits due (above); it waits for revisits to come due or the library to grow |

`fixIts.ready` (getProgression) and `practice.fixItChecksReady` count exactly
the fix-its whose check can start now, so the API never says a fix-it is
ready when nothing can be done with it.

Fix-its are never dropped to save room: dropping one would lift the 87 cap
without the proof. A learner meets each template once in new rounds, and a
premise with an open fix-it is never revisited, so at most one fix-it per
template is open and the library bounds them
(`test_progression_modules_service.py` pins the stored state with a fix-it
on every template well under DynamoDB's item limit).

The review list is unchanged in this release: a miss is still queued for
review and a correct review still earns its XP. Reviews never close a
fix-it (the answer was shown; `test_learner_modules.py` pins it); the next
release turns them into unscored reviews of the item itself (not to be
confused with spaced revisits, below, which count).

## Spaced revisits (`standing.py`)

The owner's decision (2026-11-25): keep the pass mark at 80, and let a
learner who has used up the library keep earning it with spaced revisits. The
library is finite (235 templates), and before revisits a learner who ran out
of it below 80 stayed there for good (the tables below). Revisits are also
retrieval practice: a premise met weeks ago, met again in another guise, is a
real test of what was learned.

A **revisit** is a premise (a library entry, the template) the learner met at
least three weeks before, served again as **another pool item about another
company**.

**What may come back** (`standing.revisits_for_learner`, the one rule, beside
`new_to_learner`; both apply the same servable rule, `_servable_practice`).
A pool item is a revisit for the learner now when all of these hold, and the
composer takes only the type this function returns (`RevisitItems`):

- It is servable as a new item would be: a practice item, not withdrawn or
  unverified, so never an alias's or a retired entry's item (The shared pool,
  below).
- Its premise was met, an alias met counting as the entry it repeats
  (`canonical_template`), and the item itself was never served to the
  learner.
- No item of the premise the learner met was about its company. When one of
  them names no company, nothing can be ruled out and no item qualifies (fail
  closed).
- The premise was met at most twice so far, by any of its items, in rounds or
  fix-it checks (`RevisitRules.per_premise`, 2: a premise is met three times at
  most).
- The premise was last met, by any item, at least 21 days before
  (`RevisitRules.after`), counted from the end of the UTC date of that serve
  (`revisit_due_at`): at least 21 days and at most 22 after it.
- It is not on the learner's lists: no open fix-it and no pending review of
  the premise. A fix-it shows its item with the answer and a review can be
  answered to see it, so a premise there would be answered by looking it up.
- In a round, its module's history holds at least 16 new answers of each kind
  (`RevisitRules.history_min`, `learner.revisit_modules`; Why these numbers,
  below). A fix-it check with no new pair left may take a returning pair in
  any module (Fix-its, above).

**When a round of revisits comes** (`pool.practice_supply`). Only when no
round of new items can be made for the learner, now or by a fill: a learner
is never served an old premise where a new one could be made, and a fill
that would only add new items no round can use is refused
(`PoolAlreadySufficientError` while a round of revisits can start, and
readiness, `itemsNeeded` and fill admission all read the same answer, the
second review's finding 3). The round is **revisits only** and composed like
any round (`rounds.compose_revisits`: the split drawn first, each place's
module drawn before its kind, in proportion to the places each module offers
of both kinds, then the kinds shuffled over the places). A module whose due
premises are all of one kind holds no place. When too few are due for a
round, the learner is `out_of_practice` and `nextRevisitAt` says when enough
will be (the pool and the learner's lists as they are now); the site says so.

**How a revisit counts.** Its XP, the round's status (a round of revisits is
a real round, with its bonus and streak day), the skill estimate,
achievements and tallies, and the module's record, as a new item's first
answer; a miss (or an item left unanswered when the round closes) opens a
fix-it and joins the review list, like any miss. Three exceptions, so that
what memory can do is bounded:

- **Never the module's history**: the history bar that 80 needs and the
  harder answers that 100 needs are earned on items new to the learner.
- **Never the new answers 100 needs**: 100 also needs the last 8 new first
  answers of each kind right, counted where revisits never reach
  (`History.new_run`, Modules, above). A right answer never lowers it and a
  wrong one never raises it, so the direction rule holds (the property tests
  in `test_revisits.py` draw new answers, revisits and check answers in any
  order).
- **A fix-it check takes revisits only as a returning pair**, two of them,
  and only when no new pair is left (Fix-its, above).

The record says which answers were revisits (`RecordAnswer.revisit`), the
answer log and the records export carry `revisit` (the UTC date the premise
was last met and the days since, "N days ago" by calendar date), and answers
are logged under rules version 2.

**What is stored.** One field per kind and module, `History.new_run`, written
only once a revisit has entered that kind's record (until then the record
holds new answers only and says it). When a premise was last met comes from
the served pages' `templateDays`, which items and companies from the served
`ids` and the pool's descriptors, and how often it was met from how many of
its items were served. Every field added since 1.7.0 is left out of what is
stored while it holds its default (`items.omit_unset`), so a learner never
served a revisit is stored exactly as 1.7.0 stores them
(`test_compatibility_probe.py` pins the stored fields against 1.7.0's). A
served page grows by at most one day entry per served item; the worst page is
under 375 KB (`tests/adapters`). A premise with an open fix-it is never
revisited, so the open fix-its stay at most one per template.

**Time.** The wait is a duration, not a count of learner days: memory fades in
elapsed time, and a count of learner days can be up to 34 in 30 days for a
client that changes zones (Time, above). It runs from the end of a UTC date,
the precision the served pages keep, so no zone the client sends can move it.

**The pool.** A revisit needs another item of the template about another
company, so the pool's target grows: every template first, then up to
`pool.ITEMS_PER_TEMPLATE` (3) live items of each, one per company its entry
admits (`pool.variants_left`, `plan_variant`). The scheduled filler and the
seed publish every template before any variant. With today's library that is
413 more items (104 of them calls, each with its clip); 20 templates admit
one company and can never be revisited, 17 admit two and come back once.

### Can a revisit give the answer away?

**The invariant** (the owner's D1, after the second review's finding 1 and
the first review's B1): given everything a learner can observe before
answering (the round's composition, each item's channel, which stories feel
familiar, when and where a returning story appears, the home caption and the
counts the API reports), the chance that a returning item is phishing is not
distinguishable from the round's ordinary mix (the drawn split). What a
learner remembers of a particular premise is the residual risk, bounded
below; the company and the text an item shows are its content, which carries
for a returning item what it carries for any item.

Two leaks were reproduced before this design: at the revisit boundary only a
module's first cohort is due, and when that cohort was all phishing every
returning sign-in page was phishing without reading it (Codex); and revisits
filled a class only once it had nothing new left, genuine ran out first, and
for several rounds every familiar story was genuine (97 percent of 887 first
revisits, beside new phishing items). How the design meets the invariant:

- **A round with a revisit is revisits only.** Familiarity is the same for
  every item of the round, so it says nothing about any one of them.
- **Kinds follow the drawn split, whatever is due.** Each place's module is
  drawn before its kind, from what each module offers of both kinds, and the
  kinds are shuffled over the places, so a module with one kind due holds no
  place, and the layout of a round is the same for what is due and for its
  mirror with every kind swapped, seed for seed (`test_revisits.py`).
- **When a round of revisits comes depends on how many are due of both kinds
  together**, never on which kind.
- **The label comes only with the grade**, and the home caption says only
  that rounds now bring back stories met weeks before, which every item of
  such a round is.
- **No list holds the answer**: premises on an open fix-it or a pending
  review are not revisited.

The tests are of the invariant, not of a field: an adversary that knows the
learner's whole history and the serving rules but not the item text (each
premise's kind and when it comes due, so exactly what is due in each module)
and guesses a returning item's kind from it (the kind due more of in its
module, the kind due fewer of, the kind of which no new item is left, or
always phishing) is right half the time within four standard deviations,
over 1,500 composed items (`test_revisits.py`), over a learner's months of
play through the service (`test_progression_revisits_service.py`) and over
simulated learners (`test_simulate_module_reach.py`). The same holds for new
items and their channels (`test_rounds.py`).

**Returning a story as its opposite-verdict counterpart**, so that a familiar
story could be either kind, was weighed and is not possible with the library
as it is: an entry fixes its verdict, and the library pairs no entry with an
entry of the same story and the other verdict. A contrast (Fix-its) shares
only a broad story family, which a learner does not take for the same story,
and an item of it is a new item, served as new. Paired entries (one story,
both verdicts, as content) would make it possible; an owner decision on
content.

**The residual risk, measured.** A learner who remembers the answer shown for
every premise (or keeps notes: the records export lists their answers) is
right on every revisit. What bounds what that buys: the history bar is over
new items only, so a memorising guesser shows at most 79; revisits come only
in a module whose history holds 16 new answers of each kind; 100 needs the
last 8 new answers of each kind right, so remembered premises can clear a
record's old mistakes and, through returning checks, its fix-its, but not
make a 100 the learner's new answers did not earn. What remains: a learner
whose last 8 new answers of each kind were right, and whose record still held
an older mistake or an open fix-it once the library ran out, can clear those
from notes where an honest learner of the same skill must also answer the
revisits right. The memoriser rows below measure it.

### Why these numbers

Weighed with the simulation (`backend/scripts/simulate_module_reach.py`:
`--per-premise`, `--after-days`, `--history-min`, `--check-history`,
`--window-cap`), one round a day, on the same learners for every variant;
"stuck" is the share never reaching 80 in a module (Email / Phone calls /
Sign-in pages), and "any" in at least one:

| Variant (200 learners) | Right | Stuck below 80 (E / P / S) | Any stuck | All 80 | All 100 | Revisits | Rounds |
|---|---|---|---|---|---|---|---|
| built: two per premise, 21 days, 16 answers, check's first answer | 85% | 1% / 11% / 7% | 18% | 82% | 0.5% | 226 | 47 |
| built: two per premise, 21 days, 16 answers, check's first answer | 90% | 0% / 1% / 0.5% | 2% | 98% | 11% | 255 | 53 |
| one revisit per premise | 85% | 4% / 16% / 13% | 29% | 71% | 0.5% | 115 | 34 |
| one revisit per premise | 90% | 0% / 2% / 2% | 4% | 96% | 11% | 130 | 38 |
| three per premise | 85% | 2% / 8% / 8% | 16% | 84% | 0.5% | 308 | 57 |
| three per premise | 90% | 0% / 1% / 2% | 2% | 98% | 10% | 338 | 64 |
| two per premise, 14 days | 85% | 1% / 12% / 5% | 18% | 82% | 0.5% | 228 | 47 |
| two per premise, 14 days | 90% | 0% / 1% / 0.5% | 2% | 98% | 10% | 253 | 53 |
| two per premise, 28 days | 85% | 1% / 12% / 6% | 18% | 82% | 0.5% | 225 | 47 |
| two per premise, 28 days | 90% | 0% / 1% / 0.5% | 2% | 98% | 10% | 254 | 53 |
| revisits from 8 new answers of each kind | 85% | 1% / 10% / 6% | 17% | 83% | 0.5% | 228 | 47 |
| revisits from 8 new answers of each kind | 90% | 0% / 0% / 0.5% | 0.5% | 100% | 11% | 256 | 53 |
| from 12 | 85% | 1% / 10% / 6% | 17% | 83% | 0.5% | 228 | 47 |
| from 12 | 90% | 0% / 0% / 0.5% | 0.5% | 100% | 11% | 256 | 53 |
| at most 4 revisits in a record of 8 | 85% | 12% / 28% / 23% | 52% | 48% | 0.5% | 25 | 22 |
| at most 4 revisits in a record of 8 | 90% | 2% / 6% / 6% | 14% | 86% | 11% | 25 | 24 |
| no check answer in the history | 85% | 2% / 19% / 12% | 30% | 70% | 0.5% | 209 | 47 |
| no check answer in the history | 90% | 0% / 2% / 2% | 4% | 96% | 11% | 250 | 53 |
| both check answers in the history | 85% | 0% / 8% / 4% | 13% | 87% | 0.5% | 228 | 47 |
| both check answers in the history | 90% | 0% / 0% / 0.5% | 0.5% | 100% | 11% | 256 | 53 |

- **Two revisits per premise.** One takes "any stuck" at 85 percent right to
  29 percent, two to 18, three to 16 (at 90 percent: 4, 2, 2). The third buys
  little, costs another 141 pool items (each a paid generation, and a clip for
  calls) and is a fourth meeting with one premise.
- **21 days.** 14 and 28 land on the same figures (18 percent at 85, 2 at 90),
  so nothing measured argues for moving it. At two weeks a learner is likelier
  to remember the item itself; at four the out-of-practice wait grows. Cepeda
  et al. (2008, "Spacing effects in learning") find the best gap is about 10
  to 20 percent of the time the learning must last; for the six months this
  design plans around, 18 to 36 days.
- **16 new answers of each kind before a module's revisits.** 8, 12 and 16
  give the same within noise (17 to 18 percent stuck at 85 percent right,
  0.5 to 2 at 90, 1 to 4 learners of 200; a guesser that remembers every
  premise reaches 80 in some module 0.2 percent of the time with each), and
  since 1.9.0 each fix-it check's first answer feeds the history, so honest
  learners pass 16 sooner (the first review found the typical genuine Phone
  calls history, about 17, at the edge of it). 16 is kept for its margin
  against luck: a coin passes the history bar on 16 answers of each kind
  about 1 time in 285, on 12 about 1 in 88, on 8 about 1 in 26.
- **No cap on the share of a round or a record that revisits may fill.** A
  learner who has used up the library has no new material left, so a cap on
  revisits in the record freezes its other answers there; with at most 4 of 8
  a kind, "any stuck" is 52 percent at 85 percent right, nearly what no
  revisits leave. A cap on a round's share is impossible: a round of revisits
  is revisits only. What keeps a score from resting on old material instead:
  the history bar and the run of right new answers are earned on new items
  alone, each premise comes back at most twice and only after three weeks,
  and never while it is on the learner's lists.
- **A check's first answer in the history** (Fix-its, above): "any stuck"
  from 30 to 18 percent at 85 percent right, with no gain for a guesser; both
  answers would reach 13 but raise a guesser's reach from 0.3 to 2 percent.

### What revisits cost Mastered

A missed revisit opens a fix-it like any miss; its check takes a new pair
while one is left and a returning pair after (Fix-its, above), so it can be
cleared. 100 also needs the last 8 new answers of each kind right, which a
learner who has used up the library cannot change any more: a module whose
new answers ended with a mistake shows at most 87 until the library grows.
That is the price of Mastered meaning "proved on material never seen"; the
first review measured it (honest learners at 90 percent right reach all three
at 100 less often than with the first version of revisits) and the owner
chose it (D2).

## Rounds left open

A round that expires (30 minutes after it opened) or is left for another
device is **settled at its expiry** (`learner.settle`), on any read or write
of progression, modules, fix-its, records or a new round: it closes as it
stood when it expired, its unanswered items count as wrong in their module
records and open fix-its dated at the expiry, not at the day the learner
comes back (so a week away costs no extra wait). Settling is deterministic, so
a read shows exactly what the next write stores; a read never writes, and the
first write stores the settlement before its own event. `close_open_round`
never closes a round later than its expiry, however late it is closed.

A learner cannot keep a favourable state by staying away: Mastered, and the
first time Proficient, are never granted while the open round holds items of
the module that a pending settlement would score wrong (`answers_pending`
above), and the score already shown is the record's, which settlement can
only lower by the unanswered items (an independent review's case, 100 and
Mastered kept by leaving the last round unfinished, now reads on every read
exactly as an explicit completion would leave it).

Settlement enters every unanswered item first and only then decides each
module, once. A second review found the earlier order, one penalty and one
decision at a time, could stamp a permanent first Proficient on the way
down: a record at 100 with four items pending settled to 50, but its first
penalty left 87 and stamped the milestone. A property test plays random
sequences (rounds answered in part or in full, left to expire, completed,
replaced, checks, explanations seen late or never) and checks after every
transition that any milestone it stamped was met by the state it left, with
nothing of the module pending.

**The presented-item rule (required before the site turns corrections on;
not built).** Today every item of a round is served when the round opens, so
"unanswered" means "served and not answered", and an item never shown (a
dropped connection after the first item) counts as wrong and opens a fix-it.
That is the strict reading, kept because otherwise walking away beats a wrong
answer, but it can cost an honest learner on a technicality. Before the next
release's screens ship, it becomes:

- An item counts as unanswered-wrong only if it was **presented**: the client
  calls a new operation, `presentRoundItem(roundId, itemId)`, before it shows
  an item, and the server records the first presentation's time in the open
  round (idempotent; refused for an item already answered or a closed or
  expired round). The site presents one item at a time, in the round's
  order.
- The server presents in order: presenting item k also presents every
  earlier item that has no answer, so skipping ahead cannot hide an item.
- On settlement, a presented item with no answer is wrong, opens a fix-it
  and is logged `unanswered`, as today. An item never presented is returned
  to the learner as new: it leaves their served set (so later rounds may
  serve it, or its template) and enters no record, tally or log, so nothing
  is learned from it and nothing counts against them.
- A client that never presents (1.7.0 and older) keeps today's rule: every
  item is presented when the round opens. A round records which rule it was
  opened under, so a mixed-client round is settled by the rule it started
  with.
- A fix-it check presents both items when it opens (its pair is chosen
  together and both are shown), so it keeps today's rule.

## The correction phase

The owner's rule (2026-11-25): as in Duolingo, a learner who gets an item
wrong carries on with the round and is shown why, and at the end must give
the right answer to every item they got wrong before the round is complete.

A client that shows the phase starts the round with `corrections: true`.
Then the round is a small state machine (`learner.corrections_of`):

| Phase | When | What the client does |
|---|---|---|
| `answering` | some item has no first answer | answers the next item; wrong ones join `pending` |
| `correcting` | every item has a first answer and `pending` is not empty | answers each pending item again (`answerRoundItemCorrection`) |
| `done` | nothing pending | completes the round |

- The first answer is the one that is scored, as before: XP, the module
  record, accuracy, the skill estimate and achievements all use it.
  Corrections earn nothing and count nowhere; they are a completion
  requirement only (the learner has just been shown the answer).
- A wrong correction shows the explanation again and the item stays
  pending; a right one clears it and records the fix-it's first step.
- Each correction names its `attempt` (1, 2, ...; the round's items show
  `correction.attempts`, so another device resumes from there). A request is
  a retry exactly when it names a recorded attempt with the verdict recorded
  for it, and it returns what was recorded; one that names a recorded
  attempt with the other verdict (another device answered it first), or
  skips a number, is 409 `attempt_out_of_step` with `attempts`, so a second
  device's answer is never answered as a retry of one it did not give. Once
  an item is corrected a later attempt returns the right one. Corrections
  need no more storage than a count per item: every attempt before the right
  one was wrong, and with two verdicts a wrong one is the other
  (`learner._recorded_attempt`, the rule reviews share). The next number is
  always accepted, so a learner who keeps trying can always finish the item
  while the round is open. Each try shows the answer, so only the first 20
  wrong ones per item are logged (`learner.LOGGED_WRONG_ATTEMPTS`): a wrong
  one past them is recorded and counted in `correction.attempts` (a retry of
  it replays it) but not logged, and a right one is always recorded and
  logged, whatever its number. One item logs at most 21 corrections; in the
  log, a right one numbered past 21 shows how many wrong ones went unlogged.
- `completeRound` answers 409 `corrections_pending` while the round is open,
  not expired, every item has its first answer and some are pending; nothing
  changes. Completing earlier abandons the round as before.
- A round is finished (and can count) only if every first answer and every
  correction came before it expired; it then closes at its last correction.
  A round left with corrections pending, by expiry or by starting another,
  closes `abandoned`: its first answers keep their XP and their place in the
  records, and it earns no round bonus or streak day.
- Corrections share the round's 30 minutes, with no grace period (the
  owner's decision): a round is one sitting, and a longer limit for the
  phase would let a learner hold a round open past its time. A learner who
  runs out of time keeps every first answer and its XP; the round closes
  `abandoned`, without its bonus and streak day.
- A round started without the flag has no phase, exactly as before 1.7.0.
  A completion that does not say it shows the phase (`completeRound` without
  `{"corrections": true}`) completes a round started with it as a round
  without one: an older client that resumes another device's round is never
  told `corrections_pending`, which it could not act on (Deploys and versions
  in `docs/architecture.md`).

## Practice and final exams

The correction phase and fix-its belong to practice, where feedback is the
point. Certificate assessments (Certificate assessments, below) are final
exams and work the other way: no feedback until the end, no corrections and
no redo; an attempt is scored once, as answered. Nothing in this release
reaches the assessment path: corrections exist only on practice rounds that
ask for them, fix-it checks draw only practice items, and assessment items
live under their own pool key that rounds never read.

## Records (`records.py`)

Every answer a learner gives in rounds and reviews (first answers,
corrections, items left unanswered when a round closed, reviews) and every
module decision (a status change; a fix-it opened, seen, failed or cleared)
is appended to the learner's answer log or module event log, in order, and
never edited. Logs are stored in pages of 25 entries (about 9 KB each), so an
append costs little and a page never nears DynamoDB's item limit.

**Reviews** name an `attempt` (1, 2, ...; the review list shows `attempts`
recorded so far), by the same rule as corrections: a retry (a recorded
attempt with the verdict recorded for it) returns what was recorded and
writes nothing, so a lost response or a double submit is logged once, and a
recorded attempt with the other verdict, or a skipped number, is 409
`attempt_out_of_step`. **The next number is always accepted**, so the
protocol (send the list's `attempts` + 1) can always finish a review, and
**each numbered attempt is logged exactly once up to the logging bound**, the
first 20 wrong ones per item (`learner.LOGGED_WRONG_ATTEMPTS`). A wrong one
past the bound is recorded and counted in `attempts`, and a retry of it
replays it, but it is not logged; a right one is always recorded and logged,
once, whatever its number. So one item logs at most 21 reviews and its stored
state is one count, and in the log a right one numbered past 21 shows how
many wrong ones went unlogged. A request without a number (a client before
1.7.0) cannot be told from its own retry, so it has a weaker guarantee: it is
graded as the next attempt, and a wrong one is logged at most once per item
per learner day (`ReviewEntry.wrong_logged_on`), and never past the first 20,
so a retry the same day is not logged twice and one on a later day is logged
as another attempt; a right one is logged once, when it clears the review.
Numbered and unnumbered requests share the count: after 20 unnumbered retries
a numbered client sends 21, and it is accepted. Each answer carries the round, item and template ids, module,
kind, tier, verdict, whether it was right, new and counted, the fix-it it was
served for, the time and the rules version, and for a spaced revisit the UTC
date its premise was last met and the days since (`revisit`); each module event the score and
status after it, the pass mark it was decided under (80) and the rules
version. Ids only, never scenario text. The answer log alone reproduces every
module record (`test_progression_modules_service.py` checks it after every
step of random play with retries and a second device).

Transitions collect what they record in the state's outbox; the service
writes it in the same transaction as the state, numbered from the state's
log counts, so an entry is written exactly when its event is.

`getLearnerRecords` returns the learner's own logs and each module's score in
a documented JSON shape (`LearnerRecords`), a page at a time: at most 200
entries of each log, then `nextCursor`, which the next request sends back as
it came. It is the two offsets the next page starts at, answers then module
events, and is not signed: any offsets within the learner's own logs are
accepted and read from there (a client only ever reads its own entries), and
one not of that form, or past the end of either log, is a 400. So a response stays
far below the 6 MB a Lambda response may carry, however long a learner has
practised. Entries a pending settlement or migration would write are
included, so the export and the progress page never disagree. What an LMS
reads:

| PhishAI | SCORM 2004 | xAPI / cmi5 | LTI AGS |
|---|---|---|---|
| `lms.scoreRaw`, `scoreMin` 0, `scoreMax` 100, `scoreScaled` = score / 100 | `cmi.score.raw`, `min`, `max`, `scaled` | `result.score` raw, min, max, scaled | `scoreGiven`, `scoreMaximum` 100 |
| `lms.successStatus` (`passed` exactly when the score is at least the pass mark, `failed` below it, `unknown` while no score shows) and `scaledPassingScore` (pass mark / 100) | `cmi.success_status`, `cmi.scaled_passing_score` | `result.success`; cmi5 `masteryScore` | (score only) |
| `status`, PhishAI's own: `not_shown` goes with `unknown`, `in_progress` with `failed`, `proficient` with `passed`, and `mastered` with either, because Mastered is kept through a later slip while `successStatus` follows the live score (`test_learner_modules.py` pins the relation) | (none: read `lms`) | (none) | (none) |
| `mastered` (the module reached 100 this cycle: a badge, kept after a later slip) | (an extension or a separate objective) | a result extension | (none) |
| `lms.completionStatus` (`completed` once the record holds 8 of each kind) | `cmi.completion_status` | `result.completion` | `activityProgress` Completed |
| an answer: `itemId`, `roundId`, `verdict`, `correct`, `at`, `seq` | interactions | statement object, context registration, `result.response`, `result.success`, timestamp | `timestamp`, `gradingProgress` FullyGraded |

The export says what the numbers are: recognition scores on PhishAI's
practice items, not a measure of how anyone handles real messages.

**Resetting a learner.** A learner's progression is these items under
`USER#<sub>`: the state (`PROGRESSION`), the served pages, the closed rounds
and the pages of both logs, as `phishai.adapters.dynamodb` defines it once
(`is_progression_sort_key`). A reset deletes exactly those
(`backend/scripts/reset_learner.py`, the owner's run) and keeps the
learner's other items: the profile, analyzer and demo attempts, generated
scenarios and the daily quota counters (deleting a counter mid-day would hand
back that day's paid allowance). A test fails when the adapter gains a sort
key nobody has classified as progression or not. Deleting only the state leaves log pages the fresh state
does not count: the next write that logs then fails with a named error,
`progression log out of step` (a 500, logged, counted by the API's 5xx
alarm, never retried), instead of retrying forever as contention. Dev test
accounts are reset this way after this release merges.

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

**Forms** have the exact tier quotas and channel minimums per class, and at
most one item of a template. The choice is a maximum flow over both classes:
source to (class, tier) with the quota, to each template with capacity 1,
to (class, channel), to the sink with the channel minimum or through the
class's excess node with what the minimums leave. One item per template is
chosen inside the flow, never before it, so every item of a template stays
available and adding an item to the pool never makes a form harder. When the
flow pairs the tier of one item of a template with the class or channel of
another, the template is restricted to each of its real cells in turn (the
flow may still leave it out), and the largest real choice wins (branch and
bound; never needed when a template's items share a class and a tier, or a
class and a channel). A form is refused only when no valid form exists, and
`FormUnavailableError.missing` completes the largest choice, each missing
item of a tier in the class's emptiest channel (which always meets the
channel minimums): the fewest items, by class, channel and tier, whose
generation makes one possible. Tests check this against brute force
over random pools, with and without templates shared across tiers, channels
and classes, and check that feasibility and the missing count only improve
as the pool grows. No feedback until the end.

**Retakes.** 24 elapsed hours after a failed attempt. A form left open fails
when it expires, so opening forms to see items and abandoning them waits as
long as failing. While a form is open no other can start. After a pass, no
retake until the refresh is due; then a new assessment renews it.

**Validity**, fixed at issue: `issue_certificate(tier, passed_at, zone)`
records the pass instant, its local date in the learner's zone then, and the
instants at which the refresh date (the same day 6 months later) and the
expiry date (12 months later) begin in that zone; a short month clamps the
day, so 31 August refreshes on 28 or 29 February. Eligibility and
`Certificate.status` take only the current instant, so a zone given later
can never move the dates (it used to: a pass at 00:30 UTC on 1 March, asked
about later with New York as the zone, became 28 February and fell due four
days early). Revocation is stored with the certificate, not computed.

## Invariants the tests enforce

- Durations: a form expires exactly its time limit after issue, answers
  count for exactly 30 seconds more, a retake opens exactly 24 elapsed hours
  after a fail, a round expires exactly 30 minutes after it opens, in every
  zone and across clock changes.
- Days: in one zone, consecutive local dates extend the streak by exactly
  one, one skipped date uses the freeze, two reset, and no sequence counts a
  date twice; across zones a new day never begins before the last one ended,
  and at most 3 open in 24 hours and 34 in 30 days.
- XP: never negative; an answer pays its tier's value exactly when it is
  fresh and right; bonuses only for a real round, the first round bonus once
  per learner day; one more right answer never earns less. The expected XP
  of each kind of play above is pinned exactly.
- Streak: only a real round extends it; items already seen never do.
- Items seen before move no rating and advance no achievement; unanswered
  items of a closed round count as misses.
- Rounds and forms: at most one item of a template; adding an item to the
  pool never shrinks a round, never makes a possible form impossible and
  never raises the missing count; forms exist exactly when brute force says
  they can, and the missing items reported are the fewest that make one.
- Certificates: dates fixed at issue; status and eligibility depend only on
  the stored certificate and the instant.
- Modules: the score is in 0 to 100, 100 needs a clean full record, harder
  answers and no open fix-it, 80 or more needs the history bar; a right first
  answer never lowers the displayed score or status and a wrong one never
  raises them (also through settlement and checks); one verdict for
  everything scores 0, and random guessing has informedness 0 on average
  (its floored, clamped displayed score averages about 9.7); time changes
  nothing.
- Fix-its and corrections: a fix-it closes only by its check, both items new
  and answered right, after the end of the mistake's learner day and 8 hours
  on, one instant whatever zone is sent later; a blind learner clears at most
  about half; a check's answers enter no record; every open fix-it holds a
  pair, seen or not; rounds never serve held items; every pair is servable;
  corrections earn nothing and count nowhere; every answer and module
  decision is logged exactly once under retries, double submits and a second
  device, and so is every correction and numbered review up to the logging
  bound (the first 20 wrong ones per item; past it a wrong one is counted,
  not logged, and a right one is always logged once); the next attempt
  number is always accepted; a second device's attempt is never answered as
  a retry; and an unnumbered wrong review is logged at most once a learner
  day, never past the bound.
- Settlement and milestones: an expired round reads, and is stored, as it
  stood at its expiry; Mastered waits while answers of the module are
  pending; a milestone is stamped only by a state that meets it with nothing
  pending.
- Starts: a start with `ifOpenRound` never closes a round the client did not
  name, under a second device's start between its read and its write.
- Items: every path that picks an item for a learner reads it through
  `standing.new_to_learner` or, for a spaced revisit,
  `standing.revisits_for_learner` (the composer and the holds take only their
  types), and both apply the same servable rule.
- Composition (`test_rounds.py`): each place's channel drawn before its kind,
  a channel offering one kind never served, the layout the same for a pool
  and its kind-swapped mirror, an adversary who knows what is left per
  channel guessing kinds no better than half; what the next round is made of
  read once (`pool.practice_supply`) by startRound, readiness, `itemsNeeded`
  and fills, which agree at every step of a learner's play
  (`test_progression_revisits_service.py`).
- Spaced revisits (`test_revisits.py`, `test_progression_revisits_service.py`):
  never the item met, never a company met for the premise, at least 21 days
  after the last meeting with any item of it, at most three meetings, never a
  premise on an open fix-it or a pending review, only once no round of new
  items can be made, in rounds of revisits only whose kinds an adversary who
  knows the whole history predicts no better than half, only in a module
  whose history holds 16 new answers of each kind, one item a template;
  labelled only once graded; in the record, never the history or the run of
  right new answers 100 needs; a missed one opens a fix-it that a returning
  pair can clear; a right answer of any kind never lowers a score and a wrong
  one never raises it; revisits never carry a guesser past the history bar;
  stored only when set; logged and exported with the days since.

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
- **No anti-farming on XP**: the research's balanced accuracy gate on the
  round bonus and its quarter rate past 150 XP a day are gone, and so is
  what an earlier revision of this pull request added (an accuracy bar over
  the last 50 + 50 answers, a hard cap of 300 a day, an answer time rule).
  An independent review showed the bar left an 80 percent learner unpaid for
  ten rounds and a new one unpaid on a third of first rounds; the owner then
  decided XP must never penalise honest learners to stop someone inflating
  their own. The completion bonus is paid for any real round, as the draft
  had it.
  The numbers moved accordingly: a first round of the day at 85 percent
  earns 88 (before: about 85 once the windows were full, nothing while they
  disagreed), random play and always one verdict earn 60 (before: about 0),
  and nothing caps a day (before: 300). Level 20 at one round a day comes on
  day 57 at 85 percent and day 73 at 60 percent (before: day 62 for a
  typical 80 XP round, and a 60 percent learner, below the 65 percent bar,
  earned almost nothing).
- **Fresh items only**: the research's "a template already answered
  correctly pays 0" became "an item or template ever served counts nowhere":
  no XP, rating or achievement progress.
- **XP per answer**, as the research showed it ("+10"); only the round
  bonuses wait for the round to finish.
- **Review XP** needs only a correct answer, as drafted.
- **Calibration feedback** is new: the round summary's rates and lean.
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

## Left for later

What the approved proposal has that this release does not build, and why:

- **The three-failures card** (proposal, section 5): after 3 failed checks of
  one fix-it, a short "how to spot this" card. `failedAttempts` is stored on
  every fix-it, which is all it needs; it is screen work, for the release
  with the screens.
- **The presented-item rule** (Rounds left open, above): required before the
  site turns corrections on, since it needs the site to present items one at
  a time.
- **Learners who exhaust the library below 80.** Spaced revisits (built)
  rescue most of them (Known limits, below, has the figures before and
  after); most of those left are held by the history bar on a small history.
  More library entries, above all genuine calls (8 genuine call entries admit
  one company and can never come back), are what lifts the rest; the PR
  that built revisits estimated the sizes.
- **Paired entries** (one story, both verdicts), which would let a returning
  story be either kind (Can a revisit give the answer away?, above): content
  work, an owner decision.
- **XP changes, focus rounds, the proving zone and refresh cycles** (the next
  release). Mastered does not expire until refresh cycles land; learners who
  reach 80 or 100 before milestone XP exists are not paid it later ("no
  milestone XP backwards").
- **Reviews as unscored revisits** (the next release); until then a correct
  review still pays 5 XP and never closes a fix-it.
- **A history bar over recent answers** rather than the whole history, so a
  learner who started weak is not held below Proficient by early mistakes;
  an owner decision for the next release.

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

## The shared pool (`pool.py`)

Rounds draw from one pool of generated scenarios served to every learner
(approved: generated once, served to many). Each pool item is stored with its
descriptor: id, template, channel, answer, tier (from the scenario's
difficulty) and categories (a phishing item's red flag categories), and its
use. Practice and assessment items live under separate keys from the start
(`POOL#practice`, `POOL#assessment`), so a form can never draw a practice
item.

- **Templates.** A template is one entry of the pretext library
  (`pretext_library.py`): its premise, sender and ask, in its channel. Two
  items are "the same story" when they share an entry, whatever the company:
  the entry fixes the answer, so having seen one gives the other away. The
  company does not (it is drawn alike for both answers), and neither does the
  family (the library shares families between the answers so the kind of
  story does not tell the answer). Two entries of one family with the same
  ask stay different templates: reading the ask out of a new premise is the
  skill being trained. Entries belong to one answer, so a template never spans
  both classes. `standing.template_id` and `pool.template_catalog` are the only
  places that say what a template is and which exist, so new entries extend
  practice with no count to update. The catalog is what the generator can
  plan (`generation.plannable`, below), so a retired or alias entry, or one
  no company that plays its channel fits, is not in it. With the library
  today that is 235 templates: 123 phishing (51 email, 35 voice, 37 web) and
  112 legitimate (49, 30, 33); text message entries are data only.
- **Template ids are stored, so the id rules are binding.** Since the pool
  reached dev, template ids live in its database: each pool item's
  descriptor and its permanent `TEMPLATE#<id>` claims, and every learner's
  served sets, which keep them forever. The rules in `pretext_model.py`
  (beside `alias_of`) and `backend/AGENTS.md` therefore bind every change to
  the library from here on: an id is never reused or deleted, wording that
  keeps the story keeps the id, a premise rewritten to tell a different story
  gets a new id and the old entry is retired naming it, and a duplicate
  becomes an alias of the entry it repeats. A renamed entry would be a new
  template that learners who met it could be served again.
- **What that means for one learner.** A learner meets each template at most
  once in rounds that count, so the legitimate class (112) is the limit: at
  most 29 full rounds of 8 (232 items), 25 to 29 with the drawn 3 to 5
  splits (27.5 on average and 200 to 232 items over 200 simulated learners
  on a full pool, before rounds were composed per channel; since 1.9.0 a
  few fewer, as a channel's leftover kind cannot be served), after which
  rounds are spaced revisits as they come due, and starting answers
  `out_of_practice` (with `nextRevisitAt`) while too few are due. This is the price of never serving a story whose answer
  the learner already knows; a wider identity (entry and company) would allow
  hundreds of rounds by repeating stories.
- **Legitimate items carry no categories.** The library says what makes a
  genuine message genuine, not which warning signs it resembles; inventing
  categories would make the weak category focus and per category accuracy
  claim more than they do. The focus applies to phishing items. A genuine
  entry of a family the learner's weak categories show still weighs more when
  the plan targets them (the library's own weighting, below).
- **Categories.** A phishing item carries the categories its red flags name,
  any of the 15 the generator emits (`EMITTED_CATEGORIES`, the six request
  categories of contract 1.5.0 included). Weak categories, which aim rounds
  and fills, rank only those; a stored category that is no longer emitted
  still counts in per category accuracy. The mastery achievements (Domain eye,
  Cool under pressure, Credential guard, Sender check) name emitted
  categories that at least 20 phishing templates can show
  (`test_pool.py` holds both). Credential guard counts `credential_request`
  (a password or sign-in), not `code_request`, which is its own category.
  Clients show a category they do not know as "Other warning sign" (the
  contract's open enum).
- **Cells.** A cell is a class, a channel and a tier. A template belongs to a
  cell when `make_plan` can plan its entry, for some company, at a difficulty
  of that tier (`pool.cell_templates`, from `generation.plannable`: the
  companies `organization_weights` draws, those that play the channel and,
  for a phishing call, the never-calls lane, and the entries
  `pretext_weights` gives each, so what an entry requires or forbids, the
  channel-plays rule, the lane and the family caps all hold; the window
  widens until it holds four families and shares two with the other
  answer). Windows overlap, so most templates belong to two or three cells:
  phishing email 35, 45 and 45 templates for tiers 1 to 3, voice 15, 26 and
  26, web 29, 37 and 36; legitimate email 43, 47 and 47, voice 24, 24 and
  28, web 30, 33 and 33. An item is published once, in one cell. The pool is
  stocked, read and filled by cell. Over each cell's templates at 50/50, the
  kind of story and whether there is a link guess the answer 58 to 67
  percent of the time, within the bound on generation plans (75;
  `test_pool.py`).
- **Can start.** A start whose plan has at least 3 items of each class is
  served (fewer than 8 counts too). `pool.items_needed` counts the new items
  missing before that is true, and is what `pool_exhausted` and a fill's
  response report (`itemsNeeded`, 0 means start now), never per class.
- **Ready at the learner's level.** The pool holds a full round for a learner
  when each class has at least 5 fresh templates (the largest share of a class
  a round can draw) at the tier the skill estimate prefers in each item's
  channel, so every 3 to 5 split is served in full and difficulty keeps
  adapting as the learner improves: a learner the estimate puts at tier 3 is
  not "ready" on a pool of tier 1 items.
- **Out of new practice.** When, for a class, the learner's fresh templates
  plus every template that could still be generated (catalog minus pool minus
  what the learner has met) are fewer than 3, no round that counts can be
  made for them until entries are added to the library. Starting a round then
  answers `out_of_practice`, its own 409 code, which the screens show as a
  state of its own, not an error.
- **What the screens read** (`getProgression`'s `practice`, also the
  `practice` member of the `pool_exhausted` and `out_of_practice` problems).
  `status` is `ready` (a start serves a round now), `preparing`
  (`itemsNeeded` more items first; `fillsAvailable` is what the learner's and
  the global `pool` counters still allow today, read now) or
  `out_of_practice`. `freshRoundsLeft` is an upper bound on the rounds of new
  templates left for the learner: per class the templates they have not met
  (in the pool or still to generate), each round needing 8 with at least 3 of
  each class. Counts only, never per class. `openRound` (id, open or expired,
  items and answers so far) saves the dashboard a request.
- **Target and seed.** The pool's target is the catalog: every template
  published once (items are never used up, since each learner meets a
  template once), then its revisit variants (below). The seed (`backend/scripts/seed_practice_pool.py`, the
  owner's paid run, checked against the environment before any write or
  paid call) publishes all of it and renders every voice item's clip.
- **Scheduled filler** (`pool.stock_target`, `ProgressionService.stock_pool`).
  An EventBridge schedule invokes the function with a fixed internal event
  (not an HTTP route; `infra/scheduler.tf`, every 4 hours, off until the
  owner enables it per environment after the seed). Each run first indexes
  any parked item (below), then makes at most one paid call: the clip of a
  pooled voice item that has none, else one item for a template the pool does
  not hold yet, in a cell holding fewest items, so entries added to the
  library are picked up, else one revisit variant; with none of these it pays
  nothing. It counts against the
  `pool` quota under its own principal and daily cap (`POOL_FILLER_DAILY_QUOTA`,
  6 in prod, 0 while the filler is off), within the global `pool` limit (12),
  never the analyzer's `model` quota. The cap plus one learner's limit fits
  the global limit, so the filler never starves a learner's fill.
- **Fill on demand** (`addPracticePoolItem`, `pool.fill_target`). A fallback
  for a learner who is ahead of the pool: one item per request, counted
  against the `pool` quota (per learner and global), refused before counting
  when the pool is ready for the learner (`conflict`), when they are out of
  new practice (`out_of_practice`), or while another request is generating
  what they need (503 with Retry-After). What to generate is decided in code:
  a class short of starting first, then a class short of ready; of its
  channels, one whose cell at the learner's tier still has a template nobody
  generated and the learner has not met (falling back across channels before
  refusing, and, for a class short of starting, which any tier helps, to the
  nearest tier with one left), the one with the fewest fresh templates at the
  learner's tier; for phishing, the learner's weakest categories the channel
  can teach as the plan's targets. The plan is made by the generator's own
  `make_plan`, restricted to the cell's templates still available: the
  company is drawn with `organization_weights` among those whose window holds
  one of them, and the family and the entry with the library's weights
  (shared families, targets, family caps), so a pooled item is always about a
  company its entry admits, and a phishing call about a never-calls company
  carries the company's own words, which validation makes the explanation
  quote and the pool stores and serves with the scenario. The reply passes the same
  validation as any generated scenario (the planned ask flagged with its
  category, one corrective regeneration, also for a reply that breaks the
  schema). A refusal always means none is left.
- **Reservations.** Every fill, scheduled or on demand, first reserves its
  template and cell on the pool index, conditioned on the index revision it
  planned from, before the quota counts and the model is paid. A concurrent
  fill's reservation then fails, and it plans again from the newer pool,
  where the first fill counts toward readiness and stock and its template is
  taken: two fills never generate the same template and a stampede never
  overfills. A reservation lapses after 2 minutes if its fill dies, and is
  released at once when the quota refuses or the model call fails.
- **Publishing.** The item, a permanent claim on its template's generation
  (`TEMPLATE#<id>` for the first item, `TEMPLATE#<id>#<n>` for the
  replacement after n withdrawn items; naming the one item that may have
  it), the index count
  and revision and the index page are written in one transaction, so a
  template is published at most once whatever any planner saw. A duplicate is
  discarded and logged. When the index stays contended through the retries,
  the paid item is parked: the scenario, its template claim and its
  descriptor under `PARKED` in one transaction (all or nothing, idempotent),
  so it is part of the pool as read, its template stays claimed and no fill
  pays for it again; the next fill, scheduled or on demand, indexes it. If
  even that cannot be written the request is a 503 that says the call was
  counted. A scheduled run whose paid call fails ends normally (counted,
  logged), so the asynchronous invocation is never retried into another paid
  call.
- **Dates.** A pool item is served for months, so it is generated without a
  calendar date: the prompt asks for relative dates (today, within 24 hours,
  this month), also where the premise mentions dates, a deadline or an
  appointment (a booking confirmation, a price change), and validation
  rejects a month or weekday name, a year or a numeric date, which sends the
  scenario back to the model once like any rejected output. The rule is a
  content rule, not a schema one, so the field descriptions and their parity
  test are unchanged. A learner's own generated scenario still uses their
  today.
- **Audio.** A voice item's clip is rendered once per item, not per learner,
  and kept as long as the item (`pool-audio/`, which no lifecycle rule
  expires). The seed and the filler render it under the pool's budget; a
  learner served the item before that renders it once, for everyone, through
  `createPoolItemAudio`, counting one `audio` unit; later requests by anyone
  are free.
- **Served days.** Each served page also records `<template>@<UTC date>` for
  every template a round served (`templateDays`), which spaced revisits read
  for when a premise was last met, so they needed no migration.
- **Revisit variants.** Once every template is published, the filler and the
  seed stock each template up to `ITEMS_PER_TEMPLATE` (3) live items, each
  about another company its entry admits (`variants_left`, `plan_variant`),
  under the next claim generation, so a premise can come back to a learner
  as another item about another company (Spaced revisits, above). A variant is
  new to every learner who has not met its template, like the first item, and
  rounds take at most one item of a template.

### Known limits today

- **Fresh rounds per learner.** A template is served to a learner once, ever.
  With the current library (235 templates: 123 phishing, 112 genuine) that is
  at most 29 full rounds, and fewer with the drawn 3 to 5 splits and rounds
  composed per channel (1.9.0), after which rounds are spaced revisits as
  they come due (Spaced revisits) and the learner is `out_of_practice`
  between them and once those run out, until entries are added.
  `freshRoundsLeft` shows the bound on new rounds as it shrinks; withdrawn
  items (below) are not in it, their replacements are.
- **Withdrawn pool items.** The library can stop standing behind an item it
  once published: its entry was retired (its premise was found wrong or no
  company was confirmed to do it), made an alias of another entry, no longer
  fits any company that plays its channel, no longer admits the item's
  company (a capability that a company's own page did not confirm), its
  premise changed since the item was written from it (below), or its stored
  scenario fails today's content rules when judged again. An item whose
  template names no library entry at all is withdrawn too: the id rules mean
  the pool never holds one, so nothing in the library stands behind it, and
  with no entry there is nothing to replace it with. Such an
  item is withdrawn (`standing.item_state`): never served to a learner who has
  not met it, left out of `itemsNeeded`, `freshRoundsLeft`, readiness and the
  filler's counts, and its clip is not rendered by the filler. Served
  history stays valid: a round that already served it, its review and its
  clip still open, and its answers still count where they counted.
- **Replacements.** A library correction must not shrink the pool for good.
  A template whose every item is withdrawn is fillable again
  (`pool.unavailable_templates`): the filler, the seed and a learner's fill
  plan it like a new entry, so the replacement is about a company the current
  facts admit, and it claims the next generation (`pool.claim_generation`,
  the number of items of the template the pool holds, which only grows), so
  two fills racing to replace it claim the same key and the store publishes
  one; reservations keep the other from paying, and a parked replacement
  holds its claim like any parked item. Once published, the template is
  present again for readiness, `freshRoundsLeft` and the cell counts. A
  learner who met the withdrawn item has met the template and is not served
  the replacement. A retired or alias entry, or a template that names no
  entry, is not in the catalog, so it is never replaced; an alias the learner met counts as the entry it repeats
  (`standing.canonical_seen`), since it is the same story.
- **What a descriptor records, and what it is judged by.** Each descriptor
  records three things a fill knows when it publishes: its company
  (`PoolItem.organization`), the content rules its scenario passed
  (`PoolItem.checked`, the pinned fingerprint `CONTENT_RULES` of everything
  validation reads, phishai's modules, data and the dependencies they import
  with everything those depend on, as `backend/uv.lock` pins them),
  and the premise it was written from (`PoolItem.premise`, the fingerprint of
  what the prompt reads from its entry, `pretext_model.premise_fingerprint`).
  The three are judged differently:
  - *Premise: withdrawn.* An item whose entry's premise has changed since is
    withdrawn whatever its content, and its template replaced: no rule can
    tell whether a stored text follows a corrected premise (a Netflix call
    about a "yearly renewal" passes every check after the premise says
    "regular renewal"). Changed means regenerate; wording is not exempt.
  - *Rules: unverified until judged.* An item judged under other rules (a
    `CONTENT_RULES` bump), or with no company or premise recorded, is
    unverified: not served (nothing shows its content passes today's rules)
    and not replaced (nothing shows it fails them, so a replacement would be
    paid for nothing). Every pool read that finds any logs
    `pool items unverified` with their count, which the stack's alarm
    counts, and a paid seed run refuses.
  - *The backfill decides.* The owner's free, idempotent backfill
    (`seed_practice_pool.py --backfill`) judges each unverified item's stored
    scenario under today's rules (withdrawn when it fails), writes its
    company, and stamps a descriptor that has no premise with its entry's
    premise when dev's pool was seeded (`progression/seeded.py`, every entry
    of the library at commit 053ed12, the only library such items came
    from; a template it lacks is stamped unknown, which matches no entry),
    so the comparison above withdraws those whose entry changed since. Of
    dev's 145 seeded templates still in the catalog, 24 changed premise (13
    emails, 6 pages, 5 calls). The function never reads stored scenarios
    for any of this.
- **Tiers.** An item keeps the tier it was published at, also when new
  entries later narrow its entry's windows so that its cell at that tier no
  longer holds the template: the tier is the difficulty the scenario was
  written at, which stays true, and cells only say where new fills write.
- **The level ladder.** Fresh rounds alone do not reach the later levels:
  232 items at about 85 percent, mostly tiers 1 and 2, earn roughly 2,200 to
  3,000 XP (levels 12 to 15 of 20); only a learner right on every item at
  tier 3 with every round bonus (about 5,200 XP) reaches level 20. Reviews
  and analyses add a little. Spaced revisits pay as new items do, so they
  bring the later levels into reach over the months after the library runs
  out; more library entries would too.
- **The streak** extends only on a round that counts, so it pauses at
  `out_of_practice` too; a round of revisits counts.
- **Reaching 100 in a module.** `backend/scripts/simulate_module_reach.py`
  (free and local) plays simulated learners through the real rules (rounds
  that never serve held items, fix-it checks whose answers count for the
  fix-it only, settlement) on a pool of every template of today's library
  (235: Email 51 phishing / 49 genuine, Phone calls 35 / 30, Sign-in pages
  37 / 33). Each learner day starts with a check for every ready fix-it,
  then plays rounds, until no round can be made and no fix-it can ever be
  checked. Each first answer is right with a fixed chance; 300 learners
  each, seed 1. Five ways to play: one round a day, every explanation seen at
  once and every correction made; every round on day 1; one round a day with
  1 in 20 left halfway; one round a day with no explanation seen until no
  round can be made (late); and one round a day with none ever seen (a client
  before 1.7.0, which cannot start a check). Share reaching 80 / 100 in each
  module, all three and any; checks cleared; learners left with a fix-it
  that can never be cleared:

  | Play | Right | Email | Phone calls | Sign-in pages | All 80 | All 100 | Any 100 | Checks cleared | Fix-it left |
  |---|---|---|---|---|---|---|---|---|---|
  | one round a day | 85 percent | 87 / 30% | 66 / 24% | 70 / 28% | 39% | 2% | 61% | 73% | 88% |
  | one round a day | 90 percent | 98 / 74% | 91 / 51% | 94 / 56% | 84% | 22% | 96% | 81% | 68% |
  | one round a day | 95 percent | 100 / 93% | 99 / 88% | 100 / 87% | 99% | 71% | 100% | 91% | 39% |
  | all rounds on day 1 | 85 percent | 87 / 1% | 70 / 4% | 74 / 3% | 42% | 0% | 8% | 72% | 100% |
  | all rounds on day 1 | 90 percent | 99 / 13% | 93 / 19% | 93 / 14% | 85% | 0% | 40% | 81% | 99% |
  | all rounds on day 1 | 95 percent | 100 / 42% | 100 / 57% | 100 / 51% | 100% | 13% | 90% | 90% | 71% |
  | a day, 1 in 20 left halfway | 85 percent | 77 / 25% | 59 / 19% | 61 / 21% | 30% | 1% | 53% | 73% | 88% |
  | a day, 1 in 20 left halfway | 90 percent | 94 / 60% | 81 / 46% | 85 / 43% | 66% | 13% | 87% | 82% | 68% |
  | a day, 1 in 20 left halfway | 95 percent | 99 / 92% | 96 / 80% | 97 / 78% | 93% | 58% | 100% | 90% | 50% |
  | a day, "see why" late | 85 percent | 88 / 2% | 73 / 4% | 70 / 3% | 44% | 0% | 9% | 73% | 100% |
  | a day, "see why" late | 90 percent | 99 / 10% | 93 / 18% | 92 / 15% | 86% | 0% | 37% | 81% | 98% |
  | a day, "see why" late | 95 percent | 100 / 46% | 100 / 52% | 99 / 51% | 99% | 10% | 88% | 90% | 71% |
  | a day, "see why" never | 85 percent | 85 / 1% | 73 / 1% | 71 / 0% | 46% | 0% | 2% | none | 100% |
  | a day, "see why" never | 90 percent | 98 / 5% | 93 / 10% | 94 / 5% | 85% | 0% | 19% | none | 100% |
  | a day, "see why" never | 95 percent | 100 / 24% | 100 / 39% | 100 / 26% | 99% | 2% | 66% | none | 100% |

  What moved it in the second review round (all three at 80 / all three at
  100 / any 100, before then after):

  | Change | Play | 85 percent | 90 percent | 95 percent |
  |---|---|---|---|---|
  | a pair held for every open fix-it, seen or not (S1) | "see why" late | 71 / 0 / 4 then 58 / 0 / 13 | 93 / 0 / 22 then 90 / 0 / 40 | 100 / 2 / 62 then 100 / 14 / 91 |
  | the same | "see why" never | 70 / 0 / 5 then 46 / 0 / 3 | 93 / 0 / 22 then 83 / 0 / 20 | 100 / 2 / 64 then 100 / 2 / 64 |
  | check answers out of the record (S2) | one round a day | 52 / 4 / 70 then 39 / 2 / 61 | 90 / 24 / 97 then 84 / 22 / 96 | 99 / 82 / 100 then 99 / 71 / 100 |
  | the same | all rounds on day 1 | 57 / 0 / 11 then 42 / 0 / 8 | 88 / 0 / 36 then 85 / 0 / 40 | 100 / 16 / 94 then 100 / 13 / 90 |
  | the same | a day, 1 in 20 left halfway | 45 / 4 / 56 then 30 / 1 / 53 | 78 / 18 / 90 then 66 / 13 / 87 | 97 / 63 / 99 then 93 / 58 / 100 |

  Holding a pair for every fix-it is what lets a learner who sees why late
  clear their fix-its at all (any module at 100 from 62 to 91 percent at 95
  percent right), and it changes nothing for learners who see why at once.
  The pairs it holds leave the late learner fewer ordinary rounds before
  they see why (all three at 80, 85 percent right: 71 to 58 percent).
  It costs learners whose client never acknowledges: their pairs are held
  for good, so they have fewer rounds and fewer reach 80 (85 percent right:
  all three at 80 from 70 to 46 percent). No such client reaches `main`
  (Deploys and versions, `docs/architecture.md`). Keeping check answers out
  of the record costs every learner some reach, most at 85 percent right
  (all three at 80 from 52 to 39 percent), because each check uses two new
  items of its module that no longer count; it is the price of a record the
  learner cannot steer. Checks clear 73, 81 and 91 percent of the time at 85,
  90 and 95 percent right (both answers right), unchanged.

  The library limits the rest: when a learner stops, every module short of
  Mastered still holds a mistake in its record (8 newer answers of that kind
  are needed to push it out, and none are left), and for 11 to 52 percent of
  them a fix-it is open too, its pair used by a failed check with no other
  left. Without revisits a learner who ran out of library below 80 stayed
  there: at 85 percent right, one round a day, 13 percent of learners never
  reached 80 in Email, 34 percent in Phone calls and 30 percent in Sign-in
  pages (at 90 percent: 2, 9 and 6). Spaced revisits are the way out (the
  next item has the figures with them). A learner who plays everything in one
  sitting has nothing left on later days to push late mistakes out or to
  replace a failed check's pair, so 100 there needs very few mistakes:
  practising on several days is what the product should tell learners. On
  the 158 templates the library held before the pretext library grew (#19),
  the rules before this round gave all three 100 to 0, 5 and 48 percent of
  one-round-a-day learners at 85, 90 and 95 percent: the larger library makes
  100 far more reachable. More genuine phone and sign-in entries are what
  raises it further, and the next release's proving zone (items aimed at 90
  percent right once a module is proficient) helps too.
- **Reaching 80 and 100 with spaced revisits** (1.9.0; every figure above
  this item predates rounds composed per channel). The simulation
  (`backend/scripts/simulate_module_reach.py`) plays each learner through the
  real rules on a pool the scheduled filler builds through the real planning
  rules (every template, then its revisit variants, each about a company its
  entry admits); "before" plays the same learners, item for item (each
  learner's answers are drawn per item, so the same learner answers the same
  item the same way under both), on the pool's first item of each template
  under the rules before 1.9.0 (no revisits, rounds composed by class,
  `rounds.compose_by_class`, no check answer in the history). 300 learners
  per row (1,500 guessers), seed 1 (guessers 2), learners spread over three
  pools the filler built from the seed; a learner stops when no round can be
  made, none ever will and no fix-it can ever be checked, or after 400 days.
  "Stuck" is never reaching 80 in a module (E / P / S); "any" in at least one.

  | Play | Right | Rules | Email 80 / 100 | Phone calls 80 / 100 | Sign-in pages 80 / 100 | All 80 | All 100 | Stuck below 80 (E / P / S) | Any stuck | Rounds | Revisits | Fix-it left |
  |---|---|---|---|---|---|---|---|---|---|---|---|---|
  | one round a day | 85% | before | 81% / 31% | 70% / 24% | 74% / 28% | 43% | 3% | 19% / 30% / 26% | 57% | 20 | 0 | 87% |
  | one round a day | 85% | after | 99% / 20% | 90% / 26% | 93% / 17% | 83% | 0.7% | 0.7% / 10% / 7% | 17% | 47 | 226 | 30% |
  | one round a day | 90% | before | 98% / 63% | 90% / 55% | 93% / 60% | 82% | 22% | 2% / 10% / 7% | 18% | 23 | 0 | 62% |
  | one round a day | 90% | after | 100% / 51% | 99% / 50% | 99% / 38% | 98% | 11% | 0% / 1% / 0.7% | 2% | 53 | 254 | 12% |
  | one round a day | 95% | before | 100% / 95% | 100% / 88% | 100% / 89% | 100% | 73% | 0% / 0.3% / 0% | 0.3% | 25 | 0 | 36% |
  | one round a day | 95% | after | 100% / 92% | 100% / 82% | 100% / 77% | 100% | 59% | 0% / 0% / 0% | 0% | 60 | 284 | 11% |
  | all rounds on day 1 | 85% | before | 87% / 3% | 73% / 3% | 76% / 4% | 48% | 0% | 13% / 27% / 24% | 52% | 22 | 0 | 100% |
  | all rounds on day 1 | 85% | after | 97% / 4% | 91% / 8% | 94% / 8% | 83% | 0% | 3% / 9% / 6% | 17% | 48 | 216 | 28% |
  | all rounds on day 1 | 90% | before | 99% / 10% | 90% / 17% | 92% / 16% | 82% | 0.3% | 0.7% / 10% / 8% | 18% | 23 | 0 | 96% |
  | all rounds on day 1 | 90% | after | 100% / 21% | 100% / 25% | 100% / 20% | 100% | 0.3% | 0% / 0% / 0% | 0% | 53 | 248 | 14% |
  | all rounds on day 1 | 95% | before | 100% / 43% | 99% / 54% | 99% / 48% | 99% | 13% | 0% / 0.7% / 0.7% | 1% | 25 | 0 | 70% |
  | all rounds on day 1 | 95% | after | 100% / 61% | 100% / 57% | 100% / 55% | 100% | 20% | 0% / 0% / 0% | 0% | 59 | 278 | 7% |
  | a day, 1 in 20 left halfway | 85% | before | 71% / 25% | 62% / 20% | 65% / 21% | 30% | 0.7% | 29% / 38% / 35% | 70% | 20 | 0 | 88% |
  | a day, 1 in 20 left halfway | 85% | after | 96% / 12% | 82% / 20% | 89% / 14% | 72% | 0.3% | 4% / 18% / 11% | 28% | 46 | 212 | 30% |
  | a day, 1 in 20 left halfway | 90% | before | 97% / 53% | 83% / 40% | 85% / 42% | 67% | 9% | 3% / 17% / 15% | 33% | 22 | 0 | 77% |
  | a day, 1 in 20 left halfway | 90% | after | 100% / 37% | 97% / 40% | 98% / 28% | 96% | 4% | 0% / 3% / 2% | 4% | 51 | 235 | 22% |
  | a day, 1 in 20 left halfway | 95% | before | 99% / 91% | 99% / 81% | 97% / 77% | 95% | 58% | 1% / 1% / 3% | 5% | 24 | 0 | 47% |
  | a day, 1 in 20 left halfway | 95% | after | 100% / 81% | 100% / 71% | 100% / 61% | 99% | 37% | 0% / 0.3% / 0.3% | 0.7% | 57 | 265 | 12% |

  Revisits take the share left below 80 for good in some module from 57 to 17
  percent at 85 percent right, one round a day (18 to 2 at 90, 0.3 to 0 at
  95; all rounds on day 1: 52 to 17, 18 to 0; one round in 20 abandoned: 70
  to 28, 33 to 4). Fix-its left when a learner stops fall from 87 to 30
  percent (85 percent right), since a returning pair can check what no new
  pair can. What is still stuck is mostly the history bar on a small history,
  above all in Phone calls (the module with the fewest genuine entries), which
  revisits by design cannot lift; more library entries would.

  All three at 100 is lower after than before for one round a day (3 to 0.7,
  22 to 11, 73 to 59 percent at 85, 90 and 95 percent right) and higher for
  all rounds on day 1 at 95 (13 to 20). That gap is not the revisits or this
  release's rules: on the same pool (every template's variants stocked), the
  rules before 1.9.0 give the same 59 percent at 95, with or without revisits
  (300 learners each), and composing rounds per channel instead of by class,
  on the first items only, costs nothing at 100 (2, 21 and 75 percent at 85,
  90 and 95). It comes with the pool holding three items of most templates:
  the composer then finds the learner's preferred tier more often, so the
  simulated learner (right equally often at every tier) meets fewer medium and
  hard items early, its skill estimate climbs more slowly, and 100's harder
  answers come later, after more chances of a new slip (only with variants do
  "harder items needed" blockers appear). How much of that a real learner,
  who is right less often on harder items, would see is not known; it is a
  cost of the variants the owner is asked to approve.

  The memorising learners and the guesser (one round a day):

  | Learner | Right on new items | Revisits right | Email 80 / 100 | Phone calls 80 / 100 | Sign-in pages 80 / 100 | All 80 | All 100 | Any stuck |
  |---|---|---|---|---|---|---|---|---|
  | before (no revisits) | 85% | - | 81% / 31% | 70% / 24% | 74% / 28% | 43% | 3% | 57% |
  | honest | 85% | 85% | 99% / 20% | 90% / 26% | 93% / 17% | 83% | 0.7% | 17% |
  | remembers half the premises | 85% | 93% | 99% / 20% | 95% / 26% | 96% / 17% | 91% | 0.7% | 9% |
  | remembers every premise | 85% | 100% | 99% / 20% | 95% / 26% | 96% / 17% | 91% | 0.7% | 9% |
  | before (no revisits) | 90% | - | 98% / 63% | 90% / 55% | 93% / 60% | 82% | 22% | 18% |
  | honest | 90% | 90% | 100% / 51% | 99% / 50% | 99% / 38% | 98% | 11% | 2% |
  | remembers half the premises | 90% | 95% | 100% / 51% | 99% / 50% | 100% / 38% | 99% | 11% | 1% |
  | remembers every premise | 90% | 100% | 100% / 51% | 99% / 50% | 100% / 38% | 99% | 11% | 1% |
  | before (no revisits) | 95% | - | 100% / 95% | 100% / 88% | 100% / 89% | 100% | 73% | 0.3% |
  | honest | 95% | 95% | 100% / 92% | 100% / 82% | 100% / 77% | 100% | 59% | 0% |
  | remembers half the premises | 95% | 97% | 100% / 92% | 100% / 82% | 100% / 77% | 100% | 59% | 0% |
  | remembers every premise | 95% | 100% | 100% / 92% | 100% / 82% | 100% / 77% | 100% | 59% | 0% |

  | Guesser (1,500 learners, seed 2; a coin on new items, every revisit remembered, checks by the opposite of the graded first answer) | Rules | Revisits | Email 80 | Phone calls 80 | Sign-in pages 80 | Any module at 80 | Any module at 100 |
  |---|---|---|---|---|---|---|---|
  | guesser | before | 0 | 0% | 0% | 0.1% | 0.1% | 0% |
  | guesser | after | 259 | 0% | 0% | 0.1% | 0.1% | 0% |

  Memory buys 80 sooner, as accepted (all three at 80 at 85 percent right:
  83 percent honest, 91 remembering half the premises or all of them), and
  nothing at 100: the remembering learners reach all three at 100 exactly as
  often as honest ones of the same skill (0.7, 11 and 59 percent), because
  100 needs the last 8 new answers of each kind right, which revisits never
  touch, and the same learners answer the same new items the same way. The
  residual advantage at 100 (a learner whose last new answers were clean
  clearing an older mistake or a fix-it from notes) is real in principle and
  did not show in these 300 learners per row. A guesser that remembers every
  premise and plays checks by the opposite of the graded first answer reaches
  80 in some module 0.1 percent of the time, before and after: the history
  bar is over new items only and revisits never enter it.

## How it is wired (`learner.py`)

**One item per learner** (`USER#<sub>` / `PROGRESSION`, versioned), written
in one transaction per event, so retries and second devices pay nothing
twice (`docs/architecture.md`, Data model): total XP (level and title
derived), the `DayLedger`, the `StreakState`, the `SkillEstimate` (stored as
JSON text, so float ratings survive), the `AchievementStats`, per channel and
per category tallies of fresh round answers, the last 40 (answer, verdict)
pairs for the lean shown on the progress page, the time zone and when it last
changed, the served count, the open round and up to 30 misses to review. The
served scenario and template ids are kept forever beside it, in pages
(`SERVED#<n>`), marked when served, not when answered.

**The time zone.** Starting a round sends the learner's IANA zone. A malformed
name is a 400; a well formed one the zone database does not know (Chromium
sends `Etc/Unknown` when it cannot tell) never blocks practice: the round
starts and the stored zone is kept, which is UTC until a known zone arrives.
The first zone is taken; after that a different one at most
once in 24 elapsed hours, and otherwise the stored one stays in effect (the
round says which). Until a first round, analyses and reviews use UTC. The
Lambda package ships `tzdata`, since Lambda runtime images carry no zone
database (`test_architecture.py` pins it as a runtime dependency).

Beside it, per module the record and its decisions, the open fix-its, the
log counts and whether the state was migrated (Records, Fix-its). A state
stored before modules is migrated as it is read (`learner.migrate`): module
records start empty (they cannot be rebuilt honestly: the state kept
tallies, not item ids, and closed round records last 30 days) and each
pending review becomes a fix-it whose first step is done, opened when it was
missed. It is deterministic, so reads use it in memory and the next write
stores it; no batch job runs.

**Events.**
- **Start** (`startRound`): retry safe by a client chosen round id. With
  `ifOpenRound` (`none`, or the id of the round the client believes is open)
  it is conditional: when that does not hold, nothing changes and the answer
  is 409 `open_round_mismatch` with the open round, so a start never
  abandons a round another device opened a moment earlier (an abandoned round
  costs score). The condition is checked on the state the start's write is
  conditioned on, after any expired round is settled, so a round opened
  between the read and the write fails the write, and the retry reads it and
  refuses; a start whose id was already used returns that round whatever it
  believes. Without the field (every client before 1.7.0) a start closes
  the open round as before. Closes
  the open round first, under the zone and state it was played in (recorded
  as below and returned as `closedRound`), then takes the new zone, then
  composes from the pool with the weakest categories and preferred tiers of
  the resulting state, marks the items served and opens the round, all in the
  event's one write (`learner.prepare_start`, `learner.start`). So a
  replacing start and a completion followed by a start credit the same
  streak day and choose the same difficulty.
- **Answer** (`answerRoundItem`): the first verdict per item is recorded with
  its server measured time (from the later of the opening and the previous
  answer) and `answer_xp` is added to total XP in the same write. Repeats,
  also after the round closed, return the recorded result; answers after
  expiry or after the round closed are refused with nothing recorded. Fresh
  answers update the tallies and their module's record; a wrong one is queued
  for review and opens a fix-it; in a fix-it check the second answer decides
  the check (Fix-its). Every answer is logged.
- **Correction** (`answerRoundItemCorrection`): the correction phase, above.
- **Acknowledgement** (`acknowledgeFixIt`): a fix-it's first step, once.
- **Close** (`completeRound`, or a start that supersedes the round):
  `round_bonus`, `skill.record_round`, `achievements.record_round`,
  `streak.record_completion`, `achievements.record_streak`, `award`,
  `levels_gained` (since the round opened), in that order. A round whose
  items were all answered before it expired closes at the instant of its last
  answer, however late the completion arrives, so a slow network never turns
  a finished round into an abandoned one and its streak day is the day it was
  played. Its unanswered new items are scored wrong in their modules, open
  fix-its and are logged; with a correction phase it is finished only once
  its corrections are made. The record is kept 30 days for retries.
- **Review** (`answerReviewItem`): `review_xp`; a correct review is recorded
  once and leaves the list, a wrong one stays to review again. Attempts are
  numbered and replayed as corrections are (Records).
- **Analysis**: `analysis_xp`, `record_analysis`, `award`, returned as the
  analysis response's `progression`. When storage stays busy the paid
  analysis is still returned, without `progression`, and the award is not
  recorded.

**Not yet built.** Certificate assessments (start, submit, issue, the public
verification page) are rules in `certificates.py` with no API; they need the
assessment pool filled, a public route outside `/v1/demo/` (an
infrastructure rule the owner must approve) and the holder's opt-in name.
