# Link and sender checker

The free checker at `/check`. It reads one address in the visitor's browser and says, in plain words, what stands out. Nothing is sent, stored or opened.

| File | What it does |
| --- | --- |
| `suffixes.ts` | Finds the registered part of a host with the Public Suffix List |
| `address.ts`, `punycode.ts` | Takes a link apart the way a browser reads it, and flags every way a person would read it differently |
| `imitation.ts`, `carried.ts`, `findings.ts` | Whose domain it is, whose name it borrows, links inside links, and the severity of each sign |
| `pasted.ts` | Every link and sender in what was pasted, with the text a link shows in place of its target |
| `names.ts`, `services.ts` | The site's own readings: company names in longer words, short links, services that keep pages for their users |
| `ahead.ts` | Rules the backend does not have yet |
| `signs.ts`, `check.ts` | The words, the outcome and the steps |
| `trick.ts` | Where in the address a borrowed name stands, and which of its characters only pass for letters, so the page can point at them. It judges nothing |
| `CheckPage.tsx`, `CheckResult.tsx`, `Readout.tsx`, `content.ts` | The page. Its light is in `src/styles/public.css` (design rules B4) |

## One set of rules

The first three rows are a second implementation of the backend's analyzer (`phishai.domain.analyzer.urls`, `redirects`, `checks` and `phishai.domain.lookalikes`), because the browser cannot ask the backend without sending it the address. They are held together from both ends:

- `backend/tests/unit/test_link_checker_parity.py` writes what the backend reads in more than 450 addresses to `backend/tests/fixtures/link_checks.json`, and fails when that file is out of date.
- `parity.test.ts` runs the same addresses through this code and expects the same answers, but for the addresses that `frontend/src/test/checkerAhead.ts` lists by name.

`data/rules.json` (the companies, their true domains and the word lists) and `data/publicSuffixes.json` (the list the backend pins) are written by the same backend test. After a change to a rule, a company or the pinned list:

```bash
cd backend && UPDATE_FIXTURES=1 uv run pytest tests/unit/test_link_checker_parity.py --no-cov
cd ../frontend && pnpm exec vitest run src/features/check
```

The site adds signs the backend has no rule for: shortened links, pages on hosting services, a company's name taken on one (`paypal.vercel.app`), a registered name that starts with an ending so that what stands in front looks complete (`e-zpass.com-tollpay.vip`), "gov" in a name outside .gov, pages and files that users publish on a company's own domain (Google Sites, Dropbox links), names one letter off or cut into pieces, names dressed up in one word ("appleid"), a company named after the slash, a US office named outside .gov, free mailboxes. They are never stronger than "take a second look", with these exceptions: a company's or an office's name on a free mailbox, on a hosting service or beside another address, an ending inside the registered name, digits for letters inside a longer word ("micros0ftonline"), and a link whose words show a company's address while it opens another.

## Where the site is ahead of the backend

`ahead.ts` holds six things that belong in the backend's rules: more letters that pass for plain ones (so a name written wholly in Cyrillic is named), names of several words written with their own word breaks (`bank-of-america-alert.com`), alphabets that one language writes together (Japanese mixes three), domains that companies own besides the ones a practice scenario may name (`youtube-nocookie.com`), two more endings that toll texts use (.vip and .xin), and a translator's address that shows another site's page (`translate.google.com/translate`). They are only on the site because the stored practice scenarios were judged by the backend's rules too: changing those moves `CONTENT_RULES`, and practice stops until the owner has run the revalidation (`docs/progression.md`, "Rollout after a CONTENT_RULES change"). Take them over with the next change that moves it anyway. `parity.test.ts` then fails until they are gone from `ahead.ts` and from the list.

## Where the page is milder than the analyzer

The analyzer reports a brand joined to other words, or in front of somebody else's domain, as a high finding. For a brand that is an everyday word or widely run software (`OFTEN_HONEST` in `names.ts`: Apple, Chase, Box, GitHub and others), that also fits `apple.stackexchange.com`, `chevy-chase.com` and `github.mit.edu`. The finding stays the same here, but the page then says "take a second look" and words it as a page that may be about the company, unless something else is there too: a word such as "login" or "refund", a whole true domain in front, or an ending known for abuse. The same goes for a brand of up to four letters with a digit in it (`a77.com`). `mayBeHonest` is the one place that decides it, and `check.test.ts` allows the milder tone there and nowhere else.

The analyzer also reads a company's name on a hosting service as that name under another ending, a note and no more, as it is for `amazon.co.uk`. Anyone can take such an address, so the page is stricter there: a strong sign, or a second look where a company may well keep the page itself (`github.io`) and for everyday words.

## What the visitor's browser asks for

Nothing that depends on what was pasted. The rules and every part of the site's font (Cyrillic letters are in a file of their own) are fetched when the page opens; `e2e/check.spec.ts` then cuts the connection and watches for requests. The Paste button on phones reads the clipboard when it is pressed and at no other time.

## More than one address

Every link and sender in the text is read, and the worst one leads. A company's true domain never gets the green answer while another domain, or an address that could not be read, is in the same paste: a scammer only has to put one true link first. For a link whose words show an address (`shown <target>`, Markdown, HTML), the target is judged.

A short link on a company's own domain (`lnkd.in`) is a short link first, and a file or form on one (`dropbox.com/scl/`) is somebody else's page first.

## What it may say

It never says that something is safe, and never that somebody is a scammer. The best outcome is "this is Chase's true domain", with what that leaves open. `check.test.ts` runs every case through the words and fails on either claim.

## The Public Suffix List

`data/publicSuffixes.json` is the list from publicsuffix.org, reduced to its rules. It stays under the Mozilla Public License 2.0, and the notice travels inside the file. It is about 41 KB compressed and loads with the checker, never with another page.
