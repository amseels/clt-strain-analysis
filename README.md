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

File mana yang dipakai diatur di profil (lihat di bawah).

## Menjalankan

```
python run_clt.py
```

Kalau ada lebih dari satu profil di `settings/profiles/`, program menanyakan
profil mana yang dipakai (Enter = profil di `config.json`). Lalu:

```
 Profil : default   (settings/profiles/default.json)
 Data   : CLT Data List.xlsx / EDITFRONT
          961 step, 42 rosette, 74 step cyc
 Gambar : CLT.png
 Output : output/default/EDITFRONT
 DPI 300 | 4 proses | prefix 'S'   (settings/config.json)
----------------------------------------------------------------
  1) Preview satu step
  2) Proses semua (Excel + gambar semua step)
  0) Keluar
```

- **Preview satu step**: ketik nomor step (`871`) atau label cyc (`-17P`).
  Ketik `c` untuk daftar semua step yang punya label cyc.
- **Proses semua**: tulis Excel hasil, satu gambar per step di `S_Quiver/`,
  dan salinan step yang kolom cyc-nya terisi di `S_Quiver_cyc/`.

Tanpa menu (opsi hanya berlaku untuk run itu, file JSON tidak diubah):

```
python run_clt.py --step 871
python run_clt.py --all --profile CLT2
python run_clt.py --help
```

## Pengaturan

Semua pengaturan ada di file JSON dan diedit dengan text editor. File yang
belum ada dibuat otomatis dengan nilai default.

**`settings/config.json`**, sama untuk semua spesimen:

| Kunci | Arti |
|---|---|
| `profile` | profil yang dipakai kalau tekan Enter saat ditanya |
| `scale` | mm di gambar per microstrain (0.1151) |
| `strain_ref` | panjang scale bar, microstrain (1000) |
| `margin` | ruang di luar dinding untuk panah panjang, mm |
| `dpi` | resolusi gambar (150 = cepat, 300 = untuk laporan) |
| `head_len`, `head_wid` | ukuran kepala panah, mm |
| `workers` | jumlah proses CPU untuk render; `null` = semua core |

**`settings/profiles/<nama>.json`**, satu per spesimen:

| Kunci | Arti |
|---|---|
| `excel`, `sheet` | file data (relatif ke folder proyek, atau path lengkap) dan nama sheet |
| `image` | foto spesimen untuk background (`""` = tanpa gambar) |
| `tag` | prefix nama file gambar |
| `wall_w`, `wall_h` | ukuran dinding, mm |
| `x_gauge` | posisi kolom gauge, kiri ke kanan, mm |
| `y_gauge` | posisi baris gauge, atas ke bawah, mm |
| `first_strain_col` | kolom Excel gauge pertama (A = 1, AE = 31) |

**Spesimen baru:** salin `settings/profiles/default.json` jadi misalnya
`CLT2.json`, lalu edit isinya. Kalau isinya salah (JSON rusak, file tidak ada,
jumlah kolom kurang), program menampilkan pesan error-nya.

Jumlah rosette = jumlah `x_gauge` x jumlah `y_gauge`. Rosette di sheet dibaca
per kolom gauge: kolom gauge pertama dari atas ke bawah, lalu kolom kedua, dan
seterusnya. Tiap rosette 3 kolom Excel (L, V, R).

## Output

```
output/<profil>/<sheet>/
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
| `clt/settings.py` | Baca pengaturan dan profil dari `settings/` |
| `clt/menu.py` | Menu: pilih profil, preview, proses semua |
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
