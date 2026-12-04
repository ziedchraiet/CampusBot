import { Router } from 'express';
import multer from 'multer';

import { asyncHandler } from '../asyncHandler.js';
import { requireAdmin } from '../middleware/auth.js';

export const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;

const upload = multer({
  storage: multer.memoryStorage(),
  limits: { fileSize: MAX_UPLOAD_BYTES, files: 1 },
});

const parseId = (value) => {
  const id = Number(value);
  return Number.isInteger(id) && id > 0 ? id : null;
};

export const documentsRouter = ({ ai, auth }) => {
  const router = Router();

  router.get(
    '/documents',
    auth,
    asyncHandler(async (_req, res) => res.json({ documents: await ai.listDocuments() })),
  );

  // Consultation du PDF (tous les utilisateurs connectés : vérifier une source).
  router.get(
    '/documents/:id/file',
    auth,
    asyncHandler(async (req, res) => {
      const id = parseId(req.params.id);
      if (!id) return res.status(404).json({ error: 'Document introuvable.' });
      const { buffer, disposition } = await ai.getDocumentFile(id);
      res.set('content-type', 'application/pdf');
      if (disposition) res.set('content-disposition', disposition);
      return res.send(buffer);
    }),
  );

  router.post(
    '/admin/documents',
    auth,
    requireAdmin,
    upload.single('file'),
    asyncHandler(async (req, res) => {
      if (!req.file) return res.status(400).json({ error: 'Aucun fichier reçu (champ « file »).' });
      // multer décode le nom en latin1 : on le remet en UTF-8 pour garder les accents.
      const filename = Buffer.from(req.file.originalname, 'latin1').toString('utf8');
      const result = await ai.uploadDocument(req.file.buffer, filename);
      return res.status(201).json(result);
    }),
  );

  router.delete(
    '/admin/documents/:id',
    auth,
    requireAdmin,
    asyncHandler(async (req, res) => {
      const id = parseId(req.params.id);
      if (!id) return res.status(404).json({ error: 'Document introuvable.' });
      await ai.deleteDocument(id);
      return res.status(204).end();
    }),
  );

  router.post(
    '/admin/reindex',
    auth,
    requireAdmin,
    asyncHandler(async (_req, res) => res.json(await ai.reindex())),
  );

  return router;
};
