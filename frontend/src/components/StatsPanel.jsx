import { useEffect, useState } from 'react';

import { api } from '../api.js';

const ms = (value) => (value == null ? '—' : value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${Math.round(value)} ms`);
const pct = (value) => (value == null ? '—' : `${Math.round(value * 100)} %`);
const num = (value) => (value ?? 0).toLocaleString('fr-FR');
const usd = (value) => `${(value ?? 0).toLocaleString('fr-FR', { maximumSignificantDigits: 3 })} $`;

export default function StatsPanel({ onClose }) {
  const [stats, setStats] = useState(null);
  const [error, setError] = useState('');

  useEffect(() => {
    api.stats().then(setStats).catch((e) => setError(e.message));
  }, []);

  const tiles = stats && [
    [
      'Réponses',
      num(stats.answers),
      `${num(stats.conversations)} conversations · ${num(stats.cached ?? 0)} depuis le cache`,
    ],
    ['Satisfaction', pct(stats.satisfaction), `${stats.likes} 👍 · ${stats.dislikes} 👎`],
    ['Sans réponse', pct(stats.answers ? stats.not_found / stats.answers : null), `${stats.not_found} question(s) hors documents`],
    ['Premier mot', ms(stats.ttft_p50), `P95 ${ms(stats.ttft_p95)} · objectif < 800 ms`],
    ['Réponse complète', ms(stats.total_p50), `P95 ${ms(stats.total_p95)} · objectif < 5 s`],
    ['Recherche', ms(stats.retrieval_avg), 'moyenne (hybride + reranker)'],
    ['Jetons', num(stats.prompt_tokens + stats.completion_tokens), `${num(stats.prompt_tokens)} entrée · ${num(stats.completion_tokens)} sortie`],
    [
      'Coût estimé',
      usd(stats.cost_usd),
      stats.cost_usd ? `${usd(stats.cost_per_answer_usd)} par réponse` : 'offre gratuite du LLM',
    ],
  ];

  return (
    <div className="overlay" onClick={onClose}>
      <section className="card panel" onClick={(e) => e.stopPropagation()}>
        <header className="panel-header">
          <h2>Statistiques (30 derniers jours)</h2>
          <button className="link" onClick={onClose}>Fermer</button>
        </header>
        {error && <p className="error">{error}</p>}
        {!stats && !error && <p className="muted">Chargement…</p>}
        {stats && (
          <>
            <div className="stats">
              {tiles.map(([label, value, hint]) => (
                <div key={label} className="stat">
                  <span className="stat-label">{label}</span>
                  <strong className="stat-value">{value}</strong>
                  <span className="stat-hint">{hint}</span>
                </div>
              ))}
            </div>
            <h3 className="stats-title">Dernières réponses jugées pas utiles</h3>
            {stats.negative.length === 0 ? (
              <p className="muted">Aucun avis négatif pour l’instant.</p>
            ) : (
              <ul className="negative">
                {stats.negative.map((n) => (
                  <li key={n.id}>
                    <strong>{n.question}</strong>
                    <span className="muted">{n.answer}</span>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </section>
    </div>
  );
}
