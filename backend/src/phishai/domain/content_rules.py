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
phishai.domain.generation and every phishai module it imports, directly or not (with
docstrings, comments and layout left out), and the data files they read. It is pinned
here, not computed at run time, and tests/unit/test_content_rules.py recomputes it, so a
change to any rule or fact that could change a stored scenario's verdict fails CI until the
pin is updated, which is the version bump: after the deploy that carries a new pin, the
owner runs --backfill (docs/progression.md, Withdrawn items). The fingerprint is
deliberately broad (a change to a prompt or a weight moves it too): a needless
revalidation costs one free run, a missed one would serve content the rules now refuse.
"""

CONTENT_RULES = "8b45de3e0ee3ad37"
