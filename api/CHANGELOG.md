# API contract changelog

The versions of [`openapi.yaml`](openapi.yaml). A minor version only adds:
fields, operations, and values of an enum marked `x-open-enum`. Why, and how
the site and the API stay compatible while they deploy minutes apart, is in
[docs/architecture.md](../docs/architecture.md#deploys-and-versions).

Two open pull requests may take the same next version. Whichever merges into
`dev` second renumbers its version to the next minor (here, in
`api/openapi.yaml`'s `info.version` and in `CONTRACT_VERSION` in
`backend/tests/contract/openapi.py`).

## 1.7.0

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
  `QuotaKind`. Only `joinWaitlist` returns them, which no 1.6.0 site calls,
  and every site build reads a problem with a code or kind it does not know
  as one without a known code, never as a contract error
  (docs/architecture.md, Deploys and versions).
- `Problem.quota.scope` `user` now also names the caller's network address
  for `waitlist`. No value changed.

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
