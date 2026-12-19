import assert from 'node:assert/strict';
import { test } from 'node:test';
import request from 'supertest';

import { openapi } from '../src/openapi.js';
import { buildApp } from './helpers.js';

const routes = [
  ['get', '/api/health'],
  ['post', '/api/auth/register'],
  ['post', '/api/auth/login'],
  ['get', '/api/auth/me'],
  ['post', '/api/chat'],
  ['post', '/api/chat/stream'],
  ['get', '/api/conversations'],
  ['get', '/api/conversations/{id}/messages'],
  ['put', '/api/messages/{id}/feedback'],
  ['get', '/api/documents'],
  ['get', '/api/documents/{id}/file'],
  ['post', '/api/admin/documents'],
  ['delete', '/api/admin/documents/{id}'],
  ['post', '/api/admin/reindex'],
  ['get', '/api/admin/stats'],
];

test('la spécification OpenAPI documente toutes les routes', () => {
  assert.equal(openapi.openapi, '3.0.3');
  for (const [method, path] of routes) {
    assert.ok(openapi.paths[path]?.[method], `${method.toUpperCase()} ${path} non documentée`);
  }
});

test('Swagger UI et la spécification sont servis', async () => {
  const { app } = buildApp();
  const spec = await request(app).get('/api/openapi.json');
  assert.equal(spec.status, 200);
  assert.equal(spec.body.info.title, 'CampusBot — API backend');
  const page = await request(app).get('/api/docs/');
  assert.equal(page.status, 200);
  assert.match(page.text, /swagger-ui/);
});
