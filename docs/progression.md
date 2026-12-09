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
record of every answer and module decision. XP, levels, the streak,
achievements and certificates are as below. Not built: XP changes, focus
rounds, the proving zone, refresh cycles, reviews as unscored revisits and the
three-failures card (Left for later).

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
  honest learner meets a repeat only on review.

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

**No metadata seen before answering tells the answer.** The invariant: for any
learner history and pool state, an adversary who knows the serving rules,
the learner's whole history and everything the round shows before an
answer (each item's channel, company and place, how many items the round
holds, and the grades of the items already answered in it), but not the
item text, cannot predict an item's verdict better than one half. That
holds for everything the learner can read or set off while the round is open
too (the practice block, a fill and its response or refusal, a start in its
place, a fix-it check and which fix-its hold one), and for all an answered
item's result tells (its difficulty, its red flags): none of it depends on
the kind of an item not answered yet (What an open round shows, below).
Exactly, for everything the composer chooses by (the channel, the size, the
order, the grades); within the library's own bound for the company, which
generation binds to an item (below). An item's difficulty is not shown
before its answer (contract 1.9.0: a round's item not answered yet comes
without it, and the answer tells it, so the site's "Hard" tag appears once
the item is answered; after a miss the heading reads "a hard one" and a
plain sentence, "This was one of the harder ones.", follows the outcome, never
the bare word beside it); rounds keep it following the learner inside each
kind, so shown before the answer it could tell the answer. Five leaks are ruled
out, each held by a test that fails on the rule that allowed it
(`test_composition_leaks.py` at the domain,
`test_composition_leaks_service.py` through the service,
`test_simulate_module_reach.py` in simulated play):

- **Channel.** Balancing verdicts overall would give a learner who had met
  every genuine email only phishing emails. A channel holding one kind for
  the learner gets no place.
- **Difficulty.** Choosing each kind's items by tier, with the tier shown
  before the answer, would make "Hard" mean phishing. The difficulty is not
  shown before the answer.
- **The bounded split.** A round that always held 3 to 5 genuine items would
  let the grades so far predict the rest. Each place's kind is its own coin.
- **Readiness during an open round.** Counting an open round's items by kind
  would let each read of readiness tell the kinds not answered yet. An
  unanswered place counts by its channel alone (`standing.Counted`), so
  every read is the same for every kind vector agreeing on the grades.
- **Item assignment.** Giving each kind's nearest items to however many
  places drew it would let an answered item's difficulty or red flags tell
  how many of its kind the round held. Each place takes its slot's item of
  its own kind (`rounds._slots`): the same item whatever the other places
  drew.

**Composition** (`compose_round`):

- 8 items. Each item's kind is a coin of its own, drawn after its channel,
  so half are genuine on average and no split can be counted on.

In this order:

1. **The places.** A round has 8 places, or fewer when the learner's new
   items offer fewer, and none below 6 (a round that counts needs 6 new
   items), so the caller generates items instead (below). How many a pool
   offers is `standing.Supply.capacity`.
2. **Each place's channel.** A place's kind is drawn only after, so a
   channel must be able to fill it either way: a channel holding m places
   needs at least m new items of each kind (`Supply.both`, the smaller
   count). A channel holding one kind for the learner gets no place, however
   many items it has; each place goes to a channel in proportion to the
   places it can still take.
3. **Each place's kind**: one bit of a single draw uniform over the 256 kind
   vectors (`kinds_drawn`), taken after the channels and independent of them
   and of every other place. The number of genuine items is binomial: half
   on average, 0 or 8 in 1 round of 128. No bound a learner could count on,
   so no grade says anything about the next item.
4. **Each place's item**: a new item of its channel and kind, at most one of
   a template, at the tier the skill estimate prefers for the channel
   (`skill.preferred_tiers`) or the nearest the pool has, so difficulty
   adapts per learner and per channel. Chosen slot by slot before any kind
   is drawn (`_slots`): each of a channel's places is a slot (the order the
   places got the channel), and each slot gets an item of each kind, the
   nearest the tier; the first half of a channel's slots (rounded up) take
   the nearest carrying the learner's weakest red flag categories, in turn
   from the weakest, when there is one (genuine items carry none). A place
   takes its slot's item of the kind its coin drew. So the item a place
   holds depends on its channel, its slot and its own kind alone: giving
   each kind's nearest items to however many places drew it would let an
   answered item's tier or red flags (told with its answer) say how many of
   its kind the round holds. The price is paid in nearness and focus, not
   in reach: a place can serve an item farther from the preferred tier while
   a nearer one of its kind goes unused (with two items of each kind left at
   the preferred tier and plenty one tier away, a round of 8 serves exactly
   two at the preferred tier, where taking each kind's nearest served about
   four, 251 / 64), and a round whose phishing places all fall in the back
   half of their channels' slots targets no weak category (the share a
   learner gets over rounds is unchanged). The company is never looked at.
5. The items are shuffled.

Only practice items the learner has never been served, by scenario or by
template, are used, except in a round of revisits (below) (`standing.new_to_learner`, read with the items held for
fix-it checks counted as seen: Fix-its below), so a round never serves a
held item, a withdrawn or unverified one, or an alias of an entry the
learner met; the composer takes them as a type only that function returns,
so the type checker proves every caller read them through it. A template
counts once, by its smallest id (`standing.one_per_template`; a template's
revisit variants, stocked for spaced revisits, are never new to a learner who
met the template, and a learner who has not meets one item of it).
Adding an item to the pool never shrinks a round (property tested). The same
pool, inputs and seed give the same plan.

Once no round of new items can be made, a round of **spaced revisits** is
composed by this same composition from the premises due to come back (Spaced
revisits, below): `rounds.compose_revisits` and `compose_round` are one
function over different items, so every property above holds for both.

The exact proofs (`test_composition_leaks.py`): over random pool states,
one-sided channels included, every one of the 256 kind vectors gives the
same size and the same channel at every place and can be filled; the draw
maps one uniform value to the places one bit each; the best adaptive blind
play is enumerated exactly (139 / 240 under the old split, 1/2 now, and still
above 1/2 for a wider bounded split of 1 to 7, which is why no bound is
kept). Through the service: no view of a round shows an unanswered item's
difficulty, and its answer does.

**Everything else a round shows before an answer.** The ids of served items
are random (uuid4). The order is shuffled. Nothing previews an item's XP
before its answer (the XP an answer earned, which follows its tier, comes
with its grade, as the difficulty does). A fix-it check's two items show no
difficulty either. `practice` (below) holds counts only, a function of what
the learner has met and the pool holds, never of the kinds a round will
draw, nor of those an open round has not told yet (next). The text, its
length and a call's recording are the content, which is what the learner is
there to judge.

**What an open round shows** (`standing.Counted`). A round's items are
served when it opens, but each kind is told only as its item is answered.
So while a practice round is open, every count the learner can read or set
off says what starting another round now would do, whatever kinds the open
round drew. Each item not answered yet counts as new, and its place by what
it then takes in its channel: its own item, of a kind not told (one of each
kind), and the pair its item's fix-it holds once the round is left (one more
of each), so two of each kind (`Counted.taken`, `Supply.less`). The pairs
already held for fix-its come first, from what the places leave after their
own items (`fixits.holds`). An answered item counts as met, by the kind its
grade showed. That is the fewest the learner can have once the round is
left, over every way its coins fell, so it never depends on a kind not yet
told, and it is the most a rule that depends on no kind can promise.

One picture, read everywhere: readiness, `itemsNeeded`, `freshRoundsLeft`
and the status; a start over the open round (admitted exactly when the read
says `ready`: what it admits always composes, from what the learner really
has once the round is closed); its refusal (which carries exactly what the
read says, and leaves the round open); a fix-it check (started exactly when
`fixItChecksReady` says one is ready); and a fill, its admission and its
response. A channel can be left owing (a count below zero: the abandoned
items' fix-its would hold their pairs before any round is served), and the
count keeps the debt rather than clamping it, so a fill there is counted the
same planned as published. While places are unanswered a fill aims only at
letting a round start, never at a fuller round at the learner's tiers, so a
fill is paid for only when it changes what the learner may start, and each
lowers `itemsNeeded` by one: a start refused for supply is always followed
by an admitted fill, and with no fill admitted no start is refused for
supply (tested through the service, with the second review's reproduction:
20 + 20 emails and a round of 4 + 4 left unanswered, where a start had been
refused while its fill was refused too).

The cost is a pessimistic count until the round is answered: with 8 + 8
emails, `itemsNeeded` reads 12 while the round is open (4, 5 or 6 once it is
finished, by its split), and falls as each answer tells a kind. The site
reads `practice` only when no round is open (an expired round is settled
before any read), so on the site a learner sees the true count; the
pessimistic one is met by a client that starts or fills over a round left
unanswered, and costs it at most the fills the count asks for (each one
publishes a catalog template the learner will meet). Finishing the round,
or letting it expire, ends it.

The proofs: over random worlds (pools, histories, open fix-its, tiers, weak
categories) every count, hold and fill decision is the same for all 256
kind vectors before any answer, and for every vector agreeing on the grades
after each answer, and so is the item each answered place holds
(`test_composition_leaks.py`); through the service, the same for the
progress page whole, the fix-its, the round as shown and the answered items'
results, with a fill, a replacing start and a fix-it check decided before
any answer, after one and halfway, on the reviewers' 8 + 8 emails and on a
lopsided pool with a check ready (`test_composition_leaks_service.py`); and
the second review's exact Bayes adversary at both levels: 67.7 percent read
by kind, exactly one half as counted.

**The company.** The composer never looks at it; it was drawn when the item
was generated, by draws alike for both kinds of a channel
(`generation.make_plan`, under the content rules' fingerprint). Part of what
it tells is the lesson itself: some companies say they never phone their
customers, so a call "from" one of them is phishing (the never-calls lane;
the explanation quotes the company's own words). That is knowledge to learn,
not a leak, and it is 1.4 percent of the items served (right 100 percent of
the time). The rest is an artefact of how often the library's entries and
weights give each company to each kind: guessing every other item's kind
from its company with the library's frequencies per kind and channel
(learned from 12 other pools) is right 56.4 percent of the time in simulated
play of an honest learner who is right 90 percent of the time (55.7 to 57.7
over seeds 1 to 3, 300 learners each, one round a day), and 55.8 (55.1 to
57.1) on every item outside the never-calls lane, the protocol of every
company figure in this section unless it says otherwise; the 235-template
library gave 57.9 (56.3 to 58.8) the same way. Over whole pools (every
template once) the figures depend on the pools drawn, a few points either way:
the three the test reads (`filler_pool("1:0")` to `"1:2"`) give 56.7 for
emails, 58.3 for calls and 54.7 for sign-in pages (55.7, 64.3 and 56.2
before). Means over `filler_pool("1:0")` to `"1:23"`, with the library's
frequencies learned from `filler_pool("library:0")` to `"library:11"`, give
55.0, 56.8 and 52.1 (54.1, 61.0 and 55.8 before); over `"1:0"` to `"1:119"`
they give 54.9, 57.3 and 52.2 (53.9, 62.2 and 57.2 before). This change adds
no email entry, so the email figures are sampling noise (and one point worse
on the means, which is not claimed as a trend); the gain is in calls and
pages. These rose about a point in play, and three points for emails and
pages, when entries were narrowed to the companies their story fits (an
in-game giveaway is a game company's, not a social network's): fewer
companies share each phishing story, so the company says a little more. 17
entries, each only about the companies whose own page (read 2026-11-27) says
what it asserts (genuine calls the learner placed to a number a company
publishes, genuine pages the learner reached on their own, and phishing for
the companies that had only genuine ones), lowered what the company tells; the
story family tells more (Known limits, the company and the story together).
More genuine entries per company lower it further (the work
list below). Tests pin these figures a point above
(`test_simulate_module_reach.py`), so a library change cannot raise them
unnoticed. A learner who
knows their own remaining items by channel, company and kind could do
better (80.8), but that knowledge is an answer key, which a second account
in the shared pool already gives (every item's answer); the shared pool
accepts that (`docs/architecture.md`, Generated scenarios has the
content-level bounds of the story, the link and the company).

**What the coins change elsewhere.** A round's kinds are coins, so whether it
counts never asks how many of each it held (below). A round summary names a
lean only on at least 3 answers of each kind (`ROUND_BIAS_MIN_PER_KIND`: one
slip on a round's only genuine item is not a lean); recent answers
(`getProgression`) keep naming one from an answer of each. No overreach needs
3 genuine items, which not every round has. Clean round needs 8 right of 8:
a blind learner earns it 1 time in 256 whatever they do, as every item is a
coin. XP expectations are unchanged (they are linear in the kinds: XP,
below). The 8 + 8 module record and the history bar read answers per kind,
so the mix of a round does not matter to them, and fix-it checks, held pairs
and their scoring are unchanged.

**A round of one kind** happens: all 8 phishing or all 8 genuine, 1 round in
128 (about 15 percent of learners meet one in 21 rounds, 7.9 percent an
all-genuine one). It is not prevented, because any rule that does (at least
one of each kind) makes the grades tell the rest: the best blind play is
then 1023 / 2032 = 50.34 percent at 8 places, 50.7 at 7 and 51.3 at 6.
Played, it is a round like any other (tested through the service, both
kinds): it counts (its XP, round bonus and streak day), a clean one earns
Clean round, the summary names no lean (it needs 3 answers of each kind),
and what needs the other kind waits for it (No overreach needs 3 genuine
items, First catch a phishing one). What the site says about it is the
screens release's (one line, such as "all real this time: it happens about
1 round in 128").

**Playing.** A `Round` is the declared list of served items, each marked
fresh or not, with the time it opened and its expiry (30 elapsed minutes
later). `close_round` records every declared item, answered or not. Starting
a new round while one is open closes the open one first (`start_round`), so
a learner cannot keep rounds open and answer only the easy items.

Its answers earn as they are recorded, whatever happens to the round. The
rest needs a **real round**:

| A closed round | When | Earns beyond its answers |
|---|---|---|
| `counts` (a real round) | every item answered before it expired, and at least 6 of its items fresh, whatever their kinds | the round bonuses, a streak day, the round achievements |
| `too_few_fresh` | finished, but fewer than 6 fresh items | nothing (replaying items already seen is not showing up for a round) |
| `too_small` | fewer than 6 items (a fix-it check has 2) | nothing |
| `abandoned` | not every item answered before it expired (a round with nothing answered is the extreme case), or closed by a new round | nothing; its unanswered fresh items count as misses for the skill estimate and achievements |

**Round summary** (`rounds.calibration`, over a round's answers or any
recent answers the caller chooses): hits, misses, false alarms, correct
rejections, the hit rate and the false alarm rate, and a plain lean:
`cautious` when the false alarm rate exceeds the miss rate by more than a
third, `trusting` the other way, otherwise `balanced` (one slip among 3 items
of a class is not a habit; two among 4 or 5 are). A round's summary names no
lean until it holds 3 answers of each class; the recent answers on the
progress page, none until both classes were answered.

## XP (`xp.py`)

| Source | XP | When |
|---|---|---|
| Right answer | 10 x tier multiplier: 10, 15, 20 for tiers 1, 2, 3 | A fresh item, phishing or legitimate alike. Paid as the answer is recorded (`answer_xp`), so the site can show "+10" at once |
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
from becoming the quickest way to level up. No XP is paid for naming the red
flag: rounds ask only for a verdict, so there is nothing to grade yet; it can
come back as its own rule with a step that asks for the red flag.

**What a round earns** (informational, pinned by exact enumeration through
`answer_xp` and `round_bonus` in `test_xp.py`): a first round of the day of 8
fresh tier 1 items, each item's kind a coin as the composer draws it.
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

That is 80 p + 20 for a learner right with chance p, whatever the mix of
kinds (the XP is linear in it, so only the average, half, matters). Always
one verdict earns half the item XP and the two bonuses, and its round summary shows it
flagged every genuine message (or missed every phish); that is acceptable,
and it never passes a certificate. A learner who improves moves up to tiers
2 and 3 and earns 15 or 20 a right answer.

**What bounds remain.** No daily XP cap. An item pays once per learner,
ever, and a real round needs at least 6 fresh items, so a learner's lifetime
XP is at most about 23 per practice item in the pool (20 for the item at tier
3, plus 20 in bonuses per 6 items at most), plus 35 a day from review and
analysis; how fast it can be earned is bounded only by the API rate limits.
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

Level 20 is titled Guardian, not Defender, which would collide with the
Phishing Defender certificate.

Pacing at one round a day of 8 tier 1 items (expected XP through the real
rules in `test_levels.py`; a lower bound, since a learner who improves moves
up a tier):

| Learner | XP a day | Level 2 | Level 5 | Level 10 | Level 20 |
|---|---|---|---|---|---|
| Right 85 percent of the time | 88 | day 1 | day 5 | day 17 | day 57 |
| Right 60 percent | 68 | day 2 | day 7 | day 22 | day 73 |

These paces assume a fresh round every day. With today's library a learner
has about 23 fresh rounds at one a day (Known limits, below;
`freshRoundsLeft` first estimates 30 with an empty pool, 31 once all 252
templates are seeded, and shrinks), so the level 20 column is
not reachable from fresh rounds alone; revisits add rounds (Spaced revisits)
and more library entries add fresh ones.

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
| No overreach | A round with at least 3 legitimate items (a round's kinds are coins, so not every round has them), no false alarm, and more than half the phishing caught | |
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
learner counts (a revisit's first answer enters too, never the history), and only its first answer; an item left unanswered when its
round closes counts as wrong (as for the skill estimate). Corrections,
reviews and repeats never enter it: the answer was already shown.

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
| 100 | also needs at least 2 right answers of tier 2 or 3 of each kind in the module (counted over the module's cycle, not the record, so a right easy answer can never push one out) and no open fix-it in the module; until then a record that alone scores 100 shows 87 (`capped`) |
| Proficient | the score is at least the pass mark, 80. The score also needs the whole history to beat guessing: over every new item ever answered in the module, caught share minus flagged share at least 0.5. Until it does, the score shows at most 79 (`capped`, `history_below_bar`), so 80 or more always means Proficient |
| Mastered | the module reached 100 while proficient; the status stays for the module's cycle even if a later slip lowers the number (refresh cycles are not built, so the cycle is the module's life, and Mastered does not expire). The number is always the live record's |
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

**Answers to spaced revisits** (Spaced revisits, below). A served item can
carry `revisit`: its premise was met before and this is another item of it.
Its first answer enters the record as a new item's does (XP, skill, tallies,
the round's status, a fix-it when wrong), flagged `revisit` in the record and
the answer log, and never the history: the history bar and the harder answers
are earned on new items only. 100 also needs the last 8 new first answers of
each kind right, counted where revisits never reach (`History.new_run`, `None`
until the first revisit of a kind enters the record, when it is set from the
record's trailing run of right answers; a new answer then moves it, a
revisit never does). A record made clean by revisits over a shorter new run
shows 87 with the cap reason `new_answers_needed` (and `missing.newPhishing`
and `newGenuine` say how many right new answers of each kind are still
needed). Direction holds: a right answer never lowers the score and a wrong
one never raises it, whichever kind of answer (`test_revisit_records.py`).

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

- Neither answer of a check enters the module's record, its history or its
  harder evidence, pays XP, or moves the tallies, the skill estimate or
  achievements, and a wrong one opens no fix-it: a check proves its fix-it
  and nothing else (below).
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

**A fix-it with no new pair left is held a returning pair** (`fixits.holds`):
the learner has used up its module's new items of a kind, and without this a
mistake made once nothing new is left (a missed revisit above all) could never
be cleared. It is two spaced revisits (`standing.revisits_for_learner`, any
module's premises, last met at least three weeks ago, at companies not met for
them, never on the learner's lists, so never the fix-it's own premise nor
another open fix-it's), one similar and one of the other kind, chosen by the
same rules, counted as new pairs are (a module holds as many returning pairs as
the fewer of its two kinds, less what an open round's places take), and held
from the first moment, so a pair never moves between two reads. A check takes
two new items or a returning pair, never one of each (`learner.start` refuses
both a mixed pair and the fix-it's own premise); a check of revisits is a check
in every other way, so its answers enter nothing, not even the history. Rounds
never serve a premise held here. The supply is finite, as for new items:
once a module has neither a new nor a returning pair left, its fix-it waits for
content (Spaced revisits, What revisits cost Mastered, below).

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
preferred tier, then by id. A check's items show no difficulty before
their answers, as in any round, so a difference in tier cannot tell the
learner which is the similar one.

The fix-its list shows the item with its answer and red flags (it was
graded, or closed unanswered and can never be answered for credit) and a
`state`:

| State | Meaning |
|---|---|
| `see_why` | the first step is not done |
| `waiting` | a check pair is held; the check opens at the end of the learner day of the mistake or the last failed try, and 8 hours or more after it |
| `ready` | a check can start now |
| `waiting_for_content` | seen, but no pair is left for the learner now (no new pair, and no returning pair of spaced revisits due); it waits for the library to grow or for premises to come due |

`fixIts.ready` (getProgression) and `practice.fixItChecksReady` count exactly
the fix-its whose check can start now, so the API never says a fix-it is
ready when nothing can be done with it.

Fix-its are never dropped to save room: dropping one would lift the 87 cap
without the proof. A learner meets each template once as new (a revisit is a later meeting), so the library bounds
them (`test_progression_modules_service.py` pins the stored state with a
fix-it on every template well under DynamoDB's item limit).

A miss is queued for review and a correct review earns 5 XP. Reviews never
close a fix-it (the answer was shown; `test_learner_modules.py` pins it);
unscored revisits are not built (Left for later).

## Spaced revisits (`standing.py`)

The owner's decision: keep the pass mark at 80, and let a learner who has used
up the library keep earning it with spaced revisits. The library is finite
(252 templates), and before revisits a learner who ran out of it below 80
stayed there for good (Known limits, below). Revisits are also retrieval
practice: a premise met weeks ago, met again in another guise, is a real test
of what was learned.

A **revisit** is a premise (a library entry, the template) the learner met at
least three weeks before, served again as **another pool item about another
company**, in a **round of revisits only**, once no round of new items can be
made for them.

**What may come back** (`standing.revisits_for_learner`, the one rule, beside
`new_to_learner`; both apply the same servable rule, `_servable_practice`).
A pool item is a revisit for the learner now when all of these hold, and the
composer takes only the type this function returns (`RevisitItems`):

- It is servable as a new item would be: a practice item, not withdrawn or
  unverified, so never an alias's or a retired entry's item (The shared pool,
  below).
- Its premise was met, an alias met counting as the entry it repeats
  (`canonical_template`), and the item itself was never served to the
  learner. However the premise was first met (the first published item, or a
  variant stocked later), every item of it the learner was served counts.
- No item of the premise the learner met was about its company. When one of
  them names no company (or the pool holds no descriptor of an item they
  were served), nothing can be ruled out and no item qualifies (fail
  closed).
- The premise was met at most twice so far, by any of its items, in rounds or
  fix-it checks (`RevisitRules.per_premise`, 2: a premise is met three times
  at most).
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

**When a round of revisits comes** (`pool.next_round`, the one answer).
Only when no round of new items can be made for the learner, now or once fills
land (a learner is never served an old premise where a new one could be
made). The same answer is read by `startRound`, the practice status and
`itemsNeeded`, fill admission and the fix-it holds, and, while a round is open,
by the counts a learner can read (`standing.counted`), so none of them can say
something another contradicts: `ready` exactly when a round of new items or of
revisits starts, `preparing` exactly while a fill's worth is missing,
`out_of_practice` otherwise (with `nextRevisitAt` when time alone can bring a
round: the first of the moments more revisits come due at which the whole read,
the pairs held for fix-it checks included, says a round can start then). A fill
while a round of revisits can start is refused as sufficient
(`PoolAlreadySufficientError`), not as out of practice.

**How a round of revisits is composed** (`rounds.compose_revisits`): exactly as
any round is (Rounds, above), from the revisits one per premise: each place's
channel first, then its kind by a coin of its own, then the item at the
learner's tier. A channel offering one kind only holds no place, so which kind
is due more of, or at all, in a channel never shifts a place's odds. The round
is revisits only, so familiarity is the same for every item of it.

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
  in `test_revisit_records.py` draw new answers and revisits in any order).
- **A fix-it check takes revisits only as a returning pair**, two of them,
  and only when no new pair is left (Fix-its, above). A check's answers enter
  nothing but the fix-it, as before.

The record says which answers were revisits (`RecordAnswer.revisit`), the
answer log and the records export carry `revisit` (the UTC date the premise
was last met, and `daysSinceSeen`, the calendar days from that date to the
serve: informational, kept in the contract, read by nothing. The site ignores it
and says "about three weeks ago", counted in weeks from the time elapsed since
the end of `lastSeenOn` when the line is shown, and says "You met this story
before" when that date is malformed or ahead of its clock; the rules
version stays 1, since an answer's `revisit` already says which rules applied).
The label is told only once the item is graded (`RoundAnswerResult.revisit`).

**What is stored.** Read by the release before this one (Stored records,
Two-step changes): `revisit` on served items and answer log entries,
`revisit` on a module record's answers and `newRun` in a module's history,
each left out of the stored record while unset, so a learner never served a
revisit is stored exactly as before. When a premise was last met comes from
the served pages' `templateDays`, which items and companies from the served
`ids` and the pool's descriptors, and how often it was met from how many of
its items were served. A premise with an open fix-it is never revisited, so
the open fix-its stay at most one per template.

**Time.** The wait is a duration, not a count of learner days: memory fades in
elapsed time, and a count of learner days can be up to 34 in 30 days for a
client that changes zones (Time, above). It runs from the end of a UTC date,
the precision the served pages keep, so no zone the client sends can move it.

**The pool.** A revisit needs another item of the template about another
company, so the pool's target grows: every template first, then up to
`pool.ITEMS_PER_TEMPLATE` (3) live items of each, one per company its entry
admits (`pool.variants_left`, `plan_variant`). The scheduled filler and the
seed publish every template before any variant. With today's library that is
423 more items (108 of them calls, each with its clip, and the
cost estimate the seed's dry run prints); 31 templates admit one company and
can never be revisited, 19 admit two and come back once. Revisits serve
nothing until variants exist, and a learner waits for them as for any content.

### Can a revisit give the answer away?

Two different guarantees, kept apart:

1. **Secrecy of the metadata (built and proved).** Nothing about *when, where
   and how many* tells a returning item's kind: given everything a learner can
   observe before answering that does not depend on recognising the story (the
   round's composition, each item's channel and position, how many items a
   round holds, when a round of revisits comes, the home caption, the counts
   the API reports and the grades already given), the chance a returning item
   is phishing is a coin's, whatever is due.
2. **No secrecy against recognising the story (not a guarantee, and cannot be
   one).** A revisit is another item of the same library entry, and an entry
   fixes its verdict. A learner who recognises the premise and remembers the
   verdict the earlier meeting showed knows the answer with certainty: an
   adversary that remembers every premise's verdict is right on all 2,048 of
   2,048 items of 256 revisit rounds (the second review's enumeration), and the
   exact tests below are unaffected, since they are of the metadata. What a
   remembered answer buys is bounded in the score and not in the answers
   (below, The residual risk). **The owner accepted this on 2026-11-27:**
   recognising a story met before is the skill being trained, so revisits keep
   counting toward a module's score; Mastered still needs new answers only.

How the design meets it:

- **A round with a revisit is revisits only.** Familiarity is the same for
  every item of the round, so it does not separate one item of the round from
  another (it does not say which are phishing: that is the story, guarantee 2).
- **Kinds are coins, after the channels, whatever is due.** The composition is
  the one every round has (above), so a module with one kind due holds no
  place, the layout of a round (its channels) is the same for what is due and
  for its mirror with every kind swapped, seed for seed, and a place's item
  depends on its channel, its slot and its own kind alone.
- **The difficulty is not shown before the answer** (Rounds): a returning
  story's tier, which a pool whose kinds sit at different tiers could let tell
  the kind (a constructed pool in which "Hard means phishing" was right 800 of
  800 times, found in review), is told only with the answer, in a round of
  revisits as in any.
- **When a round of revisits comes depends on how many are due of both kinds
  together** (channels holding both kinds), never on which kind.
- **The counts read while a round is open never depend on a kind not yet
  told**: its unanswered revisit places count as still due to come back, by
  channel (`standing.counted`), and take one item of each kind of their channel
  and the pair their item's fix-it would hold.
- **The label comes only with the grade**, and the caption says only that
  rounds now bring back stories met weeks before, which every item of such a
  round is (so it, too, separates no item from another).
- **No list holds the answer**: premises on an open fix-it or a pending review
  are not revisited.

The tests are of guarantee 1, not of a field: the exact one over every kind
vector of a round of revisits, random worlds and every count, hold and fill
decision a learner can read (`test_revisit_leaks.py`, with a control that reads
the round by kind and is told), an adversary that knows the learner's whole
history and the serving rules (the kind due more of in the item's module, the
kind due fewer of, or always phishing) right half the time within four standard
deviations over 900 composed rounds (`test_revisits.py`) and through the
service (`test_progression_revisits_service.py`).

**Returning a story as its opposite-verdict counterpart**, so that a familiar
story could be either kind, is not possible with the library as it is: an entry
fixes its verdict, and the library pairs no entry with an entry of the same
story and the other verdict. A contrast (Fix-its) shares only a broad story
family, which a learner does not take for the same story, and an item of it is
a new item, served as new. Paired entries (one story, both verdicts, as
content) would make it possible; an owner decision on content.

**The residual risk, measured.** A learner who remembers the answer shown for
every premise (or keeps notes: the records export lists their answers) is right
on every revisit, so remembered revisits can lift the module's record. What
bounds that: revisits come only in a module whose history holds 16 new answers
of each kind; 100 needs the last 8 new answers of each kind right; and the
history bar (80 needs the whole history of new answers to beat guessing by
0.5) is over new items only. **What does not hold, and is not claimed: that a
learner who memorises cannot reach 80.** The score shows at most 79 only while
the history bar is unmet. A history that clears the bar exactly (0.5) can
carry a record of mistakes; right remembered revisits then push them out, with
no new answer changing the history: 16 new answers of each kind in the pattern
right, right, right, wrong four times over score 50, and two rounds of
remembered revisits take the record to 75 and then 87, Proficient
(`test_revisit_records.py`, pinned). And a guesser that remembers every premise
reached 87 in the voice module on day 27 in a returning round of eight returning
items (seed 1, learner 634, `Rules.REVISITS`; `test_simulate_module_reach.py`,
pinned): it passes the history bar by luck on a short history, as before
revisits. The earlier pinned reproduction (seed 2, learner 62, web, day 29) was
found on the 235 template library and no longer reaches 80 on the 252 template
one. Mastered still needs the last 8
new answers of each kind right, which memory cannot supply. The tables below
measure the honest and the half-remembering learner and the guesser. The
owner accepted the residual figure on 2026-11-27, **on the 235 template
library**: about 1 learner in 270 of the guessers reaches 80 in some module, the
same rate as without revisits, though not the same learners (Codex's
reproductions were the two pinned tests). **On the 252 template library the
measured figures differ:** over
3,000 guessers (seeds 1 to 3, learners 0 to 999 each), 5 reach 80 in some module
without revisits (1 in 600, 0.17 percent), all by luck on new items in the first
9 days, and 11 with them (1 in 273, 0.37 percent): 5 the same way, and 6 in a
returning round, on days 24 to 28 (a score of 87 each time). So revisits about
double the rate, rather than leave it unchanged. On the 270 of the table below
(90 on each of seeds 1 to 3) it was 0 and 2. **The owner accepted these
figures on 2026-12-08:** about 1 guesser in 273 who remembers every premise
reaches 80 in some module with revisits, against 1 in 600 without; none of the
270 in the table below reaches 100.

### Why these numbers

Weighed with the simulation (`backend/scripts/simulate_module_reach.py`:
`--rules after revisits`, `--recall`), one round a day, 90 learners on each of
seeds 1 to 3 (270 per row, **means over the three seeds**), on pools the real
filler builds (every item live, every company and tier one its entry admits;
the revisit pool adds each template's variants after the first items, which
are the same items), every learner's random choices drawn from its own streams
so a row and its "before" are the same learners, item for item, until their
rounds part. "Before" is today's rules without revisits. "Stuck" is the share
never reaching 80 in a module (Email / Phone calls / Sign-in pages), and "any
stuck" in at least one; "revisits" is the mean number served to a learner, and
"fix-it left" the share still holding an open fix-it when they stopped (no pair
left to check it):

| Right | Rules | Email 80 / 100 | Phone calls 80 / 100 | Sign-in pages 80 / 100 | All 80 | All 100 | Stuck below 80 (E / P / S) | Any stuck | Rounds | Revisits | Fix-it left |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 85% | before | 85% / 37% | 70% / 26% | 71% / 31% | 42% | 1.5% | 15% / 30% / 29% | 58% | 20 | 0 | 39% |
| 85% | after | 96% / 36% | 86% / 23% | 89% / 27% | 74% | 2.2% | 3.7% / 14% / 11% | 26% | 51 | 304 | 22% |
| 90% | before | 98% / 73% | 92% / 55% | 94% / 61% | 85% | 27% | 2.2% / 7.8% / 5.6% | 15% | 23 | 0 | 23% |
| 90% | after | 100% / 69% | 99% / 59% | 100% / 56% | 99% | 19% | 0.4% / 0.7% / 0% | 0.7% | 58 | 306 | 13% |
| 95% | before | 100% / 96% | 99% / 90% | 100% / 93% | 99% | 81% | 0% / 0.7% / 0% | 0.7% | 25 | 0 | 7.8% |
| 95% | after | 100% / 97% | 100% / 92% | 100% / 90% | 100% | 80% | 0% / 0% / 0% | 0% | 63 | 304 | 8.5% |

And a learner who remembers the answer of half the premises that come back
(a remembered revisit is answered right, in a round and in a returning check),
beside the guesser that remembers all of them, plays checks by the opposite of
the graded first answer and a coin on new items (the strongest blind play):

| Learner | Right on new items | Email 80 / 100 | Phone calls 80 / 100 | Sign-in pages 80 / 100 | All 80 | All 100 | Any stuck | Revisits | Fix-it left |
|---|---|---|---|---|---|---|---|---|---|
| honest | 85% | 96% / 36% | 86% / 23% | 89% / 27% | 74% | 2.2% | 26% | 304 | 22% |
| remembers half | 85% | 97% / 36% | 90% / 23% | 92% / 27% | 80% | 2.2% | 20% | 294 | 7.0% |
| honest | 90% | 100% / 69% | 99% / 59% | 100% / 56% | 99% | 19% | 0.7% | 306 | 13% |
| remembers half | 90% | 100% / 69% | 99% / 59% | 100% / 56% | 99% | 19% | 0.7% | 297 | 8.9% |
| honest | 95% | 100% / 97% | 100% / 92% | 100% / 90% | 100% | 80% | 0% | 304 | 8.5% |
| remembers half | 95% | 100% / 97% | 100% / 92% | 100% / 90% | 100% | 80% | 0% | 304 | 3.0% |

| Guesser (270) | Rules | Revisits | Email 80 | Phone calls 80 | Sign-in pages 80 | Any module at 80 | Any module at 100 |
|---|---|---|---|---|---|---|---|
| guesser | before | 0 | 0% | 0% | 0% | 0% | 0% |
| guesser | after | 64 | 0.4% | 0% | 0.4% | 0.7% | 0% |

What the tables say. Revisits take "stuck below 80 in some module" from 58 to
26 percent at 85 percent right and from 15 to 0.7 at 90 (0.7 to 0 at 95), and
all three modules at 80 from 42 to 74, 85 to 99 and 99 to 100 percent; learners
play 31 to 38 more rounds. Memory buys 80 sooner (all three at 80: 74 for the
honest learner, 80 remembering half) and **nothing at 100** (2.2, 19 and 80
percent for honest and remembering learners alike), because 100 needs the last
8 new answers of each kind right. A guesser that remembers every premise
reaches 80 in some module 0.7 percent of the time (two learners of 270) with
revisits and none without in this sample; the larger sample (The residual risk,
above: 3,000 guessers) gives 0.37 and 0.17 percent. All three at 100 is not
raised by revisits (1.5 to 2.2, 27 to 19, 81 to 80 percent: the 90 percent row
is about two standard errors, 270 learners): what revisits add is the record's
mistakes pushed out, and 100 asks for new answers they cannot supply. The
fix-its left when learners stop fall at 85 and 90 percent right (39 to 22 and
23 to 13 percent) and are about the same at 95 (7.8 and 8.5), and they do not
vanish: the supply of returning pairs is finite (below).

Not re-weighed on today's composer: the parameters (two revisits per premise,
21 days, 16 new answers of each kind), which are the owner's and #30's own
measured choices (#30's variants table, there, found 14 and 28 days the same
as 21, one revisit per premise worse, three marginally better at 141 more
pool items each, and 8 to 16 new answers the same within noise); a check's
first answer in the history (#30's D5), which is not built (Fix-its, above;
an open decision).

### What revisits cost Mastered, and what they leave

A missed revisit opens a fix-it like any miss; its check takes a new pair
while one is left and a returning pair after (Fix-its, above), so it can be
cleared while premises are left to return. The supply is finite: a returning
pair uses premises the module's learner can meet only three times, so a learner
who misses a great deal can still end with a fix-it no pair is left for
(`waiting_for_content`, the same limit as before revisits, for fewer learners:
the tables' last column). 100 also needs the last 8 new first answers of each
kind right, which a learner who has used up the library cannot change any more:
a module whose new answers ended with a mistake shows at most 87 until the
library grows. That is the price of Mastered meaning "proved on material never
seen".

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
no redo; an attempt is scored once, as answered. Nothing in practice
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
served for, the time and the rules version; each module event the score and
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
alarm, never retried), instead of retrying forever as contention.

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

There is no rating gate, because the rating is hidden and not a credential,
and no per-category gate, because a form holds too few items per category to
measure one. Both bars must be met. An unanswered item counts against the learner (a miss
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
  (or returning, when no new pair is left) and answered right, after the end of the mistake's learner day and 8 hours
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
  `standing.new_to_learner` (the composer and the holds take only its type).
- Composition: for every pool state, the size of a round and the channel of
  each of its places are the same whatever kinds its coins draw, and every
  draw can be filled; each kind is one bit of a uniform draw; the best blind
  play within a round is right exactly half the time; readiness,
  `itemsNeeded`, `practice_left` and fill admission read the one supply
  (`standing.Supply`), so a learner told ready gets a round and one told out
  of practice could not be helped by any fill; no view of a round shows an
  unanswered item's difficulty.

## Left for later

What the approved proposal has that is not built, and why:

- **The three-failures card** (proposal, section 5): after 3 failed checks of
  one fix-it, a short "how to spot this" card. `failedAttempts` is stored on
  every fix-it, which is all it needs; it is screen work, for the release
  with the screens.
- **The presented-item rule** (Rounds left open, above): required before the
  site turns corrections on, since it needs the site to present items one at
  a time.
- **Learners who exhaust the library below 80** no longer stay there: spaced
  revisits count as fresh evidence (Spaced revisits, above, has the figures).
  What remains of it is in Known limits.
- **Company weights alike for both kinds** of a channel, so the company tells
  nothing beyond the never-calls lane (Rounds, The company; Known limits has
  the work list and why the composer does not do it); a library and planner
  change under the content rules' fingerprint.
- **XP changes, focus rounds, the proving zone and refresh cycles** (not built). Mastered does not expire until refresh cycles land; learners who
  reach 80 or 100 before milestone XP exists are not paid it later ("no
  milestone XP backwards").
- **Reviews as unscored revisits** (not built); until then a correct
  review still pays 5 XP and never closes a fix-it.
- **A history bar over recent answers** rather than the whole history, so a
  learner who started weak is not held below Proficient by early mistakes;
  an owner decision for a later release.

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
  today that is 252 templates: 130 phishing (51 email, 39 voice, 40 web) and
  122 legitimate (49, 35, 38); text message entries are data only.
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
  once in rounds of new items (a revisit meets one again, in a round of revisits
  alone), and a round places items only in channels that
  still hold both kinds for them. So the scarcer kind of each channel is the
  limit, and when a round's coins use up a channel's scarcer kind the rest of
  that channel is never served: about 23 rounds at one a day (median, 90
  percent right), with 27 of the 252 templates never met when the learner
  stops (10 under the rules before, which served whatever was left), after
  which starting answers `out_of_practice` until entries are added. This is the price of never serving a story as new whose answer the
  learner already knows and never letting any metadata shown tell an answer; a
  wider identity (entry and company) would allow hundreds of rounds by
  repeating stories.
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
  phishing email 36, 45 and 44 templates for tiers 1 to 3, voice 19, 30 and
  30, web 32, 40 and 38; legitimate email 46, 48 and 48, voice 29, 29 and
  33, web 35, 36 and 36. An item is published once, in one cell. The pool is
  stocked, read and filled by cell. Over each cell's templates at 50/50, the
  kind of story and whether there is a link guess the answer 56.1 to 68.8
  percent of the time (the highest is calls at tier 1), within the bound on
  generation plans (75;
  `test_pool.py`).
- **One rule for what a round can be made of** (`standing.Supply`, read by
  the composer, readiness, `itemsNeeded`, fill admission and the filler's
  choice). Per channel, the learner's new templates of each kind (`have`),
  and how many of each fills could add (`could`: fills in progress, and every
  catalog template of the channel nobody generated and the learner has not
  met). A channel offers as many places as the smaller of its two kinds; a
  round of n places needs n such places. How many fills a round still needs
  is exact: in a channel each further place costs nothing while both kinds
  are had, one fill while an item of the plentiful kind waits for its other
  kind, then two, and the channels are independent, so the cheapest places
  across channels are the answer. A learner is never told ready when no
  round can be composed, nor out of practice while a fill would help.
- **Can start.** A start is served when the learner's new items offer 6
  places (8 when they offer 8). `pool.items_needed` counts the fewest fills
  missing before that is true, and is what `pool_exhausted` and a fill's
  response report (`itemsNeeded`, 0 means start now), never per kind. An
  empty pool needs 12 (6 places, one item of each kind behind each, whatever
  the channels: a place's kind is drawn after it, so either kind must be
  there). A learner's daily `pool` allowance is at least 6
  (`settings.FIRST_ROUND_DAYS`: a first round within two days); one who runs
  out of today's fills short of it sees the site's "come back tomorrow"
  state (`fillsAvailable` 0, `status` `preparing`), never a refusal.
- **Ready at the learner's level.** The pool holds a full round for a learner
  when its items at the tier the skill estimate prefers in each channel offer
  8 places, so every draw of kinds is served at that tier and difficulty keeps
  adapting as the learner improves: a learner the estimate puts at tier 3 is
  not "ready" on a pool of tier 1 items.
- **Out of new practice.** When no fills could give 6 places (the learner's
  new items and every template that could still be generated, paired within
  channels), no round that counts can be made for them until entries are added
  to the library. Starting a round then answers `out_of_practice`, its own
  409 code, which the screens show as a state of its own, not an error.
- **What the screens read** (`getProgression`'s `practice`, also the
  `practice` member of the `pool_exhausted` and `out_of_practice` problems).
  `status` is `ready` (a start serves a round now), `preparing`
  (`itemsNeeded` more items first; `fillsAvailable` is what the learner's and
  the global `pool` counters still allow today, read now) or
  `out_of_practice`. A fill's `itemsNeeded` is what the next read reports, with
  no change in between (another fill or an answer lands first): it
  comes from the same computation, over what the fill already read and the item
  it published (which can change which pairs the fix-it checks hold), with no
  response-building read after a successful publication, so a failing store
  cannot turn a paid fill into an error. A fill in progress counts as supply
  only until the pool holds its template: a parked item keeps its reservation
  until adopted, and counts once. `freshRoundsLeft` estimates the rounds of new templates
  left for the learner: the new items in channels that hold both kinds, and
  two for each pair fills could still add, over 8 (for a new learner on the library today, 30 with an empty pool and
  31 with every template seeded); usually a few fewer, since a round's coins can use up
  a channel's scarcer kind first. Counts only, never per kind. `openRound` (id, open or expired,
  items and answers so far) saves the dashboard a request.
- **Target and seed.** The pool's target is the catalog: every template
  published once (new items are never used up, since each learner meets a
  template once as new; revisit variants follow, above). The seed (`backend/scripts/seed_practice_pool.py`, the
  owner's paid run, checked against the environment before any write or
  paid call) publishes all of it and renders every voice item's clip.
- **Scheduled filler** (`pool.stock_target`, `ProgressionService.stock_pool`).
  An EventBridge schedule invokes the function with a fixed internal event
  (not an HTTP route; `infra/scheduler.tf`, every 4 hours, off until the
  owner enables it per environment after the seed). Each run first indexes
  any parked item (below), then makes at most one paid call: the clip of a
  pooled voice item that has none, else one item for a template the pool does
  not hold yet, in a cell holding fewest items, so entries added to the
  library are picked up; with neither it pays nothing. It counts against the
  `pool` quota under its own principal and daily cap (`POOL_FILLER_DAILY_QUOTA`,
  6 in prod, 0 while the filler is off), within the global `pool` limit (12),
  never the analyzer's `model` quota. The cap plus one learner's limit fits
  the global limit, so the filler never starves a learner's fill.
- **Fill on demand** (`addPracticePoolItem`, `pool.fill_target`). A fallback
  for a learner who is ahead of the pool: one item per request, counted
  against the `pool` quota (per learner and global), refused before counting
  when the pool is ready for the learner (`conflict`), when they are out of
  new practice (`out_of_practice`), or while another request is generating
  what they need (503 with Retry-After). What to generate is decided in code,
  by the supply: first the fill that most reduces the fills a start needs,
  then one toward a full round at the learner's tier; of fills equally good,
  one that gives a channel holding one kind its other kind first (it makes a
  place at once); it writes at the learner's tier when a template is left
  there, else the nearest; for
  phishing, the learner's weakest categories the channel can teach as the
  plan's targets. The plan is made by the generator's own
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
  (Spaced revisits, above).

### Known limits today

- **Fresh rounds per learner.** A template is served to a learner once, ever,
  and only while its channel holds both kinds for them. With the current
  library (252 templates: 130 phishing, 122 genuine) that is about 23 rounds
  at one a day, after which the learner is `out_of_practice` until entries
  are added. `freshRoundsLeft` shows the estimate as it shrinks; withdrawn
  items (below) are not in it, their replacements are.
- **Templates a learner never meets.** When a channel's scarcer kind runs out
  for a learner, the rest of the channel is never served to them: on average
  27 templates when a learner stops (90 percent right, one round a day; 26.6,
  25.9 to 27.6 over seeds 1 to 3; 10.4 under the rules before, 9.8 to 10.8). On
  the 235 templates of origin/dev, run the same way, they were 28 (27.6). Two
  parts: the library's surplus of phishing, which the 17 new entries took from
  11 templates (123 against 112: 5 calls, 4 sign-in pages and 2 emails) to 8
  (130 against 122: two emails, four calls, two pages), and the coins, which
  empty one kind of a channel before the other (in a channel of n of each,
  about the square root of n is left). What shrinks it now: more entries
  overall (the coins' share shrinks as channels grow), and genuine templates
  where phishing still leads (two emails, four calls, two sign-in pages).
- **The company** tells the answer partly by design (a call about a company
  that never phones is phishing, the lesson of those calls, 1.4 percent of
  items) and partly by how often the library gives each company to each kind
  (55.8 percent right on every other item from the company alone with the
  library's frequencies, 57.9 before the 17 entries of 2026-11-27; Rounds
  has the figures, pinned by tests). The
  composer could close it, at a cost no learner should pay. Measured (300
  learners each, seeds 1 to 3, means; one round a day, the library adversary
  on every other item; all three at 80 / all three at 100 / stuck below 80 /
  templates never met at 90 percent right, then 85 and 95):

  | Composition | Company adversary | 90 percent | 85 percent | 95 percent | Rounds |
  |---|---|---|---|---|---|
  | today: channel, coin, slots (252 templates) | 55.8 (55.1 to 57.1) | 83 / 25 / 17% / 27 | 42 / 3 / 58% / 25 | 100 / 81 / 0% / 28 | 23 |
  | the same on the 235 templates (origin/dev before the 17 entries, run the same way) | 57.9 (56.3 to 58.8) | 78 / 21 / 22% / 28 | 36 / 2 / 64% / 25 | 99 / 71 / 1% / 29 | 21 |

  Composers that chose the company before the kind were measured on earlier
  versions of the library and rejected (they left most of a company's surplus
  kind unserved); the script no longer keeps them, so those measurements are
  in the pull requests' history, not repeated here. The fix belongs to the
  library and the planner (under the content rules' fingerprint): each
  company should be given both kinds of each channel about equally often.
  Every company the library admits for a channel is admitted for both kinds
  (the never-calls lane aside); the work list is the companies whose
  frequencies, in pools the filler builds, are two or more times apart
  between the kinds (a snapshot, which goes stale with each library entry).
  Measured on 40 pools (`filler_pool("library:0")` to `"library:39"`), both
  directions (a company is listed when one kind is 2x or more the other's),
  before the 17 entries of 2026-11-27, then now:
  - Emails, leaning phishing: Chase 2.8x, Twitch 2.2x, Zoom 2.1x, GitHub
    2.1x, McAfee 2.0x, Okta 2.0x, then Zoom 2.2x, Twitch 2.2x and Wells Fargo
    2.1x; leaning genuine: Spotify 2.8x and FedEx 2.1x, then Spotify 2.4x,
    Airbnb 2.3x, FedEx 2.2x and DoorDash 2.2x. No email entry is in this
    change. The one written (a workspace invitation) was withdrawn: GitHub's
    page describes an invitation with a link, and no page read says where that
    link leads, so it needs a page stating where the invitation link leads.
    The pages read for the other email stories were about appearance (which
    sender addresses are real), which the product does not teach, or could not
    be fetched (UPS's page refused automated reading, Zoom's help article
    rendered no text), so the emails of Twitch, Zoom, Chase and Norton are
    still to do.
  - Calls, leaning phishing: Norton 3.7x, Target 3.2x, Amazon 3.1x, Apple
    2.7x, DoorDash 2.5x, USPS 2.1x, American Express 2.0x, then Amazon 4.0x,
    Norton 2.7x, DoorDash 2.3x and Airbnb 2.0x; leaning genuine: Intuit 4.6x
    and Robinhood 2.4x, then none. Amazon, Norton and DoorDash stay on the list:
    no page that could be read says what a genuine call to any of them does
    (a genuine Norton entry and a DoorDash and Target order call were withdrawn
    for that reason). The never-calls lane (Coinbase, Google, Spotify calls) is
    phishing by design.
  - Sign-in pages, leaning phishing: Okta 8.4x, Google 4.0x, Coinbase 2.4x,
    AT&T 2.1x, then Okta 9.7x, AT&T 2.6x, Coinbase 2.3x, Twitch 2.2x and
    Airbnb 2.0x (the last two new); leaning genuine: Steam 3.8x, Bank of
    America 3.6x, Chase 3.6x, DoorDash 2.2x and TikTok 2.0x, then DoorDash
    2.7x. Okta has no genuine page that a read source supports (status pages
    were dropped for Okta: its page shows incident records, not a current
    status). A pool of 40 draws moves each ratio a little, so a company near
    2x comes and goes between runs. Eleven of the new templates are about one
    company only (a number or a page only that company's own page supports);
    each of those companies still has the other kind in the channel, so the
    company alone is no tell.
- **The company and the story together** tell more than either does alone.
  One protocol for every figure in this item: a guesser learns from 12 filler
  pools (`filler_pool("library:0")` to `"library:11"`) how often each value of
  its cue holds each kind, and is scored on 120 held-out pools
  (`filler_pool("1:0")` to `"1:119"`); the never-calls lane is left out of
  training and scoring, and accuracy is balanced over the two kinds for every
  cue (a tie counts half). The cues are the company, the story family and the
  link; the best single cue is the best of the three, and the combined cue is
  the (company, story family) pair (`test_simulate_module_reach.py`,
  `_combined_cue`, which scores 24 held-out pools).

  | Channel | Best single cue, origin/dev | Best single cue, this branch | Change | Combined cue, origin/dev | Combined cue, this branch | Change |
  |---|---|---|---|---|---|---|
  | Email | 56.54% (family) | 56.54% (family) | unchanged | 62.48% | 63.74% | +1.26 points |
  | Calls | 62.84% (company) | 58.96% (family) | 3.88 points harder | 70.68% | 68.01% | 2.66 points harder |
  | Pages | 57.30% (company) | 57.04% (family) | 0.26 points harder | 65.53% | 63.20% | 2.33 points harder |

  This change lowers what the company tells (calls from 62.84 to 57.03, pages
  from 57.30 to 52.46, the company cue under the same protocol) and raises what
  the story family tells over every template once (calls 57.4 to 58.5, pages 55.8 to 57.0,
  against a guard that stays at 60 percent, with 1.5 points of headroom left on
  calls). Against the strongest cue, the pair, calls are 2.66 points harder
  and pages 2.33. The email rise of 1.26 points is sampling variation, not a
  worse email pool: no email entry was added, every email company, difficulty
  and verdict weight, every tier's eligibility and every template's set of
  eligible companies are identical on both sides, and the pool builder
  (`filler_pool`) uses one random stream for all channels, so the call and page
  entries added here change which emails are drawn under the same seed.
  Training on more pools and scoring on more held-out ones shows it: with 12
  training pools and 500 held-out pools the email combined cue is 62.70 on
  origin/dev and 63.48 here, and with 120 training and 500 held-out pools
  68.25 and 68.17, level.
  The test pins the combined cue for 24 held-out pools a point above its
  measure, which is 64.0, 68.0 and 63.5 here (63.2, 71.3 and 64.2 on
  origin/dev): email 65.0, calls 69.0, pages 64.5.
- **Work list.** Calls story-family headroom is about 1.5 points: the next
  library change must add phishing/genuine balance within families, not only
  across companies. The email company tripwire in
  `test_simulate_module_reach.py` (`COMPANY_BY_CHANNEL_PIN`, email 0.567) has
  0.03 points of headroom on its three pools (170 of 300 right, 0.5667): one
  more correct prediction fails it, so an unrelated library change can trip it
  through the shared random stream. Raising it is the owner's decision (a
  guard is never weakened to get a green run); the right fix is to measure
  that pin over more pools (24 pools give 55.0, 120 give 54.9), so the pin
  sits a point above a measure that does not move with the draw.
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
    so the comparison above withdraws those whose entry changed since. The
    function never reads stored scenarios for any of this.
  - *The backfill's floor, a second guard.* A channel whose live items a
    learner has not met are all of one answer gives that answer away to
    that learner. The round composition prevents that for every learner; a global count
    cannot, since it does not know what a learner has met. The floor only
    stops a backfill that would leave a channel nearly empty for everyone:
    it first judges every descriptor in memory, with reads only, and
    refuses, writing nothing, when it would leave fewer than 20 distinct
    templates with a live item (`BACKFILL_FLOOR`; `--floor`, 0 or more, is
    the owner's explicit override) in any channel and answer.
  - *The audit.* `--audit` (free, read-only) prints what the next
    revalidation would withdraw (template, company, channel, answer, the
    rule and at most 40 characters of what the rule quotes), the live items
    left of each channel and answer, the floor, and the top-up's estimate
    and the `--max-calls` cap it needs. It reads the pool with the code it
    runs, so it can run before the deploy that moves `CONTENT_RULES`.
  - *Rollout after a `CONTENT_RULES` change.* `--audit`; the owner approves
    the cap it prints; deploy;
    `--backfill` at once (refused if the floor
    does not hold, and then nothing changes and the pool stays unverified
    until the owner decides); then at once `--dry-run` and the capped
    `--all-templates --max-calls <cap> --confirm-cost` top-up.
- **Tiers.** An item keeps the tier it was published at, also when new
  entries later narrow its entry's windows so that its cell at that tier no
  longer holds the template: the tier is the difficulty the scenario was
  written at, which stays true, and cells only say where new fills write.
- **The level ladder.** Fresh rounds alone do not reach the later levels:
  232 items at about 85 percent, mostly tiers 1 and 2, earn roughly 2,200 to
  3,000 XP (levels 12 to 15 of 20); only a learner right on every item at
  tier 3 with every round bonus (about 5,200 XP) reaches level 20. Reviews
  and analyses add a little. Spaced revisits add rounds that pay XP (Spaced
  revisits); the later levels are reached as they and more library entries land.
- **The streak** extends only on a round that counts, so it stops at
  `out_of_practice` too.
- **Reaching 100 in a module.** `backend/scripts/simulate_module_reach.py`
  (free and local) plays simulated learners through the real rules (rounds
  composed channel before kind, never serving held items, fix-it checks
  whose answers count for the fix-it only, settlement) on a pool built the
  way the seed and the filler build it (`pool.stock_target`, then
  `plan_fill`, the real planner, so each item's company and tier is one its
  entry admits: 252 templates, Email 51 phishing / 49 genuine, Phone calls
  39 / 35, Sign-in pages 40 / 38). Each learner day starts with a check for
  every ready fix-it, then plays rounds, until no round can be made and no
  fix-it can ever be checked. Learners are paired: whether a first answer to
  an item is right is drawn once per learner and item, so "before" and
  "after" rows are the same learners answering the same items the same way
  until their rounds part. 300 learners each, seeds 1 to 3 (the tables give
  the means; the all three columns differ by up to 8 points between seeds at
  90 percent right, so a difference smaller than that is sampling), three
  pools. Five ways
  to play: one round a day, every explanation seen at once and every
  correction made; every round on day 1; one round a day with 1 in 20 left
  halfway; one round a day with no explanation seen until no round can be
  made (late); and one round a day with none ever seen (a client before
  1.7.0, which cannot start a check). Share reaching 80 / 100 in each module,
  all three and any; checks cleared; templates never met when the learner
  stopped:

  | Play | Right | Email | Phone calls | Sign-in pages | All 80 | All 100 | Any 100 | Checks cleared | Never met |
  |---|---|---|---|---|---|---|---|---|---|
  | one round a day | 85 percent | 83 / 37% | 69 / 28% | 71 / 29% | 42% | 3% | 67% | 73% | 25 |
  | one round a day | 90 percent | 98 / 73% | 92 / 56% | 93 / 61% | 83% | 25% | 96% | 81% | 27 |
  | one round a day | 95 percent | 100 / 96% | 100 / 90% | 100 / 92% | 100% | 81% | 100% | 90% | 28 |
  | all rounds on day 1 | 85 percent | 85 / 4% | 74 / 6% | 77 / 5% | 50% | 0% | 14% | 73% | 21 |
  | all rounds on day 1 | 90 percent | 98 / 15% | 93 / 21% | 95 / 19% | 87% | 1% | 47% | 81% | 24 |
  | all rounds on day 1 | 95 percent | 100 / 53% | 99 / 58% | 100 / 55% | 99% | 17% | 91% | 90% | 27 |
  | a day, 1 in 20 left halfway | 85 percent | 73 / 29% | 61 / 22% | 64 / 23% | 31% | 2% | 56% | 72% | 24 |
  | a day, 1 in 20 left halfway | 90 percent | 93 / 61% | 84 / 47% | 87 / 49% | 70% | 16% | 85% | 81% | 26 |
  | a day, 1 in 20 left halfway | 95 percent | 100 / 92% | 98 / 81% | 99 / 81% | 96% | 63% | 99% | 91% | 27 |
  | a day, "see why" late | 85 percent | 85 / 5% | 73 / 6% | 77 / 4% | 49% | 0% | 14% | 73% | 21 |
  | a day, "see why" late | 90 percent | 98 / 16% | 93 / 20% | 95 / 17% | 87% | 0% | 46% | 81% | 23 |
  | a day, "see why" late | 95 percent | 100 / 55% | 99 / 58% | 99 / 55% | 99% | 17% | 91% | 90% | 27 |
  | a day, "see why" never | 85 percent | 85 / 1% | 73 / 2% | 77 / 2% | 49% | 0% | 5% | none | 78 |
  | a day, "see why" never | 90 percent | 98 / 7% | 93 / 9% | 95 / 7% | 87% | 0% | 21% | none | 64 |
  | a day, "see why" never | 95 percent | 100 / 29% | 99 / 31% | 99 / 28% | 99% | 2% | 66% | none | 48 |

  **Before and after this rule** (`--rules both`, one round a day; "before"
  replays the composer it replaced, `compose_by_class` in the script, served
  whenever a round held 3 of each class), means over seeds 1 to 3 with the
  range of the all three columns. All three at 80 / all three at 100 / stuck
  below 80 in some module / templates never met:

  | Learner | Before (dev) | Now |
  |---|---|---|
  | honest, 85 percent | 48 (45 to 53) / 2 (2 to 3) / 52% / 10 | 42 (40 to 44) / 3 (2 to 4) / 58% / 25 |
  | honest, 90 percent | 87 (85 to 90) / 25 (25 to 26) / 13% / 10 | 83 (82 to 84) / 25 (24 to 26) / 17% / 27 |
  | honest, 95 percent | 100 (99 to 100) / 80 (78 to 82) / 0% / 10 | 100 (99 to 100) / 81 (80 to 82) / 0% / 28 |
  | strongest blind guesser | right on 58.0% of round items (57.7 to 58.4); 80 in some module 0.9% | right on 49.8% (49.4 to 50.3); 80 in some module 0.3% |

  Every figure above is on the 252-template library. Run the same way on the
  235 templates of origin/dev, at 90 percent right the composer before reads
  83 (81 to 85) / 20 (19 to 22) / 17% / 13 and the composer now in force
  78 (76 to 80) / 21 (20 to 22) / 22% / 28. Seeds differ by up to 8 points in
  the all three at 80 column, so the 4 points between before and now at 90
  percent are about that spread; fewer fresh rounds (23 against 25) is the
  visible cost of the composer.

  Per module, stuck below 80 at 85 / 90 percent right: Email 14 / 2 before
  and 17 / 2 now, Phone calls 25 / 7 and 31 / 8, Sign-in pages 25 / 5 and
  29 / 7.

  The strongest blind guesser never reads an item: in a round it answers the
  kind most likely given the grades shown so far (exact, under each rule's
  split), and in a check a coin and then the opposite of the first item's
  grade, so it clears half its checks. Before, the bounded split made it
  right on 58.0 percent of round items (57.7 to 58.4 over seeds; the exact
  figure for full rounds, 139 / 240, is 57.9), enough to reach 80 in some module
  0.9 percent of the time; now 49.8 (49.4 to 50.3), a coin (0.3 percent reach 80
  in a module, by luck).

  The cost to honest learners is the templates a learner never meets: a
  channel's surplus kind once its scarcer kind is used up (Known limits,
  Templates a learner never meets): 27 instead of 10 (25.9 to 27.6 against 9.8 to
  10.8 over seeds). Reach is a few points lower at 90 percent right, about the spread
  between seeds: all three at 80 is 83 (82 to 84) against 87 (85 to 90), and
  at 100 25 against 25. Neither the cells nor the slots move
  it systematically here: a simulated learner's first answer to an item is
  right with one fixed chance whatever the item's tier, so which items a
  round serves only changes which drawn outcomes fall in which record window
 . What
  the slots cost a real learner, items farther from their preferred tier
  (Rounds, step 4), this simulation cannot see. Smaller rounds at the
  end (a round of 3 served when 6 cannot be) were not taken: such rounds
  would not count, and a real round stays 6 items or more.

  The measurements below used the earlier simulation (each pool item's tier
  drawn uniformly among its entry's, every company the first one admitted,
  answers drawn in play order), not the one described above. What moved it
  (all three at 80 / all three at 100 / any 100, before then after):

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
  learner cannot steer. Checks clear 73, 81 and 90 percent of the time at 85,
  90 and 95 percent right (both answers right), unchanged.

  The library limits the rest: when a learner stops, every module short of
  Mastered still holds a mistake in its record (8 newer answers of that kind
  are needed to push it out, and none are left), and for 3 to 18 percent of
  them at one round a day (49 to 82 percent at 85 and 90 percent right when
  every round is played on day 1) a fix-it is open too, its pair used by a
  failed check with no other left. A learner who runs out of library below 80 stays there: at 85
  percent right, one round a day, 17 percent of learners never reach 80 in
  Email, 31 percent in Phone calls and 29 percent in Sign-in pages (at 90
  percent: 2, 8 and 7; under the composer before this rule, 14, 25 and 25,
  and 2, 7 and 5; means over seeds 1 to 3). Spaced revisits counted as fresh evidence are the
  way out (Spaced revisits, Why these numbers: 26 percent of 85 percent learners stuck
  in some module instead of 58). A learner who plays everything in one
  sitting has nothing left on later days to push late mistakes out or to
  replace a failed check's pair, so 100 there needs very few mistakes:
  practising on several days is what the product should tell learners. On
  the 158 templates the library held before the pretext library grew (#19),
  the rules before this round gave all three 100 to 0, 5 and 48 percent of
  one-round-a-day learners at 85, 90 and 95 percent: the larger library makes
  100 far more reachable. More genuine phone and sign-in entries are what
  raises it further, and the proving zone (not built: items aimed at 90
  percent right once a module is proficient) would help too.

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
