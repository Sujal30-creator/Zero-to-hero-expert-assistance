---
name: your-skill-name
description: Clear, specific summary of what this skill does and exact triggers for when the agent should load it. Keep under 200 characters.
---

# Skill Title

## Goal
State the primary outcome this skill achieves in one sentence.

## When to Use
- Trigger condition 1 (e.g., user asks to format a specific report)
- Trigger condition 2 (e.g., user provides a specific file type)

## Inputs
- **Input 1:** Description of required context or parameters.
- **Input 2:** Optional context (default behavior if omitted).

## Instructions
1. **Step 1 (Gather):** Specify what files, parameters, or context to inspect first.
2. **Step 2 (Process):** Detail the exact rules, logic, or transformations to apply.
3. **Step 3 (Verify):** Check constraints before outputting (e.g., length, tone, edge cases).

## Output Format
Provide an exact skeleton or example of the expected response:

```text
[Section Header]
- Bullet point 1
- Bullet point 2
```

## Guardrails
- Do not fabricate missing data; ask the user if required inputs are absent.
- Keep responses concise and strictly aligned with the output format.
