# Buku Panduan Pengguna InBlock

## 1. Setup aplikasi

InBlock versi desktop digunakan pada Windows, dengan Python 3.10 atau lebih
baru dan Google Chrome.

1. Buka PowerShell pada folder proyek InBlock.
2. Pasang dependensi aplikasi:

   ```powershell
   python -m pip install -r .\requirements.txt
   ```

3. Jalankan agent InBlock:

   ```powershell
   python .\apps\desktop-agent\inblock_agent\main.py
   ```

4. Dashboard akan terbuka pada jendela Chrome InBlock. Biarkan proses agent
   tetap berjalan selama menggunakan aplikasi.
5. Sebelum memulai sesi, pilih **Pengaturan AI** pada bagian atas dashboard.
   Pilih penyedia AI, lalu periksa atau isi **URL dasar API** dan **Nama model**.
   Masukkan API key jika diperlukan, kemudian pilih **Simpan & uji koneksi**.

Untuk penyedia cloud, siapkan koneksi internet dan API key dari penyedia
tersebut. Jika menggunakan **Ollama (lokal)**, pasang dan jalankan Ollama, lalu
unduh model yang dipilih. Model bawaan Qwen 2.5 3B dapat diunduh dengan:

```powershell
ollama pull qwen2.5:3b
```

Pada sesi penggunaan berikutnya, jalankan kembali agent dan gunakan dashboard
yang dibuka oleh InBlock.

## 2. Menggunakan halaman produk

Dashboard memiliki tiga halaman: **Persiapan**, **Fokus**, dan **Pemahaman**.
Pilih nama halaman pada navigasi atas atau gunakan tombol **Kembali** dan
**Lanjut** di bagian bawah.

### Persiapan

**Fitur yang tersedia:** pengaturan nama dan durasi sesi, daftar aplikasi dan
situs yang diblokir, penulisan atau unggah materi belajar, serta tombol untuk
memulai sesi.

Gunakan fitur-fitur tersebut untuk menyiapkan sesi:

1. Isi **Nama** dan atur **Durasi fokus** antara 15 dan 120 menit.
2. Pilih **Kelola daftar** untuk menentukan aplikasi dan situs yang ingin
   diblokir:
   - Pada tab **Aplikasi**, pilih sumber **Preset**, **Terpasang**, **Sedang
     berjalan**, atau **Pilih file .exe**. Cari dan pilih aplikasi, lalu tekan
     **Tambahkan pilihan**. Untuk file `.exe`, pilih **Telusuri file .exe**.
   - Pada tab **Situs web**, masukkan domain seperti `instagram.com`, lalu
     tekan **Tambah**.
   - Sebelum sesi dimulai, aktifkan atau nonaktifkan aplikasi dan hapus aturan
     yang tidak diperlukan.
3. Masukkan materi ke kolom **Materi belajar**, atau pilih berkas PDF, TXT, atau
   Markdown dan tekan **Unggah berkas**. Berkas maksimal 10 MB; PDF hasil scan
   tanpa teks yang dapat dibaca belum didukung.
4. Pastikan materi dan sedikitnya satu aturan blokir aktif sudah tersedia.
   Materi yang digunakan untuk kuis dan ringkasan maksimal 30.000 karakter.
5. Tekan **Mulai sesi fokus** untuk memulai.

Pengaturan AI dapat dibuka dari tombol **Pengaturan AI** di bagian atas. Atur
atau uji koneksi sebelum memulai sesi. Saat sesi aktif, aturan blokir yang
sedang digunakan tidak dapat dinonaktifkan atau dihapus.

### Fokus

**Fitur yang tersedia:** timer hitung mundur dan indikator progres, status sesi,
daftar aplikasi dan situs yang dijaga, penghitung gangguan yang diblokir, tombol
untuk menambah aturan blokir, serta Asisten belajar.

Gunakan fitur-fitur tersebut selama sesi:

- Gunakan waktu sesi untuk belajar dari materi yang disiapkan.
- Jika perlu menambah aturan blokir, pilih **Tambah aplikasi atau situs**.
- Untuk bertanya tentang materi, buka **Asisten belajar**, tulis pertanyaan,
  lalu pilih **Tanyakan ke AI**.
- Setelah timer selesai, lanjutkan ke halaman **Pemahaman** untuk mengerjakan
  kuis.

Timer tidak dapat dihentikan dari halaman. Pemblokiran tetap aktif sampai
kuis berhasil diselesaikan.

### Pemahaman

**Fitur yang tersedia:** kuis dari materi belajar, penilaian otomatis dengan
batas lulus 80%, pengulangan kuis, penyelesaian melalui refleksi jika kuis AI
gagal dibuat, ringkasan belajar berisi gambaran umum/poin penting/glosarium,
serta catatan pribadi.

Gunakan fitur-fitur tersebut setelah timer berakhir:

1. Jawab setiap pertanyaan kuis dengan memilih satu pilihan jawaban.
2. Tekan **Kirim jawaban** untuk melihat hasil.
3. Nilai minimal 80% diperlukan untuk menyelesaikan kuis dan membuka blokir.
   Jika belum lulus, tinjau materi lalu pilih **Coba lagi**.
4. Jika kuis tidak dapat dibuat, pilih **Coba buat kuis lagi**. Jika masih
   gagal, ikuti petunjuk di halaman untuk menyelesaikan sesi dengan refleksi
   minimal 30 karakter.
5. Setelah sesi selesai, baca **Ringkasan belajar**. Jika belum tersedia,
   pilih **Buat ringkasan belajar**. Isi **Catatan pribadi** jika ingin
   mencatat pemahaman sendiri.

## 3. Panel lain pada dashboard

### Pengaturan AI

Pilih penyedia AI yang akan digunakan untuk asisten dan kuis. Periksa **URL
dasar API** dan **Nama model**, masukkan API key jika diminta, lalu pilih
**Simpan & uji koneksi** untuk menyimpan sekaligus menguji pengaturan. Pilih
**Simpan konfigurasi** jika hanya ingin menyimpan tanpa menguji koneksi.
OpenRouter memerlukan ID model yang tersedia di OpenRouter; Google Gemini
memerlukan API key; Ollama memerlukan runtime lokal dan model yang sudah
diunduh.

### Kelola daftar blokir

Panel ini dibuka dari **Kelola daftar** pada halaman Persiapan atau **Tambah
aplikasi atau situs** pada halaman Fokus. Gunakan tab **Aplikasi** untuk memilih
aplikasi Windows dan tab **Situs web** untuk menambah domain. Tutup panel
setelah selesai.

### Asisten belajar

Buka panel **Asisten belajar**, masukkan pertanyaan tentang materi yang sedang
digunakan, lalu tekan **Tanyakan ke AI**. Tutup panel dengan tombol × setelah
selesai.

### Riwayat belajar

Pilih **Riwayat** pada bagian atas dashboard untuk melihat sesi yang selesai
beserta ringkasan dan catatan yang tersedia. Buka ringkasan lengkap dari entri
sesi. Pilih **Hapus semua riwayat** jika ingin menghapus daftar riwayat.
