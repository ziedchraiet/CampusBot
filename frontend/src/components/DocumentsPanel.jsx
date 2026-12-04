import { useEffect, useRef, useState } from 'react';

import { api } from '../api.js';

const MAX_SIZE = 20 * 1024 * 1024;

const formatDate = (value) =>
  value
    ? new Date(value).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' })
    : '—';

export default function DocumentsPanel({ isAdmin, onClose }) {
  const [documents, setDocuments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [uploads, setUploads] = useState([]);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState('');
  const inputRef = useRef(null);

  const load = async () => {
    try {
      setDocuments((await api.documents()).documents);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const setUpload = (index, patch) =>
    setUploads((list) => list.map((u, i) => (i === index ? { ...u, ...patch } : u)));

  const uploadFiles = async (fileList) => {
    const files = Array.from(fileList);
    if (files.length === 0) return;
    setError('');
    setBusy(true);
    setUploads(files.map((f) => ({ name: f.name, state: 'pending', message: 'En attente…' })));

    // Un fichier à la fois : l'indexation utilise le modèle d'embeddings.
    for (const [i, file] of files.entries()) {
      if (!file.name.toLowerCase().endsWith('.pdf')) {
        setUpload(i, { state: 'error', message: 'Seuls les fichiers PDF sont acceptés.' });
        continue;
      }
      if (file.size > MAX_SIZE) {
        setUpload(i, { state: 'error', message: 'Fichier trop volumineux (20 Mo maximum).' });
        continue;
      }
      setUpload(i, { state: 'running', message: 'Envoi et indexation…' });
      try {
        const r = await api.uploadDocument(file);
        setUpload(i, {
          state: 'done',
          message: r.status === 'unchanged' ? 'Déjà indexé (inchangé)' : `Indexé : ${r.chunks} passages`,
        });
      } catch (e) {
        setUpload(i, { state: 'error', message: e.message });
      }
    }
    setBusy(false);
    if (inputRef.current) inputRef.current.value = '';
    load();
  };

  const remove = async (doc) => {
    if (!window.confirm(`Supprimer « ${doc.title} » ? Le bot ne pourra plus s’en servir.`)) return;
    setError('');
    try {
      await api.deleteDocument(doc.id);
      setDocuments((list) => list.filter((d) => d.id !== doc.id));
    } catch (e) {
      setError(e.message);
    }
  };

  const open = async (doc) => {
    setError('');
    try {
      await api.openDocument(doc.id);
    } catch (e) {
      setError(e.message);
    }
  };

  return (
    <div className="overlay" onClick={busy ? undefined : onClose}>
      <section className="card panel" onClick={(e) => e.stopPropagation()}>
        <header className="panel-header">
          <h2>Documents officiels</h2>
          <button className="link" onClick={onClose} disabled={busy}>Fermer</button>
        </header>

        {isAdmin && (
          <div
            className={`dropzone ${dragging ? 'dragging' : ''}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              if (!busy) uploadFiles(e.dataTransfer.files);
            }}
          >
            <p>
              <strong>Ajouter des documents</strong>
              <br />
              <span className="muted">Glissez vos PDF ici ou choisissez-les (20 Mo maximum par fichier).</span>
            </p>
            <button className="primary" onClick={() => inputRef.current?.click()} disabled={busy}>
              {busy ? 'Indexation en cours…' : 'Choisir des PDF'}
            </button>
            <input
              ref={inputRef}
              type="file"
              accept="application/pdf,.pdf"
              multiple
              hidden
              onChange={(e) => uploadFiles(e.target.files)}
            />
          </div>
        )}

        {uploads.length > 0 && (
          <ul className="uploads">
            {uploads.map((u) => (
              <li key={u.name} className={`upload ${u.state}`}>
                <span className="upload-name">{u.name}</span>
                <span className="upload-message">{u.message}</span>
              </li>
            ))}
          </ul>
        )}

        {error && <p className="error">{error}</p>}

        {loading ? (
          <p className="muted">Chargement…</p>
        ) : documents.length === 0 ? (
          <p className="muted">
            Aucun document indexé pour le moment.{isAdmin ? ' Ajoutez le premier PDF ci-dessus.' : ''}
          </p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Document</th>
                  <th>Pages</th>
                  <th>Passages</th>
                  <th>Ajouté le</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {documents.map((d) => (
                  <tr key={d.id}>
                    <td>
                      <span className="doc-title">{d.title}</span>
                      <span className="muted doc-file">{d.filename}</span>
                    </td>
                    <td>{d.pages}</td>
                    <td>{d.chunks}</td>
                    <td>{formatDate(d.updated_at)}</td>
                    <td>
                      <div className="actions">
                        <button className="link" onClick={() => open(d)}>Ouvrir</button>
                        {isAdmin && (
                          <button className="link danger" onClick={() => remove(d)} disabled={busy}>
                            Supprimer
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="muted small">{documents.length} document(s) indexé(s).</p>
      </section>
    </div>
  );
}
