import pg from 'pg';

/** Accès aux données métier (utilisateurs, conversations, messages). */
export const createRepository = (databaseUrl) => {
  const pool = new pg.Pool({ connectionString: databaseUrl });
  const one = async (sql, params) => (await pool.query(sql, params)).rows[0] ?? null;
  const many = async (sql, params) => (await pool.query(sql, params)).rows;

  return {
    ping: () => pool.query('SELECT 1'),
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
        `SELECT id, role, content, sources, created_at FROM messages
         WHERE conversation_id = $1 ORDER BY id`,
        [conversationId],
      ),
    addMessage: (conversationId, role, content, sources = []) =>
      one(
        `INSERT INTO messages (conversation_id, role, content, sources) VALUES ($1, $2, $3, $4)
         RETURNING id, role, content, sources, created_at`,
        [conversationId, role, content, JSON.stringify(sources)],
      ),
  };
};
