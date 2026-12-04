import { useState } from 'react';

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
  // On garde le numéro d'origine [n] de chaque source ; si la réponse cite des numéros,
  // seules les sources citées sont affichées.
  const all = (message.sources ?? []).map((source, i) => ({ ...source, number: i + 1 }));
  const cited = new Set([...message.content.matchAll(/\[(\d+)\]/g)].map((m) => Number(m[1])));
  const sources = cited.size > 0 ? all.filter((s) => cited.has(s.number)) : all;

  return (
    <div className={`message ${message.role}`}>
      <div className="bubble">
        <p className="content">{renderInline(message.content)}</p>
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
      </div>
    </div>
  );
}
