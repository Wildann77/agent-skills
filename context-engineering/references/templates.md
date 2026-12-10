# Context Engineering Templates & Anti-Overlap Contract

## 1. Anti-Overlap Matrix (Single Source of Truth)

| File | Owns Exclusively | Must Link To | Never Include |
| :--- | :--- | :--- | :--- |
| `PRD.md` *(external)* | Problem, user stories, business rules, domain modules, NFR, out-of-scope | — | Tech stack guesses, folder trees, CSS tokens, task checkboxes |
| `AGENTS.md` | `§1` Stack & CLI commands, `§2` Guardrails, `§3` Project/Workspace skills, `§4` Quick Navigation Map | `PRD.md`, `ARCHITECTURE.md`, `DESIGN.md`, `TASKS.md` | Duplicated PRD prose, long architecture essays, design tokens, task lists |
| `ARCHITECTURE.md` | Locked tech stack, bird's-eye folder map, module import boundaries, macro interfaces/data flow, env invariants, anchor files | `PRD.md` | User stories, UI styling/colors, task checklists, volatile function-level docs |
| `DESIGN.md` | YAML visual tokens, 9 UI sections, negative constraints, domain UI state styling & breakpoints | `PRD.md`, `ARCHITECTURE.md` (if needed) | Business logic, CLI commands, backend/contract structure |
| `TASKS.md` / `TASK.md` | Ordered phases, `[ ] T001` items, `[P]` markers, target file paths, verification commands, DoD | `PRD.md`, `ARCHITECTURE.md`, `DESIGN.md` | Re-explaining specs — link to spec section instead |
| `PROMPT.md` | Copy-pasteable Task Execution Prompt (Role, `AGENTS.md §4` protocol, categorized skills, `Task Aktif` slots, DoD gate) | `AGENTS.md` | Hardcoded task details or duplicated specs |

---

## 2. `AGENTS.md` Template (Target: < 150 lines, Numbered `§1`–`§4`)

```markdown
# AGENTS.md

## §1 Project Context & Commands
<2-sentence project summary + locked tech stack.>

- **Install:** `<cmd>`
- **Dev:** `<cmd>`
- **Build / Typecheck:** `<cmd>`
- **Lint / Format:** `<cmd>`
- **Boundary Check:** `<cmd>` *(remove if N/A)*
- **Test (Unit / Integration / E2E):** `<cmd>`

## §2 Guardrails (Always / Ask First / Never)
- **Always:** Read source specs via §4 before coding; run DoD checks after edits.
- **Ask First:** New dependencies, schema/contract/API breaking changes, `.env` edits.
- **Never:** Hardcode secrets, assume unspecified details, or violate module boundaries.

## §3 Workspace & Companion Skills
Read relevant skills in `.agents/skills/` (or global skills) before implementing:
- **Architecture / Domain:** `<skill-name>` — <1-line scope>
- **Backend / Infra:** `<skill-name>` — <1-line scope>
- **Frontend / UI:** `<skill-name>` — <1-line scope>
- **Quality / Utility:** `<skill-name>` — <1-line scope>

## §4 Peta Navigasi Cepat (Quick Navigation Map)
> `PRD.md` is authored separately. Never duplicate specs here — open the target section directly:

| Kebutuhan Konteks | Dokumen Sumber | Seksi Spesifik |
| :--- | :--- | :--- |
| Aturan bisnis, user stories, edge cases, NFR | [<prd-file>](<prd-path>) | User Stories, Implementation/Testing Decisions, Logic |
| Struktur folder, batas modul, skema, invariants | [ARCHITECTURE.md](./ARCHITECTURE.md) | §1–§5 *(only if present)* |
| Token warna, tipografi, komponen, layar & state UI | [DESIGN.md](./DESIGN.md) | YAML Tokens & §1–§9 *(only if present)* |
| Roadmap fase, checklist ID, scope file, verifikasi | [<tasks-file>](./<tasks-file>) | Phase & Task ID *(only if present)* |
```

---
## 3. `ARCHITECTURE.md` Template (`@matklad` Macro Pattern)

Rule: Document only slow-changing macro structure (readable in 5–10 min). Keep stack-agnostic patterns in the template; skip sub-items marked *(if applicable)* when N/A. Never copy micro-coding rules (naming, hook/function style) from skills into `ARCHITECTURE.md`.

````markdown
# ARCHITECTURE.md

> Functional requirements, user stories, and domain logic live in
> [<prd-file>](<prd-path>). This document defines technical structure only.

## 1. Locked Tech Stack
- <Layer>: <Technology & Version (verified via official docs / MCP)>

## 2. Repository Map (Bird's-Eye View)
```text
<top-level folder tree with 1-line role per folder>
```
**Anchor Entry Points:** `<key files to read first>`

## 3. Module Boundaries & Dependency Rules
- **PRD-to-Module Map:** <Map PRD modules to concrete packages/folders and boundary responsibilities.>
- **Dependency Direction:** <Allowed import hierarchy (e.g., Entry/UI -> Features/UseCases -> Adapters/Ports -> Domain Core); forbid circular imports & direct cross-feature coupling.>
- **Forbidden Imports:** <Strict bans, e.g., UI/Domain must not import raw transport/DB clients directly.>

## 4. Core Data Flow & Macro Interfaces
- **Primary Read/Write/Event Flows:** <High-level request, transaction, or pipeline paths + public boundary interfaces/events only.>
- **State Ownership & Cache/Persistence Boundary** *(if applicable)*: <Map where each state lives (Authoritative Store vs Cache Layer + key namespace/invalidation triggers vs URL/Session vs Ephemeral Local State) and failure/retry or bundle-split boundaries.>

## 5. Key Invariants & Environment Separation
<Security/fail-fast invariants, local vs staging/prod config, env variable policy (names only, no secrets).>
````

---

## 4. `DESIGN.md` Template (Google Stitch 2-Layer Pattern)

Rule: Keep YAML frontmatter tokens + all 9 `##` sections in fixed order. If a section is not applicable, keep the heading with a one-line N/A note.

```markdown
---
version: "1.0"
name: "<Project> Design System"
colors:
  bg: "<hex>"
  surface: "<hex>"
  primary: "<hex>"
  accent: "<hex>"
  text: "<hex>"
  muted: "<hex>"
  border: "<hex>"
typography:
  sans: "<font-family>"
  mono: "<font-family>"
radius:
  sm: "<px>"
  md: "<px>"
  lg: "<px>"
spacing:
  unit: "4px"
---

## 1. Visual Theme & Atmosphere
## 2. Color Palette & Roles
## 3. Typography Rules
## 4. Component Stylings
## 5. Layout Principles
## 6. Depth & Elevation
## 7. Do's and Don'ts
## 8. Responsive Behavior & Breakpoints
## 9. Agent Prompt Guide
```

---

## 5. `TASKS.md` / `TASK.md` Template (GitHub `spec-kit` Pattern)

Rule: Split each phase's work scope into smaller, granular **actionable steps** — one atomic deliverable per task (never lump a whole phase into one broad item). Each task must include a concise 1-line `Scope:` description explaining what is done and its expected deliverable (without duplicating full specs), exact file paths, `[P]` marker if parallel-safe, optional nested sub-checkboxes for sequential micro-steps, and a verification command.

```markdown
# <TASKS.md or TASK.md>

> Anchored to [<prd-file>](<prd-path>) | [ARCHITECTURE.md](./ARCHITECTURE.md) | [DESIGN.md](./DESIGN.md)
> Workflow: Complete 1 task -> run verification -> mark `[x]` -> proceed.

## Phase 1: Setup & Environment
- [ ] T001 <Init workspace & package/toolchain config> in `<path>` — Verify: `<cmd>`
  - Scope: <1-line explanation of what to initialize/install and config files produced>
- [ ] T002 [P] <Configure env template, linter, formatter & test runner> in `<path>` — Verify: `<cmd>`
  - Scope: <1-line explanation of env keys, lint/format rules, and test harness setup>

## Phase 2: Foundational Core
> Ref: [<prd-file>](<prd-path>), [ARCHITECTURE.md](./ARCHITECTURE.md#3-module-boundaries--dependency-rules)
- [ ] T003 <Implement core schema/interface/contract> in `<path>` — Verify: `<cmd>`
  - Scope: <1-line explanation of core domain logic, interfaces, and invariants implemented>
  - [ ] <Actionable micro-step 1 (e.g., types/errors/events)>
  - [ ] <Actionable micro-step 2 (e.g., core logic/access control)>
- [ ] T004 [P] <Build boundary adapter/port & error mapper> in `<path>` — Verify: `<cmd>`
  - Scope: <1-line explanation of adapter isolation, client separation, and error mapping>
- [ ] T005 <Add unit/contract tests for foundational core> in `<path>` — Verify: `<cmd>`
  - Scope: <1-line explanation of happy paths, edge cases, and access/invariant assertions>

## Phase 3+: Feature / User Story Phases
> Ref: [<prd-file>](<prd-path>), [DESIGN.md](./DESIGN.md)
- [ ] T006 <Implement feature state/logic & validation> in `<path>` — Verify: `<cmd>`
  - Scope: <1-line explanation of hooks/state transitions, input validation, and cache updates>
- [ ] T007 [P] <Build feature UI components & 4-state views> in `<path>` — Verify: `<cmd>`
  - Scope: <1-line explanation of components, loading/empty/error/success states, and UX rules>
- [ ] T008 <Wire route/entry & add integration tests> in `<path>` — Verify: `<cmd>`
  - Scope: <1-line explanation of route binding, lazy/code-split boundaries, and test coverage>

## Final Phase: E2E Verification & Polish
- [ ] T009 <Run lint, typecheck, boundary check & production build> — Verify: `<cmd>`
  - Scope: <1-line explanation of full static quality gate and bundle/build verification>
- [ ] T010 <Run full E2E suite & responsive/accessibility check> in `<path>` — Verify: `<cmd>`
  - Scope: <1-line explanation of end-to-end user flows, breakpoints, and keyboard/a11y checks>
```

---

## 6. `PROMPT.md` Template (Reusable Task Execution Prompt)

Rule: Populate `Navigation`, `Skills`, and `Definition of Done Gate` strictly from existing/generated project files and discovered `.agents/skills/` + global skills. Keep `Task Aktif` as fill-in placeholders.

````markdown
# Task Execution Prompt Template

```text
Role: Senior Engineer <Project Name>.

Master Orchestration & Single Source of Truth Entry:
- Peta Orkestrasi & Guardrails: AGENTS.md

Protokol Navigasi & Pemahaman Konteks (Wajib):
1. Akses AGENTS.md Sebagai Gerbang Utama: Sebelum melakukan analisis atau menulis kode, AI WAJIB membaca AGENTS.md untuk memahami batasan sistem, topologi, dan aturan arsitektur.
2. Navigasi Mandiri Dokumen Sumber: AGENTS.md adalah peta orkestrasi (bukan duplikat spesifikasi). AI WAJIB menggunakan Peta Navigasi Cepat (AGENTS.md §4) untuk membuka dan membaca langsung seksi spesifik pada dokumen sumber berikut sesuai task yang dikerjakan:
   - <tasks-file> — roadmap fase, checklist actionable, DoD, dan target task.
   - ARCHITECTURE.md — struktur modul, batas dependensi, skema data, dan invariants.
   - DESIGN.md — sistem desain, token UI, dan blueprint layar/komponen. *(hapus baris jika non-UI)*
   - <prd-file> — aturan bisnis domain, user stories, dan kriteria validasi.
3. Anti Kehilangan Informasi: Dilarang mengasumsikan detail teknis yang tidak tertulis di AGENTS.md. Jika membutuhkan rincian kontrak, skema, metrik, atau komponen UI, telusuri tautan file sumber di AGENTS.md dan baca file tersebut secara mandiri.

Skill Workspace (WAJIB DIBACA JIKA RELEVAN):
Sebelum dan saat mengerjakan task, WAJIB membaca dan menerapkan pedoman dari `.agents/skills/` (atau global skills terkait):
<Categorized list of real discovered skills for this project>
Aturan: Jika scope pekerjaan menyentuh domain skill di atas, wajib load skill terkait sebelum implementasi.

Task Aktif:
- Target Task: [Tulis ID / Nama task dari <tasks-file>, misal: T001 / P0.1]
- Scope File / Modul: [Contoh: path modul/folder target]
- Kebutuhan Spesifik: [Jelaskan requirement khusus, kriteria penerimaan, atau use case yang dikerjakan]

Output Yang Diharapkan:
- Analisis singkat file terdampak sebelum modifikasi.
- Implementasi kode bersih, modular, tipe aman, dan siap pakai.
- Jalankan verifikasi kualitas (Definition of Done Gate):
  <Exact lint / typecheck / boundary / test commands from AGENTS.md §1>
- Tandai checklist task di <tasks-file> setelah verifikasi hijau.
```
````
