# PhishAI: instructions for coding agents

PhishAI is a phishing awareness trainer. Learners decide whether realistic
emails, phone calls and sign in pages are phishing or genuine and get instant
feedback on the red flags. A React site talks to one Python Lambda behind an
API Gateway HTTP API (Cognito, DynamoDB, Bedrock, Polly), all defined in
Terraform. The repository is public.

People start at `README.md`. The reasons behind the design are in
`docs/architecture.md`; branches, commits and the review process are in
`CONTRIBUTING.md`.

## Repository map

- `api/openapi.yaml`: the API contract. Backend validation and the site's
  types are checked against it.
- `backend/`: the Python 3.14 Lambda. Rules in `backend/AGENTS.md`.
- `frontend/`: the React 19 site. Rules in `frontend/AGENTS.md`.
- `infra/`: Terraform for the stack and the one-time bootstrap. Rules in
  `infra/AGENTS.md`.
- `docs/`: architecture, roadmap, the progression rules, the design rules
  the site follows, search and AI crawler discoverability
  (`docs/discoverability.md`), and incident notes (`docs/incidents.md`).
- `.github/workflows/ci.yml`: CI. Its `ci-ok` job is the one check a merge
  needs.
- `.github/workflows/deploy.yml`: deploys the environment of the pushed
  branch, `dev` to dev and `main` to prod.
- `.github/scripts/`: pytest guards for the workflows, the site release guard,
  the secret scan, and the links, paths and commands in these guides.
- `amplify.yml`, `customHttp.yml`: the site build and its response headers,
  including the Content-Security-Policy.

Before you edit files in `backend/`, `frontend/` or `infra/`, read that
directory's `AGENTS.md`.

## Commands

Each `sh ci` block below is what CI runs for that component, and
`.github/scripts/check_docs.py` fails if a line is not, whole and with its
flags, a command `.github/workflows/ci.yml` runs, or if the lines of a block
run in a different order. The `--exclude-newer` timestamp is
`TOOL_DEPENDENCY_CUTOFF` in the workflow; from the repository root, set it
once with:

```sh
export TOOL_DEPENDENCY_CUTOFF=$(sed -n 's/^  TOOL_DEPENDENCY_CUTOFF: "\(.*\)"$/\1/p' .github/workflows/ci.yml)
```

CI runs a component when its files change. Before you finish, run the blocks
for every component you touched and read the output.

Backend, from `backend/` (uv 0.13.9 or newer; uv installs Python 3.14):

```sh ci
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

One test file: `uv run pytest tests/unit/test_quota.py --no-cov` (the coverage
gate in `backend/pyproject.toml` fails any partial run).

Frontend, from `frontend/` (Node 24; `corepack enable` provides the pinned
pnpm). Once: `cp .env.example .env.local` (the build refuses missing values)
and `pnpm exec playwright install chromium firefox webkit`.

```sh ci
pnpm install --frozen-lockfile
pnpm typecheck
pnpm lint
pnpm test
pnpm build
pnpm test:e2e
```

`pnpm check` runs the last five in that order; CI runs `pnpm test:e2e` in
shards (`frontend/README.md`). One test file:
`pnpm test src/api/client.test.ts`. The end to end suite serves six builds
on fixed ports 4173 to 4178 (accounts, no accounts, waitlist mode, team mode,
Google sign-in with teams, Google sign-in in waitlist mode) and fails if any is
taken.

Infrastructure, from `infra/` (Terraform 1.17, tflint, uv; no AWS credentials
needed or wanted):

```sh ci
terraform fmt -check -recursive -diff
terraform init -backend=false -input=false -lockfile=readonly
terraform validate
terraform test
tflint --init --config "$PWD/.tflint.hcl"
tflint --recursive --config "$PWD/.tflint.hcl" --format compact
uvx --exclude-newer "$TOOL_DEPENDENCY_CUTOFF" checkov@3.4.7 --config-file .checkov.yaml
```

Then run the `init`, `validate` and `test` lines again from `infra/bootstrap/`.

Contract, workflows and these guides, from the repository root:

```sh ci
uvx --exclude-newer "$TOOL_DEPENDENCY_CUTOFF" openapi-spec-validator@0.9.0 api/openapi.yaml
actionlint -color
uvx --exclude-newer "$TOOL_DEPENDENCY_CUTOFF" --with pyyaml==6.0.4 pytest@9.2.0 -p no:cacheprovider .github/scripts
uvx --exclude-newer "$TOOL_DEPENDENCY_CUTOFF" zizmor@1.32.0 --format=github .
uv run --no-project --exclude-newer "$TOOL_DEPENDENCY_CUTOFF" --with pyyaml==6.0.4 python .github/scripts/check_docs.py
```

CI also scans the full history of the commit under test for secrets with
gitleaks on every pull request and push (allowlist and reasons in
`.gitleaks.toml`).

## How to work here

- Change `api/openapi.yaml` first, then the backend and the generated frontend
  types. The contract only adds fields within a minor version, and values
  only to an enum marked `x-open-enum`; a removal waits one release, because
  the site and the API deploy minutes apart. A new red flag category ships
  in two releases (`docs/architecture.md`, Deploys and versions), and so
  does a change to stored data an older release would mishandle: the first
  release reads it, the next writes it. Any change to what can be stored
  shows in `api/compatibility/stored-schema.json`, and the release gate holds
  it back from `main` until the owner acknowledges it; the gate also has the
  release before read and rewrite every raw item the change writes, and make
  the same of them through its read paths and conditional writes
  (`api/compatibility/stored-items.json`; `docs/architecture.md`, Stored
  records).
- Write the failing test first. For a bug, reproduce it in a test that fails
  before the fix.
- Fix the root cause in the shared layer, then look for the same bug in
  sibling paths. No one-off patches, hardcoded values or silent fallbacks.
- Never weaken, skip or delete a test, a guard test, a lint rule or a CI gate
  to get a green run. If a guard is wrong, say so and leave the change to the
  owner.
- Update the docs that describe what you changed in the same pull request:
  the component README, `docs/architecture.md`, and this file when a command
  or rule changes.
- Open pull requests into `dev` and follow the review process in
  `CONTRIBUTING.md`.

## Product rules

- PhishAI trains recognition. Never claim it reduces real world click rates,
  and keep every product claim to what the code does.
- The product never sends email, places calls or hosts pages for anyone. Do
  not add anything that contacts a real person or a real company.
- Scenarios name real companies, and only from
  `backend/src/phishai/domain/organizations.py`, which owns each company's
  name, true domains, logo slug and colour.
- Scenario and model text is always rendered as text. Links in scenarios are
  never clickable and forms are inert.
- Phone numbers in scenarios are in the fictional 555-0100 to 555-0199 range.
- Pasted analyzer content is never stored or logged, and logs never carry
  request bodies, scenario text or exception messages. Errors are problem
  details with no internal text.

## Safety

- Never create, change or delete AWS resources. Do not run `terraform apply`,
  `terraform destroy`, `terraform import` or any mutating `aws` command. Only
  the owner deploys, by the runbooks in `infra/README.md`, with explicit
  approval each time.
- Paid API calls (Bedrock, Polly) only with the owner's explicit approval and
  a stated call cap. The tests never reach AWS, and the scripts that do
  (`backend/scripts/evaluate_live.py`,
  `backend/scripts/generate_demo_audio.py`,
  `backend/scripts/seed_practice_pool.py`) refuse to make a paid call without
  `--confirm-cost`. The seed script's `--backfill` makes none but writes to
  the environment's table, so it is the owner's to run too. A fourth,
  `backend/scripts/copy_practice_pool.py`, makes no paid call: it copies dev's
  judged practice pool and its clips into prod's table and bucket, so it
  writes to the destination and is the owner's to run (`--dry-run` first).
- Never commit secrets, AWS account ids, app ids, personal email addresses,
  machine specific paths or real people's data. CI's secret scan reads the
  whole history, and a pushed secret stays public.
- Never push to `main` or `dev` directly, never force push a shared branch,
  and never merge a pull request: a merge into `dev` deploys the dev
  environment and one into `main` deploys production. The owner merges.
- Keep personal notes, local paths and account details out of committed
  files. Put them in your tool's user level instructions, or for Claude Code
  in `CLAUDE.local.md`, which git ignores.
