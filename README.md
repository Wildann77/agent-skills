# Agent Skills

Kumpulan custom AI agent skills untuk Antigravity dan agen kompatibel `SKILL.md`.

## Daftar Skills

| Skill | Deskripsi | Path |
|---|---|---|
| `academic-research-agent` | Pencarian, verifikasi sitasi anti-halusinasi (2D Traceability: Tier T1-T4 × Level L0-L4), ekstraksi PDF, jurnal internasional & SINTA/Garuda, serta skripsi/tesis `.ac.id`. | [`academic-research-agent/`](./academic-research-agent/SKILL.md) |
| `antigravity-updater` | Runbook teknis pembaruan Antigravity IDE dan Antigravity 2.0 Standalone dari paket tarball di Linux. | [`antigravity-updater/`](./antigravity-updater/SKILL.md) |
| `context-engineering` | Generator dokumen konteks proyek (`AGENTS.md`, `ARCHITECTURE.md`, `DESIGN.md`, `TASKS.md`, `PROMPT.md`) terhubung ke `PRD.md` tanpa tumpang tindih. | [`context-engineering/`](./context-engineering/SKILL.md) |

## Cara Penggunaan

### Opsi 1: Skills CLI
```bash
npx skills add Wildann77/agent-skills
```

### Opsi 2: Clone Manual
Clone repository ini dan salin folder skill yang diinginkan ke direktori skills agen kamu (misalnya `~/.gemini/config/skills/` atau `~/.agents/skills/`):

```bash
git clone https://github.com/Wildann77/agent-skills.git
```

## Keamanan & Environment

Skill `academic-research-agent` mendukung API key opsional melalui variabel lingkungan. Salin `.env.example` menjadi `.env` di dalam folder skill sebelum mengisi kredensial, dan jangan pernah commit file `.env`.
