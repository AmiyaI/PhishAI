# Contributing to PhishAI

PhishAI is source available, not open source: read [LICENSE](LICENSE) before
you contribute code. Bug reports and ideas are welcome as
[issues](https://github.com/AmiyaI/PhishAI/issues). Open an issue before a
pull request so the change can be agreed first. Report security problems
privately, as [SECURITY.md](SECURITY.md) describes, never in an issue.

The same rules apply to people and to coding agents. Agents also follow
[AGENTS.md](AGENTS.md), which lists the exact check commands.

## Branches

- `dev` is the integration branch and deploys the dev preview environment.
  `main` is production. A merge into either deploys it.
- Branch from `dev` with a short prefixed name, for example
  `feat/progression-core`, `fix/analyzer-calibration` or `docs/agent-guides`.
- Every change reaches `dev` through a pull request, and `dev` reaches `main`
  through a pull request. Branch protection on both requires a pull request
  and the `ci-ok` check, and nobody pushes to either directly.
- The owner squash merges pull requests, so the title becomes the commit on
  `dev`.

## Commits and pull requests

- Write the subject as `Area: what changed`, in sentence case with no full
  stop, for example `Branded scenarios: real company logos and colours in
  every channel`. Use the body to say why, in plain sentences.
- Keep each commit one logical step that passes its component's checks.
- Open the pull request as a draft into `dev`. Its description says why the
  change is needed, what it does, how it was tested (the commands and their
  results), and anything still open.

## Engineering rules

The rules in [AGENTS.md](AGENTS.md) under "How to work here", "Product rules"
and "Safety" apply to everyone: contract first, the failing test first, root
cause fixes, no weakened tests or gates, docs updated with the change, and no
AWS changes or paid calls without the owner's approval.

## Review

Every pull request into `dev` goes through these steps before it is marked
ready. Each review is posted as a pull request comment whose first line names
it.

1. **Self-review** by the author, against the checklist below, posted as a
   comment starting `Self-review`.
2. **Independent review** by a reviewer who did not write the change and has
   not seen how it was written, posted as a comment starting
   `Independent review`.
3. **Second independent review** by a reviewer from a different model family
   or a different person, posted the same way. The owner uses the OpenAI Codex
   CLI for this when the change was written with Claude.
4. **Verify before fixing.** Check every finding against the code. Reproduce
   a real one with a failing test, then fix its root cause. Record findings
   that turn out to be wrong, with the reason.
5. **Re-review** the fixes when they are more than trivial, posted as a
   comment starting `Re-review`.
6. `ci-ok` passes, the pull request is marked ready, and the owner
   merges it.

Promotions from `dev` to `main` carry code that was already reviewed and skip
steps 1 to 5.

### Review checklist

- **Correctness.** Edge cases, error paths, concurrency and retries, time
  zones and UTC day boundaries.
- **Security.** Every read is keyed by the signed in user; input is validated
  at the edge; failures fail closed; errors are problem details with no
  internal text; pasted analyzer content is never stored or logged and
  scenario content is never logged (generated scenarios are stored, for
  grading and audio); no secrets, account ids or personal data in the diff.
- **Cost.** No new paid call outside the daily quotas; paid clients are never
  retried.
- **Contract and compatibility.** The contract changed first and the
  generated types match it; fields are added before they are removed; the
  backend, the site, `infra/function-contract.json`, the organizations
  fixture and the Content-Security-Policy still agree.
- **Stored records.** A diff to `api/compatibility/stored-schema.json` is a
  change to what can be stored: the description says what changed and
  whether a rollback across it is safe. An additive optional field on a
  tolerant model needs only that judgement (the older release keeps it;
  say why ignoring it is correct). A new enum value or union alternative, a
  widened limit, a removed field, or anything on `Scenario` or the legacy
  profile ships in two releases: this pull request is either the reading
  release (reads and handles it, writes none) or the writing release (after
  the reading one serves prod), and says which. The reading release of a
  widened limit declares it `readsOnly` (and `WRITER_CAPS` names the
  writers' cap); a brand-new item type no older release reads, in its own
  key space, is declared in `independentRoots`. A diff to
  `api/compatibility/stored-items.json` is a change to what is written, or
  (its `expected`) to what the read paths and conditional writes make of it;
  a deliberate change there is listed in `probeDifferences`.
  Before promotion the owner's acknowledgement goes in
  `api/release-gates.json` (`docs/architecture.md`, Stored records,
  Two-step changes).
- **Release gate acknowledgements.** The gate ties an entry in
  `api/release-gates.json` to one change and refuses placeholders, but it
  cannot tell who wrote it: any change to that file is reviewed by the
  owner, who confirms each `schemaChanges` entry and `metBy` is theirs and
  true, before the pull request merges.
- **Tests.** New tests fail without the change; no test, guard or gate was
  weakened; coverage holds.
- **Product honesty.** Claims match what the code does; scenarios stay
  training examples (real companies on their true domains, links not
  clickable, fictional phone numbers).
- **Interface.** Design rules followed; checked in both themes at 390 and
  1280 pixels; keyboard and screen reader use still work.
- **Docs.** Updated where the change makes them wrong.
