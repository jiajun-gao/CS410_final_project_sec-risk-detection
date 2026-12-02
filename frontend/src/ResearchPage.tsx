import { useEffect, useRef, useState } from 'react';
import {
  ArrowUp,
  ArrowUpRight,
  BookOpen,
  Check,
  Copy,
  FileSearch,
  FileText,
  Layers2,
  LoaderCircle,
  MessageSquareText,
  Plus,
  Search,
  ShieldCheck,
  Square,
  Trash2,
  X,
} from 'lucide-react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { request } from './api';
import { date, number, utcTime, type AgentReply } from './types';
import type { DisclosureContext } from './DisclosureDiffDrawer';

interface Message {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  reply?: AgentReply;
}
interface Conversation {
  id: string;
  title: string;
  updated: string;
  messages: Message[];
}
const STORAGE = 'riskdiff.conversations.v1';
function readConversations(): Conversation[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(STORAGE) || '[]');
    return Array.isArray(saved)
      ? saved
          .filter(
            (item): item is Conversation =>
              item &&
              typeof item.id === 'string' &&
              typeof item.title === 'string' &&
              typeof item.updated === 'string' &&
              Array.isArray(item.messages) &&
              item.messages.every(
                (message: Message) =>
                  ['user', 'assistant'].includes(message.role) &&
                  typeof message.content === 'string',
              ),
          )
          .slice(0, 20)
      : [];
  } catch {
    return [];
  }
}
const newConversation = (): Conversation => ({
  id: crypto.randomUUID(),
  title: 'New conversation',
  updated: new Date().toISOString(),
  messages: [],
});

function AssistantMessage({ message }: { message: Message }) {
  const [copied, setCopied] = useState(false);
  const reply = message.reply;
  return (
    <article className={`chat-message ${message.role}`}>
      <div className="message-avatar">
        {message.role === 'assistant' ? <Layers2 size={18} /> : 'You'}
      </div>
      <div className="message-content">
        <div className="message-byline">
          <strong>{message.role === 'assistant' ? 'Riskdiff' : 'You'}</strong>
          {message.role === 'assistant' && <span>RESEARCH ASSISTANT</span>}
        </div>
        {reply?.warnings.map((warning, i) => (
          <div className="notice warning" key={i}>
            {warning}
          </div>
        ))}
        <div className="markdown-content">
          {message.role === 'assistant' ? (
            <Markdown
              remarkPlugins={[remarkGfm]}
              components={{
                a: (props) => (
                  <a href={props.href} target="_blank" rel="noreferrer">
                    {props.children}
                  </a>
                ),
              }}
            >
              {message.content}
            </Markdown>
          ) : (
            <p>{message.content}</p>
          )}
        </div>
        {!!reply?.passages?.length && (
          <details className="research-evidence" open>
            <summary>
              <FileText size={16} />
              <strong>Retrieved filing passages</strong>
              <span>{reply.passages.length}</span>
            </summary>
            <div>
              {reply.passages.map((passage) => (
                <section key={`${passage.filing_id}:${passage.passage_id}`}>
                  <span className="evidence-label">{passage.section || 'Filing text'}</span>
                  <div className="citation">
                    <span>
                      {passage.filing_id} · Filed {date(passage.filing_date)}
                    </span>
                    <blockquote>{passage.text}</blockquote>
                    <a href={passage.source_url} target="_blank" rel="noreferrer">
                      Open SEC filing · {passage.passage_id}
                      <ArrowUpRight size={14} />
                    </a>
                  </div>
                </section>
              ))}
            </div>
          </details>
        )}
        {!!reply?.quotes.length && (
          <div className="agent-quotes">
            {reply.quotes.map((quote, i) => (
              <div className="agent-quote" key={i}>
                <div>
                  <strong>{quote.ticker}</strong>
                  <span>Market quote</span>
                </div>
                <b>
                  {number(quote.price)} <small>{quote.currency}</small>
                </b>
                <p>
                  {utcTime(quote.as_of_utc)} · {quote.as_of_basis}
                </p>
                <small>
                  {quote.source} · {quote.cache}
                </small>
              </div>
            ))}
          </div>
        )}
        {!!reply?.evidence.length && (
          <details className="research-evidence">
            <summary>
              <FileText size={16} />
              <strong>Cited passages</strong>
              <span>{reply.evidence.length}</span>
            </summary>
            <div>
              {reply.evidence.map((row, index) => (
                <section key={index}>
                  <span className="evidence-label">{row.label}</span>
                  {(['old', 'new'] as const).map(
                    (side) =>
                      row[side] && (
                        <div className="citation" key={side}>
                          <span>
                            {side === 'old' ? 'Earlier' : 'Later'} filing ·{' '}
                            {date(row[side]!.filing_date)}
                          </span>
                          <blockquote>{row[side]!.text}</blockquote>
                          <a href={row[side]!.source_url} target="_blank" rel="noreferrer">
                            {row[side]!.paragraph_id}
                            <ArrowUpRight size={14} />
                          </a>
                        </div>
                      ),
                  )}
                </section>
              ))}
            </div>
          </details>
        )}
        {!!reply?.trace.length && (
          <details className="tool-trace">
            <summary>
              <Search size={14} />
              View {reply.trace.length} tool {reply.trace.length === 1 ? 'operation' : 'operations'}
            </summary>
            {reply.trace.map((step, i) => (
              <section key={i}>
                <strong>{String(step.tool || 'Research operation').replaceAll('_', ' ')}</strong>
                <pre>{JSON.stringify(step, null, 2)}</pre>
              </section>
            ))}
          </details>
        )}
        {message.role === 'assistant' && (
          <button
            className="message-copy"
            aria-label={copied ? 'Answer copied' : 'Copy answer'}
            onClick={() =>
              void navigator.clipboard
                .writeText(message.content)
                .then(() => setCopied(true))
                .catch(() => setCopied(false))
            }
          >
            {copied ? <Check size={14} /> : <Copy size={14} />}
            {copied ? 'Copied' : 'Copy answer'}
          </button>
        )}
      </div>
    </article>
  );
}

export function ResearchPage({
  active,
  company,
  onDataChanged,
  disclosureContext,
  onContextConsumed,
}: {
  active: boolean;
  company: string;
  onDataChanged: () => void;
  disclosureContext?: DisclosureContext | null;
  onContextConsumed?: () => void;
}) {
  const [conversations, setConversations] = useState<Conversation[]>(() => {
    const saved = readConversations();
    return saved.length ? saved : [newConversation()];
  });
  const [selected, setSelected] = useState('');
  const [draft, setDraft] = useState('');
  const [changeContext, setChangeContext] = useState<DisclosureContext | null>(null);
  const receivedContext = useRef('');
  const [status, setStatus] = useState<{
    available: boolean;
    configured: boolean;
    database: string | null;
  } | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [storageError, setStorageError] = useState(false);
  const [historyFilter, setHistoryFilter] = useState('');
  const controller = useRef<AbortController | null>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const conversation = conversations.find((item) => item.id === selected) || conversations[0];
  const messages = conversation?.messages || [];
  const contextQuestion =
    'Explain the possible business implications of this disclosure change, citing the source passages and noting uncertainty.';
  const outgoingQuery = [
    draft.trim() || (changeContext ? contextQuestion : ''),
    changeContext?.text,
  ]
    .filter(Boolean)
    .join('\n\n');
  useEffect(() => {
    if (!active || !disclosureContext || receivedContext.current === disclosureContext.id) return;
    receivedContext.current = disclosureContext.id;
    setChangeContext(disclosureContext);
    onContextConsumed?.();
  }, [active, disclosureContext, onContextConsumed]);
  useEffect(() => {
    if (!active || !changeContext) return;
    const frame = requestAnimationFrame(() => {
      input.current?.focus({ preventScroll: true });
      input.current?.scrollIntoView({
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
          ? 'instant'
          : 'smooth',
        block: 'center',
      });
    });
    return () => cancelAnimationFrame(frame);
  }, [active, changeContext?.id]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE, JSON.stringify(conversations.slice(0, 20)));
      setStorageError(false);
    } catch {
      setStorageError(true);
    }
  }, [conversations]);
  useEffect(() => {
    if (!active) return;
    const abort = new AbortController();
    request<typeof status>('/agent/status', { signal: abort.signal })
      .then(setStatus)
      .catch((error) => {
        if (!abort.signal.aborted) setError(error.message);
      });
    return () => abort.abort();
  }, [active]);
  useEffect(() => {
    if (active && viewport.current)
      viewport.current.scrollTop = messages.length ? viewport.current.scrollHeight : 0;
  }, [active, messages.length, pending, selected]);
  useEffect(() => () => controller.current?.abort(), []);

  const startConversation = () => {
    const item = newConversation();
    setConversations((items) => [item, ...items].slice(0, 20));
    setSelected(item.id);
    setDraft('');
    setError('');
    setChangeContext(null);
    input.current?.focus();
  };
  const deleteConversation = (id: string) => {
    if (
      !window.confirm(
        'Delete this conversation from this browser? Server research logs are retained.',
      )
    )
      return;
    setConversations((items) => {
      const next = items.filter((item) => item.id !== id);
      return next.length ? next : [newConversation()];
    });
    if (id === conversation.id) {
      setSelected('');
      setDraft('');
      setError('');
    }
  };
  async function send() {
    const query = outgoingQuery;
    if (!query || pending || !status?.available || query.length > 8000) return;
    const id = conversation.id;
    const userMessageId = crypto.randomUUID();
    const history = messages
      .slice(-8)
      .map((message) => ({ role: message.role, content: message.content.slice(0, 8000) }));
    const abort = new AbortController();
    controller.current = abort;
    setPending(id);
    setError('');
    setDraft('');
    setChangeContext(null);
    setConversations((items) =>
      items.map((item) =>
        item.id === id
          ? {
              ...item,
              title: item.messages.length ? item.title : query.slice(0, 65),
              updated: new Date().toISOString(),
              messages: [...item.messages, { id: userMessageId, role: 'user', content: query }],
            }
          : item,
      ),
    );
    try {
      const reply = await request<AgentReply>('/agent/messages', {
        method: 'POST',
        signal: abort.signal,
        body: JSON.stringify({ query, history }),
      });
      if (abort.signal.aborted) return;
      setConversations((items) =>
        items.map((item) =>
          item.id === id
            ? {
                ...item,
                updated: new Date().toISOString(),
                messages: [
                  ...item.messages,
                  { id: crypto.randomUUID(), role: 'assistant', content: reply.response, reply },
                ],
              }
            : item,
        ),
      );
      onDataChanged();
    } catch (error) {
      if (!abort.signal.aborted) {
        setConversations((items) =>
          items.map((item) =>
            item.id === id
              ? {
                  ...item,
                  messages: item.messages.filter((message) => message.id !== userMessageId),
                }
              : item,
          ),
        );
        setError((error as Error).message);
        setDraft(query);
      }
    } finally {
      if (controller.current === abort) setPending(null);
    }
  }
  if (!active) return null;
  const prompts = [
    {
      icon: FileText,
      category: 'ANNUAL REPORT',
      title: 'Investigate a company’s business',
      query: `Retrieve the latest 10-K for ${company || 'Costco (COST)'}. What are its main sources of revenue, and how does management explain their performance? Cite passages from Business and Management’s Discussion and Analysis.`,
    },
    {
      icon: FileSearch,
      category: 'COMPARE DISCLOSURES',
      title: 'What changed between filings?',
      query: `Compare ${company}'s latest two annual 10-K Risk Factors sections. Cite the most important potential revisions and identify extraction warnings.`,
    },
    {
      icon: Plus,
      category: 'EMERGING DISCLOSURES',
      title: 'Find newly disclosed risks',
      query: `Find potential additions in ${company}'s latest two 10-K filings. Cite exact paragraphs and their SEC sources.`,
    },
    {
      icon: Search,
      category: 'TOPIC RESEARCH',
      title: 'Follow the supply chain',
      query: `Search ${company}'s stored changes for supply chain disclosures. Cite the source paragraphs and explain any missing evidence.`,
    },
    {
      icon: BookOpen,
      category: 'MARKET CONTEXT',
      title: 'Put the disclosures in context',
      query: `Compare ${company}'s latest annual risk disclosures and show its current stock quote in a separate section. Do not infer causality between the two.`,
    },
  ];
  return (
    <main
      className="main-content workspace-page research-page"
      id="research-workspace"
      tabIndex={-1}
    >
      <section className="page-heading">
        <div>
          <div className="eyebrow title-eyebrow">
            <span />
            EVIDENCE-LED RESEARCH
          </div>
          <h1>
            A better question. A clearer picture<span>.</span>
          </h1>
          <p>Explore corporate disclosures with a research partner that brings the sources.</p>
        </div>
        <span className={`connection-badge ${status?.available ? 'connected' : ''}`}>
          <i />
          {status?.available
            ? 'Research assistant ready'
            : status
              ? 'Research assistant unavailable'
              : 'Checking assistant availability'}
        </span>
      </section>
      <div className="research-layout panel">
        <aside className="conversation-sidebar" aria-label="Conversation history">
          <div className="conversation-heading">
            <h2>Conversations</h2>
            <MessageSquareText size={16} />
          </div>
          <button className="button primary full-width" onClick={startConversation}>
            <Plus size={16} />
            New conversation
          </button>
          <label className="history-search">
            <Search size={15} />
            <input
              aria-label="Search conversations"
              placeholder="Search conversations"
              value={historyFilter}
              onChange={(e) => setHistoryFilter(e.target.value)}
            />
          </label>
          <span className="eyebrow history-caption">YOUR RESEARCH</span>
          <div className="conversation-list">
            {conversations
              .filter((item) => item.title.toLowerCase().includes(historyFilter.toLowerCase()))
              .map((item) => (
                <div
                  className={`conversation-item ${item.id === conversation.id ? 'active' : ''}`}
                  key={item.id}
                >
                  <button
                    onClick={() => {
                      setSelected(item.id);
                      setDraft('');
                      setError('');
                    }}
                    aria-pressed={item.id === conversation.id}
                  >
                    <MessageSquareText size={15} />
                    <span>
                      <strong>{item.title}</strong>
                      <small>
                        {item.messages.length} messages{pending === item.id ? ' · Working' : ''}
                      </small>
                    </span>
                  </button>
                  <button
                    className="delete-conversation icon-button"
                    aria-label={`Delete ${item.title}`}
                    disabled={pending === item.id}
                    onClick={() => deleteConversation(item.id)}
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
          </div>
          <div className="history-privacy">
            <ShieldCheck size={17} />
            <p>
              {storageError
                ? 'Browser storage is full or unavailable. Keep this tab open to retain the conversation.'
                : 'Conversation history is saved in this browser. Completed research is also logged in your database.'}
            </p>
          </div>
        </aside>
        <section className="chat-workspace" aria-label="Research conversation">
          <header className="chat-header">
            <div>
              <span className="assistant-orb">
                <Layers2 size={17} />
              </span>
              <strong>Riskdiff Assistant</strong>
              <span className="subtle-pill">SEC RESEARCH</span>
            </div>
            <span className="chat-context">Context: {company}</span>
          </header>
          <div
            className="conversation-scroll"
            ref={viewport}
            tabIndex={0}
            role="region"
            aria-label="Conversation messages"
          >
            {!messages.length ? (
              <div className="assistant-welcome">
                <div className="welcome-emblem">
                  <Layers2 size={32} strokeWidth={1.3} />
                  <span />
                </div>
                <div className="eyebrow">YOUR DISCLOSURE RESEARCH PARTNER</div>
                <h2>
                  Start with a question.
                  <br />
                  Stay close to the evidence.
                </h2>
                <p>
                  Enter a company name or ticker to investigate its SEC filings, compare risk
                  disclosures, or explore market context.
                </p>
                <div className="prompt-grid">
                  {prompts.map((prompt) => (
                    <button
                      className="prompt-card"
                      key={prompt.category}
                      onClick={() => {
                        setDraft(prompt.query);
                        input.current?.focus();
                      }}
                    >
                      <span className="prompt-icon">
                        <prompt.icon size={19} />
                      </span>
                      <span>
                        <small>{prompt.category}</small>
                        <strong>{prompt.title}</strong>
                      </span>
                      <ArrowUpRight size={16} />
                    </button>
                  ))}
                </div>
                <span className="welcome-note">
                  <ShieldCheck size={14} />
                  Source-grounded analysis. Human judgment remains essential.
                </span>
              </div>
            ) : (
              <div className="message-list">
                {messages.map((message) => (
                  <AssistantMessage message={message} key={message.id} />
                ))}
                {pending === conversation.id && (
                  <div className="research-working" role="status">
                    <span className="assistant-orb">
                      <Layers2 size={17} />
                    </span>
                    <span>
                      <strong>Researching your question</strong>
                      <small>Retrieving evidence and preparing a source-grounded response.</small>
                    </span>
                    <LoaderCircle size={17} className="spin" />
                  </div>
                )}
              </div>
            )}
          </div>
          <div className="composer-area">
            {changeContext && (
              <div className="disclosure-context-chip">
                <FileText size={15} />
                <span title={changeContext.title}>Referenced change: {changeContext.title}</span>
                <button
                  className="icon-button"
                  aria-label="Remove disclosure context"
                  onClick={() => setChangeContext(null)}
                >
                  <X size={15} />
                </button>
              </div>
            )}
            {outgoingQuery.length > 8000 && (
              <p className="notice warning" role="alert">
                The question and disclosure context exceed 8,000 characters. Shorten your question
                or remove the reference.
              </p>
            )}
            {error && (
              <div role="alert" className="notice error">
                {error}
              </div>
            )}
            {status && !status.available && (
              <div className="notice warning">
                {!status.database
                  ? 'Connect a database from Data & sources to enable research.'
                  : 'Configure the research model and API key in the local server environment to enable the assistant.'}
              </div>
            )}
            <form
              className="floating-composer"
              onSubmit={(e) => {
                e.preventDefault();
                void send();
              }}
            >
              <label className="sr-only" htmlFor="research-question">
                Research question
              </label>
              <textarea
                id="research-question"
                ref={input}
                rows={2}
                maxLength={8000}
                placeholder={
                  changeContext
                    ? 'Ask about this change, or send to explore its possible implications…'
                    : 'Ask about a company by name or ticker…'
                }
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    void send();
                  }
                }}
              />
              <div className="composer-toolbar">
                <span>
                  <FileText size={14} />
                  SEC filings & market evidence
                </span>
                <div>
                  <small>
                    {draft.length > 7000
                      ? `${draft.length}/8000`
                      : 'Enter to send · Shift + Enter for a new line'}
                  </small>
                  {pending ? (
                    <button
                      type="button"
                      className="send-button"
                      aria-label="Stop waiting for response"
                      onClick={() => {
                        controller.current?.abort();
                        setPending(null);
                        setError(
                          'Stopped waiting. Server research may still finish and be saved in its logs.',
                        );
                      }}
                    >
                      <Square size={16} />
                    </button>
                  ) : (
                    <button
                      type="submit"
                      className="send-button"
                      aria-label="Send research question"
                      disabled={
                        !outgoingQuery.trim() || outgoingQuery.length > 8000 || !status?.available
                      }
                    >
                      <ArrowUp size={19} />
                    </button>
                  )}
                </div>
              </div>
            </form>
            <p className="composer-note">
              Research assistance, not investment advice. Verify findings against the cited filings.
            </p>
          </div>
        </section>
      </div>
    </main>
  );
}
