import { Router } from 'express';

import { asyncHandler } from '../asyncHandler.js';
import { requireAdmin } from '../middleware/auth.js';
import { writeEvent } from '../sse.js';

const MAX_QUESTION = 1000;

const titleFrom = (question) => (question.length > 60 ? `${question.slice(0, 57)}…` : question);

const AI_DOWN = 'Le service IA est indisponible, réessayez plus tard.';

export const chatRouter = ({ repo, ai, auth, config = {} }) => {
  const router = Router();

  /** Valide la question et retrouve (ou crée) la conversation. Répond lui-même en cas d'erreur. */
  const prepare = async (req, res) => {
    const question = String(req.body?.question ?? '').trim();
    if (question.length < 3 || question.length > MAX_QUESTION) {
      res.status(400).json({ error: `La question doit contenir entre 3 et ${MAX_QUESTION} caractères.` });
      return null;
    }
    let conversation;
    if (req.body?.conversationId) {
      conversation = await repo.getConversation(Number(req.body.conversationId), req.user.id);
      if (!conversation) {
        res.status(404).json({ error: 'Conversation introuvable.' });
        return null;
      }
    } else {
      conversation = await repo.createConversation(req.user.id, titleFrom(question));
    }
    return { question, conversation };
  };

  // Même chose en streaming (Server-Sent Events) : meta, sources, token…, puis done ou error.
  router.post('/chat/stream', auth, async (req, res, next) => {
    let streaming = false;
    const abort = new AbortController();
    res.on('close', () => {
      if (!res.writableEnded) abort.abort(); // l'utilisateur a fermé l'onglet : on arrête le LLM
    });
    try {
      const prepared = await prepare(req, res);
      if (!prepared) return undefined;
      const { question, conversation } = prepared;
      const userMessage = await repo.addMessage(conversation.id, 'user', question);
      const events = await ai.askStream(question, abort.signal);

      res.writeHead(200, {
        'content-type': 'text/event-stream; charset=utf-8',
        'cache-control': 'no-cache, no-transform',
        'x-accel-buffering': 'no',
        connection: 'keep-alive',
      });
      res.flushHeaders();
      streaming = true;
      writeEvent(res, 'meta', { conversation, userMessage });

      for await (const { event, data } of events) {
        if (event === 'done') {
          const message = await repo.addMessage(
            conversation.id,
            'assistant',
            data.answer,
            data.sources,
            data.trace,
          );
          await repo.touchConversation(conversation.id);
          writeEvent(res, 'done', { message, found: data.found });
        } else if (event === 'error') {
          writeEvent(res, 'error', { error: data.detail ?? AI_DOWN });
        } else {
          writeEvent(res, event, data);
        }
      }
      return res.end();
    } catch (err) {
      if (!streaming) return next(err);
      if (!abort.signal.aborted) {
        console.error(err);
        writeEvent(res, 'error', { error: AI_DOWN });
      }
      return res.end();
    }
  });

  router.put(
    '/messages/:id/feedback',
    auth,
    asyncHandler(async (req, res) => {
      const value = req.body?.value;
      if (![1, -1, 0, null].includes(value)) {
        return res.status(400).json({ error: 'Valeur attendue : 1 (utile), -1 (pas utile) ou 0 (retirer).' });
      }
      const updated = await repo.setFeedback(Number(req.params.id), req.user.id, value || null);
      if (!updated) return res.status(404).json({ error: 'Réponse introuvable.' });
      return res.json({ id: Number(updated.id), feedback: updated.feedback });
    }),
  );

  router.get(
    '/admin/stats',
    auth,
    requireAdmin,
    asyncHandler(async (_req, res) => {
      const s = await repo.stats();
      const cost =
        (s.prompt_tokens * (config.llmPriceInput ?? 0) + s.completion_tokens * (config.llmPriceOutput ?? 0)) /
        1e6;
      const rated = s.likes + s.dislikes;
      return res.json({
        ...s,
        satisfaction: rated ? s.likes / rated : null,
        cost_usd: cost,
        cost_per_answer_usd: s.answers ? cost / s.answers : 0,
      });
    }),
  );
  // Pose une question : crée la conversation si besoin, interroge le service IA, sauvegarde tout.
  router.post('/chat', auth, async (req, res, next) => {
    try {
      const prepared = await prepare(req, res);
      if (!prepared) return undefined;
      const { question, conversation } = prepared;

      const userMessage = await repo.addMessage(conversation.id, 'user', question);
      const result = await ai.ask(question);
      const assistantMessage = await repo.addMessage(
        conversation.id,
        'assistant',
        result.answer,
        result.sources,
        result.trace,
      );
      await repo.touchConversation(conversation.id);

      return res.json({ conversation, messages: [userMessage, assistantMessage], found: result.found });
    } catch (err) {
      return next(err);
    }
  });

  router.get('/conversations', auth, async (req, res, next) => {
    try {
      return res.json({ conversations: await repo.listConversations(req.user.id) });
    } catch (err) {
      return next(err);
    }
  });

  router.get('/conversations/:id/messages', auth, async (req, res, next) => {
    try {
      const conversation = await repo.getConversation(Number(req.params.id), req.user.id);
      if (!conversation) return res.status(404).json({ error: 'Conversation introuvable.' });
      return res.json({ conversation, messages: await repo.listMessages(conversation.id) });
    } catch (err) {
      return next(err);
    }
  });

  return router;
};
