# InBlock

## Menjalankan aplikasi Windows
InBlock memiliki agent lokal untuk memantau proses aplikasi, mengelola daftar
blokir, menjalankan sesi fokus, dan menjaga situs pada jendela Chrome khusus.
Tab yang membuka situs terblokir akan ditutup, sementara Chrome tetap terbuka.
Gunakan Windows, Python 3.10+, dan Google Chrome.

Pasang dependensi runtime lalu jalankan agent dari PowerShell:

```powershell
python -m pip install -r .\requirements.txt
python .\apps\desktop-agent\inblock_agent\main.py
```

Untuk menjalankan pengujian, pasang dependensi pengembangan dengan
`python -m pip install -r .\requirements-dev.txt`.

### Membuat aplikasi `.exe`

Di Windows, pasang dependensi build lalu jalankan PyInstaller dari folder proyek:

```powershell
python -m pip install -r .\requirements-build.txt
python -m PyInstaller --clean --noconfirm .\inblock.spec
```

Executable mandiri akan dibuat di `dist\InBlock.exe`. Saat dibuka, aplikasi
menjalankan agent tanpa jendela konsol dan membuka tampilan InBlock di jendela
aplikasi Chrome terkelola (tanpa tab dan bilah alamat browser). Google Chrome
harus sudah terpasang di komputer tujuan. Build menonaktifkan UPX dan memuat
modul AI saat fitur AI pertama kali digunakan agar startup lebih cepat; ukuran
berkas `.exe` dapat berbeda dari build sebelumnya. Setelah sesi belajar berhasil
diselesaikan, pilih **Selesai dan keluar dari InBlock** untuk menutup aplikasi;
menutup jendela InBlock juga menghentikan agent. Data pengguna tetap disimpan di
`%APPDATA%\InBlock` dan tidak dimasukkan ke executable.

### Mengunduh aplikasi `.exe`

Unduh `InBlock.exe` dari halaman [GitHub Releases](https://github.com/Noir-MD/InBlock---Manov-Project/releases/latest).
Setiap push tag versi dengan format `v*` (misalnya `v1.0.0`) otomatis
membangun executable Windows dan menerbitkannya sebagai aset release. Untuk
menerbitkan versi baru, buat dan push tag setelah perubahan siap dirilis:

```powershell
git tag v1.0.0
git push origin v1.0.0
```

Jika memakai instalasi Anaconda seperti pada komputer pengembangan:

```powershell
& "$env:USERPROFILE\anaconda3\python.exe" .\apps\desktop-agent\inblock_agent\main.py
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
yang belum selesai setelah dijalankan ulang. Unggah materi PDF, TXT, atau
Markdown dari panel persiapan; berkas disimpan lokal di folder `materials` dan
teksnya digunakan sebagai materi sesi. Asisten belajar di panel pemahaman dapat
menjawab pertanyaan dan pertanyaan lanjutan berdasarkan materi tersebut,
menampilkan kutipan sumber, analogi sederhana, serta memberi tahu jika jawabannya
tidak ditemukan di materi. Percakapan disimpan di browser lokal dan dihapus saat
materi diganti. Atur URL dasar, nama model, dan API key (bila diperlukan) pada
panel **Model AI untuk belajar** yang terlihat di awal
persiapan sesi. Pilih preset OpenAI-compatible, Google Gemini, OpenRouter,
Ollama, atau **Provider / model sendiri** untuk memasukkan URL API dan nama
model. Untuk OpenRouter,
request memakai tepat ID model di kolom **Nama model** (preset awal Gemma gratis
dan dapat diganti dengan ID model OpenRouter lain). Aplikasi memakai API
kompatibel OpenAI Chat Completions; HTTP hanya diizinkan untuk server lokal
seperti Ollama. Preset Ollama memakai Qwen 2.5 3B agar lebih ringan; runtime
Ollama harus terpasang dan model perlu diunduh terlebih dahulu
(`ollama pull qwen2.5:3b`). Respons Ollama lokal dapat memerlukan beberapa menit;
InBlock memberi waktu hingga lima menit untuk satu permintaan model.
Preset Google Gemini mengisi endpoint dan model otomatis; pengguna hanya perlu
mengisi API key Google AI Studio. Penggunaan Gemini mengikuti kuota dan
ketersediaan model pada akun Google tersebut.
API key disimpan terenkripsi dengan Windows DPAPI dan tidak dikirim kembali ke browser.
Materi dan pertanyaan dikirim ke penyedia API yang
dipilih saat bertanya; setelah timer selesai materi juga dikirim untuk membuat
kuis. Tidak ada pertanyaan pilihan ganda statis sebagai cadangan. Jika AI tidak
tersedia, pengguna dapat mencoba lagi atau menyelesaikan sesi dengan menulis
refleksi minimal 30 karakter. Ukuran berkas dibatasi 10 MB. PDF hasil scan tanpa
lapisan teks belum didukung.

Integrasi AI dipisahkan ke `services/api/app/modules/ai/` untuk konfigurasi,
provider, prompt berversi, pipeline kuis, ekstraksi/chunking, validasi evidence,
dan guardrails. UI web berada di `apps/web/src/`; agent berada di
`apps/desktop-agent/inblock_agent/` dan dipisah ke modul blocker, session,
server, dan webguard. `inblock_server.py`, `inblock_core.py`, dan
`inblock_url_guard.py` di root adalah shim kompatibilitas untuk pemanggilan lama.
API saat ini tetap dijalankan oleh server lokal; database/cloud, embeddings, dan
riwayat terpusat dari schema belum menjadi bagian aplikasi desktop ini.
Client HTTP web ada di `apps/web/src/services/agentClient.js`, sementara state
sesi browser berada di `apps/web/src/state/sessionStore.js`.

Jalankan pengujian unit dengan:

```powershell
python -m pytest
```

## Batasan saat ini
- Pemantauan situs hanya berlaku di jendela Chrome InBlock; browser lain dan
  jendela Chrome biasa tidak dipantau.
- Pengguna masih dapat mematikan agent atau menjalankan aplikasi dengan hak
  administrator yang lebih tinggi. Ini bukan mekanisme anti-tamper.
- Asisten belajar dan kuis AI menggunakan endpoint kompatibel OpenAI yang
  dikonfigurasi pengguna; akun, sinkronisasi cloud, riwayat terpusat, serta
  dukungan Android/iOS belum tersedia.
- Hanya Windows yang didukung untuk agent desktop.

## Dokumen proyek
- [Rencana MVP](./docs/InBlock-MVP.md)
- [Daftar tugas](./docs/InBlock-Todo-List.md)
- [Skema pengembangan](./docs/InBlock-Development-Schema.md)
