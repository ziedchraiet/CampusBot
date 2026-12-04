import { parseSse } from './sse.js';

/** Client HTTP du micro-service IA (FastAPI). */
export class AiServiceError extends Error {
  /** status : code HTTP renvoyé par le service IA (undefined s'il est injoignable). */
  constructor(message, status) {
    super(message);
    this.status = status;
  }

  /** Erreur due à la requête (fichier refusé, document introuvable…) et non à une panne. */
  get isClientError() {
    return this.status >= 400 && this.status < 500;
  }
}

export const createAiClient = (baseUrl, { timeoutMs = 120_000 } = {}) => {
  const send = async (path, options = {}) => {
    let response;
    try {
      const timeout = AbortSignal.timeout(timeoutMs);
      const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout;
      response = await fetch(`${baseUrl}${path}`, { ...options, signal });
    } catch (err) {
      if (options.signal?.aborted) throw err;
      throw new AiServiceError(`Service IA injoignable : ${err.message}`);
    }
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      const detail = typeof body.detail === 'string' ? body.detail : `Service IA : HTTP ${response.status}`;
      throw new AiServiceError(detail, response.status);
    }
    return response;
  };

  const json = async (path, options = {}) =>
    (await send(path, { ...options, headers: { 'content-type': 'application/json', ...options.headers } })).json();

  return {
    ask: (question) => json('/ask', { method: 'POST', body: JSON.stringify({ question }) }),
    /** Réponse en streaming : itérateur d'événements { event, data } (sources, token, done, error). */
    askStream: async (question, signal) => {
      const response = await send('/ask/stream', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ question }),
        signal,
      });
      return parseSse(response.body);
    },
    listDocuments: () => json('/documents'),
    reindex: () => json('/ingest', { method: 'POST' }),

    uploadDocument: async (buffer, filename) => {
      const form = new FormData();
      form.append('file', new Blob([buffer], { type: 'application/pdf' }), filename);
      return (await send('/documents', { method: 'POST', body: form })).json();
    },
    deleteDocument: async (id) => {
      await send(`/documents/${id}`, { method: 'DELETE' });
    },
    /** Renvoie le PDF sous forme de Buffer. */
    getDocumentFile: async (id) => {
      const response = await send(`/documents/${id}/file`);
      return {
        buffer: Buffer.from(await response.arrayBuffer()),
        disposition: response.headers.get('content-disposition'),
      };
    },
  };
};
