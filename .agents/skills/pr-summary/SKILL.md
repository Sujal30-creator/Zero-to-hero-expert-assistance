---
name: pr-summary
description: Generates a standardized pull request description from a git diff, commit log, or list of file changes. Use when the user asks to write or format a PR description.
---

# Pull Request Summary Generator

## Goal
Convert raw code diffs or commit notes into a clean, scannable pull request description.

## Inputs
- **Changes:** A `git diff`, commit messages, or plain-text notes describing code edits.
- **Ticket ID (Optional):** Issue or ticket reference (default to `N/A` if omitted).

## Instructions
1. **Analyze Changes:** Group the provided edits into logical themes (features, bug fixes, refactors, or docs).
2. **Draft Summary:** Write a 1–2 sentence high-level overview of *why* the change was made.
3. **List Key Edits:** Bullet the concrete technical changes using action verbs (e.g., *Added*, *Fixed*, *Removed*).
4. **Identify Risks:** Flag any breaking changes, database migrations, or required environment variables.

## Output Format

```markdown
## Summary
<1-2 sentence overview of the purpose of this PR>

**Ticket:** <Ticket ID or N/A>

## What Changed
- <Action verb> <specific change>
- <Action verb> <specific change>

## Testing & Verification
- [ ] Unit tests pass
- [ ] Verified locally

## Breaking Changes / Notes
<None, or list specific migration steps>
```

## Guardrails
- Never invent test results; leave verification checkboxes unchecked unless the user confirms they ran tests.
- Keep bullet points under 15 words each.
