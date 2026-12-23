# CLT Strain Analysis

Menghitung regangan utama minimum dari strain gauge rosette (3 gauge: L, V, R)
pada dinding CLT, lalu menggambarnya sebagai panah di atas foto spesimen untuk
setiap step pembebanan. Ini versi Python dari script MATLAB `CLT.m`.

## Instalasi

Butuh Python 3.9 atau lebih baru.

```
pip install -r requirements.txt
```

## Menyiapkan data

Taruh file di folder `data/` (folder ini tidak ikut ke git):

- `CLT Data List.xlsx`: data pengukuran (sheet EDITFRONT, EDITBACK, ...)
- `CLT.png`: foto spesimen untuk background (opsional)

Kalau di `data/` hanya ada satu file Excel, file itu dan sheet `EDITFRONT`
langsung dipilih otomatis saat program dibuka.

## Menjalankan

```
python run_clt.py
```

Menu yang muncul:

```
 File   : CLT Data List.xlsx
 Sheet  : EDITFRONT  (961 step)
 Gambar : CLT.png
 Output : output/EDITFRONT
 DPI 300 | 4 proses | prefix 'S'
------------------------------------------------------------
  1) Pilih file Excel
  2) Pilih sheet
  3) Pilih gambar background
  4) Info data
  5) Preview satu step
  6) Simpan hasil ke Excel
  7) Render semua step (+ salin step cyc)
  8) Jalankan semua (Excel + render)
  9) Pengaturan
  0) Keluar
```

- **Preview satu step**: ketik nomor step (`871`) atau label cyc (`-17P`).
  Ketik `c` untuk daftar semua step yang punya label cyc.
- **Render semua step**: satu gambar per step di `S_Quiver/`. Step yang kolom
  cyc-nya terisi juga disalin ke `S_Quiver_cyc/`.
- **Pengaturan**: prefix nama file, DPI (150 = cepat, 300 = untuk laporan),
  jumlah proses CPU, margin di luar dinding.

Tanpa menu (misalnya untuk script lain):

```
python run_clt.py --step 871
python run_clt.py --all --sheet EDITFRONT --image data/CLT.png
python run_clt.py --help
```

## Output

```
output/<sheet>/
  CLT Results <sheet>.xlsx     emin, theta_deg, theta_min_deg, theta_opp_deg, eminx, eminy
  S_Quiver/S_0001.png ...      semua step
  S_Quiver_cyc/S_0871_-17P.png step yang punya label cyc
  preview/                     hasil menu Preview
```

## Struktur kode

| File | Isi |
|---|---|
| `clt/core.py` | Baca sheet dan hitung regangan utama (tanpa plot, tanpa tulis file) |
| `clt/plot.py` | Gambar satu step: layout dinding, koordinat gauge, panah, scale bar |
| `clt/output.py` | Tulis Excel, render semua gambar (paralel), salin step cyc |
| `clt/menu.py` | Menu interaktif |
| `run_clt.py` | Entry point: menu, atau mode tanpa menu kalau diberi opsi |

## Perhitungan

Per rosette, dengan Ea = L, Eb = V, Ec = R (microstrain), dan gauge L di 45°
dari sumbu x:

```
gamma_xy  = 2*Eb - Ea - Ec
emin      = (Ea+Ec)/2 - sqrt(((Ea-Ec)/2)^2 + (gamma_xy/2)^2)
phi0      = 0.5 * atan(gamma_xy / (Ea-Ec))        diukur dari gauge L, -45..+45 deg
theta_min = phi0 + 90 + 45   jika Ea > Ec         phi0 = arah emax, +90 ke emin
          = phi0 + 45        selain itu           phi0 = arah emin
theta_opp = theta_min + 180                       ujung panah yang lain
```

Tambahan +45 memindahkan acuan sudut dari gauge L ke sumbu x. Ini berlaku
karena urutan L (45°) -> V (90°) -> R (135°) berputar berlawanan jarum jam
dilihat dari depan.

Catatan: untuk sel dengan Ea = Ec (47 sel di EDITFRONT), aturan `Ea > Ec`
(sama dengan MATLAB) membuat panah menunjuk ke arah emax. Mengganti ke
`Ea >= Ec` di `clt/core.py` membuat sel-sel itu menunjuk ke emin. Panah di
sel-sel ini pendek (median 3 mm), jadi gambarnya hampir tidak berubah; yang
berubah adalah angka `theta_min_deg` di Excel.

## Pengaturan gambar

Di `clt/plot.py` (`Layout`):

- `scale = 0.1151` mm per microstrain: dipakai sama untuk semua spesimen
- `strain_ref = 1000`: panjang scale bar (microstrain)
- `margin = 300` mm: ruang di luar dinding untuk panah yang panjang
- `x_gauge`, `y_gauge`: koordinat gauge (mm), tampak depan
