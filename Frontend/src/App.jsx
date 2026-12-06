import { useEffect, useRef, useState } from "react";
import {
  Activity, ArrowDownToLine, ArrowRight, BadgeCheck, Bot, ChevronDown,
  CircleHelp, FileCheck2, FileText, Files, Fingerprint, Headphones,
  LoaderCircle, LockKeyhole, MessageSquareText, MoreHorizontal, Paperclip,
  Plus, Send, Shield, ShieldAlert, Sparkles, Upload, X,
} from "lucide-react";

const configuredApiBase = import.meta.env.VITE_API_BASE_URL?.trim();
const API_BASE_URL = (configuredApiBase || (import.meta.env.DEV ? "http://localhost:8000" : ""))
  .replace(/\/+$/, "");
const suggestions = [
  "What are the payment terms?",
  "How can either party terminate?",
  "What happens if the SLA is missed?",
];

async function api(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, options);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || "Something went wrong. Please try again.");
  }
  return response;
}

function RiskGauge({ score }) {
  const color = score >= 75 ? "#16a47a" : score >= 50 ? "#e5a331" : "#df5f57";
  return (
    <div className="risk-gauge" style={{ "--score": `${score * 3.6}deg`, "--risk-color": color }}>
      <div className="gauge-center">
        <strong>{score}</strong><span>out of 100</span>
      </div>
    </div>
  );
}

function App() {
  const [document, setDocument] = useState(null);
  const [messages, setMessages] = useState([]);
  const [question, setQuestion] = useState("");
  const [loadingDoc, setLoadingDoc] = useState(false);
  const [asking, setAsking] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState("");
  const [exportOpen, setExportOpen] = useState(false);
  const fileInput = useRef(null);
  const chatEnd = useRef(null);

  useEffect(() => { loadSample(); }, []);
  useEffect(() => { chatEnd.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, asking]);

  async function loadSample() {
    setLoadingDoc(true);
    setError("");
    try {
      const response = await api("/api/documents/sample");
      setDocument(await response.json());
      setMessages([]);
    } catch (err) {
      const apiLocation = API_BASE_URL || "this deployment's /api routes";
      setError(`${err.message} Check ${apiLocation}.`);
    } finally {
      setLoadingDoc(false);
    }
  }

  async function uploadFile(file) {
    if (!file) return;
    setLoadingDoc(true);
    setError("");
    const body = new FormData();
    body.append("file", file);
    try {
      const response = await api("/api/documents", { method: "POST", body });
      setDocument(await response.json());
      setMessages([]);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingDoc(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  async function ask(value = question) {
    const prompt = value.trim();
    if (!prompt || !document || asking) return;
    setQuestion("");
    setMessages((current) => [...current, { role: "user", text: prompt }]);
    setAsking(true);
    try {
      const response = await api(`/api/documents/${document.id}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: prompt }),
      });
      const result = await response.json();
      setMessages((current) => [...current, { role: "assistant", ...result }]);
    } catch (err) {
      setMessages((current) => [...current, { role: "assistant", text: err.message, citations: [] }]);
    } finally {
      setAsking(false);
    }
  }

  async function exportReport(format) {
    if (!document) return;
    setExportOpen(false);
    try {
      const response = await api(`/api/documents/${document.id}/export?format=${format}`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = window.document.createElement("a");
      link.href = url;
      link.download = `documind-risk-audit.${format}`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err.message);
    }
  }

  function onDrop(event) {
    event.preventDefault();
    setDragging(false);
    uploadFile(event.dataTransfer.files[0]);
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="#" aria-label="DocuMind home">
          <span className="brand-mark"><Fingerprint size={21} strokeWidth={2.2} /></span>
          <span className="brand-name">documind<span> AI</span></span>
        </a>
        <div className="topbar-center"><span className="workspace-dot" /> Workspace <span className="crumb">/</span> Contract review</div>
        <div className="topbar-actions">
          <span className="secure-label"><LockKeyhole size={13} /> Private workspace</span>
          <button className="avatar" aria-label="User menu">JD</button>
        </div>
      </header>

      <main className="workspace">
        <div className="page-heading">
          <div>
            <div className="eyebrow"><span className="eyebrow-line" /> CONTRACT INTELLIGENCE</div>
            <h1>Review with confidence.</h1>
            <p>Uncover risk, understand the fine print, and get answers you can trust.</p>
          </div>
          <div className="heading-actions">
            <button className="button button-outline" onClick={loadSample} disabled={loadingDoc}><Plus size={16} /> New review</button>
            <div className="export-wrap">
              <button className="button button-primary" onClick={() => setExportOpen((open) => !open)} disabled={!document}>
                <ArrowDownToLine size={16} /> Export audit <ChevronDown size={14} />
              </button>
              {exportOpen && <div className="export-menu">
                <button onClick={() => exportReport("xlsx")}><FileCheck2 size={15} /> Excel workbook <span>.xlsx</span></button>
                <button onClick={() => exportReport("json")}><FileText size={15} /> JSON report <span>.json</span></button>
              </div>}
            </div>
          </div>
        </div>

        {error && <div className="error-banner" role="alert"><ShieldAlert size={17} /> {error}<button onClick={() => setError("")} aria-label="Dismiss error"><X size={15} /></button></div>}

        <div className="workspace-grid">
          <section className="left-column">
            <div className={`upload-card ${dragging ? "drag-active" : ""}`}
              onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
              onDragLeave={() => setDragging(false)} onDrop={onDrop}>
              <input ref={fileInput} type="file" accept=".pdf,application/pdf" hidden onChange={(event) => uploadFile(event.target.files[0])} />
              <div className="upload-icon"><Upload size={19} /></div>
              <div className="upload-copy">
                <strong>{loadingDoc ? "Analyzing your document…" : "Drop a contract to get started"}</strong>
                <span>PDF files up to 20 MB · Secure and confidential</span>
              </div>
              {loadingDoc ? <LoaderCircle className="spin upload-spinner" size={19} /> :
                <button className="button button-small" onClick={() => fileInput.current?.click()}><Upload size={14} /> Browse files</button>}
            </div>

            {document ? <>
              <section className="panel document-panel">
                <div className="panel-heading">
                  <div className="panel-title"><span className="title-icon indigo"><Files size={16} /></span><h2>Document overview</h2></div>
                  <button className="icon-button" aria-label="More document options"><MoreHorizontal size={19} /></button>
                </div>
                <div className="document-file">
                  <div className="pdf-icon">PDF</div>
                  <div className="file-details"><strong title={document.name}>{document.name}</strong><span>{document.page_count} pages <i /> Uploaded just now</span></div>
                  <BadgeCheck className="verified-icon" size={18} />
                </div>
                <div className="metadata-grid">
                  <div><span>COUNTERPARTY</span><strong>{document.counterparty}</strong></div>
                  <div><span>DOCUMENT TYPE</span><strong>{document.contract_type}</strong></div>
                </div>
                <div className="panel-divider" />
                <div className="risk-heading"><div><div className="section-kicker">AUTOMATED SCREENING</div><h3>Risk &amp; compliance</h3></div><span className={`risk-pill ${document.risk_level.toLowerCase()}`}><span /> {document.risk_level} risk</span></div>
                <div className="risk-layout">
                  <RiskGauge score={document.risk_score} />
                  <div className="risk-description">
                    <strong>{document.risk_score >= 75 ? "Looking good" : "Needs a closer look"}</strong>
                    <p>{document.risk_score >= 75 ? "This agreement has a solid foundation. Review the clauses below before signing." : "We found terms that may deserve a closer review with your legal team."}</p>
                    <span><Shield size={13} /> Preliminary AI assessment</span>
                  </div>
                </div>
              </section>

              <section className="panel clauses-panel">
                <div className="panel-heading">
                  <div className="panel-title"><span className="title-icon mint"><Activity size={16} /></span><div><h2>Key clauses</h2><span className="subheading">What we found in this agreement</span></div></div>
                  <span className="clause-count">{document.clauses.length} identified</span>
                </div>
                <div className="clause-list">
                  {document.clauses.map((clause, index) => <details className="clause-item" key={clause.name} open={index === 0}>
                    <summary><span className={`clause-dot dot-${index}`} /><strong>{clause.name}</strong><ChevronDown size={15} /></summary>
                    <p>{clause.summary}</p>
                  </details>)}
                </div>
                <div className="analysis-note"><Sparkles size={14} /> AI-generated insights may need verification.</div>
              </section>
            </> : <div className="panel empty-document"><div className="empty-icon"><FileText size={24} /></div><h3>Your next review starts here</h3><p>Upload a PDF contract or open the sample agreement to explore the workspace.</p><button className="text-button" onClick={loadSample}>Load sample contract <ArrowRight size={14} /></button></div>}
            <div className="sample-link"><span>Want to see how it works?</span><button onClick={loadSample} disabled={loadingDoc}><Sparkles size={14} /> Try the sample contract</button></div>
          </section>

          <section className="panel chat-panel">
            <div className="chat-header">
              <div className="panel-title"><span className="chat-brand"><Bot size={19} /></span><div><h2>Ask your contract</h2><span className="subheading"><span className="online-dot" /> Answers grounded in your document</span></div></div>
              <button className="icon-button chat-help" aria-label="Chat help"><CircleHelp size={18} /></button>
            </div>
            <div className="chat-context">
              <FileText size={15} /><span>Chatting with</span><strong>{document?.name || "No document selected"}</strong><ChevronDown size={14} />
            </div>
            <div className="chat-scroll">
              {messages.length === 0 ? <div className="chat-welcome">
                <div className="welcome-icon"><MessageSquareText size={21} /></div>
                <h3>Your contract, in plain English.</h3>
                <p>Ask a question and get a clear answer, backed by exact citations from your document.</p>
                <div className="suggestion-label">TRY ASKING</div>
                <div className="suggestions">{suggestions.map((item) => <button key={item} onClick={() => ask(item)} disabled={!document || asking}>{item}<ArrowRight size={14} /></button>)}</div>
              </div> : <div className="message-list">
                {messages.map((message, index) => <div className={`message ${message.role}`} key={`${message.role}-${index}`}>
                  {message.role === "assistant" && <span className="message-avatar"><Sparkles size={14} /></span>}
                  <div className="message-body">
                    <span className="message-label">{message.role === "user" ? "You" : "DocuMind"} {message.role === "assistant" && <span className="grounded-label"><BadgeCheck size={11} /> GROUNDED</span>}</span>
                    <p>{message.text || message.answer}</p>
                    {message.citations?.length > 0 && <div className="citations"><span className="citation-heading">SOURCES</span>{message.citations.map((citation, citationIndex) => <details className="citation" key={`${citation.page}-${citationIndex}`}>
                      <summary><FileText size={12} /> Page {citation.page}<ChevronDown size={12} /></summary><p>{citation.excerpt}</p>
                    </details>)}</div>}
                  </div>
                </div>)}
                {asking && <div className="message assistant"><span className="message-avatar"><Sparkles size={14} /></span><div className="thinking"><span /><span /><span /></div></div>}
                <div ref={chatEnd} />
              </div>}
            </div>
            <div className="composer-wrap">
              <form className="composer" onSubmit={(event) => { event.preventDefault(); ask(); }}>
                <textarea value={question} onChange={(event) => setQuestion(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); ask(); } }} placeholder="Ask anything about this contract…" rows="1" disabled={!document || asking} />
                <div className="composer-bottom"><button type="button" className="attach-button" aria-label="Attach a document" onClick={() => fileInput.current?.click()}><Paperclip size={16} /></button><span>AI can make mistakes. Verify important details.</span><button className="send-button" type="submit" disabled={!question.trim() || asking || !document} aria-label="Send question">{asking ? <LoaderCircle className="spin" size={16} /> : <Send size={15} />}</button></div>
              </form>
              <div className="privacy-caption"><LockKeyhole size={11} /> Your documents stay private and secure</div>
            </div>
          </section>
        </div>
      </main>
      <footer className="footer"><span>© 2025 DocuMind AI</span><span className="footer-status"><span className="online-dot" /> All systems operational</span><div><button><Headphones size={13} /> Help center</button><button><Shield size={13} /> Privacy</button></div></footer>
    </div>
  );
}

export default App;
