import { useState } from 'react';

import { api } from '../api.js';

/** Affiche le **gras** renvoyé par le modèle, sans injecter de HTML. */
const renderInline = (text) =>
  text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') && part.length > 4 ? (
      <strong key={i}>{part.slice(2, -2)}</strong>
    ) : (
      part
    ),
  );

export default function Message({ message }) {
  const [open, setOpen] = useState(null);
  const [feedback, setFeedback] = useState(message.feedback ?? null);
  // Seules les réponses enregistrées (id numérique, renvoyé en texte par PostgreSQL) se notent.
  const canRate = message.role === 'assistant' && !message.streaming && /^\d+$/.test(String(message.id));

  const rate = async (value) => {
    const next = feedback === value ? 0 : value;
    const previous = feedback;
    setFeedback(next || null);
    try {
      await api.feedback(message.id, next);
    } catch {
      setFeedback(previous);
    }
  };
  // On garde le numéro d'origine [n] de chaque source ; si la réponse cite des numéros,
  // seules les sources citées sont affichées.
  const all = (message.sources ?? []).map((source, i) => ({ ...source, number: i + 1 }));
  const cited = new Set([...message.content.matchAll(/\[(\d+)\]/g)].map((m) => Number(m[1])));
  const sources = cited.size > 0 ? all.filter((s) => cited.has(s.number)) : all;

  return (
    <div className={`message ${message.role}`}>
      <div className="bubble">
        {message.streaming && !message.content ? (
          <p className="content muted">Recherche dans les documents…</p>
        ) : (
          <p className="content">
            {renderInline(message.content)}
            {message.streaming && <span className="cursor" aria-hidden="true" />}
          </p>
        )}
        {sources.length > 0 && (
          <div className="sources">
            <span className="sources-label">Sources :</span>
            {sources.map((s, i) => (
              <button
                key={s.chunk_id}
                className={`source-chip ${open === i ? 'active' : ''}`}
                onClick={() => setOpen(open === i ? null : i)}
                title="Voir l’extrait"
              >
                [{s.number}] {s.document}, p. {s.page}
              </button>
            ))}
          </div>
        )}
        {open !== null && sources[open] && (
          <blockquote className="excerpt">
            <strong>
              {sources[open].document} — page {sources[open].page}
            </strong>
            <span>{sources[open].excerpt}</span>
          </blockquote>
        )}
        {canRate && (
          <div className="feedback" aria-label="Cette réponse vous a-t-elle aidé ?">
            <button
              className={`rate ${feedback === 1 ? 'active' : ''}`}
              onClick={() => rate(1)}
              aria-pressed={feedback === 1}
              title="Réponse utile"
            >
              👍
            </button>
            <button
              className={`rate ${feedback === -1 ? 'active' : ''}`}
              onClick={() => rate(-1)}
              aria-pressed={feedback === -1}
              title="Réponse pas utile"
            >
              👎
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
