# CLT Strain Analysis

Menghitung regangan utama minimum dari strain gauge rosette (3 gauge: L, V, R)
pada dinding CLT, lalu menggambarnya sebagai panah di atas foto spesimen untuk
setiap step pembebanan. Ini versi Python dari script MATLAB `CLT.m`.

## Program Windows (tanpa install Python)

1. Buka tab **Actions** di halaman GitHub repo ini, pilih run **Build Windows
   exe** paling atas yang berstatus hijau, lalu download artifact
   `CLTStrain-Windows` di bagian bawah. Isinya `CLTStrain.exe`.
2. Taruh `CLTStrain.exe` di folder sendiri, lalu buat folder `data/` di
   sebelahnya (lihat *Menyiapkan data*).
3. Jalankan `CLTStrain.exe`. Saat pertama dibuka, folder `settings/` dibuat
   otomatis di sebelah exe, dan hasil disimpan di `output/`:

```
CLTStrain/
  CLTStrain.exe
  data/        CLT Data List.xlsx
  backgrounds/ (opsional) gambar pengganti background bawaan
  settings/    config.json, profiles/default.json   (dibuat otomatis)
  output/      hasil                                  (dibuat otomatis)
```

Exe dibuat ulang setiap ada push ke GitHub. Bisa juga dibuat sendiri di
Windows dengan `build_windows.bat` (hasilnya `dist/CLTStrain.exe`). Windows
SmartScreen mungkin memberi peringatan karena exe-nya tidak ditandatangani:
klik *More info* lalu *Run anyway*.

## Instalasi (dari source)

Butuh Python 3.10 atau lebih baru.

```
pip install -r requirements.txt
```

## Menyiapkan data

Taruh file di folder `data/` (folder ini tidak ikut ke git):

- `CLT Data List.xlsx`: data pengukuran (sheet EDITFRONT, EDITBACK, ...)
- gambar background ada di `backgrounds/` (CLT.png, S-Shape.png, C-Shape.png).
  Di exe gambar ini sudah ikut di dalamnya. Folder `backgrounds/` di sebelah
  exe hanya perlu dibuat untuk gambar baru atau pengganti dengan nama yang sama

File mana yang dipakai diatur di profil (lihat di bawah).

## Menjalankan

### Aplikasi (GUI)

```
python main.py
```

atau buka `CLTStrain.exe`. Program terdiri dari tujuh tab yang diikuti
berurutan; tombol *Next* di bawah panel kiri pindah ke tab berikutnya.

**1  Data**: cek dulu data yang dibaca.
- Pilih profil spesimen. *Reload* membaca ulang file JSON dan Excel setelah
  diedit, *Open settings folder* membuka folder `settings/`.
- Tabel kanan menampilkan kolom Excel yang dipakai program, dengan huruf
  kolom dan nama di baris 1 (STEP, cyc, comment1, Shear Strength, drift, lalu
  L, V, R tiap rosette). Kalau namanya tidak sesuai, berarti `excel`, `sheet`
  atau `first_strain_col` di profil salah.
- *Rosettes on the wall* menunjukkan rosette mana yang digambar di posisi
  mana (kolom = x gauge, baris = y gauge), dengan kolom Excel-nya.

**2  Plot**: panah regangan utama minimum.
- **Step**: geser slider atau ketik nomor step. *Jump to peak* melompat ke
  peak tertentu. Keyboard: ← → (1 step), Shift + ← → (10 step), PgUp/PgDn
  (peak sebelumnya/berikutnya).
- **Drawing / Colors / Fonts / Export**: isi `config.json` (skala, ukuran
  panah, warna, font, DPI, jumlah proses). Perubahan langsung tersimpan dan
  terlihat di preview.
- Warna diisi RGB 0–255 (`0, 0, 0` = hitam), atau klik kotak warnanya untuk
  memilih. Warna utama (panah, titik, garis, nomor, garis dinding) berlaku di
  semua tab; warna label scale bar defaultnya merah.
- **Export**: *Save this image* menyimpan step yang sedang dibuka ke
  `preview/`. *Process all* menulis Excel dan gambar semua step ke
  `S_Quiver/`, dengan progress bar dan tombol *Cancel*.

**3  Sections**: pembagian dinding untuk equivalent strut (lihat *Perhitungan*).
- Gambar: rosette sebagai titik, garis section putus-putus **tegak lurus**
  strut, dan reference line **sejajar** strut lewat pojok bawah,
  dengan busur sudut θ (= θavg) dan nilainya. Tanpa sumbu dan scale bar.
- Section (area di antara dua garis, termasuk potongan di pojok) dinomori
  sepanjang strut, dengan nomor di kedua ujungnya di luar dinding.
- Pengaturan: emax, lebar section (diukur sepanjang strut), titik awal (x di
  tepi bawah yang dilewati salah satu garis; geser kiri/kanan), seberapa jauh
  garis keluar dari dinding, font nomor section. Terpisah: panjang reference
  line, jari-jari busur θ, font label θ. Berlaku juga untuk tab 4.
- Ukuran gambar menyesuaikan isinya (nomor, reference line, label) supaya
  tidak ada yang terpotong; dinding selalu sama besar, jadi ukuran pixel
  gambar bisa sedikit berbeda antar step.
- *Process all* di tab ini menulis Excel dan gambar section ke `S_Sections/`.

**4  Eq. Strut**: hasil equivalent strut per step.
- Gambar: titik hitam = rosette efektif (memenuhi syarat sudut dan
  emin < emax, dipakai untuk Cy,i), titik putih = yang lain. Titik biru =
  Cy,i tiap section, garis biru putus-putus = central axis (tulisan
  *central axis* horizontal di luar dinding), panah biru = Cy dari pojok
  reference line. Label Cy diletakkan di samping panah di tempat yang tidak
  menutupi titik.
- Pengaturan: warna strut (default biru), warna utama, font label Cy dan
  central axis.
- Panel kiri: θavg, Cy, εm, dan tabel section step itu (jumlah rosette, yang
  efektif m, εi, Cy,i).
- *Process all* di tab ini menulis Excel dan gambar ke `S_EqStrut/`.

**5  Region**: influence region tiap rosette dan lebar strut We,i, Weq.
- Gambar: tiap section dibagi jadi region per rosette (lihat *Perhitungan*).
  Isi biru = region yang dihitung di We,i; garis tepi saja = efektif tapi di
  luar rangkaian itu; arsir = tidak efektif; segitiga biru muda di dinding =
  digambar tapi tidak dihitung.
- Panel kiri: Weq dan tabel section (jumlah rosette, yang efektif, εi, We,i).
- *Process all* di tab ini menulis Excel dan gambar ke `S_Region/`.

**6  Eq. Width**: hasil lebar equivalent strut.
- Panel kiri: tabel perhitungan Weq per section (εi, We,i, εi·We,i), baris
  Σ, dan Weq = Σ(εi·We,i) / Σεi lengkap dengan angkanya. Section tanpa We,i
  (abu-abu) tidak ikut.
- Gambar: pita strut selebar Weq, diukur searah Cy (tegak lurus central axis)
  dan berpusat di central axis, dengan panah Weq dan Cy, reference line dan θ.
- *Process all* di tab ini menulis Excel dan gambar ke `S_EqWidth/`.

**7  Shear Res.**: shear resistance dinding, Vc = Weq · cos θ · σm · t (Eq. 20).
- Panel kiri: perhitungan Vc step itu lengkap dengan angkanya, dan
  perbandingannya dengan shear terukur.
- Pengaturan: tebal dinding t (default 47.5 mm) dan kurva tegangan–regangan
  (Fig. 13) sebagai tabel titik εm (µε) – σm (MPa). Copy dua kolom dari
  Excel lalu tekan *Paste*, atau isi manual (*Add*). Selama kurva kosong, Vc
  tidak dihitung.
- Gambar: kurva tegangan–regangan dengan titik εm → σm step itu, dan Vc (bertanda sama
  dengan shear terukur) dibanding shear terukur untuk semua step.
- *Write Excel* menulis Excel (kolom `strut_angle_deg`, `sigma_m_MPa`,
  `Vc_kN` di sheet `strut`); *Save this image* menyimpan grafiknya.

Step yang dipilih sama di semua tab. Preview memakai
pengaturan yang sama dengan gambar hasil, jadi yang terlihat sama dengan yang
disimpan (resolusinya saja yang berbeda).

### Menu teks (tanpa GUI)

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

Pengaturan ada di file JSON di folder `settings/`. File yang belum ada dibuat
otomatis dengan nilai default.

**`settings/config.json`**, sama untuk semua spesimen. Bisa diedit lewat
aplikasi (panel pengaturan di tiap tab) atau dengan text editor:

| Kunci | Arti |
|---|---|
| `profile` | profil yang dibuka saat program mulai (aplikasi menyimpan pilihan terakhir) |
| `scale` | mm di gambar per microstrain (0.1151) |
| `strain_ref` | panjang scale bar, microstrain (1000) |
| `margin` | ruang di luar dinding untuk panah panjang, mm |
| `dpi` | resolusi gambar (150 = cepat, 300 = untuk laporan) |
| `head_len`, `head_wid` | ukuran kepala panah, mm |
| `workers` | jumlah proses CPU untuk render; `null` (0 di aplikasi) = semua core |
| `fonts` | daftar jenis font; yang pertama terinstal dipakai |
| `font_title` | ukuran font judul |
| `font_axis_label` | ukuran font "Width (mm)" dan "Height (mm)" |
| `font_tick` | ukuran font angka di sumbu |
| `font_scale_bar` | ukuran font label scale bar (1000 µε) |
| `emax` | θavg: hanya rosette dengan emin < emax yang ikut, µε (0 = hanya yang tertekan) |
| `strip_width` | Sections: lebar section, diukur sepanjang strut, mm |
| `strip_start` | Sections: x di tepi bawah yang dilewati salah satu garis, mm |
| `strip_over` | Sections: panjang garis yang keluar dari dinding, mm |
| `font_strip` | Sections: ukuran font nomor section |
| `ref_len` | Sections: panjang reference line keluar dari pojok, mm |
| `theta_arc` | Sections: jari-jari busur sudut θ, mm |
| `font_theta` | Sections: ukuran font label θ |
| `font_strut` | Eq. Strut: ukuran font label Cy dan central axis |
| `color_main` | RGB 0–255: panah, titik, garis, nomor, garis dinding (default `[0, 0, 0]`) |
| `color_strut` | RGB: Cy,i, central axis, Cy (default `[31, 95, 168]`) |
| `color_scale` | RGB: label scale bar (default `[255, 0, 0]`) |
| `thickness` | Shear Res.: tebal dinding t, mm (default 47.5) |
| `prism_curve` | Shear Res.: kurva tegangan–regangan `[[εm µε, σm MPa], ...]` (default kosong) |

**`settings/profiles/<nama>.json`**, satu per spesimen. Diedit dengan text
editor, lalu tekan *Reload* di aplikasi:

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
                               (per rosette), strut (per step: θavg, Cy, εm, Weq, σm, Vc)
                               dan sections (per step dan section: εi, Cy,i, We,i)
  S_Quiver/S_0001.png ...      semua step (tab Plot / menu teks)
  S_Quiver_cyc/S_0871_-17P.png step yang punya label cyc
  S_Sections/, S_Sections_cyc/ sama, dengan garis section dan sudut θ (tab Sections)
  S_EqStrut/, S_EqStrut_cyc/   sama, dengan Cy,i, central axis dan Cy (tab Eq. Strut)
  S_Region/, S_Region_cyc/     sama, dengan influence region (tab Region)
  S_EqWidth/, S_EqWidth_cyc/   sama, dengan pita strut selebar Weq (tab Eq. Width)
  preview/                     hasil Save this image / menu Preview
```

## Judul gambar

Judul diambil dari kolom `comment1`. Baris yang comment1-nya terisi adalah peak,
misalnya `+1/25_2` artinya +1/25 rad = +4.0%, siklus ke-2:

| Baris | Judul |
|---|---|
| setelah segmen sebelumnya sampai sebelum peak | `+4.0% (2) Load` |
| baris peak | `+4.0% (2) Peak` |
| setelah peak sampai baris dengan cyc `E` (ikut) | `+4.0% (2) Unload` |

Nilai minus ditulis dengan en dash (`–4.0%`). Kalau nilai di comment berbeda
lebih dari 0.3% dari drift terukur di baris peak (contoh: `+1/13.1_1` = 7.6%,
terukur 7.0%), yang dipakai drift terukur dan program menampilkan catatan.
Label ini juga ditulis di kolom `Label` pada Excel hasil.

## Struktur kode

| File | Isi |
|---|---|
| `clt/core.py` | Baca sheet, hitung regangan utama dan θavg (tanpa plot, tanpa tulis file) |
| `clt/shear.py` | Shear resistance Vc (Eq. 20), σm dari kurva tegangan–regangan (tanpa plot) |
| `clt/sections.py` | Geometri section dan reference line, influence region, hitung εi, Cy,i, Cy, εm, We,i, Weq (tanpa plot) |
| `clt/plot.py` | Gambar satu step: layout dinding, koordinat gauge, panah, scale bar, garis strip |
| `clt/output.py` | Tulis Excel, render semua gambar (paralel), salin step cyc |
| `clt/settings.py` | Baca pengaturan dan profil dari `settings/` |
| `clt/session.py` | Profil yang sedang dibuka beserta datanya (dipakai GUI dan menu) |
| `clt/gui.py` | Aplikasi desktop (PySide6): tab Data, Plot, Sections, Eq. Strut, Region, Eq. Width, Shear Res. |
| `clt/menu.py` | Menu teks: pilih profil, preview, proses semua |
| `main.py` | Entry point aplikasi (juga yang dijadikan exe) |
| `run_clt.py` | Entry point menu teks, atau mode tanpa menu kalau diberi opsi |
| `CLTStrain.spec`, `build_windows.bat` | Resep PyInstaller untuk membuat `CLTStrain.exe` |
| `.github/workflows/build.yml` | GitHub Actions: build exe Windows setiap push |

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

### Sudut strut utama (θavg) per step

Dihitung dari `theta_min_deg` (0–180°) dan kolom Shear Strength (kolom F).
Hanya rosette dengan emin < emax (batas yang diisi di tab Sections, kunci
`emax` di `config.json`) yang strut-nya condong searah gaya geser yang ikut:

```
emin < emax    (emax = 0: hanya titik yang tertekan)
shear > 0  ->  rosette dengan theta_min 90..180 deg (kuadran 2, turun ke kanan)
shear < 0  ->  rosette dengan theta_min  0..90 deg  (kuadran 1, naik ke kanan)

theta_avg = sum(emin * theta_min) / sum(emin)      atas rosette yang ikut
theta_sec = theta_avg + 90  jika theta_avg < 90    arah garis section,
          = theta_avg - 90  selain itu             tegak lurus strut
```

Rosette yang ikut di sini disebut **efektif**.

Di EDITFRONT (tampak depan), saat |shear| > 20 kN sekitar 90% strut condong
seperti ini, jadi rata-ratanya mewakili strut utama (37–39 dari 42 rosette di
peak). Step dengan shear 0 tidak punya θavg dan tidak diberi section.
Hasilnya ada di sheet `strut` (juga jumlah rosette yang dipakai dan nilai
emax-nya).

### Section, Cy dan εm (equivalent diagonal strut)

Mengikuti paper (Fig. 11, persamaan 16 dan 18):

- Dinding dipotong garis section tegak lurus strut (theta_sec), `strip_width`
  mm satu sama lain diukur sepanjang strut; salah satu garis lewat
  (`strip_start`, 0).
- Reference line sejajar strut, lewat pojok kiri bawah kalau strut turun ke
  kanan (shear > 0), pojok kanan bawah kalau strut naik ke kanan (shear < 0).
  y_j = jarak rosette j dari reference line.

```
eps_i = rata-rata emin semua rosette di section i
Cy_i  = sum(eps_j * y_j) / sum(eps_j)    hanya rosette efektif di section i (m buah)
Cy    = sum(eps_i * Cy_i) / sum(eps_i)   section yang punya Cy_i
eps_m = sum(eps_i) / n                   n = section yang berisi rosette
```

Section tanpa rosette tidak ikut. Hasil per step di sheet `strut`, per section
di sheet `sections`.

### Influence region, We,i dan Weq (Fig. 12)

- Sepanjang section i (arah garis putus-putus, diukur sebagai y dari reference
  line), tiap rosette punya region sampai titik tengah ke rosette sebelahnya.
  Batasnya tegak lurus garis putus-putus.
- Region paling ujung sampai dinding, diambil di titik garis tengah section
  kena dinding. Segitiga kecil antara titik itu dan dinding yang miring
  digambar, tapi tidak dihitung.
- We,i = panjang rangkaian region rosette efektif yang tidak terputus. Rosette
  tidak efektif memutus rangkaian; kalau ada lebih dari satu rangkaian, yang
  terpanjang yang dipakai.

```
Weq = sum(eps_i * We_i) / sum(eps_i)     section yang punya We_i
```

Di tab Eq. Width, strut digambar sebagai pita selebar Weq (searah Cy) dengan
central axis di tengahnya.

### Shear resistance Vc (Eq. 20)

```
Vc = Weq * cos(theta) * sigma_m * t      (N; dibagi 1000 jadi kN)
```

- theta = sudut strut dari horizontal: θavg kalau ≤ 90°, selain itu 180° − θavg.
- sigma_m = tegangan di |εm| dari kurva tegangan–regangan (garis lurus antar titik, mulai
  dari 0). Lewat titik terakhir kurva: tidak ada nilai.
- t = tebal dinding (`thickness`).
