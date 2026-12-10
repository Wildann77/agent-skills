---
name: academic-research-agent
description: >-
  Use this skill when the user asks to find, verify, annotate, or synthesize academic
  literature, peer-reviewed international journals, national SINTA/Garuda journals,
  Indonesian university theses/skripsi (.ac.id), preprints, evidence tables, or
  bibliographies (BibTeX, APA 7, IEEE, Vancouver, Harvard). Enforces strict anti-hallucination
  verification (2D Traceability: Tier T1-T4 x Level L0-L4) using 6 academic APIs (including Garuda)
  and Zero-Key Default web/PDF tools.
---

# Academic Research Agent (Global Skill)

SOP dan toolkit terpadu untuk mencari, memverifikasi, membaca, dan menyusun referensi ilmiah internasional maupun lokal Indonesia (jurnal SINTA & skripsi/tesis/disertasi `.ac.id`) tanpa halusinasi sitasi.

---

## 1. Prinsip Wajib & Larangan Keras (Zero Hallucination)

1. **Dilarang Mengarang Referensi**: Jangan pernah menebak atau mengarang judul, nama penulis, tahun, nama jurnal/kampus, nomor halaman, DOI, PMID, arXiv ID, maupun kutipan langsung. Jika tidak ditemukan, tulis eksplisit: `Sumber tidak ditemukan atau belum terverifikasi`.
2. **Dilarang Menyimpulkan dari Judul Saja**: Minimal baca abstrak (`L3_abstract_checked`). Jika teks penuh tidak dapat diakses, tandai eksplisit: `Hanya abstrak yang dapat diakses (abstract_only)`. Jangan klaim telah membaca full-text kecuali PDF/halaman penuh benar-benar dibaca (`L3_fulltext_checked`).
3. **Zero Leaks & ENV First (`GEMINI.md`)**: Jangan pernah menulis API key secara hardcoded di kode atau perintah. Gunakan variabel lingkungan di `.env` (salin dari [`.env.example`](./.env.example)) dan pastikan `.env` serta folder `outputs/` tercatat di `.gitignore`.

---

## 2. Skema Traceability 2 Dimensi (`Tier Sumber` × `Level Verifikasi`)

Setiap sumber wajib dilacak menggunakan matriks 2 dimensi berikut di `outputs/literature.csv`, `outputs/references.bib`, `outputs/references.md`, dan Evidence Table:

### Dimensi 1: Tier Sumber (`source_tier`)

| Kode | Kategori Sumber | Karakteristik & Aturan Penggunaan |
| :--- | :--- | :--- |
| **`T1`** | **Jurnal / Prosiding Internasional Peer-Reviewed** | Terindeks global (OpenAlex, Crossref, PubMed, Semantic Scholar), memiliki DOI valid. Gunakan sebagai landasan teori utama, metodologi baku, dan klaim ilmiah primer. |
| **`T2`** | **Jurnal Nasional Terakreditasi (SINTA / Garuda / OJS `.ac.id`)** | Jurnal universitas/lembaga di Indonesia (`journal.*.ac.id`, `ejournal.*.ac.id`, Garuda, Neliti). Gunakan untuk konteks regulasi, demografi, dan studi kasus di Indonesia. |
| **`T3`** | **Skripsi / Tesis / Disertasi (`.ac.id` / `type:dissertation`)** | Tugas akhir mahasiswa di repositori institusi (`repository.*.ac.id`, `eprints.*.ac.id`, `etd.*.ac.id`, `digilib.*.ac.id`, `lib.ui.ac.id`). **Batasan Keras**: Dilarang dijadikan satu-satunya landasan teori utama; gunakan untuk instrumen/kuesioner lokal, data mentah lokal, atau perbandingan studi kasus sejenis. |
| **`T4`** | **Preprint Belum Peer-Review (`arXiv`, `bioRxiv`, `medRxiv`, `SSRN`)** | Naskah awal yang belum melalui *peer-review*. Wajib diberi label `[Preprint]` dan tidak boleh diklaim sebagai bukti mapan tanpa konfirmasi sumber `T1`. |

### Dimensi 2: Level Verifikasi (`verification_level`)

| Level | Status Standar | Kriteria Teknis |
| :--- | :--- | :--- |
| **`L0`** | `L0_unverified` / `L0_title_mismatch` | Baru muncul dari pencarian kasar, metadata tidak lengkap, DOI tidak ditemukan (404), atau judul tidak cocok dengan Crossref. **Dilarang dikutip.** |
| **`L1`** | `L1_metadata_found` | Ditemukan melalui API akademik dengan identitas dasar (judul, penulis, tahun, venue, DOI/PMID/arXiv/URL), belum divalidasi silang. |
| **`L2`** | `L2_metadata_verified` / `L2_repo_url_verified` | DOI tervalidasi di Crossref dengan kesamaan judul (`title_similarity >= 0.65`), atau URL repositori `.ac.id` aktif (HTTP 200) dan tajuk halaman cocok. |
| **`L3`** | `L3_abstract_checked` / `L3_fulltext_checked` | Lolos `L2` **DAN** abstrak substansial (`>= 80` karakter) atau teks penuh PDF/web telah diambil dan diperiksa relevansinya. |
| **`L4`** | `L4_ready_for_citation` | Lolos `L3`, kemiripan judul tinggi (`>= 0.80` atau PDF langsung tervalidasi), seluruh atribut sitasi inti (`title`, `authors`, `year`, `venue`, `doi`/`url`) lengkap, dan klaim terbukti didukung sumber. |

---

## 3. Strategi Zero-Key Default + Mode Hemat Kuota (`tavily` & `serper`)

Sistem bekerja secara **Zero-Key Default** (7 API akademik gratis: OpenAlex, Crossref, Semantic Scholar, PubMed, arXiv, Europe PMC, Garuda/OneSearch) sekaligus mendukung akselerasi riset/skripsi Indonesia melalui runner **`tavily`** dan **`serper`** (Google Scholar & Search) dengan **Mode Hemat Kuota**:

### Jalur A: 7 API Akademik Gratis + 2 Runner Web/Scholar Hemat Kuota via [`scripts/search_sources.py`](./scripts/search_sources.py)
- **`openalex`**: Katalog karya ilmiah global & filter institusi Indonesia (`--country ID`, `--type dissertation`, `--lang id`, `--oa-only`), serta mesin utama Citation Snowballing forward & backward.
- **`crossref`**: Basis data registrasi DOI resmi dan metadata penerbit.
- **`semanticscholar`**: Grafik sitasi akademik, tautan `openAccessPdf`, dan fallback Citation Snowballing.
- **`pubmed`**: Literatur biomedis & ilmu hayati via NCBI E-utilities (`esearch.fcgi` + `efetch.fcgi` XML untuk abstrak penuh dan tautan PMC Open Access).
- **`europepmc`**: Basis data biomedis & ilmu hayati komprehensif via Europe PMC REST API (`https://www.ebi.ac.uk/europepmc/webservices/rest/search`), mengekstrak artikel, abstrak lengkap, tautan PDF OA, dan DOI/PMID (`T1`).
- **`arxiv`**: Preprint fisika, matematika, ilmu komputer, dan AI (pencarian token boolean tanpa *exact-phrase lock* yang salah).
- **`garuda`**: Portal resmi Garba Rujukan Digital Kemdiktisaintek (`garuda.kemdiktisaintek.go.id`) untuk jurnal nasional terakreditasi Indonesia (`T2`), parser tangguh multi-pattern fallback, dengan ekstraksi badge akreditasi/SINTA.
- **`onesearch`**: Katalog perpustakaan dan repositori institusi Indonesia via Indonesia OneSearch (`https://onesearch.id/Search/Results?lookfor=...`) berbasis katalog VuFind (`T2`/`T3`).
- **`tavily` *(Mode Hemat Kuota)***: Pencarian web akademik via Tavily API (`TAVILY_API_KEY`) dengan filter domain `.ac.id`, `neliti.com`, dan `garuda.kemdiktisaintek.go.id`, ekstraksi PDF langsung ke `open_access_url`, serta pembersihan judul/metadata repositori.
- **`serper` *(Mode Hemat Kuota)***: Pencarian Google Scholar (`google.serper.dev/scholar`) & Google Search (`google.serper.dev/search`) via `SERPER_API_KEY` yang mengekstrak `publicationInfo` (penulis, tahun, institusi/jurnal), tautan `pdfUrl`, dan metadata `<meta>` repositori kampus.

> **Aturan Mode Hemat Kuota (`tavily` & `serper`)**:
> 1. Pada pencarian umum default (tanpa filter Indonesia/skripsi dan tanpa `--sources` eksplisit), `search_sources.py` **hanya** menjalankan API akademik gratis (`openalex,crossref,semanticscholar,pubmed,arxiv`) agar kuota `tavily` dan `serper` tidak terbuang.
> 2. Runner `tavily` dan `serper` **aktif otomatis** hanya ketika filter riset/skripsi Indonesia digunakan (`--country ID` atau `--type thesis|dissertation|skripsi`) **ATAU** ketika dipanggil secara eksplisit lewat `--sources` (mis. `--sources tavily,serper` atau `--sources openalex,tavily,serper`).

### Jalur B: Strategi Khusus Skripsi Indonesia (`.ac.id`) & Jurnal Lokal (SINTA)
Karena banyak repositori kampus Indonesia (DSpace, EPrints, ETD, OJS) tidak mendaftarkan DOI untuk skripsi S1, kombinasikan perintah berikut:
1. **Pencarian Otomatis Multi-Runner Filter Indonesia (`openalex` + `tavily` + `serper`)**:
   ```bash
   python3 /home/boyblanco/.gemini/config/skills/academic-research-agent/scripts/search_sources.py \
     --query "topik penelitian" \
     --country ID --type dissertation \
     --outdir outputs
   ```
   *(Atau panggil eksplisit `--sources openalex,tavily,serper` / `--sources tavily,serper`).*
2. **Tool Bawaan Antigravity `search_web` (Zero-Key Fallback)**:
   Gunakan operator domain kampus bila mencari manual tanpa API key:
   - `"kata kunci" site:ac.id` (seluruh kampus Indonesia)
   - `"kata kunci" (skripsi OR tesis OR disertasi) site:ac.id`
   - `"kata kunci" site:ac.id filetype:pdf` (tautan PDF langsung)
   - `"kata kunci" site:ui.ac.id OR site:ugm.ac.id OR site:itb.ac.id OR site:undip.ac.id OR site:unair.ac.id`
   - `"kata kunci" site:neliti.com OR site:garuda.kemdiktisaintek.go.id`
3. **Pembaca Halaman Repositori (Web Reader + Jina Fallback)**:
   - `verify_doi.py` secara otomatis mengekstrak tag `<meta>` (`citation_*`, `dc.*`, `dcterms.*`, `eprints.*`) dan menggunakan `JINA_API_KEY` sebagai fallback bila halaman repositori memblokir request standar, atau gunakan tool `read_url_content` / MCP `fetch`.
4. **Pembaca PDF Skripsi/Jurnal (Zero-Key PDF Reader)**:
   - Jika tautan PDF terbuka diunduh secara lokal, gunakan tool `view_file` (yang mendukung pembacaan file PDF secara native di Antigravity) atau utilitas CLI sistem (`pdfinfo`, `pdftotext`) untuk memeriksa Bab 1, Metode, dan Hasil guna menaikkan status ke `L3_fulltext_checked` / `L4_ready_for_citation`.

---

## 4. Alur Kerja (Workflow) Standar Agent

### Langkah 1: Rumuskan Multi-Query & Filter
Pecah topik pengguna menjadi 2–5 query (istilah utama, sinonim teknis bahasa Inggris untuk `T1`, dan istilah bahasa Indonesia untuk `T2`/`T3`).

### Langkah 2: Jalankan Pencarian Multi-API (`search_sources.py`)
Pencarian umum internasional (otomatis hemat kuota, hanya 5 API gratis):
```bash
python3 /home/boyblanco/.gemini/config/skills/academic-research-agent/scripts/search_sources.py \
  --query "CRISPR Cas9 genome editing" \
  --query "programmable RNA guided DNA endonuclease" \
  --max-per-source 5 \
  --year-from 2012 --year-to 2026 \
  --style apa7 \
  --outdir outputs
```
Untuk menambahkan hasil pencarian skripsi/lokal Indonesia ke CSV yang sama (`--country ID --type dissertation` akan otomatis mengaktifkan `tavily` dan `serper` bersama API akademik), gunakan `--append`:
```bash
python3 /home/boyblanco/.gemini/config/skills/academic-research-agent/scripts/search_sources.py \
  --query "usaha mikro kecil menengah e-commerce" \
  --country ID --type dissertation \
  --sources openalex,tavily,serper \
  --append --style apa7 \
  --outdir outputs
```

**Opsi CLI `search_sources.py` Lengkap**:
- `--query` / `-q`: Query pencarian (dapat diulang `--query "q1" --query "q2"` atau dipisah titik koma `"q1; q2"`). Opsional bila `--snowball` digunakan.
- `--snowball`: Seed DOI atau OpenAlex work ID untuk pelacakan sitasi maju (*forward/cites*) dan mundur (*backward/referenced_works*) via OpenAlex dan fallback Semantic Scholar.
- `--snowball-depth`: Kedalaman penelusuran sitasi (`1` atau `2`, default: `1`).
- `--extract-pdf`: Unduh PDF Open Access ke `outputs/pdfs/<cite_key>.pdf`, ekstrak teks via `pdftotext`/`pypdf`, dan deteksi heuristik seksi Metodologi (Bab 3), Hasil & Pembahasan (Bab 4), serta Keterbatasan (Limitations) untuk menaikkan verifikasi ke `L3_fulltext_checked`.
- `--download-pdf`: Unduh file PDF Open Access ke `outputs/pdfs/<cite_key>.pdf`.
- `--sources`: Pilihan API (`openalex,crossref,semanticscholar,pubmed,arxiv,garuda,tavily,serper,europepmc,onesearch` atau `all`). Bila tidak diisi, menjalankan 5 API gratis secara default dan otomatis menyertakan `garuda,tavily,serper` saat `--country ID` aktif (atau `tavily,serper` saat filter skripsi aktif).
- `--max-per-source`: Batas hasil per API per query (default: `5`).
- `--country`: Kode negara institusi ISO-2 (contoh: `ID` — otomatis mengaktifkan `garuda,tavily,serper`).
- `--lang`: Kode bahasa publikasi ISO-2 (contoh: `id`, `en`).
- `--type`: Filter jenis dokumen (`thesis` / `dissertation` / `skripsi`, `article`, `review`, `preprint`, `book`).
- `--year-from` & `--year-to`: Rentang tahun terbit.
- `--oa-only`: Hanya simpan sumber yang memiliki tautan Open Access / PDF gratis.
- `--append`: Gabungkan dan deduplikasi dengan `outputs/literature.csv` yang sudah ada.
- `--style`: Format daftar pustaka di `outputs/references.md` (`apa7`, `ieee`, `vancouver`, `harvard`; default mengikuti `CITATION_STYLE` di `.env` yaitu `apa7`).

### Langkah 3: Auto-Sync Verifikasi, Lookup SINTA, & Promosi Level `L0`–`L4` (`verify_doi.py`)
Jangan pernah melewati langkah ini. Jalankan `verify_doi.py --csv` untuk menutup loop antara pencarian dan verifikasi:
```bash
python3 /home/boyblanco/.gemini/config/skills/academic-research-agent/scripts/verify_doi.py \
  --csv outputs/literature.csv \
  --extract-pdf \
  --style apa7 \
  --out-md outputs/verification_report.md
```
Apa yang dilakukan perintah di atas secara otomatis:
1. Memvalidasi setiap DOI ke Crossref API (dengan fallback ke DOI Handle API resmi untuk DOI arXiv/DataCite/OJS).
2. Menghitung `title_similarity` antara judul hasil pencarian dan metadata resmi Crossref, serta melengkapi atribut sitasi yang kosong (`authors`, `year`, `venue`, `volume`, `issue`, `pages`).
3. Untuk skripsi/artikel lokal tanpa DOI (`T3`/`T2`), memeriksa keterjangkauan URL repositori `.ac.id` dan mencocokkan judul pada metadata HTML (`DC.title`, `citation_title`, `<title>`).
4. **Lookup Dinamis Peringkat SINTA (`S1`–`S6`)**: Untuk jurnal nasional Indonesia (`T2`), mengambil badge dari halaman Garuda dan mengecek endpoint publik SINTA (`https://sinta.kemdiktisaintek.go.id/journals?q=...`) berbasis ISSN atau nama jurnal.
5. **Auto-PDF Extraction (Bila `--extract-pdf` aktif)**: Mengunduh PDF Open Access (batas 25MB, timeout 30s), mengekstrak teks, mendeteksi seksi Metodologi, Hasil & Pembahasan, serta Keterbatasan, lalu mempromosikan status ke `L3_fulltext_checked`.
6. Menaikkan `verification_level` secara otomatis (`L0` -> `L1` -> `L2` -> `L3` -> `L4`) dan menyinkronkan hasilnya ke:
   - `outputs/literature.csv` (tabel data terstruktur dengan 27 kolom termasuk `sinta_rank`, `claim_supported`, `evidence_location`, `limitations`)
   - `outputs/references.bib` (BibTeX *source of truth* yang agnostik format)
   - `outputs/references.md` (bibliografi terformat sesuai `--style`, label akreditasi SINTA `[T2|S1|L4]`, matriks traceability, dan anotasi lengkap)

Verifikasi DOI tunggal atau dari file teks juga tetap didukung:
```bash
python3 /home/boyblanco/.gemini/config/skills/academic-research-agent/scripts/verify_doi.py --doi "10.1038/171737a0"
python3 /home/boyblanco/.gemini/config/skills/academic-research-agent/scripts/verify_doi.py --file outputs/dois.txt --out-md outputs/doi_verification.md
```

### Langkah 4: Susun Evidence Table & Daftar Pustaka
Setelah `outputs/literature.csv`, `outputs/references.bib`, dan `outputs/references.md` tersinkronisasi, sajikan ke pengguna dengan struktur wajib:

1. **Ringkasan Strategi & Matriks Traceability (`T1`–`T4` × `L0`–`L4`)**
2. **Evidence Table (Tabel Bukti)**:

| No | Klaim / Subtopik | Sitasi (`[cite_key]`) | Tier & Level | Jenis Bukti | Temuan Pendukung & Lokasi Bukti | Keterbatasan |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | ... | Penulis (Tahun) `[key]` | `T1` \| `L4` atau `T2` \| `S1` \| `L4` | `primary` / `review` / `thesis` | ... (dari `evidence_location`) | ... (dari `limitations`) |

3. **Daftar Pustaka Terformat** (diambil dari `outputs/references.md` sesuai gaya `apa7` / `ieee` / `vancouver` / `harvard`, dengan sematan label `[T2|S1|L4]` atau `[T2|S2|L4]` bila peringkat SINTA tersedia).
4. **Laporan Ketidakpastian & Keterbatasan Riset** (daftar sumber yang hanya abstrak, potensi paywall, preprint `T4`, atau skripsi `T3`).

---

## 5. Instalasi & Konfigurasi (Antigravity Customization)

Bagian ini mengintegrasikan panduan instalasi dan konfigurasi langsung di dalam `SKILL.md` (tanpa file `INSTALL.md` terpisah sesuai aturan `GEMINI.md`).

### Lokasi Pemasangan & Discovery
1. **Global Skill**: Terpasang di `/home/boyblanco/.gemini/config/skills/academic-research-agent/` sehingga otomatis tersedia di seluruh workspace pada mesin ini.
2. **Deklarasi Konfigurasi Global (`skills.json`)**: File `/home/boyblanco/.gemini/config/skills.json` mendaftarkan `/home/boyblanco/.agents/skills` agar koleksi skill bersama di `~/.agents/skills` juga dimuat secara global.
3. **Struktur Direktori Skill**:
   ```text
   /home/boyblanco/.gemini/config/skills/academic-research-agent/
   ├── SKILL.md               # SOP utama, panduan instalasi, dan prosedur pengujian
   ├── .env.example           # Template konfigurasi environment (Zero Leaks)
   ├── .gitignore             # Git Guard untuk mencegah kebocoran .env & file output
   └── scripts/
       ├── search_sources.py  # Mesin pencari 6 API akademik (termasuk Garuda) + Tavily/Serper (Hemat Kuota) + generator CSV, BibTeX (.bib), & Markdown (.md)
       └── verify_doi.py      # Verifikator Crossref/Handle/.ac.id + auto-sync L0-L4 ke CSV/BibTeX/MD
   ```

### Konfigurasi Variabel Lingkungan (`.env`)
Skrip menggunakan Python 3 standard library (`urllib`, `json`, `csv`, `xml.etree.ElementTree`, `difflib`) sehingga **tidak memerlukan `pip install`**.
Untuk mengatur email *Polite Pool*, gaya sitasi default, atau API key opsional:
```bash
cp /home/boyblanco/.gemini/config/skills/academic-research-agent/.env.example \
   /home/boyblanco/.gemini/config/skills/academic-research-agent/.env
chmod 600 /home/boyblanco/.gemini/config/skills/academic-research-agent/.env
```
Variabel yang didukung di `.env`:
- `RESEARCH_MAILTO`: Email aktif untuk *Polite Pool* OpenAlex, Crossref, dan PubMed.
- `CITATION_STYLE`: Gaya sitasi default (`apa7`, `ieee`, `vancouver`, `harvard`).
- `OPENALEX_API_KEY`, `NCBI_API_KEY`, `S2_API_KEY`: Opsional untuk menaikkan kuota rate-limit API akademik.
- `TAVILY_API_KEY`, `SERPER_API_KEY`: Digunakan oleh runner `tavily` dan `serper` di `search_sources.py` dengan **Mode Hemat Kuota** (aktif otomatis hanya saat `--country ID` atau `--type thesis|dissertation|skripsi`, atau saat dipanggil eksplisit lewat `--sources`).
- `JINA_API_KEY`, `FIRECRAWL_API_KEY`: Digunakan sebagai fallback pembaca halaman repositori di `verify_doi.py` saat terhalang WAF/403.

> **Pengingat Git Guard (`GEMINI.md`)**: Setiap kali membuat repositori proyek baru yang menyimpan `.env` atau folder `outputs/`, pastikan `.env` sudah masuk ke `.gitignore` proyek tersebut agar kredensial tidak bocor ke Git.

---

## 6. Prosedur Pengujian & Kriteria Keberhasilan (Smoke Test)

Bagian ini mengintegrasikan prosedur pengujian dan kriteria lulus langsung di dalam `SKILL.md` (tanpa file `TESTING.md` terpisah sesuai aturan `GEMINI.md`).

### Tes 1: Validasi Normalisasi DOI, Klasifikasi Bukti, Mode Hemat Kuota, Format Penulis, Parser HTML Meta, Ekstraksi PDF, & SINTA Rank
Jalankan pengujian unit satu baris untuk memastikan normalisasi DOI membersihkan tanda baca penutup tanpa merusak tanda kurung sah, `classify_evidence()` mengklasifikasikan bukti secara tepat, Mode Hemat Kuota `resolve_selected_sources()` mengatur runner default vs opsional (`europepmc`, `onesearch`, `tavily`, `serper`, `garuda`), tiering sumber akurat (T1 untuk Europe PMC, T2 untuk Garuda/OneSearch), parser nama akademis (`apa7`, `vancouver`) membersihkan gelar dan menangani inisial, parser meta HTML memprioritaskan tag ilmiah, parser seksi PDF mendeteksi metodologi/hasil/limitasi, ekstraksi SINTA badge & ISSN berfungsi, dan kolom CSV 2D Traceability lengkap:
```bash
python3 -c "
import sys; sys.path.insert(0, '/home/boyblanco/.gemini/config/skills/academic-research-agent/scripts')
import search_sources as ss, verify_doi as vd
assert ss.normalize_doi('https://doi.org/10.1038/171737a0).') == '10.1038/171737a0'
assert ss.normalize_doi('doi:10.1016/s0021-9258(18)34217-x,') == '10.1016/s0021-9258(18)34217-x'
assert ss.classify_evidence({'type': 'journal-article', 'venue': 'Physical Review Letters', 'title': 'Quantum entanglement in photons'}) == 'primary'
assert ss.classify_evidence({'type': 'dissertation', 'venue': 'Universitas Indonesia', 'title': 'Analisis UMKM'}) == 'thesis'
assert ss.resolve_selected_sources(None, {}) == {'openalex', 'crossref', 'semanticscholar', 'pubmed', 'arxiv'}
assert ss.resolve_selected_sources(None, {'country': 'ID', 'type': 'dissertation'}) == {'openalex', 'crossref', 'semanticscholar', 'pubmed', 'arxiv', 'garuda', 'tavily', 'serper'}
assert ss.resolve_selected_sources('tavily,serper', {}) == {'tavily', 'serper'}
assert ss.resolve_selected_sources('garuda', {}) == {'garuda'}
assert ss.resolve_selected_sources('europepmc', {}) == {'europepmc'}
assert ss.resolve_selected_sources('onesearch', {}) == {'onesearch'}
assert 'garuda' in ss.resolve_selected_sources(None, {'country': 'ID'})
assert ss.classify_source_tier({'source_api': 'Garuda', 'title': 'AI Multimodal'}) == 'T2'
assert ss.classify_source_tier({'source_api': 'Europe PMC', 'title': 'Gene expression'}) == 'T1'
assert ss.classify_source_tier({'source_api': 'OneSearch', 'type': 'journal-article', 'title': 'Studi Kasus'}) == 'T2'
assert vd._is_local_id_repo_url('https://garuda.kemdiktisaintek.go.id/documents/detail/815124') is True
assert vd._is_local_id_repo_url('https://jurnal.muaraedukasi.id/index.php/murakom/article/view/560') is True
assert ss.clean_web_academic_title('[PDF] Analisis Sentimen Pengguna - Eprints Undip') == 'Analisis Sentimen Pengguna'
assert ss.format_authors_apa7('John Smith, Jr.') == 'Smith, J., Jr.'
assert ss.format_authors_vancouver('Johannes Diderik van der Waals') == 'van der Waals JD'
assert ss.format_authors_apa7('Fajar Suryawan, S.T., M.Eng.Sc., Ph.D') == 'Suryawan, F.'
assert ss.format_authors_apa7('Jesan, Jesan') == 'Jesan'
assert ss.format_authors_apa7('MD Kainama') == 'Kainama, M. D.'
assert vd.extract_html_titles('<meta name=\"citation_title\" content=\"Student\'s &amp;amp; Teacher\'s AI\">') == [\"Student's & Teacher's AI\"]
assert vd.extract_html_titles('<title>Repository PNB</title><meta name=\"eprints.title\" content=\"Monitoring Air\">')[0] == 'Monitoring Air'
assert ss._is_public_http_url('https://10.252.252.181/doc.pdf') is False
sec = ss.parse_pdf_sections('BAB 3 METODOLOGI PENELITIAN\nData dikumpulkan dengan survei.\n\nBAB 4 HASIL DAN PEMBAHASAN\nHasil menunjukkan akurasi 95%.\n\nKETERBATASAN\nSampel terbatas pada satu kota.')
assert 'survei' in sec['methodology']
assert '95%' in sec['results']
assert 'terbatas' in sec['limitations']
assert ss.extract_issn('ISSN: 2621-9980 (Online)') == '2621-9980'
assert ss.extract_sinta_from_garuda_html('<a href=\"https://sinta.kemdiktisaintek.go.id/journals/detail?id=5187\"><span class=\"badge-sinta-s2\">S2</span></a>') == 'S2'
assert all(f in ss.CSV_FIELDNAMES for f in ['sinta_rank', 'claim_supported', 'evidence_location', 'limitations'])
assert callable(ss.run_citation_snowballing)
assert callable(ss.download_pdf)
assert callable(ss.extract_pdf_text)
print('ASSERTIONS PASSED')
"
```


### Tes 2: Smoke Test Pencarian Multi-API + Filter Skripsi Indonesia (`search_sources.py`)
1. **Pencarian Jurnal Internasional + Biomedis + Preprint (Mode Hemat Kuota Default)**:
   ```bash
   python3 /home/boyblanco/.gemini/config/skills/academic-research-agent/scripts/search_sources.py \
     --query "CRISPR Cas9 genome editing" \
     --max-per-source 2 \
     --sources openalex,crossref,pubmed,arxiv \
     --outdir /tmp/ara_smoketest
   ```
2. **Append Pencarian Disertasi/Skripsi Institusi Indonesia (`--country ID --type dissertation` dengan `openalex,tavily,serper`)**:
   ```bash
   python3 /home/boyblanco/.gemini/config/skills/academic-research-agent/scripts/search_sources.py \
     --query "machine learning" \
     --country ID --type dissertation \
     --max-per-source 2 \
     --sources openalex,tavily,serper \
     --append --style ieee \
     --outdir /tmp/ara_smoketest
   ```

### Tes 3: Smoke Test Auto-Sync Verifikasi DOI & Repositori (`verify_doi.py --csv`)
```bash
python3 /home/boyblanco/.gemini/config/skills/academic-research-agent/scripts/verify_doi.py \
  --csv /tmp/ara_smoketest/literature.csv \
  --style apa7 \
  --out-md /tmp/ara_smoketest/verification_report.md
```

### Kriteria Lulus (Pass Criteria)
1. **Ketiga File Output Terbentuk & Tersinkronisasi**: `literature.csv`, `references.bib`, dan `references.md` terbentuk tanpa error dan ketiganya memiliki `cite_key`, `source_tier` (`T1`–`T4`), serta `verification_level` (`L0`–`L4`) yang konsisten.
2. **Abstrak PubMed Terambil Penuh**: Record dari `PubMed` memiliki abstrak teks nyata (hasil `efetch.fcgi` XML), bukan string kosong.
3. **Hasil arXiv Tidak Terkunci Frasa Eksak**: Query multi-kata di `arXiv` mengembalikan preprint yang relevan.
4. **Filter Indonesia & Disertasi (`OpenAlex` + `Tavily` + `Serper`) Berfungsi**: Query dengan `--country ID --type dissertation` mengembalikan karya bertipe `dissertation` dari repositori `.ac.id` dengan `source_tier = T3` dan `evidence_type = thesis`.
5. **Promosi Otomatis `L1` -> `L2`/`L3`/`L4`**: Setelah menjalankan `verify_doi.py --csv`, record dengan DOI valid atau URL repositori `.ac.id` valid dan abstrak lengkap naik otomatis ke `L3` atau `L4_ready_for_citation`, sementara DOI fiktif diturunkan ke `L0_not_found`.
