/** Client HTTP du micro-service IA (FastAPI). */
export class AiServiceError extends Error {}

export const createAiClient = (baseUrl, { timeoutMs = 90_000 } = {}) => {
  const call = async (path, options = {}) => {
    let response;
    try {
      response = await fetch(`${baseUrl}${path}`, {
        ...options,
        headers: { 'content-type': 'application/json', ...options.headers },
        signal: AbortSignal.timeout(timeoutMs),
      });
    } catch (err) {
      throw new AiServiceError(`Service IA injoignable : ${err.message}`);
    }
    if (!response.ok) {
      throw new AiServiceError(`Service IA : HTTP ${response.status}`);
    }
    return response.json();
  };

  return {
    ask: (question) => call('/ask', { method: 'POST', body: JSON.stringify({ question }) }),
    listDocuments: () => call('/documents'),
    reindex: () => call('/ingest', { method: 'POST' }),
  };
};
