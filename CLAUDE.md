@AGENTS.md

## Claude Code

- `AGENTS.md` above is the shared guide for every coding agent. Change rules
  there, not here; this file holds only what is specific to Claude Code.
- `backend/`, `frontend/` and `infra/` each have a `CLAUDE.md` that imports
  that directory's `AGENTS.md`, so its rules load when you work there.
- For the independent review in `CONTRIBUTING.md`, use the `reviewer`
  subagent (`.claude/agents/reviewer.md`) or `/code-review`. Run them in a
  session that did not write the change: the `reviewer` subagent starts
  without the author's reasoning, and a review that has seen it is not
  independent. The second review, by a different model family, is run outside
  Claude Code.
- A gitignored `CLAUDE.local.md` exists only in the worktree where it was
  created. To share personal notes across worktrees, keep them in a file under
  `~/.claude/` and import that file from each worktree's `CLAUDE.local.md`.
  Claude Code asks you once to approve that import because it points outside
  the repository; if you decline, the import stays disabled.
