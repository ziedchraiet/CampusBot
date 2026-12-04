import { createAiClient } from './aiClient.js';
import { createApp } from './app.js';
import { loadConfig } from './config.js';
import { createRepository } from './repository.js';

const config = loadConfig();
const repo = createRepository(config.databaseUrl);
const ai = createAiClient(config.aiServiceUrl);

await repo.migrate();

const server = createApp({ repo, ai, config }).listen(config.port, () => {
  console.log(`Backend CampusBot sur http://localhost:${config.port}`);
});

const shutdown = () => server.close(() => repo.close().then(() => process.exit(0)));
process.on('SIGTERM', shutdown);
process.on('SIGINT', shutdown);
