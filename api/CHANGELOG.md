# API contract changelog

The versions of [`openapi.yaml`](openapi.yaml). A minor version only adds:
fields, operations, and values of an enum marked `x-open-enum`. Why, and how
the site and the API stay compatible while they deploy minutes apart, is in
[docs/architecture.md](../docs/architecture.md#deploys-and-versions).

Every version has one section here, newest first, and the first is
`info.version` (`backend/tests/contract/test_contract.py` checks both). Two
open pull requests may take the same next version: whichever merges into
`dev` second renumbers its version to the next minor (in `api/openapi.yaml`'s
`info.version`, `CONTRACT_VERSION` in `backend/tests/contract/openapi.py` and
its section here), so a merge that keeps both sections under one heading
fails that test.

## 1.13.0

- Team mode (docs/architecture.md, Team mode): 18 operations under `/v1/team`,
  marked `x-feature: team`. They exist only in an environment where the owner
  turned team mode on; elsewhere no route is created and nothing else here is
  ever returned. A manager invites people with a link, assigns rounds by a
  date and reads who did them; everything they can see about a person is
  `TeamMemberRecord`.
- `TeamAccuracy.months` is the average of each person's own share of right first
  answers, not a share of all the answers, so no one person's is most of it.
- `getTeamReport` is of one moment, and answers 503 if people keep leaving while it
  is read.
- `setTeamDisplayName` answers 409 `conflict` after 3 changes in a day.
- `TeamInvitation.uses` counts joinings, not people.
- `ProblemCode` gains `already_in_team`, `team_full` and
  `invitation_not_valid`, returned only by the team operations.
- `Problem.quota.scope` becomes the open enum `QuotaScope` and gains `team`:
  the people in one team together used the team's share of a shared limit. It
  is returned only to a person in a team. A site built since 1.8.0 reads a
  problem whose scope it does not know as one that does not say whose limit it
  was, so it needs no release of its own.

## 1.12.0

- `WaitlistRequest.interest` (`WaitlistInterest`: `teams`, `brand_watch`): asks
  to be written to about one offer instead of accounts opening. Each interest
  has a list of its own, open in both sign up modes, answered by the same rules
  as the waitlist; the daily limits are shared.
- `WaitlistConsentVersion` gains `2026-12-27`, the consent text of the interest
  lists. A consent version of the other kind of list is 400.
- Nothing about a stored shape changes: an interest entry holds the same
  attributes as a waitlist entry, in a partition no earlier release reads
  (docs/architecture.md, Waitlist). A site that sends `interest` to an API
  before 1.12.0 gets 409 `signup_open`, or 400 `validation_error` in waitlist
  mode. The form says the request was not taken and offers PhishAI's address,
  so either may deploy first.

## 1.11.0

- Spaced revisits (release 2 of 2, after the stored shapes were read in
  release 1; docs/progression.md, Spaced revisits): a premise (library entry)
  the learner met at least 21 days before comes back as another scenario about
  another company, in a round of revisits only, once no round of new scenarios
  can be made for them. A revisit's first answer earns XP and enters the
  module's record (the score), never the history condition for 80 and never
  the new answers 100 needs; a miss opens a fix-it like any miss.
- `Revisit` (`lastSeenOn`, a UTC date; `daysSinceSeen`, informational calendar days, at least 22) on
  `RoundAnswerResult.revisit` (a graded answer only, so the response to an
  unanswered item never says it is one; the home caption already says the next
  round is of revisits, every item of it), `AnswerRecord.revisit` (the records export) and,
  as `RecordAnswer.revisit` (a boolean), on a module's record.
- `Practice.nextRevisitAt`: with `out_of_practice`, when enough revisits come
  due for a round, with `status` `ready` and `freshRoundsLeft` 0 once they do.
- `ModuleScore.missing` gains `newPhishing` and `newGenuine`, the counts behind
  the cap reason `new_answers_needed` that 1.10.0 added: 100 also needs the last
  8 new first answers of each kind right.
- A site built before 1.11.0 ignores each of these and plays a round of
  revisits as an ordinary round (docs/architecture.md, Deploys and versions).

## 1.10.0

- `CapReason` gains `new_answers_needed` (an open enum): 100 also needs the
  last 8 new first answers of each kind right once spaced revisits count, and a
  module whose record is clean while those answers are not shows 87 with this
  reason. The first of two releases of spaced revisits: this one reads what a
  revisit leaves in the stored records and serves none, so the value is
  returned only once a revisit exists (docs/architecture.md, Stored records,
  Two-step changes). The second release adds the revisit label and the rest
  (it takes the next version).

## 1.9.0

- A scenario's `difficulty` becomes optional: from the next release a round's
  item not answered yet comes without it, so nothing a learner sees before
  answering says how hard the item is (docs/progression.md, Rounds). The API
  of this release still sends it everywhere. A round answer's result
  (`RoundAnswerResult`) and a review's (`ReviewResult`) gain `difficulty`,
  which the API sends. The first of two releases: a site built before 1.9.0
  requires `difficulty` on every scenario, so the release that stops sending
  it merges only after this one is deployed (docs/architecture.md, Deploys
  and versions).

## 1.8.0

- `joinWaitlist` (`POST /v1/waitlist`): public, no token. Joins the waitlist
  while the environment's sign up mode is `waitlist`. 202
  `WaitlistReceipt` for a new address, a listed one and a discarded automated
  request alike; 400 `validation_error`; 409 `signup_open` (sign up is open,
  there is no waitlist) or `waitlist_full`; 429 `quota_exceeded` with quota
  kind `waitlist`; 503 `service_unavailable`.
- Schemas `WaitlistRequest` (`email`, `consentVersion`, optional `source` and
  the hidden field `website`), `WaitlistConsentVersion` (`2026-11-25`),
  `WaitlistSource` and `WaitlistReceipt`.
- `Problem.code` and `Problem.quota.kind` become the named schemas
  `ProblemCode` and `QuotaKind`, marked `x-open-enum` with a pattern, so a
  later minor version may add values to them. This release adds
  `signup_open` and `waitlist_full` to `ProblemCode` and `waitlist` to
  `QuotaKind`. Only `joinWaitlist` returns them, which no earlier site calls,
  and every site build reads a problem with a code or kind it does not know
  as one without a known code, never as a contract error
  (docs/architecture.md, Deploys and versions).
- `Problem.quota.scope` `user` now also names the caller's network
  for `waitlist`. No value changed.

## 1.7.0

- Module scores, fix-its, the correction phase and learner records: new
  members on `Progression`, `Round`, `RoundItem`, `OpenRound`, `ReviewItem`
  and the answer result; optional request fields (`corrections`,
  `fixItCheck`, `fixItId` and `ifOpenRound` on `startRound`, `attempt` on
  `answerReviewItem`, the `completeRound` body); the operations
  `answerRoundItemCorrection`, `getFixIts`, `acknowledgeFixIt` and
  `getLearnerRecords`; the problem codes `corrections_pending`,
  `attempt_out_of_step` and `open_round_mismatch`, each returned only to a
  client that sends a 1.7.0 field; the open enums `RoundKind`,
  `ModuleStatus`, `CapReason`, `FixItCause`, `FixItState`, `AnswerPhase` and
  `ModuleEventKind`. Held back from `main` until the 1.6.1 compatibility
  release (`api/release-gates.json`; docs/architecture.md, Deploys and
  versions).

## 1.6.0

- Rounds, the shared practice pool, progression and reviews (`startRound`,
  `getCurrentRound`, `answerRoundItem`, `completeRound`, `addPracticePoolItem`,
  `createPoolItemAudio`, `getProgression`, `listReviewItems`,
  `answerReviewItem`), the problem codes `pool_exhausted` and
  `out_of_practice` and the quota kind `pool`. `generateScenario` and
  `getProgress` are deprecated.

## 1.5.0

- Six request based red flag categories in `IndicatorCategory`, the first of
  the two releases a new category ships in.
