/**
 * Documentation OpenAPI 3 de l'API backend, affichée par Swagger UI sur /api/docs.
 * Le service IA (FastAPI) a sa propre documentation générée sur :8000/docs.
 */

const error = (description) => ({
  description,
  content: { 'application/json': { schema: { $ref: '#/components/schemas/Error' } } },
});

const json = (schema, description = 'Succès') => ({
  description,
  content: { 'application/json': { schema } },
});

const ref = (name) => ({ $ref: `#/components/schemas/${name}` });
const secured = [{ bearerAuth: [] }];
const idParam = (description) => ({
  name: 'id',
  in: 'path',
  required: true,
  description,
  schema: { type: 'integer', minimum: 1 },
});

export const openapi = {
  openapi: '3.0.3',
  info: {
    title: 'CampusBot — API backend',
    version: '0.1.0',
    description:
      "API métier de CampusBot (Node.js / Express) : comptes, conversations, questions au service IA, " +
      'documents officiels et statistiques.\n\n' +
      '**Pour tester :** `POST /api/auth/register` ou `/api/auth/login`, copiez le `token`, puis cliquez ' +
      'sur **Authorize** et collez-le. Les routes `/api/admin/*` exigent un compte dont l’e-mail est ' +
      'listé dans `ADMIN_EMAILS`.',
  },
  servers: [{ url: '/', description: 'Ce serveur' }],
  tags: [
    { name: 'Santé' },
    { name: 'Authentification' },
    { name: 'Chat', description: 'Questions posées au service IA (RAG)' },
    { name: 'Documents', description: 'Documents officiels indexés' },
    { name: 'Administration', description: 'Réservé au rôle admin (scolarité)' },
  ],
  components: {
    securitySchemes: {
      bearerAuth: { type: 'http', scheme: 'bearer', bearerFormat: 'JWT' },
    },
    schemas: {
      Error: {
        type: 'object',
        properties: { error: { type: 'string', example: 'Authentification requise.' } },
      },
      User: {
        type: 'object',
        properties: {
          id: { type: 'integer', example: 1 },
          email: { type: 'string', format: 'email', example: 'sarra@etudiant.tn' },
          fullName: { type: 'string', example: 'Sarra Ben Ali' },
          role: { type: 'string', enum: ['student', 'admin'] },
        },
      },
      AuthResponse: {
        type: 'object',
        properties: { token: { type: 'string', description: 'JWT à envoyer dans Authorization: Bearer' }, user: ref('User') },
      },
      Source: {
        type: 'object',
        properties: {
          chunk_id: { type: 'integer' },
          document: { type: 'string', example: 'Reglement des etudes 2026 2027' },
          filename: { type: 'string', example: 'Reglement_des_etudes_2026-2027.pdf' },
          page: { type: 'integer', example: 7 },
          excerpt: { type: 'string' },
          score: { type: 'number' },
        },
      },
      Trace: {
        type: 'object',
        properties: {
          model: { type: 'string', example: 'openai/gpt-oss-120b' },
          retrieval_ms: { type: 'number' },
          ttft_ms: { type: 'number', nullable: true },
          generation_ms: { type: 'number' },
          total_ms: { type: 'number' },
          prompt_tokens: { type: 'integer' },
          completion_tokens: { type: 'integer' },
          cached: { type: 'boolean' },
        },
      },
      Conversation: {
        type: 'object',
        properties: {
          id: { type: 'integer' },
          title: { type: 'string' },
          created_at: { type: 'string', format: 'date-time' },
          updated_at: { type: 'string', format: 'date-time' },
        },
      },
      Message: {
        type: 'object',
        properties: {
          id: { type: 'integer' },
          role: { type: 'string', enum: ['user', 'assistant'] },
          content: { type: 'string' },
          sources: { type: 'array', items: ref('Source') },
          trace: { allOf: [ref('Trace')], nullable: true },
          feedback: { type: 'integer', enum: [1, -1], nullable: true },
          created_at: { type: 'string', format: 'date-time' },
        },
      },
      Question: {
        type: 'object',
        required: ['question'],
        properties: {
          question: {
            type: 'string',
            minLength: 3,
            maxLength: 1000,
            example: "Si j'abandonne le 5 novembre, est-ce que je suis remboursé ?",
          },
          conversationId: { type: 'integer', description: 'Absent : une nouvelle conversation est créée' },
        },
      },
      Document: {
        type: 'object',
        properties: {
          id: { type: 'integer' },
          title: { type: 'string' },
          filename: { type: 'string' },
          pages: { type: 'integer' },
          chunks: { type: 'integer' },
          updated_at: { type: 'string', format: 'date-time', nullable: true },
        },
      },
    },
  },
  paths: {
    '/api/health': {
      get: {
        tags: ['Santé'],
        summary: 'État du backend et de la base de données',
        responses: {
          200: json({ type: 'object', properties: { status: { type: 'string', example: 'ok' } } }),
          503: json({ type: 'object', properties: { status: { type: 'string' } } }, 'Base indisponible'),
        },
      },
    },
    '/api/auth/register': {
      post: {
        tags: ['Authentification'],
        summary: 'Créer un compte',
        requestBody: {
          required: true,
          content: {
            'application/json': {
              schema: {
                type: 'object',
                required: ['email', 'password', 'fullName'],
                properties: {
                  email: { type: 'string', format: 'email', example: 'sarra@etudiant.tn' },
                  password: { type: 'string', minLength: 8, example: 'motdepasse123' },
                  fullName: { type: 'string', minLength: 2, example: 'Sarra Ben Ali' },
                },
              },
            },
          },
        },
        responses: {
          201: json(ref('AuthResponse'), 'Compte créé'),
          400: error('E-mail, mot de passe ou nom invalide'),
          409: error('Adresse déjà utilisée'),
        },
      },
    },
    '/api/auth/login': {
      post: {
        tags: ['Authentification'],
        summary: 'Se connecter',
        requestBody: {
          required: true,
          content: {
            'application/json': {
              schema: {
                type: 'object',
                required: ['email', 'password'],
                properties: {
                  email: { type: 'string', example: 'sarra@etudiant.tn' },
                  password: { type: 'string', example: 'motdepasse123' },
                },
              },
            },
          },
        },
        responses: { 200: json(ref('AuthResponse')), 401: error('Identifiants incorrects') },
      },
    },
    '/api/auth/me': {
      get: {
        tags: ['Authentification'],
        summary: 'Utilisateur connecté',
        security: secured,
        responses: {
          200: json({ type: 'object', properties: { user: ref('User') } }),
          401: error('Jeton absent ou expiré'),
        },
      },
    },
    '/api/chat': {
      post: {
        tags: ['Chat'],
        summary: 'Poser une question (réponse complète en une fois)',
        security: secured,
        requestBody: { required: true, content: { 'application/json': { schema: ref('Question') } } },
        responses: {
          200: json({
            type: 'object',
            properties: {
              conversation: ref('Conversation'),
              messages: { type: 'array', items: ref('Message'), description: 'Question puis réponse' },
              found: { type: 'boolean', description: 'false : les documents ne répondent pas' },
            },
          }),
          400: error('Question vide ou de plus de 1 000 caractères'),
          401: error('Authentification requise'),
          404: error('Conversation introuvable'),
          502: error('Service IA indisponible'),
        },
      },
    },
    '/api/chat/stream': {
      post: {
        tags: ['Chat'],
        summary: 'Poser une question en streaming (Server-Sent Events)',
        description:
          'Événements envoyés dans l’ordre : `meta` (conversation), `sources`, `token` (morceaux de la ' +
          'réponse), puis `done` (message enregistré) ou `error`. Swagger UI affiche le flux une fois terminé.',
        security: secured,
        requestBody: { required: true, content: { 'application/json': { schema: ref('Question') } } },
        responses: {
          200: {
            description: 'Flux SSE',
            content: {
              'text/event-stream': {
                schema: { type: 'string' },
                example: 'event: token\ndata: {"text":"Non, "}\n\nevent: done\ndata: {"message":{...},"found":true}\n',
              },
            },
          },
          400: error('Question invalide'),
          401: error('Authentification requise'),
        },
      },
    },
    '/api/conversations': {
      get: {
        tags: ['Chat'],
        summary: 'Mes conversations',
        security: secured,
        responses: {
          200: json({ type: 'object', properties: { conversations: { type: 'array', items: ref('Conversation') } } }),
          401: error('Authentification requise'),
        },
      },
    },
    '/api/conversations/{id}/messages': {
      get: {
        tags: ['Chat'],
        summary: 'Messages d’une conversation',
        security: secured,
        parameters: [idParam('Identifiant de la conversation')],
        responses: {
          200: json({
            type: 'object',
            properties: { conversation: ref('Conversation'), messages: { type: 'array', items: ref('Message') } },
          }),
          404: error('Conversation introuvable (ou appartenant à un autre utilisateur)'),
        },
      },
    },
    '/api/messages/{id}/feedback': {
      put: {
        tags: ['Chat'],
        summary: 'Avis sur une réponse (utile / pas utile)',
        security: secured,
        parameters: [idParam('Identifiant du message de l’assistant')],
        requestBody: {
          required: true,
          content: {
            'application/json': {
              schema: {
                type: 'object',
                required: ['value'],
                properties: {
                  value: { type: 'integer', enum: [1, -1, 0], nullable: true, description: '1 utile, -1 pas utile, 0 retirer' },
                },
              },
            },
          },
        },
        responses: {
          200: json({ type: 'object', properties: { id: { type: 'integer' }, feedback: { type: 'integer', nullable: true } } }),
          400: error('Valeur invalide'),
          404: error('Réponse introuvable'),
        },
      },
    },
    '/api/documents': {
      get: {
        tags: ['Documents'],
        summary: 'Liste des documents indexés',
        security: secured,
        responses: {
          200: json({ type: 'object', properties: { documents: { type: 'array', items: ref('Document') } } }),
          401: error('Authentification requise'),
        },
      },
    },
    '/api/documents/{id}/file': {
      get: {
        tags: ['Documents'],
        summary: 'Télécharger le PDF (vérifier une source)',
        security: secured,
        parameters: [idParam('Identifiant du document')],
        responses: {
          200: { description: 'Le PDF', content: { 'application/pdf': { schema: { type: 'string', format: 'binary' } } } },
          404: error('Document introuvable'),
        },
      },
    },
    '/api/admin/documents': {
      post: {
        tags: ['Administration'],
        summary: 'Envoyer un PDF (indexé immédiatement)',
        security: secured,
        requestBody: {
          required: true,
          content: {
            'multipart/form-data': {
              schema: {
                type: 'object',
                required: ['file'],
                properties: { file: { type: 'string', format: 'binary', description: 'PDF, 20 Mo maximum' } },
              },
            },
          },
        },
        responses: {
          201: json({
            type: 'object',
            properties: {
              filename: { type: 'string' },
              status: { type: 'string', enum: ['indexed', 'unchanged'] },
              chunks: { type: 'integer' },
            },
          }, 'Document indexé'),
          400: error('Fichier absent, pas un PDF, ou sans texte (PDF scanné)'),
          403: error('Réservé aux administrateurs'),
          413: error('Fichier trop volumineux'),
        },
      },
    },
    '/api/admin/documents/{id}': {
      delete: {
        tags: ['Administration'],
        summary: 'Supprimer un document et ses passages',
        security: secured,
        parameters: [idParam('Identifiant du document')],
        responses: { 204: { description: 'Supprimé' }, 403: error('Réservé aux administrateurs'), 404: error('Document introuvable') },
      },
    },
    '/api/admin/reindex': {
      post: {
        tags: ['Administration'],
        summary: 'Réindexer les PDF déposés dans data/raw',
        security: secured,
        responses: {
          200: json({
            type: 'object',
            properties: {
              indexed: { type: 'array', items: { type: 'string' } },
              skipped: { type: 'array', items: { type: 'object', properties: { filename: { type: 'string' }, reason: { type: 'string' } } } },
              chunks: { type: 'integer' },
            },
          }),
          403: error('Réservé aux administrateurs'),
        },
      },
    },
    '/api/admin/stats': {
      get: {
        tags: ['Administration'],
        summary: 'Statistiques : satisfaction, latence, jetons, coût',
        security: secured,
        responses: {
          200: json({
            type: 'object',
            properties: {
              answers: { type: 'integer' },
              likes: { type: 'integer' },
              dislikes: { type: 'integer' },
              satisfaction: { type: 'number', nullable: true },
              cost_usd: { type: 'number' },
              cost_per_answer_usd: { type: 'number' },
            },
            additionalProperties: true,
          }),
          403: error('Réservé aux administrateurs'),
        },
      },
    },
  },
};
