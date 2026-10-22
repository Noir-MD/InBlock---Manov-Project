const API_TOKEN = document.querySelector('meta[name="inblock-token"]')?.content || '';
const STORAGE_KEY = 'inblock-session-v1';
const state = {
  apps: [],
  websites: [],
  presets: [],
  processes: [],
  installedApps: [],
  source: 'preset',
  duration: 45,
  remainingSeconds: 2700,
  sessionMinutes: 45,
  sessionStatus: 'idle',
  blockedCount: 0,
  material: '',
  quiz: [],
  quizSubmitted: false,
  score: 0,
  passed: false,
  managerTab: 'apps'
};
let renderedLockState;

const elements = {
  studentName: document.getElementById('studentName'),
  duration: document.getElementById('duration'),
  studyMaterial: document.getElementById('studyMaterial'),
  appList: document.getElementById('appList'),
  blockedAppsList: document.getElementById('blockedAppsList'),
  timerDisplay: document.getElementById('timerDisplay'),
  timerCaption: document.getElementById('timerCaption'),
  timerProgress: document.getElementById('timerProgress'),
  quizState: document.getElementById('quizState'),
  overallStatus: document.getElementById('overallStatus'),
  blockedCount: document.getElementById('blockedCount'),
  manager: document.getElementById('blocklistDialog'),
  managerNotice: document.getElementById('managerNotice'),
  managedApps: document.getElementById('managedApps'),
  managedWebsites: document.getElementById('managedWebsites'),
  appChoices: document.getElementById('appChoices'),
  choiceSearch: document.getElementById('choiceSearch'),
  appLockMessage: document.getElementById('appLockMessage'),
  blockOverlay: document.getElementById('blockOverlay')
};

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  })[character]);
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.method && options.method !== 'GET') {
    headers.set('X-InBlock-Token', API_TOKEN);
    headers.set('Content-Type', 'application/json');
  }
  const response = await fetch(path, { ...options, headers });
  let payload = {};
  if (response.status !== 204) {
    const body = await response.text();
    if (body) {
      try {
        payload = JSON.parse(body);
      } catch {
        throw new Error(
          `Agent mengembalikan respons non-JSON (HTTP ${response.status}: ${body.slice(0, 100)}). ` +
          'Jalankan agent InBlock dan buka aplikasi melalui http://127.0.0.1:8765.'
        );
      }
    }
  }
  if (!response.ok) {
    throw new Error(payload.error || `Permintaan gagal (${response.status}).`);
  }
  return payload;
}

function loadSavedSession() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}');
    state.quiz = Array.isArray(saved.quiz) ? saved.quiz : [];
    state.quizSubmitted = saved.quizSubmitted === true;
    state.score = Number.isInteger(saved.score) ? saved.score : 0;
    state.passed = saved.passed === true;
    state.material = typeof saved.material === 'string' ? saved.material : '';
    state.sessionMinutes = Number.isInteger(saved.sessionMinutes) ? saved.sessionMinutes : 45;
    state.blockedCount = Number.isInteger(saved.blockedCount) ? saved.blockedCount : 0;
    if (saved.studentName) elements.studentName.value = saved.studentName;
    if (saved.material) elements.studyMaterial.value = saved.material;
  } catch (error) {
    console.error('Data sesi lokal InBlock tidak dapat dibaca:', error);
    localStorage.removeItem(STORAGE_KEY);
  }
}

function saveSession() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      quiz: state.quiz,
      quizSubmitted: state.quizSubmitted,
      score: state.score,
      passed: state.passed,
      material: state.material,
      sessionMinutes: state.sessionMinutes,
      blockedCount: state.blockedCount,
      studentName: elements.studentName.value
    }));
  } catch (error) {
    console.error('Data sesi InBlock tidak dapat disimpan:', error);
  }
}

function formatTime(seconds) {
  const minutes = Math.floor(seconds / 60).toString().padStart(2, '0');
  const remaining = (seconds % 60).toString().padStart(2, '0');
  return `${minutes}:${remaining}`;
}

function getActiveApps() {
  return state.apps.filter((app) => app.enabled);
}

function renderAppList() {
  const activeApps = getActiveApps();
  const activeSites = state.websites;
  elements.appList.replaceChildren();

  if (!activeApps.length && !activeSites.length) {
    elements.appList.innerHTML = '<p class="muted-inline">Belum ada aplikasi atau situs. Kelola daftar untuk menambah.</p>';
  }

  activeApps.slice(0, 6).forEach((app) => {
    const label = document.createElement('label');
    label.className = 'app-option';
    label.innerHTML = `<span class="app-dot"></span><span>${escapeHtml(app.name)}</span>`;
    elements.appList.appendChild(label);
  });
  activeSites.slice(0, Math.max(0, 6 - activeApps.length)).forEach((website) => {
    const label = document.createElement('span');
    label.className = 'app-option website-chip';
    label.innerHTML = `<span class="app-dot site-dot"></span><span>${escapeHtml(website.domain)}</span>`;
    elements.appList.appendChild(label);
  });

  elements.blockedAppsList.replaceChildren();
  const rows = [
    ...activeApps.map((app) => app.name),
    ...activeSites.map((website) => website.domain)
  ];
  rows.forEach((name) => {
    const item = document.createElement('li');
    item.textContent = name;
    elements.blockedAppsList.appendChild(item);
  });
  if (!rows.length) {
    const item = document.createElement('li');
    item.textContent = 'Belum ada';
    elements.blockedAppsList.appendChild(item);
  }
}

function renderManagedApps() {
  const locked = ['active', 'quiz', 'review'].includes(state.sessionStatus);
  elements.managedApps.replaceChildren();
  elements.appLockMessage.textContent = locked
    ? 'Daftar terkunci sampai kuis lulus. Aplikasi baru tetap dapat ditambahkan.'
    : 'Aplikasi terpilih akan ditutup selama sesi fokus.';

  state.apps.forEach((app) => {
    const row = document.createElement('div');
    row.className = 'managed-row';
    const checkboxId = `app-enabled-${app.id}`;
    row.innerHTML = `
      <label class="managed-app" for="${escapeHtml(checkboxId)}">
        <input id="${escapeHtml(checkboxId)}" type="checkbox" ${app.enabled ? 'checked' : ''} ${locked ? 'disabled' : ''} />
        <span><strong>${escapeHtml(app.name)}</strong><small>${escapeHtml(app.process_names.join(', ') || app.exe_path || 'Aplikasi Windows')}</small></span>
      </label>
      <button class="remove-btn" type="button" data-remove-app="${escapeHtml(app.id)}" ${locked ? 'disabled title="Terkunci sampai kuis lulus"' : ''}>Hapus</button>
    `;
    elements.managedApps.appendChild(row);
    row.querySelector('input').addEventListener('change', async (event) => {
      try {
        await api(`/api/blocklist/${encodeURIComponent(app.id)}`, {
          method: 'PATCH',
          body: JSON.stringify({ enabled: event.target.checked })
        });
        await refreshBlocklist();
        notice('Status aplikasi diperbarui.');
      } catch (error) {
        event.target.checked = app.enabled;
        notice(error.message, true);
      }
    });
  });

  elements.managedApps.querySelectorAll('[data-remove-app]').forEach((button) => {
    button.addEventListener('click', () => removeApp(button.dataset.removeApp));
  });
}

function renderManagedWebsites() {
  const locked = ['active', 'quiz', 'review'].includes(state.sessionStatus);
  elements.managedWebsites.replaceChildren();
  state.websites.forEach((website) => {
    const row = document.createElement('div');
    row.className = 'managed-row';
    row.innerHTML = `
      <span class="website-name"><strong>${escapeHtml(website.name)}</strong><small>${escapeHtml(website.domain)}</small></span>
      <button class="remove-btn" type="button" data-remove-site="${escapeHtml(website.domain)}" ${locked ? 'disabled title="Terkunci sampai kuis lulus"' : ''}>Hapus</button>
    `;
    elements.managedWebsites.appendChild(row);
  });
  elements.managedWebsites.querySelectorAll('[data-remove-site]').forEach((button) => {
    button.addEventListener('click', () => removeWebsite(button.dataset.removeSite));
  });
}

function renderAppChoices() {
  const source = state.source;
  const choices = source === 'preset'
    ? state.presets.map((app) => ({
      id: app.id,
      name: app.name,
      process_names: app.process_names
    }))
    : source === 'running'
      ? state.processes
      : state.installedApps;
  const search = elements.choiceSearch.value.trim().toLowerCase();
  const existingNames = new Set(state.apps.flatMap((app) => app.process_names));
  elements.appChoices.replaceChildren();

  choices
    .filter((choice) => {
      const label = `${choice.name || choice.process_name} ${(choice.process_names || [choice.process_name]).join(' ')}`.toLowerCase();
      return label.includes(search);
    })
    .forEach((choice) => {
      const name = choice.name || choice.process_name;
      const processNames = choice.process_names || [choice.process_name];
      const alreadyAdded = processNames.some((processName) => existingNames.has(processName.toLowerCase()));
      const row = document.createElement('label');
      row.className = `choice-row${alreadyAdded ? ' already-added' : ''}`;
      row.innerHTML = `
        <input type="checkbox" value="${escapeHtml(choice.id || choice.process_name)}" ${alreadyAdded ? 'disabled' : ''} />
        <span><strong>${escapeHtml(name)}</strong><small>${escapeHtml(processNames.join(', '))}</small></span>
        ${alreadyAdded ? '<em>Ditambahkan</em>' : ''}
      `;
      const checkbox = row.querySelector('input');
      checkbox.dataset.name = name;
      checkbox.dataset.processNames = JSON.stringify(processNames);
      checkbox.dataset.id = choice.id || '';
      checkbox.dataset.exePath = choice.exe_path || '';
      elements.appChoices.appendChild(row);
    });
  if (!elements.appChoices.children.length) {
    const empty = document.createElement('p');
    empty.className = 'muted-inline';
    empty.textContent = source === 'running'
      ? 'Tidak ada proses pengguna yang ditemukan.'
      : source === 'installed'
        ? 'Tidak ada aplikasi terpasang yang dapat diblokir ditemukan.'
        : 'Tidak ada aplikasi yang cocok dengan pencarian.';
    elements.appChoices.appendChild(empty);
  }
}

function renderSessionStatus() {
  const status = state.sessionStatus;
  const isActive = status === 'active';
  const isLocked = ['active', 'quiz', 'review'].includes(status);
  const isQuiz = ['quiz', 'review'].includes(status);
  const totalSeconds = state.sessionMinutes * 60;
  const elapsed = Math.max(0, totalSeconds - state.remainingSeconds);
  const progress = totalSeconds > 0 ? Math.min(100, (elapsed / totalSeconds) * 100) : 0;

  elements.timerDisplay.textContent = formatTime(isActive ? state.remainingSeconds : (isLocked ? 0 : Number(elements.duration.value || 45) * 60));
  elements.timerCaption.textContent = isActive
    ? 'Waktu fokus tersisa'
    : isQuiz
      ? 'Waktu fokus selesai · pemblokiran tetap aktif'
      : status === 'unlocked'
        ? 'Sesi selesai · aplikasi terbuka'
        : 'Sesi belum dimulai';
  elements.timerProgress.style.width = `${isActive ? progress : isLocked ? 100 : 0}%`;
  elements.overallStatus.textContent = isActive
    ? 'Fokus aktif'
    : status === 'quiz'
      ? 'Kuis tersedia'
      : status === 'review'
        ? 'Ulangi kuis'
        : status === 'unlocked'
          ? 'Terbuka'
          : 'Siap';
  elements.overallStatus.classList.toggle('is-active', isLocked);
  document.getElementById('startSessionBtn').disabled = isLocked;
  document.getElementById('duration').disabled = isLocked;
  document.getElementById('focusManageBtn').classList.toggle('hidden', !isLocked);
  elements.blockedCount.textContent = `${state.blockedCount} kali`;
  renderAppList();
  if (renderedLockState !== isLocked) {
    renderManagedApps();
    renderManagedWebsites();
    renderedLockState = isLocked;
  }

  if (isQuiz && !state.quiz.length) {
    generateQuiz();
  }
  if (!isQuiz && !state.quizSubmitted) {
    elements.quizState.className = 'empty-state';
    elements.quizState.textContent = 'Kuis singkat muncul setelah timer selesai. Skor minimal untuk membuka blokir adalah 80%.';
  } else if (state.quiz.length) {
    renderQuiz();
  }
}

function extractKeywords(material) {
  const words = material
    .toLocaleLowerCase()
    .replace(/[^\p{L}\p{N}\s-]/gu, ' ')
    .split(/\s+/)
    .filter((word) => word.length > 4 && ![
      'dengan', 'untuk', 'yang', 'dalam', 'pada', 'sebelum', 'sesudah',
      'adalah', 'means', 'without', 'before', 'after', 'which', 'their',
      'study', 'focus'
    ].includes(word));
  return [...new Set(words)].slice(0, 4);
}

function generateQuiz() {
  const keywords = extractKeywords(state.material || elements.studyMaterial.value);
  const target = keywords[0] || 'perhatian';
  const distractors = [...new Set(['perencanaan', 'gangguan', 'pemahaman', 'aktivitas'])]
    .filter((word) => word !== target)
    .slice(0, 3);
  state.quiz = [
    {
      question: 'Apa manfaat utama dari sesi belajar yang fokus?',
      options: ['Perhatian lebih terjaga dan gangguan berkurang', 'Lebih banyak waktu untuk membuka media sosial', 'Mengabaikan semua tugas', 'Belajar tanpa tujuan'],
      answer: 0
    },
    {
      question: 'Kebiasaan mana yang membantu menjaga fokus?',
      options: ['Mengurangi gangguan digital', 'Membuka banyak aplikasi sekaligus', 'Memeriksa pesan setiap menit', 'Belajar tanpa rencana'],
      answer: 0
    },
    {
      question: `Kata kunci mana yang muncul dalam materi belajar Anda?`,
      options: [target, ...distractors],
      answer: 0
    }
  ];
  state.quizSubmitted = false;
  state.score = 0;
  state.passed = false;
  saveSession();
  renderQuiz();
}

function renderQuiz() {
  if (state.quizSubmitted) {
    const summary = state.material || 'Sesi belajar selesai. Catat poin penting yang ingin Anda ingat.';
    elements.quizState.className = '';
    elements.quizState.innerHTML = `
      <div class="result-box ${state.passed ? '' : 'failed'}">
        <strong>${escapeHtml(elements.studentName.value || 'Pelajar')}</strong>, skor Anda ${state.score} dari ${state.quiz.length}.
        ${state.passed ? 'Kuis lulus. Blokir telah dibuka.' : 'Belum mencapai 80%. Tinjau materi lalu coba lagi.'}
      </div>
      <div class="summary-box"><strong>Ringkasan sesi</strong><p>${escapeHtml(summary.slice(0, 1000))}</p></div>
      ${state.passed ? '' : '<button id="retryQuizBtn" class="secondary-btn full-width" type="button">Coba lagi</button>'}
    `;
    document.getElementById('retryQuizBtn')?.addEventListener('click', retryQuiz);
    return;
  }
  if (!state.quiz.length) {
    elements.quizState.className = 'empty-state';
    elements.quizState.textContent = 'Kuis singkat muncul setelah timer selesai. Skor minimal untuk membuka blokir adalah 80%.';
    return;
  }

  const questions = state.quiz.map((entry, index) => `
    <article class="quiz-item">
      <h3>${index + 1}. ${escapeHtml(entry.question)}</h3>
      <div class="option-list">
        ${entry.options.map((option, choice) => `
          <button class="option-btn${entry.selectedIndex === choice ? ' selected' : ''}" type="button" data-question-index="${index}" data-choice-index="${choice}">
            ${escapeHtml(option)}
          </button>
        `).join('')}
      </div>
    </article>
  `).join('');
  elements.quizState.className = 'quiz-box';
  elements.quizState.innerHTML = `
    <div class="quiz-items">${questions}</div>
    <p class="help-text">Nilai minimal lulus: 80%</p>
    <button id="submitQuizBtn" class="primary-btn full-width" type="button">Kirim jawaban</button>
    <p id="quizNotice" class="notice" role="status"></p>
  `;
  elements.quizState.querySelectorAll('.option-btn').forEach((button) => {
    button.addEventListener('click', () => {
      const question = state.quiz[Number(button.dataset.questionIndex)];
      question.selectedIndex = Number(button.dataset.choiceIndex);
      saveSession();
      renderQuiz();
    });
  });
  document.getElementById('submitQuizBtn').addEventListener('click', submitQuiz);
}

async function submitQuiz() {
  if (state.quiz.some((question) => !Number.isInteger(question.selectedIndex))) {
    document.getElementById('quizNotice').textContent = 'Jawab semua pertanyaan sebelum mengirim.';
    return;
  }
  const correct = state.quiz.filter((question) => question.selectedIndex === question.answer).length;
  const score = correct / state.quiz.length;
  try {
    const result = await api('/api/session/quiz-result', {
      method: 'POST',
      body: JSON.stringify({ score })
    });
    state.score = correct;
    state.quizSubmitted = true;
    state.passed = result.passed;
    saveSession();
    await refreshStatus();
  } catch (error) {
    const notice = document.getElementById('quizNotice');
    if (notice) notice.textContent = error.message;
  }
}

function retryQuiz() {
  state.quizSubmitted = false;
  state.score = 0;
  state.passed = false;
  state.quiz.forEach((question) => delete question.selectedIndex);
  saveSession();
  renderQuiz();
}

function notice(message, isError = false) {
  elements.managerNotice.textContent = message;
  elements.managerNotice.classList.toggle('error', isError);
}

async function refreshBlocklist() {
  const [apps, websites] = await Promise.all([
    api('/api/blocklist'),
    api('/api/websites')
  ]);
  state.apps = apps.apps;
  state.websites = websites.websites;
  renderAppList();
  renderManagedApps();
  renderManagedWebsites();
  renderAppChoices();
}

async function refreshStatus() {
  const status = await api('/api/session/status');
  state.sessionStatus = status.state;
  state.remainingSeconds = status.remaining_seconds;
  state.sessionMinutes = status.duration_minutes || state.sessionMinutes;
  if (Number.isInteger(status.blocked_app_count)) {
    state.agentBlockedCount = status.blocked_app_count;
  }
  renderSessionStatus();
}

async function removeApp(appId) {
  try {
    await api(`/api/blocklist/${encodeURIComponent(appId)}`, { method: 'DELETE' });
    await refreshBlocklist();
    notice('Aplikasi dihapus dari daftar.');
  } catch (error) {
    notice(error.message, true);
  }
}

async function removeWebsite(domain) {
  try {
    await api(`/api/websites/${encodeURIComponent(domain)}`, { method: 'DELETE' });
    await refreshBlocklist();
    notice('Situs dihapus dari daftar.');
  } catch (error) {
    notice(error.message, true);
  }
}

async function addSelectedApps() {
  const selected = [...elements.appChoices.querySelectorAll('input:checked')];
  if (!selected.length) {
    notice('Pilih setidaknya satu aplikasi.', true);
    return;
  }
  try {
    for (const checkbox of selected) {
      const processNames = JSON.parse(checkbox.dataset.processNames || '[]');
      await api('/api/blocklist', {
        method: 'POST',
        body: JSON.stringify({
          id: checkbox.dataset.id || undefined,
          name: checkbox.dataset.name,
          process_names: processNames,
          exe_path: checkbox.dataset.exePath || undefined,
          source: state.source
        })
      });
    }
    await refreshBlocklist();
    notice(`${selected.length} aplikasi ditambahkan.`);
  } catch (error) {
    notice(error.message, true);
    await refreshBlocklist();
  }
}

async function browseExecutable() {
  try {
    const result = await api('/api/blocklist/browse', {
      method: 'POST',
      body: JSON.stringify({})
    });
    if (result.cancelled) {
      notice('Pemilihan aplikasi dibatalkan.');
      return;
    }
    await refreshBlocklist();
    notice(`${result.app.name} ditambahkan.`);
  } catch (error) {
    notice(error.message, true);
  }
}

async function addWebsite(event) {
  event.preventDefault();
  const input = document.getElementById('websiteDomain');
  try {
    await api('/api/websites', {
      method: 'POST',
      body: JSON.stringify({ domain: input.value })
    });
    input.value = '';
    await refreshBlocklist();
    notice('Situs ditambahkan ke daftar blokir.');
  } catch (error) {
    notice(error.message, true);
  }
}

async function startSession() {
  const minutes = Number(elements.duration.value);
  if (!Number.isInteger(minutes) || minutes < 15 || minutes > 120) {
    alert('Durasi sesi harus antara 15 dan 120 menit.');
    elements.duration.focus();
    return;
  }
  if (!getActiveApps().length && !state.websites.length) {
    alert('Tambahkan setidaknya satu aplikasi atau situs ke daftar blokir.');
    elements.manager.showModal();
    return;
  }
  try {
    const result = await api('/api/session/start', {
      method: 'POST',
      body: JSON.stringify({ minutes })
    });
    state.sessionMinutes = minutes;
    state.remainingSeconds = result.remaining_seconds;
    state.material = elements.studyMaterial.value.trim();
    state.quiz = [];
    state.quizSubmitted = false;
    state.score = 0;
    state.passed = false;
    state.blockedCount = 0;
    saveSession();
    await refreshStatus();
  } catch (error) {
    alert(`Sesi tidak dapat dimulai: ${error.message}`);
  }
}

function showBlockedOverlay(event) {
  const description = event.process_name
    ? `${event.process_name} ditutup karena masuk daftar blokir.`
    : `${event.website || 'Situs terlarang'} diblokir. Jendela Chrome InBlock ditutup.`;
  document.getElementById('overlayHeading').textContent = 'Gangguan diblokir';
  document.getElementById('overlayMessage').textContent = description;
  elements.blockOverlay.classList.remove('hidden');
  window.setTimeout(() => elements.blockOverlay.classList.add('hidden'), 5000);
}

function openManager(tab = 'apps') {
  state.managerTab = tab;
  setManagerTab(tab);
  elements.manager.showModal();
}

function setManagerTab(tab) {
  state.managerTab = tab;
  const appsSelected = tab === 'apps';
  document.getElementById('appsTab').classList.toggle('selected', appsSelected);
  document.getElementById('appsTab').setAttribute('aria-selected', String(appsSelected));
  document.getElementById('websitesTab').classList.toggle('selected', !appsSelected);
  document.getElementById('websitesTab').setAttribute('aria-selected', String(!appsSelected));
  document.getElementById('appsView').classList.toggle('hidden', !appsSelected);
  document.getElementById('websitesView').classList.toggle('hidden', appsSelected);
}

async function selectSource(source) {
  state.source = source;
  document.querySelectorAll('.source-btn').forEach((button) => {
    button.classList.toggle('selected', button.dataset.source === source);
  });
  const browse = source === 'browse';
  document.getElementById('choiceSourceView').classList.toggle('hidden', browse);
  document.getElementById('browseSourceView').classList.toggle('hidden', !browse);
  if (source === 'running') {
    try {
      const result = await api('/api/processes/running');
      state.processes = result.processes.map((process) => ({
        ...process,
        name: process.process_name,
        process_names: [process.process_name]
      }));
    } catch (error) {
      notice(error.message, true);
    }
  } else if (source === 'installed') {
    try {
      const result = await api('/api/apps/installed');
      state.installedApps = result.apps;
    } catch (error) {
      notice(error.message, true);
      state.installedApps = [];
    }
  }
  renderAppChoices();
}

function connectEvents() {
  const eventSource = new EventSource(`/api/events?token=${encodeURIComponent(API_TOKEN)}`);
  eventSource.addEventListener('blocked', (event) => {
    state.blockedCount += 1;
    saveSession();
    renderSessionStatus();
    showBlockedOverlay(JSON.parse(event.data));
  });
  eventSource.addEventListener('state_changed', () => refreshStatus().catch((error) => {
    console.error('Status sesi tidak dapat diperbarui:', error);
  }));
  eventSource.onerror = () => {
    elements.overallStatus.title = 'Menghubungkan ulang ke agent lokal...';
  };
}

function bindEvents() {
  document.getElementById('startSessionBtn').addEventListener('click', startSession);
  document.getElementById('manageBlocklistBtn').addEventListener('click', () => openManager('apps'));
  document.getElementById('focusManageBtn').addEventListener('click', () => openManager('apps'));
  document.getElementById('closeManagerBtn').addEventListener('click', () => elements.manager.close());
  document.getElementById('returnStudyBtn').addEventListener('click', () => elements.blockOverlay.classList.add('hidden'));
  document.getElementById('appsTab').addEventListener('click', () => setManagerTab('apps'));
  document.getElementById('websitesTab').addEventListener('click', () => setManagerTab('websites'));
  document.querySelectorAll('.source-btn').forEach((button) => {
    button.addEventListener('click', () => selectSource(button.dataset.source));
  });
  document.getElementById('addAppsBtn').addEventListener('click', addSelectedApps);
  document.getElementById('browseExeBtn').addEventListener('click', browseExecutable);
  document.getElementById('addWebsiteForm').addEventListener('submit', addWebsite);
  elements.choiceSearch.addEventListener('input', renderAppChoices);
  elements.duration.addEventListener('input', () => {
    const minutes = Math.max(15, Math.min(120, Number(elements.duration.value) || 45));
    if (!['active', 'quiz', 'review'].includes(state.sessionStatus)) {
      elements.timerDisplay.textContent = formatTime(minutes * 60);
    }
  });
  elements.studyMaterial.addEventListener('input', () => {
    state.material = elements.studyMaterial.value;
    saveSession();
  });
  elements.studentName.addEventListener('input', saveSession);
}

async function initialize() {
  loadSavedSession();
  bindEvents();
  try {
    const [blocklist, websites, presets, session] = await Promise.all([
      api('/api/blocklist'),
      api('/api/websites'),
      api('/api/blocklist/presets'),
      api('/api/session/status')
    ]);
    state.apps = blocklist.apps;
    state.websites = websites.websites;
    state.presets = presets.presets;
    state.sessionStatus = session.state;
    state.remainingSeconds = session.remaining_seconds;
    state.sessionMinutes = session.duration_minutes || state.sessionMinutes;
    state.duration = Number(elements.duration.value) || 45;
    if (['active', 'quiz', 'review'].includes(session.state)) {
      state.sessionMinutes = state.sessionMinutes || state.duration;
    }
    renderAppChoices();
    renderSessionStatus();
    connectEvents();
    window.setInterval(() => {
      refreshStatus().catch((error) => {
        console.error('Tidak dapat membaca status sesi dari agent:', error);
        elements.overallStatus.textContent = 'Agent terputus';
      });
    }, 1000);
  } catch (error) {
    elements.overallStatus.textContent = 'Agent tidak tersedia';
    elements.quizState.textContent = `Tidak dapat terhubung ke agent InBlock: ${error.message}`;
    document.getElementById('startSessionBtn').disabled = true;
  }
}

initialize();
