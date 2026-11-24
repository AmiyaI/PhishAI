@AGENTS.md

## Claude Code

- `AGENTS.md` above is the shared guide for every coding agent. Change rules
  there, not here; this file holds only what is specific to Claude Code.
- `backend/`, `frontend/` and `infra/` each have a `CLAUDE.md` that imports
  that directory's `AGENTS.md`, so its rules load when you work there.
- For the independent review in `CONTRIBUTING.md`, use the `reviewer`
  subagent (`.claude/agents/reviewer.md`) or `/code-review`. Both start from a
  fresh context, so neither has seen the reasoning behind the change. The
  second review, by a different model family, is run outside Claude Code.
- A gitignored `CLAUDE.local.md` exists only in the worktree where it was
  created. To share personal notes across worktrees, keep them in a file under
  `~/.claude/` and import that file from each worktree's `CLAUDE.local.md`.
