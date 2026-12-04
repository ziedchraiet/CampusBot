import assert from 'node:assert/strict';
import { test } from 'node:test';

import request from 'supertest';

import { parseSse } from '../src/sse.js';
import { buildApp } from './helpers.js';

const login = async (app, email = 'sarra@ecole.tn') => {
  const res = await request(app)
    .post('/api/auth/register')
    .send({ email, password: 'motdepasse123', fullName: 'Étudiant Test' });
  return `Bearer ${res.body.token}`;
};

const admin = (app) => login(app, 'scolarite@ecole.tn');

/** Lit le corps SSE renvoyé par supertest et le découpe en événements. */
const events = (text) =>
  text
    .trim()
    .split('\n\n')
    .map((block) => {
      const [eventLine, dataLine] = block.split('\n');
      return { event: eventLine.slice(7), data: JSON.parse(dataLine.slice(6)) };
    });

const ask = (app, token, question = 'Puis-je repasser un examen ?') =>
  request(app).post('/api/chat/stream').set('authorization', token).send({ question }).buffer(true).parse((res, cb) => {
    let body = '';
    res.on('data', (chunk) => {
      body += chunk;
    });
    res.on('end', () => cb(null, body));
  });

test('streaming : meta, sources, jetons puis réponse enregistrée avec sa trace', async () => {
  const { app, repo } = buildApp();
  const res = await ask(app, await login(app));

  assert.equal(res.status, 200);
  assert.match(res.headers['content-type'], /text\/event-stream/);
  const list = events(res.body);
  assert.deepEqual(
    list.map((e) => e.event),
    ['meta', 'sources', 'token', 'token', 'done'],
  );
  const text = list.filter((e) => e.event === 'token').map((e) => e.data.text).join('');
  const done = list.at(-1).data;
  assert.equal(text, done.message.content);
  assert.equal(done.found, true);
  assert.equal(repo.messages.length, 2);
  assert.equal(repo.messages[1].trace.ttft_ms, 350);
});

test('streaming : la saturation du LLM est transmise comme événement error', async () => {
  const { app, ai } = buildApp();
  ai.streamMode = 'saturated';
  const list = events((await ask(app, await login(app))).body);
  assert.equal(list.at(-1).event, 'error');
  assert.match(list.at(-1).data.error, /saturé/);
});

test('streaming : une coupure en cours de route devient un événement error', async () => {
  const { app, ai } = buildApp();
  ai.streamMode = 'crash';
  const original = console.error;
  console.error = () => {};
  try {
    const list = events((await ask(app, await login(app))).body);
    assert.equal(list.at(-1).event, 'error');
  } finally {
    console.error = original;
  }
});

test('streaming : service IA injoignable avant le début → 502', async () => {
  const { app, ai } = buildApp();
  ai.streamMode = 'down';
  const res = await request(app)
    .post('/api/chat/stream')
    .set('authorization', await login(app))
    .send({ question: 'Question ?' });
  assert.equal(res.status, 502);
});

test('streaming : question trop courte → 400, sans authentification → 401', async () => {
  const { app } = buildApp();
  const short = await request(app)
    .post('/api/chat/stream')
    .set('authorization', await login(app))
    .send({ question: 'a' });
  assert.equal(short.status, 400);
  assert.equal((await request(app).post('/api/chat/stream').send({ question: 'Question ?' })).status, 401);
});

test('avis 👍/👎 : seulement sur ses propres réponses', async () => {
  const { app, repo } = buildApp();
  const token = await login(app);
  await ask(app, token);
  const answerId = repo.messages[1].id;

  const like = await request(app)
    .put(`/api/messages/${answerId}/feedback`)
    .set('authorization', token)
    .send({ value: 1 });
  assert.equal(like.status, 200);
  assert.equal(like.body.feedback, 1);

  const other = await login(app, 'autre@ecole.tn');
  const forbidden = await request(app)
    .put(`/api/messages/${answerId}/feedback`)
    .set('authorization', other)
    .send({ value: -1 });
  assert.equal(forbidden.status, 404);

  const onQuestion = await request(app)
    .put(`/api/messages/${repo.messages[0].id}/feedback`)
    .set('authorization', token)
    .send({ value: 1 });
  assert.equal(onQuestion.status, 404);

  const invalid = await request(app)
    .put(`/api/messages/${answerId}/feedback`)
    .set('authorization', token)
    .send({ value: 5 });
  assert.equal(invalid.status, 400);
});

test('statistiques : réservées à l’admin, avec satisfaction et coût estimé', async () => {
  const { app, repo } = buildApp({ config: { llmPriceInput: 0.15, llmPriceOutput: 0.6 } });
  const student = await login(app);
  await ask(app, student);
  repo.messages[1].feedback = 1;

  assert.equal((await request(app).get('/api/admin/stats').set('authorization', student)).status, 403);
  const res = await request(app).get('/api/admin/stats').set('authorization', await admin(app));
  assert.equal(res.status, 200);
  assert.equal(res.body.answers, 1);
  assert.equal(res.body.satisfaction, 1);
  assert.ok(Math.abs(res.body.cost_usd - (1000 * 0.15 + 100 * 0.6) / 1e6) < 1e-12);
});

test('parseSse découpe les événements, même coupés entre deux paquets', async () => {
  const encoder = new TextEncoder();
  async function* body() {
    yield encoder.encode('event: token\ndata: {"text":"Bon');
    yield encoder.encode('jour"}\n\nevent: done\r\ndata: {"ok":true}\r\n\r\n');
  }
  const out = [];
  for await (const e of parseSse(body())) out.push(e);
  assert.deepEqual(out, [
    { event: 'token', data: { text: 'Bonjour' } },
    { event: 'done', data: { ok: true } },
  ]);
});
