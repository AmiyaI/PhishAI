"""Which rules and facts a stored scenario was judged by.

A pool item is generated once and served for months (phishai.domain.progression.pool),
while the rules a scenario must pass and the facts they read change: a host where a
company's purpose lives (Organization.services), what a company offers
(organization_facts), what an entry says and requires (pretext_library), the attacker
hosts that may be drawn. A pooled item is served only when its stored scenario passed
check_stored_scenario (phishai.domain.generation) under the rules in force, so every pool
descriptor records the CONTENT_RULES it was judged under (PoolItem.checked): a newly
generated item passed them at generation, and any other is unverified (never served, the
owner's alarm fires) until the owner's free revalidation (seed_practice_pool.py
--backfill) judges its stored scenario again, which withdraws it, and frees its template
for a replacement, when it fails.

CONTENT_RULES is a fingerprint of everything validation reads: the source of
phishai.domain.generation and every phishai module it imports, directly or not, relative
imports included (with docstrings, comments and layout left out), the data files they read,
and every third-party distribution they import and everything they depend on in turn
(publicsuffixlist decides a host's registrable domain; pydantic runs on pydantic-core), by
the version and artifact hashes backend/uv.lock pins and by the content of the data files
each installed (the suffix list), so a lockfile bump that could change a verdict moves it
too, and nothing an installer generates or builds for one platform does. It is pinned
here, not computed at run time, and tests/unit/test_content_rules.py recomputes it, so a
change to any rule or fact that could change a stored scenario's verdict fails CI until the
pin is updated, which is the version bump: after the deploy that carries a new pin, the
owner runs --backfill (docs/progression.md, Withdrawn items). The fingerprint is
deliberately broad within what validation reads (a change to a prompt or a weight moves
it too): a needless revalidation costs one free run, a missed one would serve content the
rules now refuse.

It covers content and nothing else. The modules in its closure are listed by name, each
with why a verdict can depend on it (CLOSURE in tests/unit/test_content_rules.py), so a
module that holds no content rule cannot join it unnoticed: an import that pulls one in
fails that test. Quota kinds, problem codes and the errors the API maps are not content
(phishai.domain.quota, phishai.domain.errors): the one type validation shares with the
errors, SchemaProblem, lives in phishai.domain.output_schema, so a new quota kind or error
leaves the pin and the practice pool alone. Before the waitlist moved it there, adding a
quota kind moved the pin through domain.errors and made every pooled item unverified.

What the rules cannot judge is whether a stored text follows its entry's premise: a
corrected premise ("regular renewal", not "yearly") leaves the old text valid. That is the
premise fingerprint's job (phishai.domain.pretext_model.premise_fingerprint,
PoolItem.premise): an item written from an earlier version of its entry is withdrawn, not
re-judged.
"""

CONTENT_RULES = "fa2f599678b179d2"
