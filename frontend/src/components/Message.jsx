import { useState } from 'react';

export default function Message({ message }) {
  const [open, setOpen] = useState(null);
  const sources = message.sources ?? [];

  return (
    <div className={`message ${message.role}`}>
      <div className="bubble">
        <p className="content">{message.content}</p>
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
                [{i + 1}] {s.document}, p. {s.page}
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
