let apiToken = document.querySelector('meta[name="inblock-token"]')?.content || '';

async function readPayload(response) {
  if (response.status === 204) return {};
  const body = await response.text();
  if (!body) return {};
  try {
    return JSON.parse(body);
  } catch {
    throw new Error(
      `Agent mengembalikan respons non-JSON (HTTP ${response.status}: ${body.slice(0, 100)}). ` +
      'Jalankan agent InBlock dan buka aplikasi melalui http://127.0.0.1:8765.'
    );
  }
}

async function refreshApiToken() {
  const response = await fetch('/', { cache: 'no-store' });
  if (!response.ok) {
    throw new Error(`Token sesi agent tidak dapat diperbarui (HTTP ${response.status}).`);
  }
  const page = new DOMParser().parseFromString(await response.text(), 'text/html');
  const refreshedToken = page.querySelector('meta[name="inblock-token"]')?.content;
  if (!refreshedToken) {
    throw new Error('Token sesi agent tidak ditemukan. Muat ulang aplikasi InBlock.');
  }
  apiToken = refreshedToken;
}

export function eventStreamUrl() {
  return `/api/events?token=${encodeURIComponent(apiToken)}`;
}

export async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const requiresToken = path === '/api/history' ||
    (options.method && options.method !== 'GET');
  if (requiresToken) {
    headers.set('X-InBlock-Token', apiToken);
  }
  if (options.method && options.method !== 'GET') {
    if (!(options.body instanceof FormData)) {
      headers.set('Content-Type', 'application/json');
    }
  }
  const request = () => fetch(path, { ...options, headers });
  let response = await request();
  let payload = await readPayload(response);
  if (
    requiresToken &&
    response.status === 403 &&
    payload.error === 'Token sesi agent tidak valid.'
  ) {
    await refreshApiToken();
    headers.set('X-InBlock-Token', apiToken);
    response = await request();
    payload = await readPayload(response);
  }
  if (!response.ok) {
    throw new Error(payload.error || `Permintaan gagal (${response.status}).`);
  }
  return payload;
}
