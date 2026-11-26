# Backend rules

The commands are in the root `AGENTS.md`; behaviour, configuration and what
the infrastructure must provide are in `backend/README.md`. Paths below are
relative to `backend/`.

## Layers

- `src/phishai/domain/` is pure: no `boto3`, `botocore` or
  `aws_lambda_powertools`, and no imports from `adapters`, `api`, `service` or
  `wiring`. `tests/unit/test_architecture.py` enforces this. Pass the clock,
  time zone and random generator in as arguments, as
  `src/phishai/domain/progression/` does (rules in `docs/progression.md`).
- `src/phishai/adapters/` is the only code that talks to AWS. It translates
  AWS errors into domain errors (`src/phishai/adapters/upstream.py`).
- `src/phishai/api/` holds routes, request validation, the auth claim and
  problem details. `src/phishai/service.py` has one use case per operation.
  `src/phishai/wiring.py` builds clients and adapters from
  `src/phishai/settings.py`, which validates every environment variable at
  import. `src/phishai/handler.py` is the Lambda entry point.

## Tests

Put each test where its layer is tested. No test reaches AWS.

- `tests/unit/`: domain, the service with fakes, settings, layering rules.
- `tests/adapters/`: moto for DynamoDB and S3, botocore `Stubber` for Bedrock
  and Polly.
- `tests/api/`: HTTP API v2 events through the real app, every route and
  status.
- `tests/contract/`: responses checked against `../api/openapi.yaml`, and the
  settings, keys and IAM actions against `../infra/function-contract.json`.
- Property tests draw their cases from a seeded `random.Random`, so a failure
  reproduces.
- Coverage below 90 percent fails the run (`pyproject.toml`). Warnings are
  errors.

## Rules

- Errors are RFC 9457 problem details from `src/phishai/api/problems.py`,
  with a `code` from the contract's enum. An unexpected exception is a generic
  500 with no internal text.
- Never log request bodies, pasted analyzer content, scenario text or
  exception messages. `src/phishai/observability.py` logs the type, AWS error
  code and frames only, and `tests/unit/test_observability.py` proves it.
- A paid request (Bedrock, Polly) increments the learner's and the global
  daily counter in one transaction before it runs. If the counters cannot be
  updated the request is refused (fail closed). One unit can cover two
  Converse calls: a generated scenario that validation (schema or content
  rules) rejects is sent back to
  the model once (`docs/architecture.md`), so do not count calls per unit. Paid clients make exactly one
  attempt and are never retried by the SDK.
- The analyzer never fetches a URL. Its checks only parse strings, and their
  findings set a floor the model cannot lower.
- Read every host with `src/phishai/domain/analyzer/urls.py`, the one parser
  that follows the browser's rules. Never extract a host another way.
- Companies come only from `src/phishai/domain/organizations.py`, with only
  domains the company certainly uses. Attacker domains are built by
  `src/phishai/domain/lookalikes.py`: hyphenated words, with or without the
  brand, never a one character typo, the brand under another ending or a free
  mailbox, and never a short dictionary pair: a brand-free domain has three
  words and a number, drawn from a fixed, finite set under endings with
  RDAP. Before each release, and after any change to that set (a test pins
  its fingerprint), run `uv run python scripts/check_attacker_domains.py`
  (free RDAP lookups of every name) and list any registered domain it finds
  with `--write`. A clean run is a snapshot, not a guarantee.
- What a scenario is about comes from the pretext library,
  `src/phishai/domain/pretext_library.py`. Every entry names the public source
  of its pattern (`basis`) and is a premise, never instructions for a fraud.
  The entry rules are in `src/phishai/domain/pretext_model.py` and run on
  import. Never teach appearance (spelling, logos, a padlock, caller ID) as a
  sign either way; the ask is the sign.
- A premise is about a company only when the company really offers or does
  what it describes: an entry names what it needs (`requires`), and each
  company's capabilities are in `src/phishai/domain/organization_facts.py`,
  each with the company's own page that says so. Add a capability only from a
  page you opened; when a fact cannot be confirmed, leave it out. A capability
  names one behaviour (an emailed sign-in code is not an address check). A host
  where a purpose of the company lives off its domains (YouTube's sign-in on
  accounts.google.com) goes in `Organization.services` with its page, and what a
  company says about calls it never makes goes in
  `src/phishai/domain/call_statements.py`, quoted verbatim from its own page.
- A premise rewritten to tell a different story gets a new id, and the old
  entry is retired naming the new one. These id rules are binding: template
  ids are stored in the practice pool's claims and in every learner's served
  sets (`docs/progression.md`, Templates), so an id is never reused or
  deleted, and a pooled item of a retired or alias entry is withdrawn
  (`src/phishai/domain/progression/pool.py`).
- After changing `src/phishai/domain/organizations.py`, regenerate the
  fixture the site reads with
  `UPDATE_FIXTURES=1 uv run pytest tests/unit/test_organization_view.py --no-cov`,
  then run the frontend checks.
- The demo pool, `src/phishai/data/demo_scenarios.json`, passes the same rules
  as generated scenarios (`src/phishai/domain/demo.py`). Changing a call
  transcript makes its recording stale, and re-rendering it is a paid Polly
  run that needs the owner's approval.
- Stored records survive a rollback (`../docs/architecture.md`, Stored
  records). Every model the table stores derives from `StoredModel`
  (`src/phishai/domain/stored.py`) and its root is registered in
  `src/phishai/domain/persisted.py`, the one boundary the adapter reads and
  writes stored models through (it refuses anything else). An event changes an
  object it read through `stored.revised` or `model_copy(update=...)`, which
  name-check and validate the change, never a new object built from known
  fields; a rewrite of an item is an UpdateItem of this release's attributes,
  a Put only creates.
- Any change to what a stored model accepts or writes changes the
  stored-schema snapshot, `../api/compatibility/stored-schema.json`, and any
  change to what the adapter writes changes the raw items,
  `../api/compatibility/stored-items.json`. Regenerate them, and the records
  the release gate probes, with
  `UPDATE_FIXTURES=1 uv run pytest tests/unit/test_stored_schema.py tests/unit/test_compatibility_probe.py tests/adapters/test_stored_items.py --no-cov`.
  A new adapter method that writes, persisted model or limit must join the
  journey (`tests/stored_items_journey.py`); `tests/adapters/test_stored_items.py`
  fails until it does. Every item attribute the adapter writes is listed in
  `LAYOUT` (`tests/stored_items.py`), the one inventory the reader reads by
  and the snapshot records; the same test fails on an attribute it does not
  list. `tests/stored_items.py` is the reader the gate runs
  from the release a rollback returns to: it imports only the runtime
  dependencies and the `probe` group (moto), never pytest.
  The gate holds the difference back from `main` until the owner
  acknowledges it in `../api/release-gates.json`. A change an older release
  would mishandle (a new enum value or union alternative, a widened limit, a
  removed field, anything on a strict model) ships in two releases: the
  first reads and handles it and writes none, the next writes it
  (`../docs/architecture.md`, Stored records). `tests/unit/test_stored_records.py`
  enforces the rest.
- A new environment variable or AWS call also needs
  `../infra/function-contract.json` and the Terraform that grants it, in the
  same pull request.
