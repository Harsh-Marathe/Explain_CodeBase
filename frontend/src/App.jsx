import React, { useState, useEffect, useRef } from 'react';
import FileTree from './components/FileTree';

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000';

function App() {
  const [repoUrl, setRepoUrl] = useState('');
  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState('');
  const [message, setMessage] = useState('');
  const [progress, setProgress] = useState({ current: 0, total: 0, file: '' });
  const [error, setError] = useState('');
  const [logs, setLogs] = useState([]);
  const [result, setResult] = useState(null);
  const [activePath, setActivePath] = useState('');
  
  const logEndRef = useRef(null);

  // Auto scroll progress logs to bottom
  useEffect(() => {
    if (logEndRef.current) {
      logEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [logs]);

  const handleAnalyze = async (e) => {
    e.preventDefault();
    if (!repoUrl.trim()) return;

    setLoading(true);
    setError('');
    setResult(null);
    setActivePath('');
    setLogs(['Initiating request to backend...']);
    setProgress({ current: 0, total: 0, file: '' });
    setStatus('initializing');
    setMessage('Connecting to analysis service...');

    try {
      // 1. Request task ID from backend
      const response = await fetch(`${API_BASE}/api/analyze`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ repo_url: repoUrl.trim() }),
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || 'Failed to start analysis.');
      }

      const { task_id } = await response.json();
      setLogs((prev) => [...prev, `Task created successfully: ID ${task_id.slice(0, 8)}...`]);

      // 2. Connect to SSE stream
      const eventSource = new EventSource(`${API_BASE}/api/stream/${task_id}`);

      eventSource.onmessage = (event) => {
        const data = JSON.parse(event.data);
        
        if (data.status === 'cloning') {
          setStatus('cloning');
          setMessage(data.message);
          setLogs((prev) => [...prev, data.message]);
        } 
        else if (data.status === 'indexing') {
          setStatus('indexing');
          setMessage(data.message);
          setLogs((prev) => [...prev, data.message]);
        } 
        else if (data.status === 'analyzing') {
          setStatus('analyzing');
          setProgress({
            current: data.current,
            total: data.total,
            file: data.file,
          });
          setMessage(`Analyzing files: ${data.current} of ${data.total}`);
          // Only log every few files to avoid spamming the log view
          if (data.current === 1 || data.current % 5 === 0 || data.current === data.total) {
            setLogs((prev) => [...prev, `[${data.current}/${data.total}] Analyzing ${data.file}`]);
          }
        } 
        else if (data.status === 'completed') {
          setStatus('completed');
          setMessage(data.message);
          setLogs((prev) => [...prev, '✓ Analysis finished. Parsing tree structure...']);
          setResult(data.result);
          setLoading(false);
          eventSource.close();
        } 
        else if (data.status === 'failed') {
          setError(data.error);
          setLoading(false);
          eventSource.close();
        }
      };

      eventSource.onerror = (err) => {
        console.error('SSE Error:', err);
        setError('Lost connection to the update stream. The server may have closed it or crashed.');
        setLoading(false);
        eventSource.close();
      };

    } catch (err) {
      setError(err.message || 'An error occurred while connecting to the server.');
      setLoading(false);
    }
  };

  const handleReset = () => {
    setResult(null);
    setActivePath('');
    setError('');
    setProgress({ current: 0, total: 0, file: '' });
    setStatus('');
    setMessage('');
    setLogs([]);
  };

  const handleSelectFile = (path) => {
    setActivePath(path);
  };

  const getActiveSummary = () => {
    if (!result || !result.summaries || !activePath) return null;
    return result.summaries[activePath] || 'Summary not found or file was skipped during analysis.';
  };

  // Check if summary contains static metadata fields
  const parseStaticMetadata = (summary) => {
    if (!summary) return null;
    
    // Look for lines containing "Imports: ...", "Defines Classes: ...", "Defines Functions: ..."
    const meta = {
      imports: '',
      classes: '',
      functions: '',
      docstring: '',
      cleanSummary: summary
    };

    const docMatch = summary.match(/(?:Module documentation|Description):\s*"(.+?)"/);
    if (docMatch) {
      meta.docstring = docMatch[1];
      meta.cleanSummary = summary.replace(/(?:Module documentation|Description):\s*".+?"\s*/, '');
    }

    const importsMatch = summary.match(/Imports(?:\s+modules)?:\s*([^.]+)/);
    if (importsMatch) {
      meta.imports = importsMatch[1];
      meta.cleanSummary = meta.cleanSummary.replace(/Imports(?:\s+modules)?:\s*[^.]+\.?\s*/, '');
    }

    const classesMatch = summary.match(/Defines Classes:\s*([^.]+)/);
    if (classesMatch) {
      meta.classes = classesMatch[1];
      meta.cleanSummary = meta.cleanSummary.replace(/Defines Classes:\s*[^.]+\.?\s*/, '');
    }

    const functionsMatch = summary.match(/Defines Functions:\s*([^.]+)/);
    if (functionsMatch) {
      meta.functions = functionsMatch[1];
      meta.cleanSummary = meta.cleanSummary.replace(/Defines Functions:\s*[^.]+\.?\s*/, '');
    }

    // Check if it starts with standard file types
    meta.cleanSummary = meta.cleanSummary.replace(/^(Python source file|JavaScript\/TypeScript source file|HTML document|CSS stylesheet|Markdown documentation file|Source file \([^)]+\)|Configuration\/data file in [^\s]+ format)\.?\s*/i, '');

    // If we parsed any structured content, return it
    if (meta.imports || meta.classes || meta.functions || meta.docstring) {
      return meta;
    }
    return null;
  };

  const activeSummary = getActiveSummary();
  const parsedMeta = parseStaticMetadata(activeSummary);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100vh' }}>
      <header className="app-header">
        <div className="logo-container">
          <div className="logo-icon">E</div>
          <span className="logo-text">Explain This Codebase</span>
          <span className="logo-badge">v1.0</span>
        </div>
        {result && (
          <button className="reset-btn" onClick={handleReset}>
            Analyze Another Repository
          </button>
        )}
      </header>

      {!result && !loading && (
        <div className="search-container">
          <h1 className="search-title">
            Understand Any <span>GitHub Codebase</span> Instantly
          </h1>
          <p className="search-subtitle">
            Paste a public GitHub repository link below. Our agent will analyze the file tree and write concise, plain-English explanations of what each module does.
          </p>
          <form className="search-form" onSubmit={handleAnalyze}>
            <input
              type="text"
              className="search-input"
              placeholder="e.g. https://github.com/pallets/flask"
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
            />
            <button className="search-button" type="submit" disabled={!repoUrl}>
              <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="11" cy="11" r="8" />
                <path d="m21 21-4.3-4.3" />
              </svg>
              Analyze
            </button>
          </form>
          {error && (
            <div className="error-banner">
              <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <circle cx="12" cy="12" r="10" /><line x1="12" x2="12" y1="8" y2="12" /><line x1="12" x2="12.01" y1="16" y2="16" />
              </svg>
              <div>{error}</div>
            </div>
          )}
        </div>
      )}

      {loading && (
        <div className="loader-container">
          <div className="spinner-outer">
            <div className="spinner-inner"></div>
          </div>
          <div className="loader-status">
            {status === 'cloning' && 'Cloning Repository...'}
            {status === 'indexing' && 'Indexing Files...'}
            {status === 'analyzing' && 'Generating Explanations...'}
            {status === 'initializing' && 'Preparing Worker...'}
          </div>
          <div className="loader-message">{message}</div>

          {status === 'analyzing' && progress.total > 0 && (
            <div style={{ width: '100%', marginBottom: '1.5rem' }}>
              <div className="progress-track">
                <div 
                  className="progress-bar" 
                  style={{ width: `${(progress.current / progress.total) * 100}%` }}
                ></div>
              </div>
              <div className="progress-text">
                {Math.round((progress.current / progress.total) * 100)}% Complete
              </div>
            </div>
          )}

          {/* Real-time terminal log viewer */}
          <div 
            style={{
              width: '100%',
              maxHeight: '180px',
              height: '180px',
              background: '#04060b',
              border: '1px solid var(--border-color)',
              borderRadius: '8px',
              padding: '0.75rem',
              overflowY: 'auto',
              textAlign: 'left',
              fontFamily: "'JetBrains Mono', monospace",
              fontSize: '0.8rem',
              color: '#34d399',
              boxShadow: 'inset 0 4px 10px rgba(0,0,0,0.5)'
            }}
          >
            {logs.map((log, index) => (
              <div key={index} style={{ marginBottom: '0.25rem' }}>
                <span style={{ color: '#64748b', marginRight: '0.5rem' }}>$</span>
                {log}
              </div>
            ))}
            <div ref={logEndRef} />
          </div>
        </div>
      )}

      {result && (
        <div className="dashboard-grid">
          <aside className="sidebar-panel">
            <div className="sidebar-header">
              <div className="repo-info-card">
                <div className="repo-name">{result.owner} / {result.repo}</div>
                <div className="repo-details">
                  <span className="badge-tag">{result.mode}</span>
                  <span>•</span>
                  <span>{result.analyzed_files} files</span>
                </div>
              </div>
            </div>

            {result.truncated && (
              <div className="truncation-banner">
                <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ flexShrink: 0, marginTop: '2px' }}>
                  <path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z" /><line x1="12" x2="12" y1="9" y2="13" /><line x1="12" x2="12.01" y1="17" y2="17" />
                </svg>
                <div>
                  <strong>Large repository cap:</strong> Clamped analysis to first 100 code files to prevent rate-limits.
                </div>
              </div>
            )}

            <div className="sidebar-tree-container">
              <FileTree 
                tree={result.tree} 
                activePath={activePath} 
                onSelectFile={handleSelectFile} 
              />
            </div>
          </aside>

          <main className="content-panel">
            {activePath ? (
              <div className="glass-panel detail-card">
                <div className="detail-header">
                  <div>
                    <div className="detail-filename">{activePath.split('/').pop()}</div>
                    <div className="detail-filepath">{activePath}</div>
                  </div>
                  <button 
                    className="reset-btn"
                    onClick={() => {
                      navigator.clipboard.writeText(activeSummary);
                      alert('Summary copied to clipboard!');
                    }}
                  >
                    Copy Summary
                  </button>
                </div>

                <div className="detail-summary-section">
                  <div className="section-title">Plain-English Explanation</div>
                  {parsedMeta ? (
                    <div className="summary-text">
                      {parsedMeta.cleanSummary || `Code file containing structural definitions of classes/functions.`}
                    </div>
                  ) : (
                    <div className="summary-text">{activeSummary}</div>
                  )}
                </div>

                {parsedMeta && (
                  <div className="parsed-metadata">
                    <div className="section-title">Static Analysis Breakdown</div>
                    
                    {parsedMeta.docstring && (
                      <div className="meta-field">
                        <div className="meta-field-title">File/Module Description</div>
                        <div style={{ color: '#e2e8f0', fontSize: '0.9rem', fontStyle: 'italic' }}>
                          "{parsedMeta.docstring}"
                        </div>
                      </div>
                    )}

                    {parsedMeta.imports && (
                      <div className="meta-field">
                        <div className="meta-field-title">Imported Libraries & Modules</div>
                        <div className="meta-field-content">{parsedMeta.imports}</div>
                      </div>
                    )}

                    {parsedMeta.classes && (
                      <div className="meta-field">
                        <div className="meta-field-title">Classes Defined</div>
                        <div className="meta-field-content">{parsedMeta.classes}</div>
                      </div>
                    )}

                    {parsedMeta.functions && (
                      <div className="meta-field">
                        <div className="meta-field-title">Functions Defined</div>
                        <div className="meta-field-content">{parsedMeta.functions}</div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            ) : (
              <div className="welcome-view">
                <div className="welcome-icon">
                  <svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                    <rect width="18" height="18" x="3" y="3" rx="2" /><path d="M15 3v18" /><path d="m8 9 3 3-3 3" />
                  </svg>
                </div>
                <h2>Explore the Repository</h2>
                <p>Click any file on the left collapsible file tree to read a detailed plain-English summary of its functions, structure, and imports.</p>
              </div>
            )}
          </main>
        </div>
      )}
    </div>
  );
}

export default App;
