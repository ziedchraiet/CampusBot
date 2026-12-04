import { useEffect, useState } from 'react';

import { api } from '../api.js';

export default function DocumentsPanel({ isAdmin, onClose }) {
  const [documents, setDocuments] = useState([]);
  const [status, setStatus] = useState('');

  const load = () =>
    api
      .documents()
      .then((d) => setDocuments(d.documents))
      .catch((e) => setStatus(e.message));

  useEffect(() => {
    load();
  }, []);

  const reindex = async () => {
    setStatus('Indexation en cours…');
    try {
      const r = await api.reindex();
      setStatus(`${r.indexed.length} document(s) indexé(s), ${r.skipped.length} ignoré(s).`);
      load();
    } catch (e) {
      setStatus(e.message);
    }
  };

  return (
    <div className="overlay" onClick={onClose}>
      <section className="card panel" onClick={(e) => e.stopPropagation()}>
        <header className="panel-header">
          <h2>Documents officiels indexés</h2>
          <button className="link" onClick={onClose}>Fermer</button>
        </header>
        {documents.length === 0 ? (
          <p className="muted">Aucun document indexé pour le moment.</p>
        ) : (
          <table>
            <thead>
              <tr><th>Document</th><th>Pages</th><th>Passages</th></tr>
            </thead>
            <tbody>
              {documents.map((d) => (
                <tr key={d.id}><td>{d.title}</td><td>{d.pages}</td><td>{d.chunks}</td></tr>
              ))}
            </tbody>
          </table>
        )}
        {isAdmin && (
          <button className="primary" onClick={reindex}>Réindexer le dossier data/raw</button>
        )}
        {status && <p className="muted">{status}</p>}
      </section>
    </div>
  );
}
