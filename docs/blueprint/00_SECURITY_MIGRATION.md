# 🔐 Security Migration — config.json → .env

## ⚠️ Status Sekarang
File `config.json` di root repo **publik di GitHub** dan berisi:
- `secret_key`: `<dihapus dari dokumen 29 Des 2026; nilainya masih ada di riwayat git, anggap bocor>`
- `account_address`: `0xA38084Eaee0AB2CC6385C5512460539aE75Fd28e`

Walaupun ini mungkin wallet testnet, **anggap sudah bocor** — kunci yang sudah pernah di-push ke git publik tidak akan pernah benar-benar aman lagi, bahkan setelah dihapus dari working tree (history git tetap menyimpannya).

---

## 🚨 Langkah Wajib (urutan eksekusi)

### 1. Rotasi Kunci di Hyperliquid
- Buka Hyperliquid → **Generate API Wallet baru** (subaccount API key, bukan main wallet).
- Cabut/disable API key yang lama.
- Catat secret baru, **jangan paste di chat / commit / file plain text**.

### 2. Pindahkan ke `.env`
File `.env.example` sudah dibuat. Salin ke `.env` lalu isi:
```bash
cp .env.example .env
nano .env   # atau editor favoritmu
```

### 3. Hapus `config.json` dari working tree
```bash
git rm config.json
git commit -m "chore: remove plaintext secrets, migrate to .env"
```

### 4. Hapus `config.json` dari git history (penting!)
Pakai `git-filter-repo` (rekomendasi modern, lebih cepat & aman dari `filter-branch`):
```bash
pip install git-filter-repo
git filter-repo --path config.json --invert-paths
git push --force-with-lease origin <branch>
```
> Setelah force-push, semua kolaborator harus re-clone repo. Karena ini repo solo / tim kecil, dampaknya kecil.

### 5. Update kode yang membaca `config.json`
Cari semua reference:
```bash
grep -rn "config.json" .
```
Ganti pola `json.load(open("config.json"))` menjadi:
```python
import os
from dotenv import load_dotenv
load_dotenv()

ACCOUNT_ADDRESS = os.getenv("HYPERLIQUID_ACCOUNT_ADDRESS")
SECRET_KEY      = os.getenv("HYPERLIQUID_SECRET_KEY")
```

Tambahkan `python-dotenv` ke `requirements.txt`:
```
reflex==0.8.27
python-dotenv>=1.0.0
hyperliquid-python-sdk
pandas
pyarrow
plotly
httpx
```

### 6. Verifikasi
```bash
git log --all --full-history -- config.json   # harus kosong setelah filter-repo
grep -rn "<awal kunci lama>" .                          # harus 0 hasil
```

---

## ✅ Aturan Main Selanjutnya
1. **Tidak ada secret di kode.** Semua kunci hanya di `.env` (lokal) atau secret manager (cloud).
2. **`.env` masuk `.gitignore`** (sudah dilakukan). Hanya `.env.example` yang di-commit.
3. **Pisahkan key per environment** — `HYPERLIQUID_NETWORK=TESTNET` saat dev, `MAINNET` hanya saat live.
4. **Untuk Pilar 4 (Execution)**, paper trade WAJIB pakai testnet key. Mainnet key hanya di-load setelah ada konfirmasi user eksplisit di UI.
5. Tambahkan **pre-commit hook** opsional:
   ```bash
   pip install detect-secrets
   detect-secrets scan > .secrets.baseline
   ```
   Pasang hook agar tiap commit dicek otomatis.
