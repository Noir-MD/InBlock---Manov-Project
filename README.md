# InBlock

## Menjalankan aplikasi Windows
InBlock memiliki agent lokal untuk memantau proses aplikasi, mengelola daftar
blokir, menjalankan sesi fokus, dan menjaga situs pada jendela Chrome khusus.
Tab yang membuka situs terblokir akan ditutup, sementara Chrome tetap terbuka.
Gunakan Windows, Python 3.10+, dan Google Chrome.

Pasang dependensi runtime lalu jalankan agent dari PowerShell:

```powershell
python -m pip install -r .\requirements.txt
python .\inblock_server.py
```

Untuk menjalankan pengujian, pasang dependensi pengembangan dengan
`python -m pip install -r .\requirements-dev.txt`.

Jika memakai instalasi Anaconda seperti pada komputer pengembangan:

```powershell
& "$env:USERPROFILE\anaconda3\python.exe" .\inblock_server.py
```

Agent membuka aplikasi dalam profil Chrome khusus. Pilih **Kelola daftar** untuk
menambahkan aplikasi dari preset, daftar aplikasi terpasang Windows, proses yang
sedang berjalan, atau dialog pilih file `.exe`, serta mengelola domain situs.
Daftar aplikasi terpasang berasal dari entri registry Windows yang memiliki
file `.exe` terdaftar; aplikasi portabel dapat dipilih lewat dialog file.
Selama sesi dan kuis, aplikasi yang
terpilih ditutup oleh pemantau proses; daftar hanya dapat ditambah. Timer tidak
bisa dihentikan dari UI, dan pemblokiran baru berhenti setelah kuis mencapai
skor minimal 80%.

Daftar blokir dan sesi tersimpan lokal di `%APPDATA%\InBlock` (atau
`%LOCALAPPDATA%\InBlock` sebagai fallback), sehingga agent melanjutkan sesi
yang belum selesai setelah dijalankan ulang. Jalankan pengujian unit dengan:

```powershell
python -m pytest .\tests
```

## Batasan saat ini
- Pemantauan situs hanya berlaku di jendela Chrome InBlock; browser lain dan
  jendela Chrome biasa tidak dipantau.
- Pengguna masih dapat mematikan agent atau menjalankan aplikasi dengan hak
  administrator yang lebih tinggi. Ini bukan mekanisme anti-tamper.
- Kuis masih berupa prototipe lokal sederhana dan ringkasan menampilkan materi
  sesi; AI, akun, unggah berkas materi,
  sinkronisasi cloud, riwayat, serta dukungan Android/iOS belum tersedia.
- Hanya Windows yang didukung untuk agent desktop.

## Dokumen proyek
- [Rencana MVP](./InBlock-MVP.md)
- [Daftar tugas](./InBlock-Todo-List.md)
