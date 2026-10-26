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
teksnya digunakan sebagai materi sesi. Atur URL dasar, nama model, dan API key
(bila diperlukan) pada panel **Model AI untuk kuis** yang terlihat di awal
persiapan sesi. Pilih preset OpenAI-compatible atau Ollama, atau **Provider /
model sendiri** untuk memasukkan URL API dan nama model. Aplikasi memakai API
kompatibel OpenAI Chat Completions; HTTP hanya diizinkan untuk server lokal
seperti Ollama. API key disimpan terenkripsi dengan Windows DPAPI dan tidak
dikirim kembali ke browser. Setelah timer selesai, materi dikirim ke penyedia API
yang dipilih untuk membuat kuis; tidak ada pertanyaan pilihan ganda statis sebagai
cadangan. Jika AI tidak tersedia, pengguna dapat mencoba lagi atau menyelesaikan
sesi dengan menulis refleksi minimal 30 karakter. Ukuran berkas dibatasi 10 MB.
PDF hasil scan tanpa lapisan teks belum didukung.

Integrasi AI dipisahkan ke `services/api/app/modules/ai/` untuk konfigurasi,
provider, prompt berversi, pipeline kuis, ekstraksi/chunking, validasi evidence,
dan guardrails. UI web berada di `apps/web/src/`; agent berada di
`apps/desktop-agent/inblock_agent/` dan dipisah ke modul blocker, session,
server, dan webguard. `inblock_server.py`, `inblock_core.py`, dan
`inblock_url_guard.py` di root adalah shim kompatibilitas untuk pemanggilan lama.
API saat ini tetap dijalankan oleh server lokal; service tutor, database/cloud,
embeddings, dan histori dari schema belum menjadi bagian aplikasi desktop ini.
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
- AI digunakan untuk membuat kuis dari materi melalui endpoint kompatibel
  OpenAI yang dikonfigurasi pengguna; tutor AI, akun, sinkronisasi cloud,
  riwayat, serta dukungan Android/iOS belum tersedia.
- Hanya Windows yang didukung untuk agent desktop.

## Dokumen proyek
- [Rencana MVP](./docs/InBlock-MVP.md)
- [Daftar tugas](./docs/InBlock-Todo-List.md)
- [Skema pengembangan](./docs/InBlock-Development-Schema.md)
