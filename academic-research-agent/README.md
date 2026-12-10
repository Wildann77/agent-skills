# Academic Research Agent 🎓🔍

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![Zero-Key Default](https://img.shields.io/badge/API%20Keys-Zero--Key%20Default-success.svg)](https://github.com/Wildann77/academic-research-agent)
[![Platform](https://img.shields.io/badge/Platform-Antigravity%20%7C%20Linux%20CLI%20%7C%20AI%20Agents-blueviolet.svg)](https://github.com/Wildann77/academic-research-agent)

**Academic Research Agent** adalah toolkit dan SOP cerdas untuk mencari, memverifikasi, membaca (*deep reading*), dan menyusun referensi publikasi ilmiah internasional serta nasional Indonesia (**Jurnal SINTA / GARUDA** & **Skripsi/Tesis/Disertasi Repositori Kampus `.ac.id`**) dengan jaminan **100% Anti-Halusinasi (Zero Hallucination)**.

Dibangun murni menggunakan **Python Standard Library** (*Zero Heavy Dependencies*), siap dipasang sebagai **Global Skill** di Google Antigravity / Claude Code / AI Agents SDK maupun dijalankan sebagai utilitas baris perintah (**Standalone CLI**) di terminal Linux/macOS/Windows.

---

## 🌟 Fitur Utama

- **🌐 10 Mesin Pencari Terpadu**:
  - **Internasional**: OpenAlex, Crossref, Semantic Scholar, PubMed (NCBI E-utilities dengan XML abstrak penuh), arXiv, dan Europe PMC.
  - **Indonesia**: Portal resmi **GARUDA Kemdiktisaintek**, **Indonesia OneSearch (IOS)**, serta dorking ratusan repositori institusi kampus (`site:ac.id`, EPrints, DSpace, ETD) via Serper & Tavily.
- **🛡️ 2D Traceability Schema (Tier Sumber T1–T4 × Level Verifikasi L0–L4)**:
  - Memisahkan hierarki bobot bukti ilmiah dari progres verifikasi teknis secara ketat.
  - Validasi silang DOI ke Crossref & DataCite dengan *title similarity check* untuk mendeteksi *mismatched DOI* atau sitasi fiktif.
- **📄 Full-Text Deep Reading & Auto-PDF Extraction**:
  - Mengunduh PDF Open Access otomatis ke `outputs/pdfs/<cite_key>.pdf`.
  - Ekstraksi bab penting: **Metodologi (Bab 3)**, **Hasil & Pembahasan (Bab 4)**, serta **Keterbatasan (*Limitations*)**.
- **🇮🇩 Dynamic SINTA Rank Detection (S1–S6)**:
  - Otomatis melacak status akreditasi nasional jurnal Indonesia (`S1` s.d. `S6` atau `Unaccredited`) langsung dari portal resmi GARUDA dan SINTA Kemdiktisaintek berbasis ISSN/nama jurnal.
- **❄️ Citation Snowballing (Forward & Backward Chaining)**:
  - Menyisir paper seminal: menemukan paper yang mengutip (*cited-by*) dan daftar pustaka yang dirujuk (*references*) via OpenAlex & Semantic Scholar.
- **📚 Multi-Format Bibliography Export**:
  - Hasilkan `outputs/literature.csv` (27 kolom data terstruktur).
  - Hasilkan `outputs/references.bib` (**BibTeX** *source of truth* agnostik format).
  - Hasilkan `outputs/references.md` terformat otomatis sesuai gaya: **APA 7th Edition**, **IEEE**, **Vancouver**, atau **Harvard**.
- **🔒 Zero-Key Default & Zero Leaks**:
  - Langsung berjalan *out-of-the-box* tanpa wajib mendaftar API key berbayar.
  - Kredensial opsional aman dikelola via file `.env` yang dilindungi `.gitignore`.

---

## 📐 Matriks Traceability 2 Dimensi (Anti-Halusinasi)

Setiap karya yang dikumpulkan diberi identitas 2 dimensi:

```
                  LEVEL VERIFIKASI (L0 - L4)
       L0              L1              L2              L3              L4
  [Unverified]    [Candidate]    [Metadata OK]    [Abstract OK]   [Ready to Cite]
 +---------------+---------------+---------------+---------------+---------------+
T1 | Int'l Peer-Reviewed Journal / Global Academic Book (Nature, IEEE, Elsevier)  |
 +---------------+---------------+---------------+---------------+---------------+
T2 | Jurnal Nasional Terakreditasi (SINTA 1-6 / GARUDA / OJS Universitas .ac.id)  |
 +---------------+---------------+---------------+---------------+---------------+
T3 | Skripsi / Tesis / Disertasi Repositori Kampus (.ac.id / type=dissertation)  |
 +---------------+---------------+---------------+---------------+---------------+
T4 | Preprint Belum Peer-Reviewed (arXiv, bioRxiv, SSRN - Wajib label [Preprint])|
 +---------------+---------------+---------------+---------------+---------------+
```

- **`T1`**: Jurnal / Prosiding Internasional *Peer-Reviewed*.
- **`T2`**: Jurnal Nasional Terakreditasi SINTA / GARUDA.
- **`T3`**: Tugas Akhir / Skripsi / Tesis / Disertasi mahasiswa repositori kampus `.ac.id`.
- **`T4`**: Preprint belum *peer-review* (wajib label `[Preprint]`).
- **`L0`**: Belum diverifikasi / DOI tidak ditemukan (dilarang dikutip).
- **`L1`**: Kandidat ditemukan via API pencarian.
- **`L2`**: DOI valid di Crossref (kemiripan judul $\ge 0.65$) atau URL repositori kampus aktif.
- **`L3`**: Abstrak substansial ($\ge 80$ karakter) atau teks penuh PDF telah dibaca.
- **`L4`**: Seluruh metadata inti lengkap, verifikasi judul tinggi ($\ge 0.80$), siap masuk naskah skripsi/jurnal.

---

## 📂 Struktur Direktori

```text
academic-research-agent/
├── SKILL.md                  # SOP lengkap, matriks 2D, dan panduan pengujian unit
├── README.md                 # Dokumentasi publik GitHub
├── LICENSE                   # Lisensi open-source MIT
├── .env.example              # Template konfigurasi environment (Zero Leaks)
├── .gitignore                # Git Guard pencegah kebocoran .env dan output lokal
└── scripts/
    ├── search_sources.py     # Mesin pencari 10 API + snowballing + PDF extractor
    └── verify_doi.py         # Verifikator DOI, repositori .ac.id, dan SINTA rank lookup
```

---

## 🚀 Panduan Instalasi & Penggunaan

### 1. Kloning Repositori
```bash
git clone https://github.com/Wildann77/academic-research-agent.git
cd academic-research-agent
```

### 2. Konfigurasi Lingkungan (`.env`)
Salin template konfigurasi `.env.example`:
```bash
cp .env.example .env
chmod 600 .env
```
Buka `.env` dan atur minimal email Anda untuk jalur *Polite Pool*:
```ini
RESEARCH_MAILTO=nama_anda@gmail.com
CITATION_STYLE=apa7
```
*(Variabel API key lainnya opsional; sistem tetap berjalan 100% dalam mode Zero-Key Default).*

---

## 💻 Contoh Penggunaan CLI (Terminal)

### A. Pencarian Literatur Internasional
```bash
python3 scripts/search_sources.py \
  --query "multimodal artificial intelligence" \
  --max-per-source 5 \
  --year-from 2021 --year-to 2026 \
  --style apa7 \
  --outdir outputs
```

### B. Pencarian Skripsi & Jurnal Indonesia
```bash
# Otomatis mengaktifkan OpenAlex (ID), GARUDA Kemdiktisaintek, Serper & Tavily (.ac.id)
python3 scripts/search_sources.py \
  --query "sistem informasi inventaris sarana prasarana sekolah" \
  --country ID --type dissertation \
  --max-per-source 5 \
  --append \
  --style apa7 \
  --outdir outputs
```

### C. Unduh & Ekstraksi Bab Metodologi/Hasil PDF Full-Text
```bash
python3 scripts/search_sources.py \
  --query "deep learning healthcare" \
  --extract-pdf \
  --max-per-source 3 \
  --outdir outputs
```

### D. Citation Snowballing (Forward & Backward Chaining)
```bash
# Menyisir paper yang mengutip dan dikutip oleh sebuah DOI seminal:
python3 scripts/search_sources.py \
  --snowball "10.1038/s41746-022-00689-4" \
  --snowball-depth 1 \
  --outdir outputs
```

### E. Auto-Sync Verifikasi DOI & Peringkat SINTA
Tutup loop pencarian dengan memvalidasi seluruh DOI dan URL repositori di `literature.csv`:
```bash
python3 scripts/verify_doi.py \
  --csv outputs/literature.csv \
  --style apa7 \
  --out-md outputs/verification_report.md
```

---

## 🤖 Pemasangan sebagai Skill di Antigravity / Agent AI

Untuk menjadikan skill ini aktif secara global di seluruh proyek Google Antigravity Anda:

1. Letakkan folder ini di direktori konfigurasi global:
   ```bash
   mkdir -p ~/.gemini/config/skills
   cp -r academic-research-agent ~/.gemini/config/skills/
   ```
2. Daftarkan di `~/.gemini/config/skills.json`:
   ```json
   {
     "entries": [
       { "path": "~/.gemini/config/skills/academic-research-agent" }
     ]
   }
   ```
3. Panggil langsung di chat agen Anda:
   > `"/academic-research-agent Carikan skripsi Indonesia tentang sistem pakar diagnosa padi dari repositori .ac.id tahun 2021-2026 format APA 7th."`

---

## 🧪 Pengujian Unit & Kriteria Kelulusan

Jalankan rangkaian pengujian bawaan untuk memvalidasi parser, format sitasi, normalisasi DOI, dan pembersihan gelar:
```bash
python3 -c "
import sys; sys.path.insert(0, './scripts')
import search_sources as ss, verify_doi as vd
assert ss.normalize_doi('https://doi.org/10.1038/171737a0).') == '10.1038/171737a0'
assert ss.format_authors_apa7('Fajar Suryawan, S.T., M.Eng.Sc., Ph.D') == 'Suryawan, F.'
assert ss.classify_source_tier({'source_api': 'Garuda', 'title': 'AI Multimodal'}) == 'T2'
assert vd._is_local_id_repo_url('https://garuda.kemdiktisaintek.go.id/documents/detail/815124') is True
print('ALL TESTS PASSED')
"
```

---

## 📜 Lisensi

Proyek ini dilisensikan di bawah lisensi **MIT License** — lihat berkas [LICENSE](LICENSE) untuk rincian lengkap. Bebas digunakan, dimodifikasi, dan didistribusikan untuk keperluan akademik maupun komersial.
