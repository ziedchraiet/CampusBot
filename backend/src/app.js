import cors from 'cors';
import express from 'express';

import { AiServiceError } from './aiClient.js';
import { requireAuth } from './middleware/auth.js';
import { authRouter } from './routes/auth.js';
import { chatRouter } from './routes/chat.js';
import { documentsRouter } from './routes/documents.js';

/** Construit l'application Express. Les dépendances sont injectées (testable sans BDD ni IA). */
export const createApp = ({ repo, ai, config }) => {
  const app = express();
  app.use(cors({ origin: config.corsOrigin }));
  app.use(express.json({ limit: '100kb' }));

  const auth = requireAuth(config.jwtSecret);

  app.get('/api/health', async (_req, res) => {
    try {
      await repo.ping();
      return res.json({ status: 'ok' });
    } catch {
      return res.status(503).json({ status: 'database unavailable' });
    }
  });

  app.use('/api/auth', authRouter({ repo, config, auth }));
  app.use('/api', chatRouter({ repo, ai, auth }));
  app.use('/api', documentsRouter({ ai, auth }));

  app.use((_req, res) => res.status(404).json({ error: 'Route introuvable.' }));

  // eslint-disable-next-line no-unused-vars
  app.use((err, _req, res, _next) => {
    if (err instanceof AiServiceError) {
      return res.status(502).json({ error: 'Le service IA est indisponible, réessayez plus tard.' });
    }
    if (err.type === 'entity.parse.failed') {
      return res.status(400).json({ error: 'Corps de requête JSON invalide.' });
    }
    console.error(err);
    return res.status(500).json({ error: 'Erreur interne du serveur.' });
  });

  return app;
};
