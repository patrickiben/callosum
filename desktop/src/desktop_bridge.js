(() => {
  'use strict';
  let sessionToken = '';
  let queue = Promise.resolve();

  async function boot() {
    const res = await fetch('/session', {
      method: 'GET',
      cache: 'no-store',
      credentials: 'same-origin',
      headers: { 'X-Callosum-Session': 'page' },
    });
    if (!res.ok) {
      throw new Error(`Could not establish local desktop session (HTTP ${res.status}).`);
    }
    const body = await res.json();
    if (!body || typeof body.token !== 'string' || body.token.length < 32) {
      throw new Error('Invalid desktop session token.');
    }
    sessionToken = body.token;
  }

  async function sendRpc(op, payload) {
    if (!sessionToken) {
      await boot();
    }
    const res = await fetch(`/api/rpc/${encodeURIComponent(op)}`, {
      method: 'POST',
      cache: 'no-store',
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        'X-Callosum-Token': sessionToken,
      },
      body: JSON.stringify(payload ?? {}),
    });
    let data = null;
    try {
      data = await res.json();
    } catch {
      throw new Error(`Desktop engine returned non-JSON response (HTTP ${res.status}).`);
    }
    if (!res.ok || (data && typeof data === 'object' && typeof data.error === 'string' && !Array.isArray(data))) {
      throw new Error((data && data.error) || `Desktop RPC '${op}' failed (HTTP ${res.status}).`);
    }
    return data;
  }

  window.callosum = {
    desktop: true,
    async open() {
      queue = boot();
      await queue;
    },
    async request(op, data) {
      const next = queue.then(() => sendRpc(op, data));
      queue = next.catch(() => {});
      return next;
    },
    async saveExport(name, text) {
      return window.callosum.request('save-export', { name, text });
    },
  };
})();
