# Link and sender checker

The free checker at `/check`. It reads one address in the visitor's browser and says, in plain words, what stands out. Nothing is sent, stored or opened.

| File | What it does |
| --- | --- |
| `suffixes.ts` | Finds the registered part of a host with the Public Suffix List |
| `address.ts`, `punycode.ts` | Takes a link apart the way a browser reads it, and flags every way a person would read it differently |
| `imitation.ts`, `carried.ts`, `findings.ts` | Whose domain it is, whose name it borrows, links inside links, and the severity of each sign |
| `signs.ts`, `check.ts` | The words, the outcome and the steps |
| `CheckPage.tsx`, `CheckResult.tsx`, `content.ts` | The page |

## One set of rules

The first three rows are a second implementation of the backend's analyzer (`phishai.domain.analyzer.urls`, `redirects`, `checks` and `phishai.domain.lookalikes`), because the browser cannot ask the backend without sending it the address. They are held together from both ends:

- `backend/tests/unit/test_link_checker_parity.py` writes what the backend reads in more than 400 addresses to `backend/tests/fixtures/link_checks.json`, and fails when that file is out of date.
- `parity.test.ts` runs the same addresses through this code and expects the same answers.

`data/rules.json` (the companies, their true domains and the word lists) and `data/publicSuffixes.json` (the list the backend pins) are written by the same backend test. After a change to a rule, a company or the pinned list:

```bash
cd backend && UPDATE_FIXTURES=1 uv run pytest tests/unit/test_link_checker_parity.py --no-cov
cd ../frontend && pnpm exec vitest run src/features/check
```

`signs.ts` adds signs the backend has no rule for: shortened links, pages on hosting services, pages and files that users publish on a company's own domain (Google Sites, Dropbox links), names one letter off, names dressed up in one word ("appleid"), a company named after the slash, a US office named outside .gov, free mailboxes. They are the site's own, never stronger than "take a second look", except for a company's or an office's name on a free mailbox or beside another address.

## What it may say

It never says that something is safe, and never that somebody is a scammer. The best outcome is "this is Chase's true domain", with what that leaves open. `check.test.ts` runs every case through the words and fails on either claim.

## The Public Suffix List

`data/publicSuffixes.json` is the list from publicsuffix.org, reduced to its rules. It stays under the Mozilla Public License 2.0, and the notice travels inside the file. It is about 41 KB compressed and loads with the checker, never with another page.
