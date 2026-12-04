import { useEffect, useRef, useState } from 'react';

import { api } from '../api.js';
import DocumentsPanel from './DocumentsPanel.jsx';
import Message from './Message.jsx';

const EXAMPLES = [
  'Puis-je repasser un examen si j’étais malade ?',
  'Quand ouvrent les inscriptions ?',
  'Comment justifier une absence ?',
];

export default function ChatPage({ user, onLogout }) {
  const [conversations, setConversations] = useState([]);
  const [current, setCurrent] = useState(null);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [showDocs, setShowDocs] = useState(false);
  const endRef = useRef(null);

  const loadConversations = () => api.conversations().then((d) => setConversations(d.conversations));

  useEffect(() => {
    loadConversations().catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, loading]);

  const openConversation = async (id) => {
    setError('');
    const data = await api.messages(id);
    setCurrent(data.conversation);
    setMessages(data.messages);
  };

  const newConversation = () => {
    setCurrent(null);
    setMessages([]);
    setError('');
  };

  const send = async (text) => {
    const q = text.trim();
    if (q.length < 3 || loading) return;
    setQuestion('');
    setError('');
    setLoading(true);
    setMessages((m) => [...m, { id: `tmp-${Date.now()}`, role: 'user', content: q, sources: [] }]);
    try {
      const data = await api.ask(q, current?.id);
      setCurrent(data.conversation);
      setMessages((m) => [...m.slice(0, -1), ...data.messages]);
      loadConversations();
    } catch (e) {
      setError(e.message);
      setMessages((m) => m.slice(0, -1));
      setQuestion(q);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="layout">
      <aside className="sidebar">
        <h1 className="brand small">CampusBot</h1>
        <button className="primary" onClick={newConversation}>+ Nouvelle question</button>
        <nav className="history">
          {conversations.map((c) => (
            <button
              key={c.id}
              className={`history-item ${current?.id === c.id ? 'active' : ''}`}
              onClick={() => openConversation(c.id)}
            >
              {c.title}
            </button>
          ))}
        </nav>
        <div className="account">
          <button className="link" onClick={() => setShowDocs(true)}>Documents</button>
          <span className="muted">{user.fullName}{user.role === 'admin' ? ' (admin)' : ''}</span>
          <button className="link" onClick={onLogout}>Déconnexion</button>
        </div>
      </aside>

      <main className="chat">
        <div className="messages">
          {messages.length === 0 && (
            <div className="empty">
              <h2>Posez votre question</h2>
              <p className="muted">
                CampusBot répond uniquement à partir des documents officiels de l’école et cite ses sources.
              </p>
              <div className="examples">
                {EXAMPLES.map((ex) => (
                  <button key={ex} className="example" onClick={() => send(ex)}>{ex}</button>
                ))}
              </div>
            </div>
          )}
          {messages.map((m) => (
            <Message key={m.id} message={m} />
          ))}
          {loading && <div className="message assistant"><div className="bubble muted">Recherche dans les documents…</div></div>}
          <div ref={endRef} />
        </div>

        {error && <p className="error chat-error">{error}</p>}
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            send(question);
          }}
        >
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ex. : Quelles sont les conditions du rattrapage ?"
            maxLength={1000}
            disabled={loading}
          />
          <button className="primary" disabled={loading || question.trim().length < 3}>Envoyer</button>
        </form>
      </main>

      {showDocs && <DocumentsPanel isAdmin={user.role === 'admin'} onClose={() => setShowDocs(false)} />}
    </div>
  );
}
