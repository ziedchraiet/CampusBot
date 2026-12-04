import assert from 'node:assert/strict';
import { test } from 'node:test';

import request from 'supertest';

import { AiServiceError } from '../src/aiClient.js';
import { buildApp, createFakeAi } from './helpers.js';

const login = async (app, email = 'sarra@ecole.tn') => {
  const res = await request(app)
    .post('/api/auth/register')
    .send({ email, password: 'motdepasse123', fullName: 'Étudiant Test' });
  return `Bearer ${res.body.token}`;
};

test('pose une question et sauvegarde la conversation avec les sources', async () => {
  const { app, ai, repo } = buildApp();
  const token = await login(app);

  const res = await request(app)
    .post('/api/chat')
    .set('authorization', token)
    .send({ question: 'Puis-je repasser un examen si j’étais malade ?' });

  assert.equal(res.status, 200);
  assert.equal(ai.calls.length, 1);
  assert.equal(res.body.messages[1].role, 'assistant');
  assert.equal(res.body.messages[1].sources[0].page, 12);
  assert.equal(repo.messages.length, 2);

  const history = await request(app)
    .get(`/api/conversations/${res.body.conversation.id}/messages`)
    .set('authorization', token);
  assert.equal(history.body.messages.length, 2);
});

test('continue une conversation existante', async () => {
  const { app, repo } = buildApp();
  const token = await login(app);
  const first = await request(app).post('/api/chat').set('authorization', token).send({ question: 'Première question ?' });
  await request(app)
    .post('/api/chat')
    .set('authorization', token)
    .send({ question: 'Et la deuxième ?', conversationId: first.body.conversation.id });
  assert.equal(repo.conversations.length, 1);
  assert.equal(repo.messages.length, 4);
});

test('refuse une question vide ou trop longue', async () => {
  const { app } = buildApp();
  const token = await login(app);
  assert.equal((await request(app).post('/api/chat').set('authorization', token).send({ question: ' ' })).status, 400);
  const long = 'a'.repeat(1001);
  assert.equal((await request(app).post('/api/chat').set('authorization', token).send({ question: long })).status, 400);
});

test('un étudiant ne voit pas les conversations des autres', async () => {
  const { app } = buildApp();
  const alice = await login(app, 'alice@ecole.tn');
  const bob = await login(app, 'bob@ecole.tn');
  const res = await request(app).post('/api/chat').set('authorization', alice).send({ question: 'Question d’Alice ?' });
  const spy = await request(app).get(`/api/conversations/${res.body.conversation.id}/messages`).set('authorization', bob);
  assert.equal(spy.status, 404);
  assert.deepEqual((await request(app).get('/api/conversations').set('authorization', bob)).body.conversations, []);
});

test('renvoie 502 si le service IA est indisponible', async () => {
  const ai = { ...createFakeAi(), ask: async () => { throw new AiServiceError('down'); } };
  const { app } = buildApp({ ai });
  const token = await login(app);
  const res = await request(app).post('/api/chat').set('authorization', token).send({ question: 'Question ?' });
  assert.equal(res.status, 502);
});

test('seul un administrateur peut réindexer (ancien test conservé)', async () => {
  const { app } = buildApp();
  const student = await login(app);
  const admin = await login(app, 'scolarite@ecole.tn');
  assert.equal((await request(app).post('/api/admin/reindex').set('authorization', student)).status, 403);
  const ok = await request(app).post('/api/admin/reindex').set('authorization', admin);
  assert.equal(ok.status, 200);
  const docs = await request(app).get('/api/documents').set('authorization', student);
  assert.equal(docs.body.documents[0].chunks, 40);
});

test('health et route inconnue', async () => {
  const { app } = buildApp();
  assert.equal((await request(app).get('/api/health')).body.status, 'ok');
  assert.equal((await request(app).get('/api/nope')).status, 404);
});
