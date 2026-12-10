---
name: context-engineering
description: >-
  Generate and cross-link universal project context engineering files
  (AGENTS.md, ARCHITECTURE.md, DESIGN.md, TASKS.md, PROMPT.md) anchored to an
  existing PRD.md with strict zero-overlap boundaries. Use when the user asks to
  set up, scaffold, adapt, or update project context docs, AI orchestration
  maps, architecture blueprints, UI design specs, execution checklists, or
  task execution prompts based on a PRD.
---

# Context Engineering Doc Generator

Builds linked, non-overlapping context documents (`AGENTS.md`,
`ARCHITECTURE.md`, `DESIGN.md`, `TASKS.md` / `TASK.md`, and `PROMPT.md`)
strictly derived from an existing PRD. Never create `PRD.md` from scratch or
silently edit it; only update `PRD.md` if technical decisions change domain
scope AND the user explicitly confirms. (`PRD.md` is initially authored
separately by the user or `/to-prd`.)

Read [references/templates.md](./references/templates.md) before drafting any
output file to enforce exact section structure and anti-overlap boundaries.

## Workflow

### Step 1: PRD Guard (Mandatory)
1. Locate the PRD file at `PRD.md` or `docs/PRD.md` (check workspace root first).
2. If not found, ask the user whether the PRD exists at a custom path.
3. If no PRD exists yet, **STOP immediately** and instruct the user to provide
   or create `PRD.md` first before running this skill.
4. Read the entire PRD and record its language and key section headings for
   cross-linking.

### Step 2: Selective Document Choice
- **Fast-Path Rule:** If the user explicitly names the target document(s) in their request (e.g. "buat `ARCHITECTURE.md`"), skip the multi-select prompt and confirm scope directly.
- Otherwise, use `ask_question` (`is_multi_select: true`) to ask which documents to generate
  or update in the repository root (detect whether `TASK.md` or `TASKS.md`
  already exists; default to `TASKS.md` for new setups):
- `AGENTS.md` — Orchestration gate & quick navigation map (`§1`–`§4`, `< 150` lines)
- `ARCHITECTURE.md` — Macro system map, locked stack, module boundaries, invariants
- `DESIGN.md` — UI design tokens (YAML) + 9 visual/component sections (UI projects only; auto-skip for pure backend/CLI/library unless explicitly selected)
- `TASKS.md` (or existing `TASK.md`) — Phased checklist (`[ ] T001`) with `[P]` markers and verification commands
- `PROMPT.md` — Reusable task execution prompt (Role, `AGENTS.md §4` protocol, discovered skills, `Task Aktif`, DoD gate)

When `AGENTS.md` is selected, also ask whether to create a
`CLAUDE.md -> AGENTS.md` symlink for Claude Code compatibility.

### Step 3: Discovery, Companion Skills, MCP Verification & Mandatory Interview
1. **Scan Environment:**
   - Inspect codebase manifests (`package.json`, `Cargo.toml`, `pyproject.toml`,
     `foundry.toml`, `bun.lock`, etc.) and existing `.md` files.
   - Auto-scan workspace skills in `.agents/skills/` (if present) and identify
     relevant global skills (`~/.gemini/config/skills/` and `~/.agents/skills/`).
2. **Companion Skills & Mandatory Tech Stack Verification:**
   - **Fast-Path Rule:** If the user already tagged `.agents/` or specific companion skills, read them directly without re-asking discovery questions.
   - Otherwise, ask via `ask_question` / short prompt whether the user wants to load additional companion skills or existing reference files to align/adapt.
   - **Mandatory MCP / Docs Verification:** Before locking `§1 Locked Tech Stack` or stack-specific architecture details, verify library versions, configuration syntax, and APIs against official docs via MCP (e.g., Context7) or web search whenever available. Never rely on stale memory for fast-moving frameworks.
3. **Mandatory Interview (One Question at a Time):**
   Interview the user one decision at a time using `ask_question` (providing a
   `(Recommended)` option first) across all relevant decisions for the selected
   documents — even if partially stated in `PRD.md` or existing code:
   - **For `AGENTS.md` / `ARCHITECTURE.md`:** Locked tech stack & versions,
     package manager & exact CLI/DoD commands (lint, typecheck, boundary check,
     test), directory layout, module dependency rules, security/env invariants.
   - **For `DESIGN.md`:** Visual theme/atmosphere, color tokens, typography
     (`sans` + `mono`), component library, domain UI states, breakpoints.
   - **For `TASKS.md` / `TASK.md`:** Delivery scope (MVP vs full PRD), phases,
     verification strategy per phase.
   - **For `PROMPT.md`:** Engineer Role title, categorized workspace/global skills
     to enforce, exact DoD gate commands.
4. If any selected target file already exists, summarize planned changes/adaptations
   and get explicit confirmation before overwriting.

### Step 4: Draft & Cross-Link (Zero Overlap)
Follow [references/templates.md](./references/templates.md) strictly:
- Enforce **Single Source of Truth**: never duplicate PRD business rules,
  architecture prose, or design tokens across files. Use `AGENTS.md §4` Quick
  Navigation Map to route AI agents to exact sections.
- In `AGENTS.md` and `PROMPT.md`, reference only documents and skills that
  actually exist (or are being generated in the current run).
- Match the PRD's language for prose while preserving predictable section
  numbering and structure.

### Step 5: Validation Gate
Before finishing, verify all generated/updated files:
1. `PRD.md` was NOT created from scratch or silently modified (only updated if technical decisions changed scope AND the user explicitly confirmed).
2. `AGENTS.md` (if generated) is `< 150` lines and includes `§1`–`§4` with a
   working Quick Navigation Map (`§4`).
3. `ARCHITECTURE.md` (if generated) stays macro-level (no low-level function docs or micro-coding rules copied from skills).
4. `DESIGN.md` (if generated) has valid YAML frontmatter tokens + all 9 sections
   + explicit negative constraints.
5. `TASKS.md` / `TASK.md` (if generated) uses sequential IDs, file paths, `[P]`
   markers where safe, and verification commands.
6. `PROMPT.md` (if generated) includes `AGENTS.md §4` navigation protocol,
   verified skill paths, `Task Aktif` slots, and exact DoD gate commands.
7. Every markdown link across all files resolves to an existing file/section.
8. **Skill Contradiction & Validity Check:** Cross-check generated docs against relevant workspace skills (`.agents/skills/`) and verify skill-cited versions, APIs, and CLI flags using MCP (e.g., Context7) or available tools/manifests. Flag any stale, invalid, or contradicting skill notes to the user and ask confirmation before applying soft updates.
