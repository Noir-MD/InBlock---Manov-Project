import { api, eventStreamUrl } from './services/agentClient.js';
import { state } from './state/sessionStore.js';

const MIN_SESSION_MINUTES = 15;
const STORAGE_KEY = 'inblock-session-v1';
let renderedLockState;

const elements = {
  studentName: document.getElementById('studentName'),
  duration: document.getElementById('duration'),
  studyMaterial: document.getElementById('studyMaterial'),
  materialFile: document.getElementById('materialFile'),
  materialFileName: document.getElementById('materialFileName'),
  uploadMaterialBtn: document.getElementById('uploadMaterialBtn'),
  studyChat: document.getElementById('studyChat'),
  studyQuestionForm: document.getElementById('studyQuestionForm'),
  studyQuestion: document.getElementById('studyQuestion'),
  askStudyQuestionBtn: document.getElementById('askStudyQuestionBtn'),
  studyAssistantStatus: document.getElementById('studyAssistantStatus'),
  studyAssistantWindow: document.getElementById('studyAssistantWindow'),
  studyAssistantToggle: document.getElementById('studyAssistantToggle'),
  closeStudyAssistantBtn: document.getElementById('closeStudyAssistantBtn'),
  aiConfigBadge: document.getElementById('aiConfigBadge'),
  aiProvider: document.getElementById('aiProvider'),
  aiProviderHelp: document.getElementById('aiProviderHelp'),
  aiEndpoint: document.getElementById('aiEndpoint'),
  aiModel: document.getElementById('aiModel'),
  aiApiKey: document.getElementById('aiApiKey'),
  clearAiApiKey: document.getElementById('clearAiApiKey'),
  aiSettingsDialog: document.getElementById('aiSettingsDialog'),
  openAiSettingsBtn: document.getElementById('openAiSettingsBtn'),
  closeAiSettingsBtn: document.getElementById('closeAiSettingsBtn'),
  aiSettingsStatus: document.getElementById('aiSettingsStatus'),
  saveAiSettingsBtn: document.getElementById('saveAiSettingsBtn'),
  testAiConnectionBtn: document.getElementById('testAiConnectionBtn'),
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
  blockOverlay: document.getElementById('blockOverlay'),
  historyDialog: document.getElementById('historyDialog'),
  historyEntries: document.getElementById('historyEntries'),
  historyStatus: document.getElementById('historyStatus'),
  clearHistoryBtn: document.getElementById('clearHistoryBtn'),
  previousPageBtn: document.getElementById('previousPageBtn'),
  nextPageBtn: document.getElementById('nextPageBtn'),
  pageProgress: document.getElementById('pageProgress')
};

const pageIds = ['setup', 'focus', 'understanding'];
const pageHeadings = {
  setup: 'setupHeading',
  focus: 'focusHeading',
  understanding: 'quizHeading'
};

let historySaveTimeout;
let historySaveRequest = Promise.resolve();
let historyClearing = false;

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;'
  })[character]);
}

async function hashMaterial(material) {
  if (!window.crypto?.subtle) {
    throw new Error('Sidik materi tidak dapat dibuat di browser ini.');
  }
  const digest = await window.crypto.subtle.digest(
    'SHA-256',
    new TextEncoder().encode(material)
  );
  return [...new Uint8Array(digest)]
    .map((byte) => byte.toString(16).padStart(2, '0'))
    .join('');
}

function loadSavedSession() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}');
    const savedQuiz = Array.isArray(saved.quiz) ? saved.quiz : [];
    state.quizSource = ['ai', 'reflection'].includes(saved.quizSource)
      ? saved.quizSource
      : '';
    state.quiz = state.quizSource === 'ai' && savedQuiz.every((question) =>
      question &&
      typeof question.question === 'string' &&
      Array.isArray(question.options) &&
      Number.isInteger(question.answer) &&
      question.answer >= 0 &&
      question.answer < question.options.length
    ) ? savedQuiz : [];
    if (!state.quiz.length && state.quizSource === 'ai') state.quizSource = '';
    state.quizMaterial = typeof saved.quizMaterial === 'string' ? saved.quizMaterial : '';
    state.quizSubmitted = (
      state.quiz.length > 0 || state.quizSource === 'reflection'
    ) && saved.quizSubmitted === true;
    state.score = Number.isInteger(saved.score) ? saved.score : 0;
    state.passed = saved.passed === true;
    state.material = typeof saved.material === 'string' ? saved.material : '';
    state.studyConversation = Array.isArray(saved.studyConversation)
      ? saved.studyConversation.filter((entry) =>
        entry &&
        ['user', 'assistant'].includes(entry.role) &&
        typeof entry.content === 'string'
      ).slice(-30)
      : [];
    const savedSummary = saved.studySummary;
    state.studySummary = savedSummary &&
      typeof savedSummary.overview === 'string' &&
      Array.isArray(savedSummary.key_points) &&
      Array.isArray(savedSummary.glossary)
      ? {
        overview: savedSummary.overview,
        key_points: savedSummary.key_points
          .filter((point) => typeof point === 'string')
          .slice(0, 10),
        glossary: savedSummary.glossary
          .filter((entry) => entry && typeof entry === 'object' && !Array.isArray(entry))
          .slice(0, 30)
      }
      : null;
    state.studySummaryMaterial = typeof saved.studySummaryMaterial === 'string'
      ? saved.studySummaryMaterial
      : '';
    state.studySummaryReused = saved.studySummaryReused === true;
    state.studyNotes = typeof saved.studyNotes === 'string'
      ? saved.studyNotes.slice(0, 5000)
      : '';
    state.materialFileName = typeof saved.materialFileName === 'string' ? saved.materialFileName : '';
    state.sessionMinutes = Number.isInteger(saved.sessionMinutes) ? saved.sessionMinutes : 45;
    state.blockedCount = Number.isInteger(saved.blockedCount) ? saved.blockedCount : 0;
    state.historySessionId = typeof saved.historySessionId === 'string'
      ? saved.historySessionId
      : '';
    state.historyStartedAt = typeof saved.historyStartedAt === 'string'
      ? saved.historyStartedAt
      : '';
    state.historySaved = saved.historySaved === true;
    state.historyExcluded = saved.historyExcluded === true;
    state.currentPage = pageIds.includes(saved.currentPage) ? saved.currentPage : 'setup';
    if (saved.studentName) elements.studentName.value = saved.studentName;
    if (typeof saved.material === 'string') elements.studyMaterial.value = saved.material;
    if (state.material !== elements.studyMaterial.value) state.studyConversation = [];
    state.material = elements.studyMaterial.value;
    if (state.materialFileName) {
      elements.materialFileName.textContent = `Materi dari berkas: ${state.materialFileName}`;
    }
  } catch (error) {
    console.error('Data sesi lokal InBlock tidak dapat dibaca:', error);
    localStorage.removeItem(STORAGE_KEY);
  }
}

function saveSession() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      quiz: state.quiz,
      quizSource: state.quizSource,
      quizMaterial: state.quizMaterial,
      quizSubmitted: state.quizSubmitted,
      score: state.score,
      passed: state.passed,
      material: state.material,
      materialFileName: state.materialFileName,
      studySummary: state.studySummary,
      studySummaryMaterial: state.studySummaryMaterial,
      studySummaryReused: state.studySummaryReused,
      studyConversation: state.studyConversation.slice(-30),
      sessionMinutes: state.sessionMinutes,
      blockedCount: state.blockedCount,
      historySessionId: state.historySessionId,
      historyStartedAt: state.historyStartedAt,
      historySaved: state.historySaved,
      historyExcluded: state.historyExcluded,
      currentPage: state.currentPage,
      studentName: elements.studentName.value
    }));
  } catch (error) {
    console.error('Data sesi InBlock tidak dapat disimpan:', error);
  }
}

function updatePageNavigation() {
  const pageIndex = pageIds.indexOf(state.currentPage);
  const hasQuiz = ['quiz', 'review', 'unlocked'].includes(state.sessionStatus);
  const completedSteps = state.sessionStatus === 'idle'
    ? 0
    : state.sessionStatus === 'active'
      ? 1
      : 2;

  document.querySelectorAll('.step-navigation-item').forEach((button) => {
    const index = pageIds.indexOf(button.dataset.page);
    const active = index === pageIndex;
    button.classList.toggle('active', active);
    button.classList.toggle('complete', index < completedSteps);
    if (active) button.setAttribute('aria-current', 'step');
    else button.removeAttribute('aria-current');
  });

  elements.previousPageBtn.hidden = pageIndex === 0;
  elements.nextPageBtn.hidden = pageIndex === pageIds.length - 1;
  elements.nextPageBtn.disabled = state.currentPage === 'focus' &&
    (state.sessionStatus === 'active' || !hasQuiz);
  elements.nextPageBtn.textContent = state.currentPage === 'setup'
    ? 'Mulai sesi'
    : state.sessionStatus === 'idle'
    ? 'Sesi belum dimulai'
    : hasQuiz
      ? 'Buka kuis'
      : 'Sesi sedang berjalan';
  elements.pageProgress.textContent = `Langkah ${pageIndex + 1} dari ${pageIds.length}`;
}

function navigateToPage(page, focusHeading = false) {
  if (!pageIds.includes(page)) return;
  state.currentPage = page;
  document.querySelectorAll('.page-view').forEach((view) => {
    view.hidden = view.id !== `${page}Page`;
  });
  updatePageNavigation();
  saveSession();
  window.scrollTo(0, 0);
  if (focusHeading) document.getElementById(pageHeadings[page]).focus();
}

function openAiSettingsSidebar() {
  if (!elements.aiSettingsDialog.open) elements.aiSettingsDialog.showModal();
}

function scheduleHistorySave() {
  if (
    !state.passed ||
    !state.quizSubmitted ||
    !state.historySessionId ||
    state.historyExcluded ||
    historyClearing
  ) return;
  state.historySaved = false;
  saveSession();
  window.clearTimeout(historySaveTimeout);
  historySaveTimeout = window.setTimeout(() => {
    persistHistoryEntry();
  }, 700);
}

async function persistHistoryEntry() {
  if (
    !state.passed ||
    !state.quizSubmitted ||
    !state.historySessionId ||
    state.historyExcluded ||
    historyClearing
  ) return;
  const isReflection = state.quizSource === 'reflection';
  const status = document.getElementById('historySaveStatus');
  const retryButton = document.getElementById('retrySaveHistoryBtn');
  if (status) {
    status.textContent = 'Menyimpan ringkasan sesi terenkripsi...';
    status.classList.remove('error');
  }
  if (retryButton) retryButton.disabled = true;
  try {
    const entry = {
      session_id: state.historySessionId,
      student_name: elements.studentName.value || 'Pelajar',
      started_at: state.historyStartedAt || new Date().toISOString(),
      duration_minutes: state.sessionMinutes,
      blocked_count: state.blockedCount,
      method: isReflection ? 'reflection' : 'quiz',
      score_percent: isReflection || !state.quiz.length
        ? null
        : Math.round((state.score / state.quiz.length) * 100),
      notes: state.studyNotes,
      summary: state.studySummary,
      material_hash: null
    };
    if (entry.summary) {
      entry.material_hash = await hashMaterial(state.studySummaryMaterial);
    }
    const request = historySaveRequest.catch(() => {}).then(() => api('/api/history', {
      method: 'POST',
      body: JSON.stringify(entry)
    }));
    historySaveRequest = request;
    await request;
    state.historySaveError = '';
    state.historySaved = true;
    if (status) status.textContent = 'Ringkasan dan catatan tersimpan terenkripsi di perangkat ini.';
    saveSession();
  } catch (error) {
    state.historySaveError = error.message;
    state.historySaved = false;
    if (status) {
      status.textContent = `Riwayat belum tersimpan: ${error.message}`;
      status.classList.add('error');
    }
    if (retryButton) retryButton.disabled = false;
    console.error('Riwayat belajar gagal disimpan:', error);
  }
}

function renderHistory(entries) {
  elements.historyEntries.replaceChildren();
  if (!entries.length) {
    const empty = document.createElement('p');
    empty.className = 'empty-state';
    empty.textContent = 'Belum ada sesi belajar yang tersimpan.';
    elements.historyEntries.appendChild(empty);
    elements.clearHistoryBtn.disabled = true;
    return;
  }

  elements.clearHistoryBtn.disabled = false;
  entries.forEach((entry) => {
    const article = document.createElement('article');
    article.className = 'history-entry';
    const heading = document.createElement('header');
    const title = document.createElement('h3');
    title.textContent = entry.student_name || 'Pelajar';
    const date = document.createElement('time');
    date.dateTime = entry.completed_at;
    const parsedDate = new Date(entry.completed_at);
    date.textContent = Number.isNaN(parsedDate.valueOf())
      ? 'Tanggal tidak tersedia'
      : new Intl.DateTimeFormat('id-ID', { dateStyle: 'medium', timeStyle: 'short' }).format(parsedDate);
    heading.append(title, date);
    const meta = document.createElement('p');
    meta.className = 'history-entry-meta';
    const score = entry.method === 'reflection'
      ? 'Refleksi'
      : `Skor ${entry.score_percent}%`;
    meta.textContent = `${entry.duration_minutes} menit · ${score} · ${entry.blocked_count} gangguan diblokir`;
    article.append(heading, meta);

    if (entry.summary?.overview) {
      const summary = document.createElement('p');
      summary.className = 'history-entry-summary';
      summary.textContent = entry.summary.overview;
      article.appendChild(summary);

      const summaryDetails = document.createElement('details');
      summaryDetails.className = 'history-summary-details';
      const summaryToggle = document.createElement('summary');
      summaryToggle.textContent = 'Buka ringkasan lengkap';
      summaryDetails.appendChild(summaryToggle);

      if (entry.summary.key_points?.length) {
        const keyPointsHeading = document.createElement('strong');
        keyPointsHeading.textContent = 'Poin penting';
        const keyPoints = document.createElement('ul');
        entry.summary.key_points.forEach((point) => {
          const item = document.createElement('li');
          item.textContent = point;
          keyPoints.appendChild(item);
        });
        summaryDetails.append(keyPointsHeading, keyPoints);
      }

      if (entry.summary.glossary?.length) {
        const glossaryHeading = document.createElement('strong');
        glossaryHeading.textContent = 'Glosarium';
        const glossary = document.createElement('ul');
        entry.summary.glossary.forEach((entryTerms) => {
          Object.entries(entryTerms).forEach(([term, meaning]) => {
            const item = document.createElement('li');
            const termLabel = document.createElement('strong');
            termLabel.textContent = `${term}: `;
            item.append(termLabel, document.createTextNode(meaning));
            glossary.appendChild(item);
          });
        });
        if (glossary.childElementCount) {
          summaryDetails.append(glossaryHeading, glossary);
        }
      }

      article.appendChild(summaryDetails);
    }
    if (entry.notes) {
      const notes = document.createElement('p');
      notes.className = 'history-entry-notes';
      notes.textContent = `Catatan: ${entry.notes}`;
      article.appendChild(notes);
    }
    elements.historyEntries.appendChild(article);
  });
}

async function loadHistory() {
  elements.historyStatus.textContent = 'Memuat riwayat...';
  try {
    const result = await api('/api/history');
    renderHistory(result.entries);
    elements.historyStatus.textContent = '';
  } catch (error) {
    elements.historyEntries.replaceChildren();
    elements.historyStatus.textContent = `Riwayat tidak dapat dimuat: ${error.message}`;
    elements.historyStatus.classList.add('error');
    return;
  }
  elements.historyStatus.classList.remove('error');
}

async function clearHistory() {
  if (!window.confirm('Hapus semua riwayat belajar yang tersimpan di perangkat ini?')) return;
  window.clearTimeout(historySaveTimeout);
  historyClearing = true;
  elements.clearHistoryBtn.disabled = true;
  try {
    await historySaveRequest.catch(() => {});
    await api('/api/history', { method: 'DELETE' });
    state.historyExcluded = true;
    saveSession();
    renderHistory([]);
    elements.historyStatus.textContent = 'Semua riwayat belajar telah dihapus.';
    elements.historyStatus.classList.remove('error');
    if (state.passed && state.quizSubmitted) renderQuiz();
  } catch (error) {
    elements.historyStatus.textContent = `Riwayat tidak dapat dihapus: ${error.message}`;
    elements.historyStatus.classList.add('error');
    elements.clearHistoryBtn.disabled = false;
  } finally {
    historyClearing = false;
  }
}

function formatTime(seconds) {
  const minutes = Math.floor(seconds / 60).toString().padStart(2, '0');
  const remaining = (seconds % 60).toString().padStart(2, '0');
  return `${minutes}:${remaining}`;
}

function createHistorySessionId() {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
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
  updatePageNavigation();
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

  if (isQuiz && state.quizSource !== 'reflection' && !state.quizGenerationAttempted && (
    state.quizSource !== 'ai' ||
    !state.quiz.length ||
    state.quizMaterial !== state.material
  )) {
    generateQuiz().catch((error) => {
      console.error('Kuis AI gagal dibuat:', error);
    });
  } else if (!isQuiz && !state.quizSubmitted) {
    elements.quizState.className = 'empty-state';
    elements.quizState.textContent = 'Kuis singkat muncul setelah timer selesai. Skor minimal untuk membuka blokir adalah 80%.';
  } else if (state.quiz.length || state.quizSubmitted) {
    renderQuiz();
  }
}

function renderStudyConversation() {
  elements.studyChat.replaceChildren();
  if (!state.studyConversation.length) {
    const empty = document.createElement('p');
    empty.className = 'study-chat-empty';
    empty.textContent = 'Percakapan tentang materi akan muncul di sini.';
    elements.studyChat.appendChild(empty);
    return;
  }

  state.studyConversation.forEach((entry) => {
    const message = document.createElement('article');
    message.className = `study-message ${entry.role}`;
    const label = document.createElement('strong');
    label.textContent = entry.role === 'user' ? 'Kamu' : 'Asisten belajar';
    const content = document.createElement('p');
    content.textContent = entry.content;
    message.append(label, content);
    if (entry.role === 'assistant') {
      if (entry.grounded === false) {
        const grounding = document.createElement('p');
        grounding.className = 'study-grounding';
        grounding.textContent = 'Informasi ini tidak ditemukan dalam materi yang diberikan.';
        message.appendChild(grounding);
      }
      if (entry.simple_analogy) {
        const analogy = document.createElement('p');
        analogy.className = 'study-analogy';
        analogy.textContent = `Analogi: ${entry.simple_analogy}`;
        message.appendChild(analogy);
      }
      (Array.isArray(entry.sources) ? entry.sources : []).forEach((source) => {
        const citation = document.createElement('blockquote');
        citation.textContent = `Sumber: “${source.quote}”`;
        message.appendChild(citation);
      });
    }
    elements.studyChat.appendChild(message);
  });
  elements.studyChat.scrollTop = elements.studyChat.scrollHeight;
}

function setStudyAssistantOpen(isOpen) {
  elements.studyAssistantWindow.classList.toggle('hidden', !isOpen);
  elements.studyAssistantToggle.setAttribute('aria-expanded', String(isOpen));
  elements.studyAssistantToggle.setAttribute(
    'aria-label',
    isOpen ? 'Tutup asisten belajar' : 'Buka asisten belajar'
  );
  if (isOpen) {
    renderStudyConversation();
    elements.studyQuestion.focus();
  } else {
    elements.studyAssistantToggle.focus();
  }
}

async function askStudyQuestion(event) {
  event.preventDefault();
  if (state.studyQuestionPending) return;
  const question = elements.studyQuestion.value.trim();
  const material = elements.studyMaterial.value.trim();
  if (!material) {
    elements.studyAssistantStatus.textContent = 'Isi atau unggah materi terlebih dahulu.';
    elements.studyMaterial.focus();
    return;
  }
  if (material.length > 30000) {
    elements.studyAssistantStatus.textContent =
      'Materi untuk asisten AI maksimal 30.000 karakter.';
    elements.studyMaterial.focus();
    return;
  }
  if (!question) {
    elements.studyAssistantStatus.textContent = 'Tulis pertanyaan terlebih dahulu.';
    elements.studyQuestion.focus();
    return;
  }

  state.studyQuestionPending = true;
  elements.studyQuestion.disabled = true;
  elements.askStudyQuestionBtn.disabled = true;
  elements.studyAssistantStatus.textContent = 'Asisten sedang membaca materi dan menyiapkan jawaban...';
  try {
    const result = await api('/api/ai/explain', {
      method: 'POST',
      body: JSON.stringify({
        material,
        question,
        history: state.studyConversation.slice(-6).map((entry) => ({
          role: entry.role,
          content: entry.content
        }))
      })
    });
    if (elements.studyMaterial.value.trim() !== material) {
      throw new Error('Materi berubah saat jawaban dibuat. Tanyakan kembali berdasarkan materi terbaru.');
    }
    state.studyConversation.push(
      { role: 'user', content: question },
      {
        role: 'assistant',
        content: result.answer,
        simple_analogy: result.simple_analogy,
        sources: result.sources,
        grounded: result.grounded
      }
    );
    state.studyConversation = state.studyConversation.slice(-30);
    state.material = material;
    saveSession();
    renderStudyConversation();
    elements.studyQuestion.value = '';
    elements.studyAssistantStatus.textContent = 'Jawaban selesai. Tanyakan hal lain untuk melanjutkan belajar.';
  } catch (error) {
    elements.studyAssistantStatus.textContent = `Pertanyaan belum dapat dijawab: ${error.message}`;
  } finally {
    state.studyQuestionPending = false;
    elements.studyQuestion.disabled = false;
    elements.askStudyQuestionBtn.disabled = false;
  }
}

async function generateQuiz() {
  if (state.quizGenerating) return;
  state.quizGenerating = true;
  state.quizGenerationAttempted = true;
  state.material = elements.studyMaterial.value.trim();
  state.quiz = [];
  state.quizSource = '';
  state.quizMaterial = '';
  elements.quizState.className = 'empty-state';
  elements.quizState.textContent = state.aiSettings.provider === 'ollama'
    ? 'Meminta Ollama membuat kuis lokal. Model lokal bisa memerlukan beberapa menit, terutama saat pertama kali digunakan...'
    : 'Meminta AI membuat kuis dari materi belajar...';
  try {
    const result = await api('/api/ai/quiz', {
      method: 'POST',
      body: JSON.stringify({ material: state.material })
    });
    state.quiz = result.questions;
    state.quizSource = 'ai';
    state.quizMaterial = state.material;
    state.quizSubmitted = false;
    state.score = 0;
    state.passed = false;
    saveSession();
    renderQuiz();
  } catch (error) {
    elements.quizState.className = 'empty-state';
    elements.quizState.textContent = '';
    const message = document.createElement('p');
    message.textContent = `Kuis AI tidak dapat dibuat: ${error.message}`;
    const settingsLink = document.createElement('button');
    settingsLink.className = 'text-btn';
    settingsLink.type = 'button';
    settingsLink.textContent = 'Buka pengaturan AI';
    settingsLink.addEventListener('click', () => {
      openAiSettingsSidebar();
      elements.aiEndpoint.focus();
    });
    const retryButton = document.createElement('button');
    retryButton.className = 'secondary-btn full-width';
    retryButton.type = 'button';
    retryButton.textContent = 'Coba buat kuis lagi';
    retryButton.addEventListener('click', () => {
      state.quizGenerationAttempted = false;
      generateQuiz().catch((retryError) => {
        console.error('Kuis AI gagal dibuat:', retryError);
      });
    });
    const reflectionLabel = document.createElement('label');
    reflectionLabel.htmlFor = 'emergencyReflection';
    reflectionLabel.textContent =
      'Atau tulis refleksi tentang hal yang dipelajari (minimal 30 karakter):';
    const reflectionInput = document.createElement('textarea');
    reflectionInput.id = 'emergencyReflection';
    reflectionInput.minLength = 30;
    reflectionInput.maxLength = 5000;
    reflectionInput.rows = 4;
    reflectionInput.placeholder =
      'Jelaskan satu konsep dari materi dan apa yang Anda pahami.';
    const reflectionButton = document.createElement('button');
    reflectionButton.className = 'secondary-btn full-width';
    reflectionButton.type = 'button';
    reflectionButton.textContent = 'Selesaikan sesi dengan refleksi';
    reflectionButton.addEventListener('click', async () => {
      const reflection = reflectionInput.value.trim();
      if (reflection.length < 30) {
        reflectionInput.setCustomValidity('Tulis refleksi minimal 30 karakter.');
        reflectionInput.reportValidity();
        return;
      }
      reflectionInput.setCustomValidity('');
      reflectionButton.disabled = true;
      try {
        await api('/api/session/reflection', {
          method: 'POST',
          body: JSON.stringify({ reflection })
        });
        state.quizSource = 'reflection';
        state.quizSubmitted = true;
        state.passed = true;
        state.score = 0;
        saveSession();
        renderQuiz();
        scheduleHistorySave();
        await refreshStatus();
      } catch (reflectionError) {
        reflectionInput.setCustomValidity(reflectionError.message);
        reflectionInput.reportValidity();
        reflectionButton.disabled = false;
      }
    });
    elements.quizState.append(
      message,
      settingsLink,
      retryButton,
      reflectionLabel,
      reflectionInput,
      reflectionButton
    );
  } finally {
    state.quizGenerating = false;
  }
}

function renderQuiz() {
  if (state.quizSubmitted) {
    elements.quizState.className = '';
    elements.quizState.innerHTML = `
      <div class="result-box ${state.passed ? '' : 'failed'}">
        <strong>${escapeHtml(elements.studentName.value || 'Pelajar')}</strong>,
        ${state.quizSource === 'reflection'
          ? 'refleksi darurat diterima.'
          : `skor Anda ${state.score} dari ${state.quiz.length}.`}
        ${state.passed ? 'Sesi selesai dan blokir telah dibuka.' : 'Belum mencapai 80%. Tinjau materi lalu coba lagi.'}
      </div>
      ${state.passed ? renderStudySummary() : ''}
      ${state.passed ? '' : '<button id="retryQuizBtn" class="secondary-btn full-width" type="button">Coba lagi</button>'}
      ${state.passed ? '<p id="historySaveStatus" class="history-save-status" role="status" aria-live="polite"></p><button id="retrySaveHistoryBtn" class="secondary-btn full-width" type="button">Coba simpan riwayat</button>' : ''}
      ${state.passed ? '<p id="shutdownStatus" class="notice" role="status" aria-live="polite"></p><button id="shutdownAgentBtn" class="secondary-btn full-width" type="button">Selesai dan keluar dari InBlock</button>' : ''}
    `;
    document.getElementById('retryQuizBtn')?.addEventListener('click', retryQuiz);
    document.getElementById('shutdownAgentBtn')?.addEventListener('click', async (event) => {
      const button = event.currentTarget;
      const status = document.getElementById('shutdownStatus');
      button.disabled = true;
      button.textContent = 'Menutup InBlock...';
      try {
        await api('/api/shutdown', {
          method: 'POST',
          body: JSON.stringify({})
        });
      } catch (error) {
        status.textContent = error.message;
        status.classList.add('error');
        button.disabled = false;
        button.textContent = 'Selesai dan keluar dari InBlock';
      }
    });
    const historyStatus = document.getElementById('historySaveStatus');
    const retrySaveHistoryBtn = document.getElementById('retrySaveHistoryBtn');
    if (historyStatus) {
      historyStatus.textContent = state.historyExcluded
        ? 'Penyimpanan riwayat dinonaktifkan setelah riwayat dihapus.'
        : state.historySaveError || (state.historySaved
          ? 'Ringkasan dan catatan tersimpan terenkripsi di perangkat ini.'
          : 'Sesi selesai. Menyimpan riwayat belajar...');
      historyStatus.classList.toggle('error', Boolean(state.historySaveError));
    }
    if (retrySaveHistoryBtn) {
      retrySaveHistoryBtn.classList.toggle('hidden', state.historyExcluded);
      retrySaveHistoryBtn.addEventListener('click', persistHistoryEntry);
    }
    document.getElementById('generateStudySummaryBtn')?.addEventListener(
      'click',
      generateStudySummary
    );
    document.getElementById('studyNotes')?.addEventListener('input', (event) => {
      state.studyNotes = event.currentTarget.value.slice(0, 5000);
      saveSession();
      scheduleHistorySave();
    });
    if (
      state.passed &&
      (!state.studySummary || state.studySummaryMaterial !== state.material) &&
      !state.studySummaryGenerating &&
      !state.studySummaryError
    ) {
      generateStudySummary().catch((error) => {
        console.error('Ringkasan belajar gagal dibuat:', error);
      });
    }
    return;
  }
  if (!state.quiz.length) {
    elements.quizState.className = 'empty-state';
    elements.quizState.textContent = state.quizGenerating
      ? state.aiSettings.provider === 'ollama'
        ? 'Ollama sedang membuat kuis lokal. Ini dapat memerlukan beberapa menit...'
        : 'Meminta AI membuat kuis dari materi belajar...'
      : 'Kuis AI akan dibuat setelah timer selesai. Skor minimal untuk membuka blokir adalah 80%.';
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

function renderStudySummary() {
  const summary = state.studySummaryMaterial === state.material
    ? state.studySummary
    : null;
  if (!summary) {
    const error = state.studySummaryError
      ? `<p class="summary-error" role="alert">${escapeHtml(state.studySummaryError)}</p>`
      : '';
    return `
      <section class="summary-box" aria-labelledby="studySummaryHeading">
        <strong id="studySummaryHeading">Ringkasan belajar</strong>
        <p>Buat rangkuman materi, poin penting, dan glosarium untuk membantu mengingat hasil belajar.</p>
        ${error}
        <button id="generateStudySummaryBtn" class="secondary-btn full-width" type="button" ${state.studySummaryGenerating ? 'disabled' : ''}>
          ${state.studySummaryGenerating ? 'Menyusun ringkasan...' : 'Buat ringkasan belajar'}
        </button>
      </section>
    `;
  }

  const keyPoints = summary.key_points.map((point) =>
    `<li>${escapeHtml(point)}</li>`
  ).join('');
  const glossary = summary.glossary.map((entry) =>
    Object.entries(entry).map(([term, meaning]) =>
      `<li><strong>${escapeHtml(term)}</strong>: ${escapeHtml(meaning)}</li>`
    ).join('')
  ).join('');
  return `
    <section class="summary-box study-summary" aria-labelledby="studySummaryHeading">
      <strong id="studySummaryHeading">Ringkasan belajar</strong>
      <p class="summary-overview">${escapeHtml(summary.overview)}</p>
      <h3>Poin penting</h3>
      <ul>${keyPoints}</ul>
      ${glossary ? `<h3>Glosarium</h3><ul>${glossary}</ul>` : ''}
      <label for="studyNotes">Catatan pribadi</label>
      <textarea id="studyNotes" rows="4" maxlength="5000" placeholder="Tambahkan pemahaman atau catatan Anda sendiri...">${escapeHtml(state.studyNotes)}</textarea>
      <p class="summary-save-status">${state.studySummaryReused
    ? 'Ringkasan digunakan kembali dari riwayat materi yang identik.'
    : 'Ringkasan dan catatan disimpan terenkripsi di riwayat lokal.'}</p>
    </section>
  `;
}

async function generateStudySummary() {
  if (state.studySummaryGenerating) return;
  const sourceMaterial = elements.studyMaterial.value;
  const material = sourceMaterial.trim();
  if (!material) {
    state.studySummaryError = 'Materi belajar tidak tersedia untuk diringkas.';
    renderQuiz();
    return;
  }
  if (material.length > 30000) {
    state.studySummaryError = 'Materi untuk ringkasan AI maksimal 30.000 karakter.';
    renderQuiz();
    return;
  }

  state.material = sourceMaterial;
  state.studySummaryGenerating = true;
  state.studySummaryError = '';
  renderQuiz();
  try {
    const materialHash = await hashMaterial(sourceMaterial);
    let history;
    try {
      history = await api('/api/history');
    } catch (error) {
      console.warn('Ringkasan tersimpan tidak dapat dicari; membuat ringkasan baru:', error);
    }
    const matchingEntry = history?.entries?.find((entry) =>
      entry.material_hash === materialHash &&
      entry.summary &&
      typeof entry.summary.overview === 'string' &&
      Array.isArray(entry.summary.key_points) &&
      Array.isArray(entry.summary.glossary)
    );
    if (matchingEntry) {
      if (elements.studyMaterial.value !== sourceMaterial) {
        throw new Error('Materi berubah saat ringkasan dicari. Silakan coba kembali.');
      }
      state.studySummary = matchingEntry.summary;
      state.studySummaryMaterial = sourceMaterial;
      state.studySummaryReused = true;
      state.studyNotes = matchingEntry.session_id === state.historySessionId
        ? matchingEntry.notes || ''
        : '';
      saveSession();
      renderQuiz();
      await persistHistoryEntry();
      return;
    }

    const result = await api('/api/ai/summary', {
      method: 'POST',
      body: JSON.stringify({ material })
    });
    if (elements.studyMaterial.value !== sourceMaterial) {
      throw new Error('Materi berubah saat ringkasan dibuat. Silakan buat ringkasan kembali.');
    }
    state.studySummary = {
      overview: result.overview,
      key_points: result.key_points,
      glossary: result.glossary
    };
    state.studySummaryMaterial = sourceMaterial;
    state.studySummaryReused = false;
    state.studyNotes = '';
    saveSession();
    renderQuiz();
    await persistHistoryEntry();
  } catch (error) {
    state.studySummaryError = `Ringkasan belum dapat dibuat: ${error.message}`;
  } finally {
    state.studySummaryGenerating = false;
    renderQuiz();
  }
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
    if (state.passed) scheduleHistorySave();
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
  const previousStatus = state.sessionStatus;
  const status = await api('/api/session/status');
  state.sessionStatus = status.state;
  state.remainingSeconds = status.remaining_seconds;
  state.sessionMinutes = status.duration_minutes || state.sessionMinutes;
  if (Number.isInteger(status.blocked_app_count)) {
    state.agentBlockedCount = status.blocked_app_count;
  }
  renderSessionStatus();
  if (
    previousStatus === 'active' &&
    ['quiz', 'review'].includes(state.sessionStatus)
  ) {
    navigateToPage('understanding', true);
  }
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
  if (!Number.isInteger(minutes) || minutes < MIN_SESSION_MINUTES || minutes > 120) {
    alert('Durasi sesi harus antara 15 dan 120 menit.');
    elements.duration.focus();
    return;
  }
  if (!state.aiSettings.configured) {
    openAiSettingsSidebar();
    alert('Atur URL dasar dan model AI terlebih dahulu agar kuis dapat dibuat setelah sesi.');
    elements.aiEndpoint.focus();
    return;
  }
  const material = elements.studyMaterial.value.trim();
  if (!material) {
    alert('Isi atau unggah materi belajar sebelum memulai sesi.');
    elements.studyMaterial.focus();
    return;
  }
  if (material.length > 30000) {
    alert('Materi untuk kuis AI maksimal 30.000 karakter. Ringkas materi sebelum memulai sesi.');
    elements.studyMaterial.focus();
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
    state.material = material;
    state.quiz = [];
    state.quizSource = '';
    state.quizMaterial = '';
    state.quizGenerationAttempted = false;
    state.quizSubmitted = false;
    state.score = 0;
    state.passed = false;
    state.studySummary = null;
    state.studySummaryMaterial = '';
    state.studySummaryReused = false;
    state.studySummaryError = '';
    state.studySummaryGenerating = false;
    state.studyNotes = '';
    state.blockedCount = 0;
    state.historySessionId = createHistorySessionId();
    state.historyStartedAt = new Date().toISOString();
    state.historySaveError = '';
    state.historySaved = false;
    state.historyExcluded = false;
    saveSession();
    navigateToPage('focus', true);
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
  const appsTab = document.getElementById('appsTab');
  const websitesTab = document.getElementById('websitesTab');
  appsTab.classList.toggle('selected', appsSelected);
  appsTab.setAttribute('aria-selected', String(appsSelected));
  appsTab.tabIndex = appsSelected ? 0 : -1;
  websitesTab.classList.toggle('selected', !appsSelected);
  websitesTab.setAttribute('aria-selected', String(!appsSelected));
  websitesTab.tabIndex = appsSelected ? -1 : 0;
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
  const eventSource = new EventSource(eventStreamUrl());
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
  document.querySelectorAll('.step-navigation-item').forEach((button) => {
    button.addEventListener('click', () => navigateToPage(button.dataset.page, true));
  });
  elements.previousPageBtn.addEventListener('click', () => {
    const pageIndex = pageIds.indexOf(state.currentPage);
    navigateToPage(pageIds[Math.max(0, pageIndex - 1)], true);
  });
  elements.nextPageBtn.addEventListener('click', () => {
    if (state.currentPage === 'setup') {
      startSession();
      return;
    }
    if (state.currentPage === 'focus' && ['quiz', 'review', 'unlocked'].includes(state.sessionStatus)) {
      navigateToPage('understanding', true);
    }
  });
  elements.aiEndpoint.addEventListener('input', markAiSettingsDirty);
  elements.aiModel.addEventListener('input', markAiSettingsDirty);
  elements.aiApiKey.addEventListener('input', markAiSettingsDirty);
  elements.clearAiApiKey.addEventListener('change', markAiSettingsDirty);
  elements.aiProvider.addEventListener('change', () => {
    selectAiProvider(elements.aiProvider.value);
    markAiSettingsDirty();
  });
  elements.uploadMaterialBtn.addEventListener('click', uploadMaterial);
  elements.studyQuestionForm.addEventListener('submit', askStudyQuestion);
  elements.studyAssistantToggle.addEventListener('click', () => {
    setStudyAssistantOpen(elements.studyAssistantWindow.classList.contains('hidden'));
  });
  elements.closeStudyAssistantBtn.addEventListener('click', () => {
    setStudyAssistantOpen(false);
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && elements.aiSettingsDialog.open) {
      elements.aiSettingsDialog.close();
      return;
    }
    if (event.key === 'Escape' && !elements.studyAssistantWindow.classList.contains('hidden')) {
      setStudyAssistantOpen(false);
    }
  });
  elements.saveAiSettingsBtn.addEventListener('click', () => saveAiSettings());
  elements.testAiConnectionBtn.addEventListener('click', () => saveAiSettings(true));
  elements.openAiSettingsBtn.addEventListener('click', openAiSettingsSidebar);
  elements.closeAiSettingsBtn.addEventListener('click', () => elements.aiSettingsDialog.close());
  document.getElementById('manageBlocklistBtn').addEventListener('click', () => openManager('apps'));
  document.getElementById('focusManageBtn').addEventListener('click', () => openManager('apps'));
  document.getElementById('openHistoryBtn').addEventListener('click', async () => {
    elements.historyDialog.showModal();
    if (state.passed && state.quizSubmitted) await persistHistoryEntry();
    await loadHistory();
  });
  document.getElementById('closeHistoryBtn').addEventListener('click', () => elements.historyDialog.close());
  elements.clearHistoryBtn.addEventListener('click', clearHistory);
  document.getElementById('closeManagerBtn').addEventListener('click', () => elements.manager.close());
  document.getElementById('returnStudyBtn').addEventListener('click', () => elements.blockOverlay.classList.add('hidden'));
  document.getElementById('appsTab').addEventListener('click', () => setManagerTab('apps'));
  document.getElementById('websitesTab').addEventListener('click', () => setManagerTab('websites'));
  document.querySelector('[role="tablist"]').addEventListener('keydown', (event) => {
    const tabs = [
      document.getElementById('appsTab'),
      document.getElementById('websitesTab')
    ];
    const currentIndex = tabs.indexOf(document.activeElement);
    if (currentIndex === -1) return;

    let nextIndex;
    if (event.key === 'ArrowRight') {
      nextIndex = (currentIndex + 1) % tabs.length;
    } else if (event.key === 'ArrowLeft') {
      nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
    } else if (event.key === 'Home') {
      nextIndex = 0;
    } else if (event.key === 'End') {
      nextIndex = tabs.length - 1;
    } else {
      return;
    }

    event.preventDefault();
    const nextTab = tabs[nextIndex];
    setManagerTab(nextTab.id === 'appsTab' ? 'apps' : 'websites');
    nextTab.focus();
  });
  document.querySelectorAll('.source-btn').forEach((button) => {
    button.addEventListener('click', () => selectSource(button.dataset.source));
  });
  document.getElementById('addAppsBtn').addEventListener('click', addSelectedApps);
  document.getElementById('browseExeBtn').addEventListener('click', browseExecutable);
  document.getElementById('addWebsiteForm').addEventListener('submit', addWebsite);
  elements.choiceSearch.addEventListener('input', renderAppChoices);
  elements.duration.addEventListener('input', () => {
    const minutes = Math.max(MIN_SESSION_MINUTES, Math.min(120, Number(elements.duration.value) || 45));
    if (!['active', 'quiz', 'review'].includes(state.sessionStatus)) {
      elements.timerDisplay.textContent = formatTime(minutes * 60);
    }
  });
  elements.studyMaterial.addEventListener('input', () => {
    const material = elements.studyMaterial.value;
    const summaryWasVisible = Boolean(state.studySummary) ||
      state.studySummaryGenerating ||
      Boolean(state.studySummaryError);
    if (material !== state.material) {
      state.studyConversation = [];
      renderStudyConversation();
      elements.studyAssistantStatus.textContent = '';
      state.studySummaryError = '';
    }
    if (
      state.studySummaryMaterial &&
      material !== state.studySummaryMaterial
    ) {
      state.studySummary = null;
      state.studySummaryMaterial = '';
      state.studySummaryReused = false;
      state.studyNotes = '';
      state.studySummaryError = '';
    }
    state.material = material;
    if (state.materialFileName) {
      state.materialFileName = '';
      elements.materialFileName.textContent = 'Materi diubah secara manual.';
    }
    saveSession();
    if (summaryWasVisible && state.quizSubmitted && state.passed) renderQuiz();
  });
  renderStudyConversation();
  elements.studentName.addEventListener('input', saveSession);
}

function showAiSettings(settings) {
  state.aiSettings = settings;
  elements.aiProvider.value = settings.provider || 'openai-compatible';
  if (settings.configured) {
    elements.aiEndpoint.value = settings.endpoint || '';
    elements.aiModel.value = settings.model || '';
  } else {
    selectAiProvider(elements.aiProvider.value);
  }
  elements.aiApiKey.value = '';
  elements.clearAiApiKey.checked = false;
  elements.aiConfigBadge.textContent = settings.configured
    ? `Terkonfigurasi · ${elements.aiModel.value}`
    : 'Belum dikonfigurasi';
  elements.aiConfigBadge.classList.toggle('connected', settings.configured);
  elements.aiSettingsStatus.textContent = settings.configured
    ? `Konfigurasi tersimpan${settings.has_api_key ? ' · API key terenkripsi tersimpan' : ' · tanpa API key (cocok untuk server lokal)'}.`
    : 'Atur endpoint dan model API AI sebelum memulai sesi.';
}

function selectAiProvider(provider) {
  const presets = {
    'openai-compatible': {
      endpoint: 'https://api.openai.com/v1',
      model: 'gpt-4o-mini',
      helper: 'Gunakan penyedia OpenAI-compatible; isi API key dari penyedia Anda.'
    },
    openrouter: {
      endpoint: 'https://openrouter.ai/api/v1',
      model: 'google/gemma-4-31b-it:free',
      helper: 'Request menggunakan model OpenRouter yang tertulis di kolom Nama model. Ganti dengan ID model yang tersedia, misalnya openai/gpt-4o-mini. Masukkan API key OpenRouter.'
    },
    gemini: {
      endpoint: 'https://generativelanguage.googleapis.com/v1beta/openai',
      model: 'gemini-3.8-flash',
      helper: 'Masukkan API key Gemini dari Google AI Studio. Model dan endpoint sudah diatur otomatis; kuota dan ketersediaan model mengikuti akun Google AI Studio Anda.'
    },
    ollama: {
      endpoint: 'http://localhost:11434/v1',
      model: 'qwen2.5:3b',
      helper: 'Ollama harus terinstal dan berjalan. Preset Qwen 2.5 3B lebih ringan untuk komputer dengan ruang terbatas; Anda dapat memilih model Ollama lain yang sudah diunduh.'
    }
  };
  const preset = presets[provider];
  if (preset) {
    elements.aiEndpoint.value = preset.endpoint;
    elements.aiModel.value = preset.model;
    elements.aiProviderHelp.textContent = preset.helper;
    return;
  }
  elements.aiProviderHelp.textContent =
    'Masukkan URL yang kompatibel dengan OpenAI Chat Completions dan nama model pilihan Anda.';
}

function markAiSettingsDirty() {
  state.aiSettings.configured = false;
  elements.aiConfigBadge.textContent = 'Perlu disimpan';
  elements.aiConfigBadge.classList.remove('connected');
  elements.aiSettingsStatus.textContent =
    'Perubahan belum disimpan. Simpan dan uji koneksi sebelum memulai sesi.';
}

async function saveAiSettings(testConnection = false) {
  elements.saveAiSettingsBtn.disabled = true;
  elements.testAiConnectionBtn.disabled = true;
  elements.aiSettingsStatus.textContent = testConnection
    ? 'Menyimpan pengaturan dan menguji koneksi...'
    : 'Menyimpan pengaturan AI...';
  try {
    const settings = await api('/api/ai/settings', {
      method: 'POST',
      body: JSON.stringify({
        provider: elements.aiProvider.value,
        endpoint: elements.aiEndpoint.value.trim(),
        model: elements.aiModel.value.trim(),
        api_key: elements.aiApiKey.value,
        clear_api_key: elements.clearAiApiKey.checked
      })
    });
    showAiSettings(settings);
    if (testConnection) {
      elements.aiSettingsStatus.textContent = 'Konfigurasi tersimpan. Menguji koneksi API...';
      const result = await api('/api/ai/test', {
        method: 'POST',
        body: JSON.stringify({})
      });
      elements.aiConfigBadge.textContent = `Terhubung · ${elements.aiModel.value}`;
      elements.aiSettingsStatus.textContent = result.message;
    }
  } catch (error) {
    elements.aiSettingsStatus.textContent = error.message;
  } finally {
    elements.saveAiSettingsBtn.disabled = false;
    elements.testAiConnectionBtn.disabled = false;
  }
}

async function uploadMaterial() {
  const file = elements.materialFile.files[0];
  if (!file) {
    elements.materialFileName.textContent = 'Pilih berkas PDF, TXT, atau Markdown terlebih dahulu.';
    return;
  }

  elements.uploadMaterialBtn.disabled = true;
  elements.materialFileName.textContent = 'Mengunggah dan membaca materi...';
  try {
    const form = new FormData();
    form.append('material', file);
    const result = await api('/api/materials/upload', {
      method: 'POST',
      body: form
    });
    if (result.text !== elements.studyMaterial.value) {
      state.studyConversation = [];
    }
    state.material = result.text;
    state.materialFileName = result.filename;
    elements.studyMaterial.value = result.text;
    elements.materialFileName.textContent = `Materi dari berkas: ${result.filename}`;
    elements.materialFile.value = '';
    renderStudyConversation();
    elements.studyAssistantStatus.textContent = '';
    saveSession();
  } catch (error) {
    elements.materialFileName.textContent = error.message;
  } finally {
    elements.uploadMaterialBtn.disabled = false;
  }
}

async function initialize() {
  loadSavedSession();
  bindEvents();
  try {
    const [blocklist, websites, presets, session, aiSettings] = await Promise.all([
      api('/api/blocklist'),
      api('/api/websites'),
      api('/api/blocklist/presets'),
      api('/api/session/status'),
      api('/api/ai/settings')
    ]);
    state.apps = blocklist.apps;
    state.websites = websites.websites;
    state.presets = presets.presets;
    state.sessionStatus = session.state;
    showAiSettings(aiSettings);
    state.remainingSeconds = session.remaining_seconds;
    state.sessionMinutes = session.duration_minutes || state.sessionMinutes;
    state.duration = Number(elements.duration.value) || 45;
    if (
      (
        ['active', 'quiz', 'review', 'unlocked'].includes(session.state) ||
        (state.passed && state.quizSubmitted)
      ) &&
      !state.historySessionId
    ) {
      state.historySessionId = createHistorySessionId();
      const elapsedSeconds = Math.max(
        0,
        state.sessionMinutes * 60 - state.remainingSeconds
      );
      state.historyStartedAt = new Date(Date.now() - elapsedSeconds * 1000).toISOString();
      saveSession();
    }
    try {
      const history = await api('/api/history');
      const entry = history.entries.find(
        (savedEntry) => savedEntry.session_id === state.historySessionId
      );
      if (entry && !state.historyExcluded) {
        state.studyNotes = entry.notes || '';
        state.historySaved = true;
        if (entry.material_hash && entry.summary) {
          const currentMaterialHash = await hashMaterial(state.material);
          if (entry.material_hash === currentMaterialHash) {
            state.studySummary = entry.summary;
            state.studySummaryMaterial = state.material;
            state.studySummaryReused = true;
          }
        } else if (
          !entry.material_hash &&
          entry.summary &&
          state.studySummary &&
          state.studySummaryMaterial === state.material
        ) {
          state.studySummary = entry.summary;
        }
      } else {
        state.historySaved = false;
      }
    } catch (error) {
      state.historySaveError = `Riwayat belum dapat dipulihkan: ${error.message}`;
      state.historySaved = false;
      console.error('Riwayat belajar tidak dapat dipulihkan:', error);
    }
    saveSession();
    if (['active', 'quiz', 'review'].includes(session.state)) {
      state.sessionMinutes = state.sessionMinutes || state.duration;
    }
    renderAppChoices();
    renderSessionStatus();
    const initialPage = ['quiz', 'review', 'unlocked'].includes(session.state)
      ? 'understanding'
      : session.state === 'active'
        ? 'focus'
        : state.currentPage;
    navigateToPage(initialPage);
    if (state.passed && state.quizSubmitted) scheduleHistorySave();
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
