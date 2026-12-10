---
name: antigravity-updater
description: >
  Panduan dan runbook teknis untuk memperbarui Antigravity IDE dan Antigravity 2.0 Standalone
  dari paket tarball (Antigravity IDE.tar.gz dan Antigravity.tar.gz) di Linux.
  Gunakan saat pengguna meminta update, install ulang, atau memperbaiki instalasi Antigravity.
---

# Antigravity Linux Updater Runbook

Gunakan runbook ini saat memperbarui Antigravity IDE atau Antigravity Standalone dari file tarball (`.tar.gz`).

## 1. Prinsip Utama & Aturan Keamanan

1. **Selalu Ekstrak di Linux Native Path**: Jangan pernah mengekstrak tarball di dalam `/mnt/windows/...` atau mount non-POSIX. Selalu ekstrak ke folder sementara di `/tmp/` (misal `/tmp/antigravity_update/`).
2. **Wajib SUID Sandbox**: File `chrome-sandbox` WAJIB diberi izin `chown root:root` dan `chmod 4755` (`-rwsr-xr-x`). Jika tidak, aplikasi akan crash seketika karena kegagalan sandbox Electron.
3. **Atomic Swap untuk Proses Aktif**: Jika aplikasi (terutama Standalone atau Language Server) sedang berjalan, gunakan pola `mv` (atomic rename) untuk menukar direktori daripada langsung menghapus via `rm -rf` saat proses sedang membaca library.
4. **Verifikasi Setelah Update**: Selalu lakukan cek checksum (`md5sum`), cek izin file (`ls -l`), dan uji jalankan `--version` sebelum menyatakan update selesai.

---

## 2. Prosedur: Antigravity IDE

- **Sumber**: File `Antigravity IDE.tar.gz` (folder hasil ekstrak: `Antigravity IDE/`)
- **Target Folder**: `/usr/share/antigravity-ide`
- **Symlink**: `/usr/bin/antigravity-ide` -> `/usr/share/antigravity-ide/bin/antigravity-ide`

### Langkah Eksekusi:
```bash
# 1. Ekstrak ke /tmp
mkdir -p /tmp/antigravity_ide_update
tar -xzf "<path_ke_tarball>/Antigravity IDE.tar.gz" -C /tmp/antigravity_ide_update

# 2. Timpa direktori instalasi
sudo rm -rf /usr/share/antigravity-ide
sudo cp -r "/tmp/antigravity_ide_update/Antigravity IDE" /usr/share/antigravity-ide

# 3. Izin SUID & Executable
sudo chown root:root /usr/share/antigravity-ide/chrome-sandbox
sudo chmod 4755 /usr/share/antigravity-ide/chrome-sandbox
sudo chmod +x /usr/share/antigravity-ide/antigravity-ide /usr/share/antigravity-ide/bin/antigravity-ide

# 4. Symlink binary
sudo ln -sf /usr/share/antigravity-ide/bin/antigravity-ide /usr/bin/antigravity-ide

# 5. Bersihkan direktori temporary
rm -rf /tmp/antigravity_ide_update
```

---

## 3. Prosedur: Antigravity 2.0 Standalone (Non-IDE)

- **Sumber**: File `Antigravity.tar.gz` (folder hasil ekstrak: `Antigravity-x64/`)
- **Target Folder**: `/usr/share/antigravity`
- **Symlink**: `/usr/bin/antigravity` -> `/usr/share/antigravity/antigravity`

### Langkah Eksekusi (Atomic Swap):
```bash
# 1. Ekstrak ke /tmp
mkdir -p /tmp/antigravity_standalone_update
tar -xzf "<path_ke_tarball>/Antigravity.tar.gz" -C /tmp/antigravity_standalone_update

# 2. Siapkan folder staging & set izin lengkap
sudo rm -rf /usr/share/antigravity_new
sudo cp -r /tmp/antigravity_standalone_update/Antigravity-x64 /usr/share/antigravity_new
sudo chown -R root:root /usr/share/antigravity_new
sudo chown root:root /usr/share/antigravity_new/chrome-sandbox
sudo chmod 4755 /usr/share/antigravity_new/chrome-sandbox
sudo chmod +x /usr/share/antigravity_new/antigravity

# 3. Atomic Swap (Aman untuk sesi aktif)
sudo mv /usr/share/antigravity /usr/share/antigravity_old
sudo mv /usr/share/antigravity_new /usr/share/antigravity
sudo ln -sf /usr/share/antigravity/antigravity /usr/bin/antigravity
sudo rm -rf /usr/share/antigravity_old

# 4. Bersihkan direktori temporary
rm -rf /tmp/antigravity_standalone_update
```

---

## 4. Verifikasi Checklist

1. **Cek SUID bit**:
   ```bash
   ls -l /usr/share/antigravity*/chrome-sandbox
   # Output harus: -rwsr-xr-x 1 root root ...
   ```
2. **Cek Symlink**:
   ```bash
   ls -l /usr/bin/antigravity*
   ```
3. **Uji Eksekusi**:
   ```bash
   antigravity-ide --version
   ```
