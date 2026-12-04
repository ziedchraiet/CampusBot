import { useEffect, useRef, useState } from 'react';

import { api } from '../api.js';
import DocumentsPanel from './DocumentsPanel.jsx';
import Message from './Message.jsx';
import StatsPanel from './StatsPanel.jsx';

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
  const [showStats, setShowStats] = useState(false);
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
    const tmpId = `tmp-${Date.now()}`;
    const streamId = `stream-${Date.now()}`;
    setMessages((m) => [
      ...m,
      { id: tmpId, role: 'user', content: q, sources: [] },
      { id: streamId, role: 'assistant', content: '', sources: [], streaming: true },
    ]);
    const patchStream = (patch) =>
      setMessages((m) => m.map((msg) => (msg.id === streamId ? { ...msg, ...patch(msg) } : msg)));
    let started = false;
    try {
      await api.askStream(q, current?.id, (event, data) => {
        if (event === 'meta') {
          started = true;
          setCurrent(data.conversation);
          setMessages((m) => m.map((msg) => (msg.id === tmpId ? data.userMessage : msg)));
        } else if (event === 'sources') {
          patchStream(() => ({ sources: data.sources }));
        } else if (event === 'token') {
          patchStream((msg) => ({ content: msg.content + data.text }));
        } else if (event === 'done') {
          setMessages((m) => m.map((msg) => (msg.id === streamId ? data.message : msg)));
        } else if (event === 'error') {
          setError(data.error);
          setMessages((m) => m.filter((msg) => msg.id !== streamId));
        }
      });
      loadConversations();
    } catch (e) {
      setError(e.message);
      setMessages((m) => m.filter((msg) => msg.id !== streamId && (started || msg.id !== tmpId)));
      if (!started) setQuestion(q);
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
          {user.role === 'admin' && (
            <button className="link" onClick={() => setShowStats(true)}>Statistiques</button>
          )}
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

      {showStats && <StatsPanel onClose={() => setShowStats(false)} />}
      {showDocs && <DocumentsPanel isAdmin={user.role === 'admin'} onClose={() => setShowDocs(false)} />}
    </div>
  );
}
