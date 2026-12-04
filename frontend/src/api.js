const TOKEN_KEY = 'campusbot.token';

export const getToken = () => {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
};

export const setToken = (token) => {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* stockage indisponible : la session ne survivra pas au rechargement */
  }
};

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

const send = async (path, { method = 'GET', body } = {}) => {
  const isForm = body instanceof FormData;
  const headers = isForm ? {} : { 'content-type': 'application/json' };
  const token = getToken();
  if (token) headers.authorization = `Bearer ${token}`;
  const response = await fetch(`/api${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(data.error ?? `Erreur ${response.status}`, response.status);
  }
  return response;
};

/** Découpe un flux Server-Sent Events et appelle onEvent(nom, données) pour chaque événement. */
const readEvents = async (response, onEvent) => {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
    let end;
    while ((end = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      const event = block.match(/^event: (.*)$/m)?.[1] ?? 'message';
      const data = block.match(/^data: (.*)$/m)?.[1];
      if (data) onEvent(event, JSON.parse(data));
    }
  }
};

const request = async (path, options) => {
  const response = await send(path, options);
  return response.status === 204 ? null : response.json();
};

export const api = {
  register: (payload) => request('/auth/register', { method: 'POST', body: payload }),
  login: (payload) => request('/auth/login', { method: 'POST', body: payload }),
  me: () => request('/auth/me'),
  ask: (question, conversationId) =>
    request('/chat', { method: 'POST', body: { question, conversationId } }),
  /** Question en streaming : événements meta, sources, token, done, error. */
  askStream: async (question, conversationId, onEvent) => {
    const response = await send('/chat/stream', { method: 'POST', body: { question, conversationId } });
    await readEvents(response, onEvent);
  },
  feedback: (messageId, value) =>
    request(`/messages/${messageId}/feedback`, { method: 'PUT', body: { value } }),
  stats: () => request('/admin/stats'),
  conversations: () => request('/conversations'),
  messages: (id) => request(`/conversations/${id}/messages`),
  documents: () => request('/documents'),
  reindex: () => request('/admin/reindex', { method: 'POST' }),
  uploadDocument: (file) => {
    const form = new FormData();
    form.append('file', file);
    return request('/admin/documents', { method: 'POST', body: form });
  },
  deleteDocument: (id) => request(`/admin/documents/${id}`, { method: 'DELETE' }),
  /** Ouvre le PDF dans un nouvel onglet (le jeton est envoyé dans l'en-tête, pas dans l'URL). */
  openDocument: async (id) => {
    const tab = window.open('', '_blank');
    try {
      const blob = await (await send(`/documents/${id}/file`)).blob();
      const url = URL.createObjectURL(blob);
      if (tab) tab.location.href = url;
      else window.location.href = url;
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      tab?.close();
      throw err;
    }
  },
};
