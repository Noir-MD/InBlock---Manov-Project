# InBlock: Schema Pengembangan Aplikasi

Dokumen ini berisi arsitektur, struktur repositori, desain kasar, dan skema fitur (terutama **App Blocker berbasis Python** dan **Daftar Blokir yang bisa ditambah**) untuk InBlock. Disusun dari `InBlock-MVP.md`, `InBlock-Todo-List.md`, dan `README.md` yang sudah ada.

---

## 1. Keputusan Arah

Karena pemblokir memakai **skrip Python yang menutup proses aplikasi**, target platform pertama adalah **desktop (Windows)**, melanjutkan prototipe `inblock_server.py` yang sudah ada. Android/iOS menjadi jalur lanjutan karena membutuhkan mekanisme native (Accessibility Service / Screen Time API), bukan Python.

| Jalur | Platform | Teknologi blokir | Status |
|---|---|---|---|
| **A (utama)** | Windows | Python agent + `psutil` | Dikerjakan sekarang |
| B (lanjutan) | Android | Kotlin Accessibility Service | Setelah jalur A tervalidasi |
| C (opsional) | iOS | Screen Time / FamilyControls | Ditunda |

Logika yang dipakai bersama semua jalur: **state machine sesi, bank soal kuis, ambang 80%, ringkasan**.

---

## 2. Arsitektur

**Pola:** monorepo, *local agent* untuk hal yang menyentuh sistem operasi, *cloud API* untuk akun, AI, dan penyimpanan.

```
┌────────────────────┐   HTTP 127.0.0.1:8765   ┌────────────────────────────┐
│      Web UI        │ ──────────────────────▶ │   Desktop Agent (Python)   │
│ setup · timer ·    │ ◀────── SSE events ──── │  ┌──────────────────────┐  │
│ daftar blokir ·    │                         │  │ Session Manager      │  │
│ kuis · ringkasan   │                         │  │ BlockList Store      │  │
└─────────┬──────────┘                         │  │ Process Watcher      │  │
          │ HTTPS (JWT)                        │  │ Web Guard (Chrome)   │  │
          ▼                                    │  │ Overlay / Notifier   │  │
┌────────────────────┐                         │  └──────────────────────┘  │
│  Cloud API         │                         └────────────────────────────┘
│  (FastAPI)         │                                      │
│  auth · materials  │                                      ▼
│  ai · quizzes ·    │                         blocklist.json · session.json
│  summaries         │                         (disimpan lokal, dibuat atomik)
└─────────┬──────────┘
          ▼
   PostgreSQL + Storage
```

**Prinsip desain**

1. **Pemblokiran berjalan lokal dan tidak bergantung internet.** Agent tetap memblokir walau API cloud mati.
2. **Kuis dibuat di awal sesi** dan di-cache di perangkat, sehingga kuis pembuka kunci tetap tersedia saat offline.
3. **Satu state machine untuk semua fitur:**

```
IDLE ──start──▶ ACTIVE ──timer habis──▶ QUIZ ──skor ≥ 80%──▶ UNLOCKED ──▶ IDLE
                                         │  ▲
                                   gagal │  │ coba lagi
                                         ▼  │
                                        REVIEW
```

   Blocker **aktif sepanjang ACTIVE, QUIZ, dan REVIEW**, dan baru berhenti saat UNLOCKED. Ini sama dengan perilaku prototipe saat ini (guard tetap hidup selama kuis diulang).
4. **Daftar blokir hanya bisa bertambah saat sesi berjalan**, tidak bisa berkurang (lihat bagian 5).

---

## 3. Struktur Repositori

```
inblock/
├─ apps/
│  ├─ web/                            # UI (dikembangkan dari index.html prototipe)
│  │  ├─ src/
│  │  │  ├─ pages/                    # Setup, Focus, Quiz, Summary, Dashboard
│  │  │  ├─ components/               # BlocklistManager, Timer, QuizCard, ...
│  │  │  ├─ services/                 # agentClient.ts, apiClient.ts
│  │  │  └─ state/                    # sessionStore
│  │  └─ package.json
│  │
│  ├─ desktop-agent/                  # PYTHON: semua yang menyentuh OS
│  │  ├─ inblock_agent/
│  │  │  ├─ main.py                   # entry point, menjalankan server lokal
│  │  │  ├─ config.py                 # path data, interval scan, port
│  │  │  ├─ server/
│  │  │  │  ├─ app.py                 # FastAPI lokal (127.0.0.1 saja)
│  │  │  │  ├─ routes_blocklist.py
│  │  │  │  ├─ routes_session.py
│  │  │  │  └─ events.py              # SSE: blocked, tick, state_changed
│  │  │  ├─ blocker/
│  │  │  │  ├─ models.py              # BlockedApp, BlockEvent
│  │  │  │  ├─ store.py               # baca/tulis blocklist.json
│  │  │  │  ├─ presets.py             # daftar bawaan (Discord, Steam, ...)
│  │  │  │  ├─ discovery.py           # daftar proses/aplikasi terpasang
│  │  │  │  ├─ watcher.py             # thread pemantau + penutup proses
│  │  │  │  └─ protected.py           # proses sistem yang tidak boleh ditutup
│  │  │  ├─ session/
│  │  │  │  ├─ manager.py             # state machine + timer
│  │  │  │  ├─ persistence.py         # session.json (pulih setelah restart)
│  │  │  │  └─ unlock.py              # token buka kunci dari hasil kuis
│  │  │  ├─ webguard/                 # URL guard Chrome (dari inblock_url_guard.py)
│  │  │  ├─ ui/
│  │  │  │  └─ overlay.py             # popup layar penuh saat app diblokir
│  │  │  └─ watchdog/
│  │  │     └─ supervisor.py          # proses pengawas agent
│  │  ├─ tests/
│  │  └─ pyproject.toml
│  │
│  └─ mobile/                         # jalur B: Flutter + Kotlin (setelah jalur A)
│
├─ services/
│  └─ api/                            # FastAPI cloud
│     └─ app/modules/
│        ├─ auth/  users/  materials/
│        ├─ ai/                       # klien LLM + prompts/
│        ├─ quizzes/                  # generate, grading, ambang 80%
│        ├─ sessions/  summaries/  history/
│        (tiap modul: router.py, service.py, schemas.py, repo.py)
│
├─ packages/
│  └─ contracts/
│     ├─ agent.openapi.yaml           # kontrak Web UI ↔ Agent
│     └─ api.openapi.yaml             # kontrak Web UI ↔ Cloud API
│
├─ prototypes/                        # prototipe lama dipertahankan sebagai acuan
│  ├─ web-ui/index.html
│  └─ windows-guard/                  # inblock_server.py, inblock_url_guard.py
│
├─ infra/                             # docker-compose, deploy
├─ docs/                              # MVP, to-do, arsitektur, adr/
├─ .github/workflows/                 # lint + test (pytest, web build)
└─ README.md
```

Pemisahan `blocker/`, `session/`, `webguard/`, dan `ui/` di dalam agent membuat tiap fungsi bisa diuji sendiri-sendiri.

---

## 4. Skema Fitur: App Blocker (Python)

### 4.1 Cara kerja

Agent memindai proses yang sedang berjalan setiap ±1 detik. Jika nama proses (atau path `.exe`) cocok dengan daftar blokir aktif, proses ditutup beserta proses anaknya, lalu event dikirim ke UI dan overlay peringatan muncul.

```
loop tiap 1 detik (hanya saat sesi ACTIVE/QUIZ/REVIEW):
   snapshot aturan blokir (nama + path)
   untuk setiap proses berjalan:
       lewati jika proses sistem / agent sendiri
       jika cocok aturan:
           terminate() → tunggu 2 dtk → kill() jika masih hidup
           catat BlockEvent
           kirim event SSE + tampilkan overlay
```

### 4.2 Model data

```python
# inblock_agent/blocker/models.py
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

@dataclass(frozen=True)
class BlockedApp:
    id: str                              # slug stabil, contoh: "discord"
    name: str                            # nama tampilan
    process_names: tuple[str, ...]       # contoh: ("discord.exe", "update.exe")
    exe_path: str | None = None          # dipakai bila ditambah lewat "Browse"
    source: Literal["preset", "running", "installed", "browse"] = "preset"
    enabled: bool = True

@dataclass
class BlockEvent:
    app_id: str
    process_name: str
    pid: int
    killed_at: datetime = field(default_factory=datetime.now)
    method: Literal["terminate", "kill"] = "terminate"
```

### 4.3 Penyimpanan daftar (`store.py`)

Daftar disimpan di `%APPDATA%/InBlock/blocklist.json` dan ditulis secara **atomik** (tulis ke file sementara lalu `os.replace`) agar tidak rusak jika agent mati saat menulis.

```python
# inblock_agent/blocker/store.py
import json, os, threading, tempfile
from pathlib import Path
from .models import BlockedApp

class BlockListStore:
    def __init__(self, path: Path):
        self._path = path
        self._lock = threading.RLock()
        self._apps: dict[str, BlockedApp] = {}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        data = json.loads(self._path.read_text(encoding="utf-8"))
        for d in data.get("apps", []):
            d["process_names"] = tuple(n.lower() for n in d["process_names"])
            self._apps[d["id"]] = BlockedApp(**d)

    def _save(self) -> None:
        payload = {"apps": [
            {**a.__dict__, "process_names": list(a.process_names)}
            for a in self._apps.values()
        ]}
        fd, tmp = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp, self._path)

    def list(self) -> list[BlockedApp]:
        with self._lock:
            return list(self._apps.values())

    def add(self, app: BlockedApp) -> None:
        with self._lock:
            self._apps[app.id] = app
            self._save()

    def remove(self, app_id: str) -> None:
        with self._lock:
            self._apps.pop(app_id, None)
            self._save()

    def active_rules(self) -> tuple[frozenset[str], frozenset[str]]:
        """Nama proses & path (lowercase) dari app yang enabled."""
        with self._lock:
            names, paths = set(), set()
            for a in self._apps.values():
                if not a.enabled:
                    continue
                names.update(a.process_names)
                if a.exe_path:
                    paths.add(a.exe_path.lower())
            return frozenset(names), frozenset(paths)
```

### 4.4 Pemantau dan penutup proses (`watcher.py`)

```python
# inblock_agent/blocker/watcher.py
import os, threading
from typing import Callable
import psutil
from .models import BlockEvent
from .protected import PROTECTED_NAMES, is_system_path

class ProcessWatcher(threading.Thread):
    def __init__(self, get_rules: Callable, on_block: Callable[[BlockEvent], None],
                 interval: float = 1.0):
        super().__init__(daemon=True, name="inblock-watcher")
        self._get_rules = get_rules
        self._on_block = on_block
        self._interval = interval
        self._stop_evt = threading.Event()
        self._own_pid = os.getpid()

    def stop(self) -> None:
        self._stop_evt.set()

    def run(self) -> None:
        while not self._stop_evt.is_set():
            try:
                self._scan()
            except Exception:           # jangan sampai thread mati diam-diam
                pass
            self._stop_evt.wait(self._interval)

    def _scan(self) -> None:
        names, paths = self._get_rules()
        if not names and not paths:
            return
        for proc in psutil.process_iter(["pid", "name", "exe"]):
            try:
                name = (proc.info["name"] or "").lower()
                exe = (proc.info["exe"] or "").lower()
                if proc.info["pid"] == self._own_pid or name in PROTECTED_NAMES:
                    continue
                if is_system_path(exe):
                    continue
                if name in names or (exe and exe in paths):
                    self._close(proc, name)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

    def _close(self, proc: psutil.Process, name: str) -> None:
        family = [proc] + proc.children(recursive=True)
        method = "terminate"
        for p in family:
            try:
                p.terminate()
            except psutil.Error:
                pass
        _, alive = psutil.wait_procs(family, timeout=2)
        for p in alive:
            try:
                p.kill()
                method = "kill"
            except psutil.Error:
                pass
        self._on_block(BlockEvent(app_id=name, process_name=name,
                                  pid=proc.pid, method=method))
```

### 4.5 Daftar proses yang dilindungi (`protected.py`)

Mencegah agent menutup proses penting sistem, misalnya jika pengguna salah menambahkan sesuatu.

```python
# inblock_agent/blocker/protected.py
PROTECTED_NAMES = frozenset({
    "system", "registry", "smss.exe", "csrss.exe", "wininit.exe",
    "winlogon.exe", "services.exe", "lsass.exe", "svchost.exe",
    "explorer.exe", "dwm.exe", "taskmgr.exe", "cmd.exe",
    "powershell.exe", "python.exe", "pythonw.exe",   # agent & tooling
})

def is_system_path(exe: str) -> bool:
    return exe.startswith(("c:\\windows\\", "c:\\program files\\windowsapps\\microsoft"))
```

Validasi yang sama dipakai juga saat **menambah** aplikasi ke daftar: jika nama proses ada di `PROTECTED_NAMES`, API menolak dengan HTTP 422.

### 4.6 Session Manager dan aturan penguncian

```python
# inblock_agent/session/manager.py  (ringkas)
import time, threading
from enum import Enum

class State(str, Enum):
    IDLE = "idle"; ACTIVE = "active"; QUIZ = "quiz"
    REVIEW = "review"; UNLOCKED = "unlocked"

class SessionManager:
    def __init__(self, store, watcher_factory, persistence):
        self.state = State.IDLE
        self._store = store
        self._watcher_factory = watcher_factory
        self._watcher = None
        self._persist = persistence
        self._ends_at_mono = 0.0           # waktu monotonic, tahan perubahan jam sistem

    # --- siklus sesi ---
    def start(self, minutes: int) -> None:
        assert self.state == State.IDLE
        self._ends_at_mono = time.monotonic() + minutes * 60
        self._watcher = self._watcher_factory(self._store.active_rules)
        self._watcher.start()
        self.state = State.ACTIVE
        self._persist.save(self)           # untuk pemulihan setelah crash

    def tick(self) -> None:
        if self.state == State.ACTIVE and time.monotonic() >= self._ends_at_mono:
            self.state = State.QUIZ        # blocker TETAP berjalan

    def submit_quiz(self, score: float, threshold: float = 0.8) -> bool:
        if self.state not in (State.QUIZ, State.REVIEW):
            return False
        if score >= threshold:
            self._finish()
            return True
        self.state = State.REVIEW
        return False

    def _finish(self) -> None:
        self._watcher.stop()
        self.state = State.UNLOCKED
        self._persist.clear()

    # --- aturan daftar blokir ---
    def can_remove_from_list(self) -> bool:
        return self.state in (State.IDLE, State.UNLOCKED)

    def can_add_to_list(self) -> bool:
        return True                        # menambah selalu boleh
```

Poin penting:
- **Menambah aplikasi saat sesi berjalan:** diizinkan, dan berlaku pada pemindaian berikutnya (≤1 detik) karena watcher membaca `active_rules()` di setiap putaran.
- **Menghapus/menonaktifkan aplikasi saat sesi berjalan:** ditolak (HTTP 409).
- **Menghentikan sesi lebih awal:** tidak ada endpoint untuk ini. Satu-satunya jalan keluar adalah lulus kuis.
- **Pemulihan:** `session.json` menyimpan waktu berakhir, daftar aturan, dan state. Jika agent dijalankan ulang di tengah sesi, sesi dilanjutkan, bukan dibatalkan.

---

## 5. Skema Fitur: Daftar Blokir yang Bisa Ditambah

### 5.1 Tiga cara menambah aplikasi

| Cara | Alur | Cocok untuk |
|---|---|---|
| **Preset** | Pilih dari daftar bawaan (Discord, Steam, Spotify, Telegram, Netflix, game populer) | Pengguna baru, satu klik |
| **Dari proses yang sedang berjalan** | Agent menampilkan aplikasi yang sedang terbuka, pengguna mencentang | Aplikasi yang tidak ada di preset, tanpa perlu tahu nama `.exe` |
| **Browse `.exe`** | Pengguna memilih file `.exe` manual | Game/aplikasi portabel |

Semua cara menghasilkan objek `BlockedApp` yang sama, sehingga watcher tidak perlu tahu asal entrinya.

### 5.2 Pemindai aplikasi berjalan (`discovery.py`)

```python
# inblock_agent/blocker/discovery.py
import psutil
from .protected import PROTECTED_NAMES, is_system_path

def running_apps() -> list[dict]:
    """Aplikasi pengguna yang sedang berjalan, unik per nama proses."""
    seen: dict[str, dict] = {}
    for p in psutil.process_iter(["pid", "name", "exe"]):
        try:
            name = (p.info["name"] or "").lower()
            exe = p.info["exe"] or ""
            if not name or not exe:
                continue
            if name in PROTECTED_NAMES or is_system_path(exe.lower()):
                continue
            seen.setdefault(name, {"process_name": name, "exe_path": exe})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return sorted(seen.values(), key=lambda d: d["process_name"])
```

### 5.3 Preset bawaan (`presets.py`)

```python
PRESETS = [
    {"id": "discord",  "name": "Discord",  "process_names": ["discord.exe"]},
    {"id": "steam",    "name": "Steam",    "process_names": ["steam.exe", "steamwebhelper.exe"]},
    {"id": "spotify",  "name": "Spotify",  "process_names": ["spotify.exe"]},
    {"id": "telegram", "name": "Telegram", "process_names": ["telegram.exe"]},
    {"id": "epic",     "name": "Epic Games", "process_names": ["epicgameslauncher.exe"]},
]
```

### 5.4 Endpoint agent (kontrak Web UI ↔ Agent)

| Method | Path | Fungsi | Aturan saat sesi aktif |
|---|---|---|---|
| GET | `/api/blocklist` | Daftar blokir saat ini | Boleh |
| GET | `/api/blocklist/presets` | Preset bawaan | Boleh |
| GET | `/api/processes/running` | Aplikasi yang sedang berjalan | Boleh |
| GET | `/api/apps/installed` | Aplikasi terpasang Windows yang memiliki file `.exe` terdaftar | Boleh |
| POST | `/api/blocklist` | Tambah aplikasi | **Boleh** |
| PATCH | `/api/blocklist/{id}` | Aktif/nonaktifkan | **409** jika sesi aktif |
| DELETE | `/api/blocklist/{id}` | Hapus aplikasi | **409** jika sesi aktif |
| POST | `/api/session/start` | Mulai sesi `{minutes}` | Hanya dari IDLE |
| GET | `/api/session/status` | State + sisa waktu | Boleh |
| POST | `/api/session/quiz-result` | Kirim skor, hasilnya lulus/tidak | Hanya QUIZ/REVIEW |
| GET | `/api/events` | Aliran SSE: `tick`, `blocked`, `state_changed` | Boleh |

Contoh body `POST /api/blocklist`:

```json
{
  "name": "Valorant",
  "process_names": ["valorant.exe", "valorant-win64-shipping.exe"],
  "exe_path": "C:\\Riot Games\\VALORANT\\live\\VALORANT.exe",
  "source": "browse"
}
```

Contoh potongan route:

```python
# inblock_agent/server/routes_blocklist.py
from fastapi import APIRouter, HTTPException, Depends
router = APIRouter(prefix="/api/blocklist")

@router.post("", status_code=201)
def add_app(body: NewApp, mgr=Depends(get_manager), store=Depends(get_store)):
    names = {n.lower() for n in body.process_names}
    if names & PROTECTED_NAMES:
        raise HTTPException(422, "Proses sistem tidak boleh diblokir")
    store.add(BlockedApp(id=slugify(body.name), name=body.name,
                         process_names=tuple(names), exe_path=body.exe_path,
                         source=body.source))
    return {"ok": True}          # watcher otomatis membaca aturan baru

@router.delete("/{app_id}")
def remove_app(app_id: str, mgr=Depends(get_manager), store=Depends(get_store)):
    if not mgr.can_remove_from_list():
        raise HTTPException(409, "Daftar tidak bisa dikurangi selama sesi berjalan")
    store.remove(app_id)
    return {"ok": True}
```

**Keamanan server lokal:** bind hanya ke `127.0.0.1`, batasi CORS ke origin Web UI, dan pakai token acak per peluncuran agar halaman web lain tidak bisa memanggil agent.

### 5.5 Pemblokir situs web

Modul `webguard/` memakai logika `inblock_url_guard.py` yang sudah ada (Chrome profil khusus, tutup instance saat membuka domain terlarang). Daftar domain disimpan di `blocklist.json` pada kunci terpisah `websites` dan dikelola dengan UI yang sama (tab "Situs").

---

## 6. Desain Kasar Aplikasi (Web UI)

### 6.1 Setup sesi

```
┌────────────────────────────────────────────────────────────┐
│ InBlock                              Beranda  Riwayat  ⚙   │
├────────────────────────────────────────────────────────────┤
│ Sesi Belajar Baru                                          │
│                                                            │
│ Durasi      [15]  [30]  [●45]  [60] menit                  │
│                                                            │
│ Daftar blokir                          [ Kelola daftar ]   │
│  ☑ Discord   ☑ Steam   ☑ Spotify   ☑ Valorant   (+2)       │
│  ☑ youtube.com   ☑ instagram.com                           │
│                                                            │
│ Materi belajar                                             │
│  📄 Bab 3 - Jaringan.pdf  ✓ diproses (8 soal siap)         │
│  [ ＋ Unggah materi ]                                       │
│                                                            │
│ Target sesi: [ Memahami konsep TCP/IP            ]         │
│                                                            │
│                         [   MULAI FOKUS   ]                │
└────────────────────────────────────────────────────────────┘
```

### 6.2 Kelola daftar blokir (fitur penambahan aplikasi)

```
┌────────────────────────────────────────────────────────────┐
│ Kelola Daftar Blokir                                  ✕    │
│ [ Aplikasi ]  [ Situs web ]                                │
├────────────────────────────────────────────────────────────┤
│ Daftar saat ini                                            │
│  ☑ Discord              discord.exe               [Hapus]  │
│  ☑ Steam                steam.exe                 [Hapus]  │
│  ☑ Valorant             valorant.exe              [Hapus]  │
├────────────────────────────────────────────────────────────┤
│ Tambah aplikasi                                            │
│  ( ) Dari preset   (●) Sedang berjalan   ( ) Browse .exe   │
│  ┌──────────────────────────────────────────────────────┐  │
│  │ 🔍 cari...                                           │  │
│  │ ☐ Telegram        telegram.exe                       │  │
│  │ ☐ Epic Launcher   epicgameslauncher.exe              │  │
│  │ ☐ Minecraft       javaw.exe                          │  │
│  └──────────────────────────────────────────────────────┘  │
│                              [ Tambahkan yang dipilih ]    │
└────────────────────────────────────────────────────────────┘
```

Saat sesi berjalan, tombol **[Hapus]** dan kotak centang dinonaktifkan dengan keterangan *"Terkunci sampai kuis lulus"*, sedangkan bagian **Tambah aplikasi** tetap aktif.

### 6.3 Sesi aktif

```
┌────────────────────────────────────────────────────────────┐
│ 🔒 MODE FOKUS                                              │
│                                                            │
│                       32:14                                │
│            ━━━━━━━━━━━━━━━░░░░░░░  71%                     │
│                                                            │
│ [ Ringkasan ]  [ Latihan soal ]  [ Tanya konsep ]          │
│ ┌────────────────────────────────────────────────────────┐ │
│ │ Poin kunci materi:                                     │ │
│ │ • TCP menjamin pengiriman terurut ...                  │ │
│ └────────────────────────────────────────────────────────┘ │
│                                                            │
│ Diblokir sesi ini: 3 kali    [ ＋ Blokir aplikasi lain ]    │
└────────────────────────────────────────────────────────────┘
```

Tidak ada tombol keluar atau hentikan.

### 6.4 Overlay saat aplikasi ditutup (`ui/overlay.py`)

```
┌───────────────────────────────┐
│              ⛔               │
│     Discord ditutup           │
│   Sisa waktu fokus: 18:40     │
│                               │
│       Kembali belajar!        │
│                               │
│        [  OK  ]  (hilang 5 dtk)│
└───────────────────────────────┘
```

Implementasi sederhana: jendela `tkinter` tanpa border dan selalu di atas, atau notifikasi toast Windows sebagai versi paling ringan.

### 6.5 Kuis, hasil, dan ringkasan

```
Kuis · Soal 3/8  ━━━━━░░░░░     Hasil: 62%  ✖ Belum lulus
Apa fungsi TCP?                 Perlu minimal 80%
 ○ A  ● B  ○ C  ○ D             Soal salah: 2, 5, 7
Lulus: minimal 80%              [ Lihat pembahasan ] [ Coba lagi ]

Hasil: 87%  ✅ Lulus  → "Aplikasi terbuka kembali"
Poin kunci sesi · Catatan · [ Simpan ke riwayat ]
```

**Alur navigasi:** Setup → (Kelola daftar) → Sesi aktif → Kuis → Review (jika gagal) → Ringkasan → Dashboard.

---

## 7. Model Data Cloud (PostgreSQL)

| Tabel | Kolom utama |
|---|---|
| `users` | id, email, nama, dibuat_pada |
| `materials` | id, user_id, nama_file, storage_url, teks_ekstrak |
| `study_sessions` | id, user_id, durasi_menit, mulai, selesai, status, jumlah_blokir |
| `blocked_snapshots` | session_id, daftar aplikasi/situs yang aktif saat sesi |
| `quizzes` / `questions` | quiz_id, material_id, soal, opsi, jawaban_benar, pembahasan |
| `quiz_attempts` | id, session_id, skor, soal_salah, percobaan_ke |
| `summaries` | id, session_id, poin_kunci, catatan |

Daftar blokir tetap **disimpan lokal** sebagai sumber utama. Cloud hanya menerima *snapshot* per sesi untuk riwayat.

---

## 8. Strategi Pengujian

| Level | Isi | Alat |
|---|---|---|
| Unit | `BlockListStore` (tambah/hapus/atomik), aturan `can_remove`, ambang 80%, `PROTECTED_NAMES` | pytest |
| Integrasi | `ProcessWatcher` dengan proses dummy (mis. `notepad.exe` atau skrip `sleep` bernama khusus) yang harus tertutup ≤ 2 detik | pytest + `subprocess` |
| Kontrak | Respons agent sesuai `agent.openapi.yaml` (termasuk 409 saat sesi aktif) | schemathesis / httpx |
| Manual | Tambah aplikasi di tengah sesi, restart agent di tengah sesi, buka app terlarang saat kuis | checklist QA |

Contoh uji integrasi inti:

```python
def test_watcher_closes_blocked_process(tmp_path):
    dummy = launch_dummy_process("inblock_dummy.exe")   # salinan python berganti nama
    rules = (frozenset({"inblock_dummy.exe"}), frozenset())
    events = []
    w = ProcessWatcher(lambda: rules, events.append, interval=0.2)
    w.start()
    time.sleep(2.5)
    w.stop()
    assert not psutil.pid_exists(dummy.pid)
    assert events and events[0].process_name == "inblock_dummy.exe"
```

---

## 9. Keterbatasan dan Mitigasi

| Keterbatasan | Dampak | Mitigasi |
|---|---|---|
| Pengguna bisa mematikan agent lewat Task Manager | Blokir berhenti | `watchdog/supervisor.py` menjalankan ulang agent; catat sesi yang terputus; jalankan agent saat startup Windows |
| Pengguna mengganti nama `.exe` | Pencocokan nama gagal | Cocokkan juga `exe_path` dan hash opsional; preset memuat banyak nama proses |
| Aplikasi dijalankan sebagai administrator | `AccessDenied` saat menutup | Jalankan agent dengan hak yang sama (opsional, dengan persetujuan UAC) |
| Pemindaian polling bukan real-time | Aplikasi sempat terbuka <1 detik | Interval 0,5-1 detik; dapat ditingkatkan dengan WMI process-start events (`wmi`) |
| Browser lain tidak terpantau | Situs bisa dibuka di browser lain | Sudah dicatat di README; blokir proses `chrome.exe`/`msedge.exe` biasa bisa ditambahkan sebagai opsi |
| Hanya Windows | Tidak untuk Android/iOS | Jalur B dengan Kotlin Accessibility Service, logika sesi dipakai ulang |
| Bukan tamper-proof | Pengguna sangat niat bisa menembus | Tujuan MVP adalah *friction*, bukan keamanan mutlak; tulis jelas di dokumentasi |

---

## 10. Urutan Pengerjaan

| Fase | Pekerjaan | Hasil |
|---|---|---|
| **0** | Rapikan repo (pindahkan prototipe ke `prototypes/`), siapkan `pyproject.toml`, CI pytest | Repo siap kerja |
| **1** | `blocker/` (`models`, `store`, `protected`, `watcher`) + tes integrasi | Penutup proses berfungsi lewat skrip |
| **2** | `session/manager.py` + persistensi + aturan kunci daftar | State machine ACTIVE→QUIZ→UNLOCKED |
| **3** | Server lokal + endpoint blocklist/session + SSE | Web UI bisa mengontrol agent |
| **4** | UI **Kelola daftar** (preset, proses berjalan, browse) + overlay | Fitur tambah aplikasi lengkap |
| **5** | Integrasikan `webguard/` ke daftar yang sama | Blokir aplikasi + situs |
| **6** | Cloud API: upload materi, `ai/` ringkasan + bank soal, kuis dari materi nyata | Kuis tidak lagi dummy |
| **7** | Akun, riwayat, ringkasan, watchdog | MVP lengkap |
| **8** | Uji ke kelompok kecil mahasiswa; mulai jalur Android | Validasi dan ekspansi |

**Dependensi Python utama:** `psutil`, `fastapi`, `uvicorn`, `pydantic`, `pytest`, `httpx`. Opsional: `pywin32`/`wmi` (event proses), `plyer` atau `win10toast` (notifikasi).
