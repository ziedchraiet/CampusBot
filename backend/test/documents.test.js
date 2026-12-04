import assert from 'node:assert/strict';
import { test } from 'node:test';

import request from 'supertest';

import { AiServiceError } from '../src/aiClient.js';
import { buildApp, createFakeAi } from './helpers.js';

const register = async (app, email) => {
  const res = await request(app)
    .post('/api/auth/register')
    .send({ email, password: 'motdepasse123', fullName: 'Compte Test' });
  return `Bearer ${res.body.token}`;
};

const pdf = Buffer.from('%PDF-1.4 contenu');

test('l’admin envoie un PDF, il est transmis au service IA', async () => {
  const { app, ai } = buildApp();
  const admin = await register(app, 'scolarite@ecole.tn');
  const res = await request(app)
    .post('/api/admin/documents')
    .set('authorization', admin)
    .attach('file', pdf, 'Règlement des études.pdf');
  assert.equal(res.status, 201);
  assert.equal(res.body.status, 'indexed');
  assert.deepEqual(ai.uploads, [{ size: pdf.length, filename: 'Règlement des études.pdf' }]);
});

test('un étudiant ne peut ni envoyer ni supprimer de document', async () => {
  const { app, ai } = buildApp();
  const student = await register(app, 'sarra@ecole.tn');
  const up = await request(app).post('/api/admin/documents').set('authorization', student).attach('file', pdf, 'a.pdf');
  assert.equal(up.status, 403);
  assert.equal((await request(app).delete('/api/admin/documents/1').set('authorization', student)).status, 403);
  assert.equal(ai.uploads.length, 0);
});

test('envoi sans fichier → 400', async () => {
  const { app } = buildApp();
  const admin = await register(app, 'scolarite@ecole.tn');
  const res = await request(app).post('/api/admin/documents').set('authorization', admin);
  assert.equal(res.status, 400);
});

test('le refus du service IA (PDF scanné) est renvoyé à l’utilisateur', async () => {
  const ai = {
    ...createFakeAi(),
    uploadDocument: async () => {
      throw new AiServiceError('Document refusé : aucun texte (PDF scanné ?)', 422);
    },
  };
  const { app } = buildApp({ ai });
  const admin = await register(app, 'scolarite@ecole.tn');
  const res = await request(app).post('/api/admin/documents').set('authorization', admin).attach('file', pdf, 'scan.pdf');
  assert.equal(res.status, 422);
  assert.match(res.body.error, /aucun texte/);
});

test('suppression par l’admin', async () => {
  const { app, ai } = buildApp();
  const admin = await register(app, 'scolarite@ecole.tn');
  assert.equal((await request(app).delete('/api/admin/documents/1').set('authorization', admin)).status, 204);
  assert.deepEqual(ai.deleted, [1]);
  assert.equal((await request(app).delete('/api/admin/documents/42').set('authorization', admin)).status, 404);
  assert.equal((await request(app).delete('/api/admin/documents/abc').set('authorization', admin)).status, 404);
});

test('tout utilisateur connecté peut ouvrir le PDF', async () => {
  const { app } = buildApp();
  const student = await register(app, 'sarra@ecole.tn');
  const res = await request(app).get('/api/documents/1/file').set('authorization', student);
  assert.equal(res.status, 200);
  assert.equal(res.headers['content-type'], 'application/pdf');
  assert.match(res.headers['content-disposition'], /inline/);
  assert.equal((await request(app).get('/api/documents/1/file')).status, 401);
  assert.equal((await request(app).get('/api/documents/7/file').set('authorization', student)).status, 404);
});
