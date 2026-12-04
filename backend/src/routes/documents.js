import { Router } from 'express';

import { requireAdmin } from '../middleware/auth.js';

export const documentsRouter = ({ ai, auth }) => {
  const router = Router();
  router.get('/documents', auth, async (_req, res, next) => {
    try {
      return res.json({ documents: await ai.listDocuments() });
    } catch (err) {
      return next(err);
    }
  });

  router.post('/admin/reindex', auth, requireAdmin, async (_req, res, next) => {
    try {
      return res.json(await ai.reindex());
    } catch (err) {
      return next(err);
    }
  });

  return router;
};
