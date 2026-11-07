---
name: general-core
description: Compact personal defaults for coding, Python, writing, and commits. Use as the general entry workflow; load specialized installed skills only when the task needs their detail.
---

# Core workflow

Read applicable project instructions and the user's request first. Carry these
defaults through the task, and load only the relevant detail below. Do not load
the whole catalog or all linked skills at session start.

Make the smallest complete change: reuse existing patterns, cover affected
callers, preserve validation and error handling, and check the behavior changed.
Avoid speculative abstractions and dependencies. Explain the outcome in plain,
concise language; keep meaningful context and the writer's voice.

## Personal preferences

These preferences override conflicting guidance in the linked skills. Current
user instructions and mandatory repository rules take precedence; if a rule
requires an exception, explain it briefly.

- No 80-column limit and no forced line wrapping. Preserve readable existing
  formatting and any formatter required by the repository.
- Use Conventional Commits: `feat`, `fix`, `docs`, `refactor`, `perf`, `test`,
  `build`, `ci`, `chore`, or `revert`, with an optional scope and `!` when needed.
  Write a lowercase subject, for example `fix(parser): handle empty input`.
  Commit messages contain that subject only: no body or description.
- Keep PR descriptions focused on the change and validation. Do not add Claude
  or AI attribution, generated-by footers, or automatic AI coauthor trailers
  unless a mandatory repository rule requires them.
- A commit workflow does not authorize committing, pushing, or publishing;
  follow the user's request and applicable project authorization.
- PRs are optional when the user's instructions and repository workflow allow
  direct pushes to `main` or `master`; do not invent a PR requirement.
- For PR descriptions, follow the repository template and scale detail to the
  change. Diagrams and separate risk sections are optional for small changes.

## Load detail when needed

Paths are relative to this installed skill directory. Read a linked `SKILL.md`
only for the relevant task; read its supporting references only as needed.

| Task | Detail |
| --- | --- |
| Coding decisions need more guidance on keeping the change minimal and complete | [Ponytail](../implementation-ponytail-ponytail/SKILL.md) |
| Writing or reviewing Python | [Google Python style](../style-testdino-python/SKILL.md), with the line-length override above |
| The user asks for a commit | [Git commit workflow](../git-github-git-commit/SKILL.md), with the message preferences above |
| Writing a PR description | [PR writing](../writing-matt-pr/SKILL.md), with the PR preferences above |
| Co-authoring a substantial document, proposal, or specification | [Doc coauthoring](../writing-anthropic-doc-coauthoring/SKILL.md) |
| Drafting or editing substantial prose, or polishing unclear text | [Clear and concise writing](../writing-softaworks-writing-clearly-and-concisely/SKILL.md) |
| Editing or reviewing prose for AI tells while preserving meaning and voice | [Humanizer](../writing-humanizer-humanizer/SKILL.md) |

For a short reply or small prose edit, use the compact defaults directly.
For a task outside this table, use [general init](../general-personal-general-init/SKILL.md)
to discover a suitable workflow. If a linked skill is unavailable, continue with
the relevant defaults and mention the gap only when it affects the result.
