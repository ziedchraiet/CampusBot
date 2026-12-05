import pg from 'pg';

/** Accès aux données métier (utilisateurs, conversations, messages). */
export const createRepository = (databaseUrl) => {
  const pool = new pg.Pool({ connectionString: databaseUrl });
  const one = async (sql, params) => (await pool.query(sql, params)).rows[0] ?? null;
  const many = async (sql, params) => (await pool.query(sql, params)).rows;

  return {
    ping: () => pool.query('SELECT 1'),
    /** Mise à jour du schéma d'une base déjà créée (idempotent). */
    migrate: () =>
      pool.query(`
        ALTER TABLE messages ADD COLUMN IF NOT EXISTS feedback SMALLINT CHECK (feedback IN (-1, 1));
        ALTER TABLE messages ADD COLUMN IF NOT EXISTS feedback_at TIMESTAMPTZ;
        ALTER TABLE messages ADD COLUMN IF NOT EXISTS trace JSONB;
      `),
    close: () => pool.end(),

    findUserByEmail: (email) =>
      one('SELECT id, email, full_name, role, password_hash FROM users WHERE email = $1', [email]),
    findUserById: (id) => one('SELECT id, email, full_name, role FROM users WHERE id = $1', [id]),
    createUser: ({ email, passwordHash, fullName, role }) =>
      one(
        `INSERT INTO users (email, password_hash, full_name, role) VALUES ($1, $2, $3, $4)
         RETURNING id, email, full_name, role`,
        [email, passwordHash, fullName, role],
      ),

    listConversations: (userId) =>
      many(
        'SELECT id, title, updated_at FROM conversations WHERE user_id = $1 ORDER BY updated_at DESC',
        [userId],
      ),
    getConversation: (id, userId) =>
      one('SELECT id, title FROM conversations WHERE id = $1 AND user_id = $2', [id, userId]),
    createConversation: (userId, title) =>
      one('INSERT INTO conversations (user_id, title) VALUES ($1, $2) RETURNING id, title', [
        userId,
        title,
      ]),
    touchConversation: (id) =>
      pool.query('UPDATE conversations SET updated_at = now() WHERE id = $1', [id]),

    listMessages: (conversationId) =>
      many(
        `SELECT id, role, content, sources, feedback, created_at FROM messages
         WHERE conversation_id = $1 ORDER BY id`,
        [conversationId],
      ),
    addMessage: (conversationId, role, content, sources = [], trace = null) =>
      one(
        `INSERT INTO messages (conversation_id, role, content, sources, trace)
         VALUES ($1, $2, $3, $4, $5)
         RETURNING id, role, content, sources, feedback, created_at`,
        [conversationId, role, content, JSON.stringify(sources), trace && JSON.stringify(trace)],
      ),

    /** Avis 👍 (1) / 👎 (-1) / retiré (null), uniquement sur une réponse d'une conversation de l'utilisateur. */
    setFeedback: (messageId, userId, value) =>
      one(
        `UPDATE messages m SET feedback = $3, feedback_at = now()
         FROM conversations c
         WHERE m.id = $1 AND m.conversation_id = c.id AND c.user_id = $2 AND m.role = 'assistant'
         RETURNING m.id, m.feedback`,
        [messageId, userId, value],
      ),

    /** Indicateurs des 30 derniers jours, calculés à partir des traces enregistrées. */
    stats: async () => {
      const totals = await one(
        `SELECT
           count(*) FILTER (WHERE role = 'assistant')::int AS answers,
           count(*) FILTER (WHERE role = 'assistant' AND sources = '[]'::jsonb)::int AS not_found,
           count(*) FILTER (WHERE feedback = 1)::int AS likes,
           count(*) FILTER (WHERE feedback = -1)::int AS dislikes,
           count(DISTINCT conversation_id)::int AS conversations,
           count(*) FILTER (WHERE (trace->>'cached')::boolean)::int AS cached,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY (trace->>'ttft_ms')::float) AS ttft_p50,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY (trace->>'ttft_ms')::float) AS ttft_p95,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY (trace->>'total_ms')::float) AS total_p50,
           percentile_cont(0.95) WITHIN GROUP (ORDER BY (trace->>'total_ms')::float) AS total_p95,
           avg((trace->>'retrieval_ms')::float)
             FILTER (WHERE NOT coalesce((trace->>'cached')::boolean, false)) AS retrieval_avg,
           coalesce(sum((trace->>'prompt_tokens')::int), 0)::int AS prompt_tokens,
           coalesce(sum((trace->>'completion_tokens')::int), 0)::int AS completion_tokens
         FROM messages WHERE created_at > now() - interval '30 days'`,
      );
      const negative = await many(
        `SELECT a.id, a.content AS answer, a.feedback_at,
           (SELECT q.content FROM messages q
             WHERE q.conversation_id = a.conversation_id AND q.role = 'user' AND q.id < a.id
             ORDER BY q.id DESC LIMIT 1) AS question
         FROM messages a WHERE a.feedback = -1 ORDER BY a.feedback_at DESC LIMIT 10`,
      );
      return { ...totals, negative };
    },
  };
};
