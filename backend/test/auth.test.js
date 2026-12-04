import assert from 'node:assert/strict';
import { test } from 'node:test';

import request from 'supertest';

import { buildApp } from './helpers.js';

const student = { email: 'Sarra@Ecole.tn', password: 'motdepasse123', fullName: 'Sarra Ben Ali' };

test('inscription puis connexion', async () => {
  const { app } = buildApp();
  const reg = await request(app).post('/api/auth/register').send(student);
  assert.equal(reg.status, 201);
  assert.equal(reg.body.user.email, 'sarra@ecole.tn');
  assert.equal(reg.body.user.role, 'student');
  assert.ok(reg.body.token);
  assert.equal(reg.body.user.password_hash, undefined);

  const login = await request(app)
    .post('/api/auth/login')
    .send({ email: student.email, password: student.password });
  assert.equal(login.status, 200);

  const me = await request(app).get('/api/auth/me').set('authorization', `Bearer ${login.body.token}`);
  assert.equal(me.body.user.fullName, 'Sarra Ben Ali');
});

test('refuse un mot de passe incorrect', async () => {
  const { app } = buildApp();
  await request(app).post('/api/auth/register').send(student);
  const res = await request(app).post('/api/auth/login').send({ email: student.email, password: 'mauvais!!' });
  assert.equal(res.status, 401);
});

test('valide les champs et refuse les doublons', async () => {
  const { app } = buildApp();
  assert.equal((await request(app).post('/api/auth/register').send({ ...student, email: 'x' })).status, 400);
  assert.equal((await request(app).post('/api/auth/register').send({ ...student, password: '123' })).status, 400);
  await request(app).post('/api/auth/register').send(student);
  assert.equal((await request(app).post('/api/auth/register').send(student)).status, 409);
});

test('les e-mails de la scolarité deviennent administrateurs', async () => {
  const { app } = buildApp();
  const res = await request(app)
    .post('/api/auth/register')
    .send({ ...student, email: 'scolarite@ecole.tn' });
  assert.equal(res.body.user.role, 'admin');
});

test('les routes protégées exigent un jeton valide', async () => {
  const { app } = buildApp();
  assert.equal((await request(app).get('/api/conversations')).status, 401);
  const bad = await request(app).get('/api/conversations').set('authorization', 'Bearer faux');
  assert.equal(bad.status, 401);
});
