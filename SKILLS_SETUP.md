# Agent Skills Setup & Usage Guide (`SKILL_SETUP.md`)

A complete, step-by-step handbook for installing, organizing, and invoking **Agent Skills** in **Antigravity IDE / CLI** (`agy`) to transform a Day 1–3 prototype into a production-grade application.

---

## 1. Prerequisites & Directory Architecture

### Prerequisites
* **Antigravity IDE / CLI (`agy`)** installed and authenticated.
* **Node.js (`v18+`)** with `npx` available in your terminal.
* **Git** initialized in your project root (`git init`).

### How Skills Are Discovered
Antigravity scans two locations for skills on startup. It reads only the lightweight `name` and `description` YAML metadata first, loading the full `SKILL.md` instructions on demand when triggered—keeping your context window lean.

| Scope | Directory Path | Best Used For |
| :--- | :--- | :--- |
| **Project-Specific** *(Recommended)* | `.agents/skills/<skill-name>/SKILL.md` | Team-shared workflows committed to Git alongside your app. |
| **Global (All Projects)** | `~/.gemini/antigravity/skills/<skill-name>/SKILL.md` | Personal utility skills you want across every repo. |

```text
your-project/
├── .agents/
│   └── skills/
│       ├── ponytail/              # Debugging & minimal-diff security audits
│       ├── frontend-design/       # Anti-slop UI engineering (design.md)
│       ├── backend-architect/     # Modular 3-layer architecture & DB schemas
│       ├── webapp-testing/        # Automated unit, integration & E2E tests
│       └── demo-blueprint/        # Custom workshop spec-grilling skill
├── frontend/
├── backend/
└── state.md
```

---

## 2. Step-by-Step Installation Guide

Open your terminal at the **root of your repository** and run the commands below.

### Step 1: Install the Core Production Skill Stack

#### A. Ponytail (Forensic Debugging & Minimal-Diff Auditing)
Installs Ponytail's review and audit workflows (`/ponytail-audit`, `/ponytail-review`) to trace real callers and fix bugs with the smallest safe diff.
```bash
# Option 1: Direct Antigravity Plugin Install
agy plugin install https://github.com/DietrichGebert/ponytail

# Option 2: Universal Skills CLI fallback
npx skills add DietrichGebert/ponytail -a antigravity
```

#### B. Frontend Design Skill (Anti-Slop UI Engineering)
Enforces cohesive typography, color systems, responsive layouts, and component modularity grounded in a `design.md` specification.
```bash
npx skills add anthropics/skills --skill frontend-design -a antigravity
```

#### C. Backend Architect Skill (Modular Design & Schema Governance)
Enforces strict separation of concerns (`Controller → Business Logic → Data Layer`), thin interfaces, vertical slices, and validated database schemas.
```bash
npx skills add sickn33/antigravity-awesome-skills --skill backend-architect -a antigravity
```

#### D. Testing Skills (Automated White-Box, Black-Box & E2E Verification)
Installs browser automation (`webapp-testing`) and structured unit/integration test patterns (`javascript-testing-patterns`).
```bash
npx skills add anthropics/skills --skill webapp-testing -a antigravity
npx skills add sickn33/antigravity-awesome-skills --skill javascript-testing-patterns -a antigravity
```

---

### Step 2: Create the Custom Workshop Demo Skill (`demo-blueprint`)

Create a custom local skill inside `.agents/skills/demo-blueprint/SKILL.md` to turn rough feature ideas into structured blueprints before writing code:

```bash
mkdir -p .agents/skills/demo-blueprint
cat << 'EOF' > .agents/skills/demo-blueprint/SKILL.md
---
name: demo-blueprint
description: Converts any rough feature idea or prototype route into a mini production blueprint with spec grilling, a 3-layer data flow, vertical-slice tickets, and white/black-box tests. Use for Day 4 workshop demos or when asked to blueprint a feature.
---

# Production Feature Blueprint (Demo Skill)

## Objective
Transform an unrefined feature request into a structured Software Engineering plan before writing code.

## Step-by-Step Instructions
When triggered, output **exactly these 4 sections** concisely:
1. **Spec Grilling:** Ask 3 clarifying questions on constraints/edge cases with Recommended Defaults.
2. **Parallel Data Flow:** Draw `[Controller]` -> `[Business Logic]` -> `[Data Layer]` with Input/Output contracts.
3. **Vertical-Slice Tickets:** Break into 2-3 end-to-end tickets (separate Backend and Frontend).
4. **Zero-Trust Test Cases:** Write 1 White-Box (branch/control structure) and 1 Black-Box (boundary value) test case.

## Guardrails
- Keep output under 300 words. Do not write full implementation code during blueprinting.
EOF
```

---

### Step 3: Verify & Reload Skills in Antigravity

1. Launch Antigravity CLI in your project root:
   ```bash
   agy
   ```
2. Reload skill discovery (or restart the Antigravity IDE window):
   ```text
   /skills reload
   ```
3. Type `/` in the chat input bar—you should see `/ponytail-audit`, `/frontend-design`, `/backend-architect`, `/webapp-testing`, and `/demo-blueprint` listed in the autocomplete menu.

---

## 3. Skill-by-Skill Playbook: Use Cases & Live Examples

Follow this exact sequence to take a feature from **raw idea → modular code → audited → tested**.

---

### Skill 1: `demo-blueprint` (Requirement Engineering & Modeling)
* **SE Concept:** Requirement Engineering, Spec Grilling, Data Flow Diagrams (DFD), Vertical Slicing.
* **When to Use:** Before writing any code for a new feature or when refactoring an undocumented prototype route.
* **Example Prompt:**
  ```text
  /demo-blueprint Add a "Save & Share RAG Summary" feature where users can export an AI chat answer as a public read-only link.
  ```
* **Expected Outcome:**
  * **Spec Grilling:** Asks whether links expire (Default: `7 days`), max summary size (Default: `10,000 chars`), and auth requirement for viewing (Default: `Public read-only via UUID`).
  * **DFD:** `POST /api/summaries (Controller)` → `SummaryService.createShareLink() (Brain)` → `SummaryRepository.save() (DB)`.
  * **Tickets:** Ticket 1 (Backend API + DB schema) and Ticket 2 (Frontend Share Modal + Copy Link button).
  * **Tests:** 1 White-Box test for expired-link branching and 1 Black-Box test for an empty/oversized summary payload.

---

### Skill 2: `backend-architect` (Modular Design & Database Governance)
* **SE Concept:** Black-Box Modules, Deep Modules with Thin Interfaces, Right DB Selection, Schema Validation.
* **When to Use:** When splitting "fat" prototype routes into clean, maintainable layers with strict request/response validation.
* **Example Prompt:**
  ```text
  /backend-architect Refactor our RAG document upload and query endpoint into a modular 3-layer design:
  1. Thin Controller (validates input & HTTP status only)
  2. Deep Business Logic Service (handles chunking, embeddings, and LLM calls behind a clean interface)
  3. Isolated Data Layer (strict schema validation + database queries)
  Also update state.md with completed work and next tickets.
  ```
* **Expected Outcome:**
  * Extracts tangled logic out of the route handler into separate `schemas/`, `services/`, and `repositories/` modules.
  * Enforces strict input validation (rejecting malformed JSON or oversized prompts before hitting the LLM).
  * Appends progress to `state.md` so the next agent session has full context.

---

### Skill 3: `frontend-design` (Anti-Slop UI Engineering)
* **SE Concept:** Visual Specification Modeling (`design.md`), Component Modularity, Accessibility.
* **When to Use:** Whenever building or redesigning UI pages so the AI does not generate generic "AI slop" layouts.
* **Setup Tip:** Create a `design.md` file in your repo root defining your color palette (e.g., GDG colors `#4285F4`, `#34A853`, `#FBBC04`, `#EA4335`), typography, spacing scale, and card border rules.
* **Example Prompt:**
  ```text
  /frontend-design Read design.md and build the "Share Summary" modal and public read-only summary view page. Use clean component composition, accessible keyboard focus states, loading skeletons, and clear error banners when a share link is expired.
  ```
* **Expected Outcome:**
  * Produces a cohesive, responsive UI matching `design.md` rather than unstyled default boilerplate.
  * Keeps UI state isolated from API fetch logic.

---

### Skill 4: `ponytail` (Forensic Auditing & Minimal-Diff Debugging)
* **SE Concept:** Software Maintenance, Security Auditing, Root-Cause Debugging without Over-Engineering.
* **When to Use:** Right after implementing a vertical slice—or when a bug appears—to catch security leaks, unhandled exceptions, and bloated code.
* **Example Prompt:**
  ```text
  /ponytail-audit Inspect our authentication middleware and RAG chat/summary endpoints. Identify missing input limits, unauthenticated data exposure, unhandled LLM/DB timeouts, or dead code paths, and propose the smallest surgical fix.
  ```
* **Expected Outcome:**
  * Traces every real caller across the codebase.
  * Flags concrete issues (e.g., missing rate limiting, raw stack traces leaked in 500 errors, missing ownership checks on `DELETE`).
  * Applies a minimal, targeted diff without rewriting unrelated files.

---

### Skill 5: `webapp-testing` & `javascript-testing-patterns` (Zero-Trust QA)
* **SE Concept:** Testing Pyramid (Unit, Integration, System), White-Box (Basis Path / Control Structure), Black-Box (Equivalence Partitioning & Boundary Value).
* **When to Use:** In a **fresh agent session** after implementation so an unbiased agent verifies acceptance criteria before deployment.
* **Example Prompt:**
  ```text
  /webapp-testing Act as an unbiased QA engineer. Do not trust prior assumptions—verify the Share Summary feature end-to-end:
  1. White-Box Tests: Cover every if/else branch in token validation and share-link expiration logic.
  2. Black-Box Boundary Tests: Test empty strings, 1-char minimum, 10,001-char overflow, and invalid UUID formats.
  3. System E2E Test: Launch the local app, log in, generate a summary, create a share link, and verify the public page renders with zero console errors.
  ```
* **Expected Outcome:**
  * Generates repeatable automated unit/integration tests and runs headless Playwright browser checks.
  * Fails the build if any boundary condition or console error slips through.

---

## 4. Golden Rules for Managing Skills (1x → 100x Discipline)

1. **Curate Strictly (Avoid Skill Bloat):** Keep only **4–6 high-impact skills** installed per project. Installing dozens of overlapping skills crowds out your context window and confuses automatic skill routing.
2. **Pair Skills with `state.md`:** Always have your backend/frontend skills read `state.md` at the start of a chat and update it at the end so fresh sessions never lose architectural context.
3. **Never Self-Grade:** Run `backend-architect` or `frontend-design` in Session A to build a vertical slice, then open **Session B** to run `/ponytail-audit` and `/webapp-testing` with fresh eyes.
4. **Gate Your Deployments:** Wire the automated test suite generated by your testing skill directly into your CI/CD or Cloud Run deployment script so broken AI code can never reach production.