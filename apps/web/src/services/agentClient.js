const API_TOKEN = document.querySelector('meta[name="inblock-token"]')?.content || '';

export function eventStreamUrl() {
  return `/api/events?token=${encodeURIComponent(API_TOKEN)}`;
}

export async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.method && options.method !== 'GET') {
    headers.set('X-InBlock-Token', API_TOKEN);
    if (!(options.body instanceof FormData)) {
      headers.set('Content-Type', 'application/json');
    }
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
