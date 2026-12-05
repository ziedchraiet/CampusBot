import { AiServiceError } from '../src/aiClient.js';
import { createApp } from '../src/app.js';

/** Dépôt en mémoire : les tests n'ont besoin ni de PostgreSQL ni du service IA. */
export const createFakeRepo = () => {
  const users = [];
  const conversations = [];
  const messages = [];
  const now = () => new Date().toISOString();
  return {
    users,
    conversations,
    messages,
    ping: async () => true,
    migrate: async () => {},
    findUserByEmail: async (email) => users.find((u) => u.email === email) ?? null,
    findUserById: async (id) => users.find((u) => u.id === id) ?? null,
    createUser: async ({ email, passwordHash, fullName, role }) => {
      const user = { id: users.length + 1, email, password_hash: passwordHash, full_name: fullName, role };
      users.push(user);
      return user;
    },
    listConversations: async (userId) => conversations.filter((c) => c.user_id === userId),
    getConversation: async (id, userId) =>
      conversations.find((c) => c.id === id && c.user_id === userId) ?? null,
    createConversation: async (userId, title) => {
      const conversation = { id: conversations.length + 1, user_id: userId, title, updated_at: now() };
      conversations.push(conversation);
      return conversation;
    },
    touchConversation: async () => {},
    listMessages: async (conversationId) => messages.filter((m) => m.conversation_id === conversationId),
    addMessage: async (conversationId, role, content, sources = [], trace = null) => {
      const message = { id: messages.length + 1, conversation_id: conversationId, role, content, sources, trace };
      messages.push(message);
      return { ...message, feedback: null };
    },
    setFeedback: async (messageId, userId, value) => {
      const message = messages.find((m) => m.id === messageId && m.role === 'assistant');
      const conversation = message && conversations.find((c) => c.id === message.conversation_id);
      if (!conversation || conversation.user_id !== userId) return null;
      message.feedback = value;
      return { id: message.id, feedback: value };
    },
    stats: async () => {
      const answers = messages.filter((m) => m.role === 'assistant');
      const sum = (key) => answers.reduce((total, m) => total + (m.trace?.[key] ?? 0), 0);
      return {
        answers: answers.length,
        not_found: answers.filter((m) => m.sources.length === 0).length,
        likes: answers.filter((m) => m.feedback === 1).length,
        dislikes: answers.filter((m) => m.feedback === -1).length,
        cached: answers.filter((m) => m.trace?.cached).length,
        prompt_tokens: sum('prompt_tokens'),
        completion_tokens: sum('completion_tokens'),
        negative: [],
      };
    },
  };
};

export const fakeAnswer = {
  answer: 'Oui, la session de rattrapage est ouverte aux absences justifiées [1].',
  found: true,
  sources: [{ chunk_id: 7, document: 'Règlement des études', filename: 'reglement.pdf', page: 12, excerpt: '…', score: 0.03 }],
  trace: { retrieval_ms: 40, ttft_ms: 350, total_ms: 1200, prompt_tokens: 1000, completion_tokens: 100 },
};

export const createFakeAi = () => {
  const calls = [];
  return {
    calls,
    ask: async (question) => {
      calls.push(question);
      return fakeAnswer;
    },
    /** Rejoue une réponse en streaming ; failAfter = nombre de jetons avant une coupure. */
    streamMode: 'ok',
    askStream: async function askStream(question) {
      calls.push(question);
      if (this.streamMode === 'down') throw new AiServiceError('Service IA injoignable', undefined);
      const mode = this.streamMode;
      return (async function* events() {
        yield { event: 'sources', data: { sources: fakeAnswer.sources } };
        yield { event: 'token', data: { text: 'Oui, la session ' } };
        if (mode === 'saturated') {
          yield { event: 'error', data: { detail: 'Le service de génération est momentanément saturé.' } };
          return;
        }
        if (mode === 'crash') throw new Error('connexion coupée');
        yield { event: 'token', data: { text: fakeAnswer.answer.slice('Oui, la session '.length) } };
        yield { event: 'done', data: fakeAnswer };
      })();
    },
    listDocuments: async () => [{ id: 1, title: 'Règlement', filename: 'reglement.pdf', pages: 20, chunks: 40 }],
    reindex: async () => ({ indexed: ['reglement.pdf'], skipped: [], chunks: 40 }),
    uploads: [],
    uploadDocument: async function uploadDocument(buffer, filename) {
      this.uploads.push({ size: buffer.length, filename });
      return { filename, status: 'indexed', chunks: 5 };
    },
    deleted: [],
    deleteDocument: async function deleteDocument(id) {
      if (id !== 1) throw new AiServiceError('Document introuvable.', 404);
      this.deleted.push(id);
    },
    getDocumentFile: async (id) => {
      if (id !== 1) throw new AiServiceError('Document introuvable.', 404);
      return { buffer: Buffer.from('%PDF-1.4 test'), disposition: 'inline; filename="reglement.pdf"' };
    },
  };
};

export const testConfig = {
  jwtSecret: 'test-secret',
  jwtExpiresIn: '1h',
  adminEmails: ['scolarite@ecole.tn'],
  corsOrigin: '*',
};

export const buildApp = (overrides = {}) => {
  const repo = overrides.repo ?? createFakeRepo();
  const ai = overrides.ai ?? createFakeAi();
  const config = { ...testConfig, ...overrides.config };
  return { app: createApp({ repo, ai, config }), repo, ai };
};
