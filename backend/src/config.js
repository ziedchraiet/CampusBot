const required = (name, fallback) => {
  const value = process.env[name] ?? fallback;
  if (value === undefined || value === '') {
    throw new Error(`Variable d'environnement manquante : ${name}`);
  }
  return value;
};

export const loadConfig = () => ({
  port: Number(process.env.PORT ?? 4000),
  databaseUrl: required('DATABASE_URL', 'postgresql://campusbot:campusbot@localhost:5432/campusbot'),
  jwtSecret: required('JWT_SECRET'),
  jwtExpiresIn: process.env.JWT_EXPIRES_IN ?? '7d',
  aiServiceUrl: required('AI_SERVICE_URL', 'http://localhost:8000'),
  adminEmails: (process.env.ADMIN_EMAILS ?? '')
    .split(',')
    .map((e) => e.trim().toLowerCase())
    .filter(Boolean),
  corsOrigin: process.env.CORS_ORIGIN ?? 'http://localhost:5173',
  // Prix du LLM en dollars par million de jetons (0 = offre gratuite), pour estimer le coût.
  llmPriceInput: Number(process.env.LLM_PRICE_INPUT_PER_M ?? 0),
  llmPriceOutput: Number(process.env.LLM_PRICE_OUTPUT_PER_M ?? 0),
});
