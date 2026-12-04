import { useState } from 'react';

import { api } from '../api.js';

export default function AuthForm({ onAuthenticated }) {
  const [mode, setMode] = useState('login');
  const [form, setForm] = useState({ email: '', password: '', fullName: '' });
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const update = (field) => (e) => setForm({ ...form, [field]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const data = mode === 'login' ? await api.login(form) : await api.register(form);
      onAuthenticated(data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="auth">
      <form className="card auth-card" onSubmit={submit}>
        <h1 className="brand">CampusBot</h1>
        <p className="muted">
          Vos questions administratives, des réponses tirées des documents officiels de l’école.
        </p>
        {mode === 'register' && (
          <label>
            Nom complet
            <input value={form.fullName} onChange={update('fullName')} required minLength={2} />
          </label>
        )}
        <label>
          E-mail
          <input type="email" value={form.email} onChange={update('email')} required />
        </label>
        <label>
          Mot de passe
          <input type="password" value={form.password} onChange={update('password')} required minLength={8} />
        </label>
        {error && <p className="error">{error}</p>}
        <button className="primary" disabled={loading}>
          {loading ? '…' : mode === 'login' ? 'Se connecter' : 'Créer mon compte'}
        </button>
        <button
          type="button"
          className="link"
          onClick={() => {
            setMode(mode === 'login' ? 'register' : 'login');
            setError('');
          }}
        >
          {mode === 'login' ? 'Pas encore de compte ? S’inscrire' : 'Déjà inscrit ? Se connecter'}
        </button>
      </form>
    </main>
  );
}
