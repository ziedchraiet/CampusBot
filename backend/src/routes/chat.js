import { Router } from 'express';

const MAX_QUESTION = 1000;

const titleFrom = (question) => (question.length > 60 ? `${question.slice(0, 57)}…` : question);

export const chatRouter = ({ repo, ai, auth }) => {
  const router = Router();
  // Pose une question : crée la conversation si besoin, interroge le service IA, sauvegarde tout.
  router.post('/chat', auth, async (req, res, next) => {
    try {
      const question = String(req.body?.question ?? '').trim();
      if (question.length < 3 || question.length > MAX_QUESTION) {
        return res
          .status(400)
          .json({ error: `La question doit contenir entre 3 et ${MAX_QUESTION} caractères.` });
      }

      let conversation;
      if (req.body?.conversationId) {
        conversation = await repo.getConversation(Number(req.body.conversationId), req.user.id);
        if (!conversation) return res.status(404).json({ error: 'Conversation introuvable.' });
      } else {
        conversation = await repo.createConversation(req.user.id, titleFrom(question));
      }

      const userMessage = await repo.addMessage(conversation.id, 'user', question);
      const result = await ai.ask(question);
      const assistantMessage = await repo.addMessage(
        conversation.id,
        'assistant',
        result.answer,
        result.sources,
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
