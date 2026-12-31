import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Download,
  ExternalLink,
  Eye,
  FileText,
  FolderOpen,
  RefreshCw,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import { deleteLibraryDocumentApi, getLibraryFileUrl } from '../services/api.js';

function formatBytes(bytes) {
  const num = Number(bytes || 0);
  if (num < 1024) return `${num} B`;
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
  return `${(num / (1024 * 1024)).toFixed(2)} MB`;
}

function formatTimestamp(iso) {
  if (!iso) return '';
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

export default function DocLibrarySection({
  documents = [],
  isLoading = false,
  error = null,
  lastBatchInfo = null,
  onRefresh,
  onBackToAnalyzer,
  onDocumentDeleted,
  apiBaseUrl = '',
}) {
  const [searchQuery, setSearchQuery] = useState('');
  const [viewingDoc, setViewingDoc] = useState(null);
  const [deletingId, setDeletingId] = useState(null);
  const [actionError, setActionError] = useState(null);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') setViewingDoc(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const filteredDocs = documents.filter((doc) => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return true;
    const hay = [
      doc.filename,
      doc.document_type,
      doc.original_pdf_name,
      doc.page_range_label,
    ]
      .filter(Boolean)
      .join(' ')
      .toLowerCase();
    return hay.includes(q);
  });

  const highlightedIds = new Set(lastBatchInfo?.savedIds || []);

  const handleDelete = async (doc) => {
    const ok = window.confirm(
      `Remove "${doc.filename}" (from ${doc.original_pdf_name}) from the Doc Library?`
    );
    if (!ok) return;

    setActionError(null);
    setDeletingId(doc.id);
    try {
      await deleteLibraryDocumentApi(doc.id, apiBaseUrl);
      if (viewingDoc?.id === doc.id) {
        setViewingDoc(null);
      }
      onDocumentDeleted?.(doc.id);
    } catch (err) {
      setActionError(err.message || 'Failed to delete document from Doc Library.');
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <section className="card">
      <div className="card-header">
        <div className="card-title-group">
          <FolderOpen size={18} color="#1d4ed8" />
          <h2 className="card-title">Doc Library</h2>
          <span className="card-badge valid">
            {documents.length} Saved PDF{documents.length === 1 ? '' : 's'}
          </span>
        </div>

        <div className="card-actions">
          {typeof onBackToAnalyzer === 'function' && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onBackToAnalyzer}>
              <ArrowLeft size={14} />
              Back to Analysis Results
            </button>
          )}
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onRefresh}
            disabled={isLoading}
          >
            <RefreshCw size={14} className={isLoading ? 'spin' : ''} />
            Refresh
          </button>
        </div>
      </div>

      <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        {lastBatchInfo && (
          <div
            className={`alert ${lastBatchInfo.failedCount > 0 ? 'alert-warning' : ''}`}
            style={{
              margin: 0,
              background:
                lastBatchInfo.failedCount > 0 ? 'var(--warning-soft)' : 'var(--success-soft)',
              borderColor:
                lastBatchInfo.failedCount > 0 ? 'var(--warning-border)' : 'var(--success-border)',
              color: 'var(--text-primary)',
            }}
          >
            {lastBatchInfo.failedCount > 0 ? (
              <AlertTriangle size={18} color="#b45309" style={{ flexShrink: 0, marginTop: 1 }} />
            ) : (
              <CheckCircle2 size={18} color="#047857" style={{ flexShrink: 0, marginTop: 1 }} />
            )}
            <div className="alert-content">
              <div className="alert-title">
                {lastBatchInfo.failedCount > 0
                  ? `Saved ${lastBatchInfo.savedCount} PDF(s), ${lastBatchInfo.failedCount} failed`
                  : `Saved ${lastBatchInfo.savedCount} individual AI-processed PDF${
                      lastBatchInfo.savedCount === 1 ? '' : 's'
                    } from "${lastBatchInfo.originalFilename}"`}
              </div>
              <div style={{ fontSize: 12.5 }}>
                Each detected document has its own independent PDF containing strictly its 8
                readable analysis sections (no raw JSON, no original pages). The untouched original
                PDF is preserved separately for reference.
              </div>
              {Array.isArray(lastBatchInfo.errors) && lastBatchInfo.errors.length > 0 && (
                <ul style={{ margin: '6px 0 0', paddingLeft: 18, fontSize: 12 }}>
                  {lastBatchInfo.errors.map((e, i) => (
                    <li key={i}>{e}</li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}

        {(error || actionError) && (
          <div className="alert alert-error" role="alert" style={{ margin: 0 }}>
            <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 1 }} />
            <div className="alert-content">
              <div className="alert-title">Doc Library Error</div>
              <div>{actionError || error}</div>
            </div>
          </div>
        )}

        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              flex: '1 1 260px',
              padding: '6px 10px',
              borderRadius: 'var(--radius-sm)',
              border: '1px solid var(--border-strong)',
              background: 'var(--bg-surface)',
            }}
          >
            <Search size={14} color="#64748b" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by filename, document type, or original PDF..."
              style={{
                border: 'none',
                outline: 'none',
                background: 'transparent',
                width: '100%',
                fontSize: 13,
              }}
            />
          </div>
          <span className="muted-note">
            Showing {filteredDocs.length} of {documents.length} PDF
            {documents.length === 1 ? '' : 's'}
          </span>
        </div>

        {filteredDocs.length === 0 ? (
          <div className="empty-json-state">
            <FolderOpen size={28} strokeWidth={1.5} color="#94a3b8" />
            <p>
              {documents.length === 0
                ? 'No split PDFs saved yet. Upload a multi-document PDF in the Analyzer tab to automatically split and save individual PDFs here.'
                : 'No saved PDFs match your search query.'}
            </p>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {filteredDocs.map((doc) => {
              const isNew = highlightedIds.has(doc.id);
              const viewUrl = getLibraryFileUrl(doc.id, false, apiBaseUrl);
              const downloadUrl = getLibraryFileUrl(doc.id, true, apiBaseUrl);
              const fileMissing = doc.file_available === false;

              return (
                <div
                  key={doc.id}
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 12,
                    padding: '12px 14px',
                    borderRadius: 'var(--radius-md)',
                    border: `1px solid ${
                      isNew ? 'var(--accent)' : 'var(--border-strong)'
                    }`,
                    background: isNew ? 'var(--accent-soft)' : 'var(--bg-surface)',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12, minWidth: 240 }}>
                    <div
                      style={{
                        width: 36,
                        height: 36,
                        borderRadius: 'var(--radius-sm)',
                        background: 'var(--bg-subtle)',
                        border: '1px solid var(--border)',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        flexShrink: 0,
                      }}
                    >
                      <FileText size={18} color="#1d4ed8" />
                    </div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 6 }}>
                        <strong style={{ fontSize: 13.5, color: 'var(--text-primary)' }}>
                          {doc.filename}
                        </strong>
                        <span className="card-badge valid">{doc.document_type}</span>
                        {doc.is_consolidated ? (
                          <span className="card-badge">Consolidated Analysis PDF</span>
                        ) : (
                          doc.is_ai_processed && (
                            <span className="card-badge">AI-Processed PDF</span>
                          )
                        )}
                        <span className="card-badge mono">
                          Pages {doc.page_range_label} ({doc.page_count}{' '}
                          {doc.page_count === 1 ? 'page' : 'pages'})
                        </span>
                        {isNew && <span className="card-badge">New</span>}
                        {doc.boundary_uncertain && (
                          <span className="card-badge edited">Uncertain Boundary</span>
                        )}
                        {fileMissing && (
                          <span
                            className="card-badge"
                            style={{
                              background: 'var(--danger-soft)',
                              borderColor: 'var(--danger-border)',
                              color: 'var(--danger)',
                            }}
                          >
                            File Missing
                          </span>
                        )}
                      </div>
                      <div className="muted-note" style={{ fontSize: 12 }}>
                        Source PDF: <strong>{doc.original_pdf_name}</strong>
                        {doc.original_pdf_view_url && doc.original_pdf_available !== false && (
                          <>
                            {' '}
                            (
                            <a
                              href={doc.original_pdf_view_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              style={{ color: 'var(--accent)' }}
                            >
                              View Original
                            </a>
                            {' · '}
                            <a
                              href={doc.original_pdf_download_url}
                              download={doc.original_pdf_name}
                              style={{ color: 'var(--accent)' }}
                            >
                              Download Original
                            </a>
                            )
                          </>
                        )}{' '}
                        · {formatBytes(doc.size_bytes)}
                        {doc.created_at ? ` · Saved ${formatTimestamp(doc.created_at)}` : ''}
                      </div>
                      {Array.isArray(doc.documents_overview) && doc.documents_overview.length > 0 && (
                        <div
                          style={{
                            display: 'flex',
                            flexWrap: 'wrap',
                            gap: 5,
                            marginTop: 4,
                          }}
                        >
                          {doc.documents_overview.map((item) => (
                            <span
                              key={`${doc.id}-sec-${item.document_index}`}
                              className={`card-badge ${
                                item.status === 'analyzed' ? '' : 'edited'
                              }`}
                              style={{ fontSize: 11 }}
                            >
                              Doc {item.document_index}: {item.document_type} (p.{' '}
                              {item.page_range_label})
                              {item.status !== 'analyzed' ? ` — ${item.status}` : ''}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="card-actions">
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => setViewingDoc(doc)}
                      disabled={fileMissing}
                    >
                      <Eye size={13} />
                      {doc.is_consolidated ? 'View Consolidated PDF' : 'View Processed PDF'}
                    </button>
                    <a
                      href={viewUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn btn-ghost btn-sm"
                      title="Open PDF in new tab"
                    >
                      <ExternalLink size={13} />
                    </a>
                    <a
                      href={downloadUrl}
                      download={doc.filename}
                      className="btn btn-primary btn-sm"
                    >
                      <Download size={13} />
                      Download
                    </a>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => handleDelete(doc)}
                      disabled={deletingId === doc.id}
                      title="Delete from Doc Library"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Built-in PDF Viewer Modal */}
      {viewingDoc && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Preview ${viewingDoc.filename}`}
          style={{
            position: 'fixed',
            inset: 0,
            zIndex: 1000,
            background: 'rgba(15, 23, 42, 0.65)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: 20,
          }}
          onClick={() => setViewingDoc(null)}
        >
          <div
            style={{
              width: 'min(1040px, 100%)',
              height: 'min(88vh, 860px)',
              background: '#fff',
              borderRadius: 'var(--radius-lg)',
              overflow: 'hidden',
              display: 'flex',
              flexDirection: 'column',
              boxShadow: '0 24px 60px rgba(15, 23, 42, 0.35)',
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 10,
                padding: '12px 16px',
                borderBottom: '1px solid var(--border)',
                background: 'var(--bg-subtle)',
              }}
            >
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
                <FileText size={16} color="#1d4ed8" />
                <strong>{viewingDoc.filename}</strong>
                <span className="card-badge valid">{viewingDoc.document_type}</span>
                <span className="card-badge mono">
                  From {viewingDoc.original_pdf_name} (Pages {viewingDoc.page_range_label})
                </span>
              </div>
              <div className="card-actions">
                <a
                  href={getLibraryFileUrl(viewingDoc.id, true, apiBaseUrl)}
                  download={viewingDoc.filename}
                  className="btn btn-primary btn-sm"
                >
                  <Download size={13} />
                  Download
                </a>
                <a
                  href={getLibraryFileUrl(viewingDoc.id, false, apiBaseUrl)}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn btn-secondary btn-sm"
                >
                  <ExternalLink size={13} />
                  Open Tab
                </a>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setViewingDoc(null)}
                >
                  <X size={16} />
                </button>
              </div>
            </div>
            <iframe
              title={viewingDoc.filename}
              src={getLibraryFileUrl(viewingDoc.id, false, apiBaseUrl)}
              style={{ width: '100%', flex: 1, border: 'none' }}
            />
          </div>
        </div>
      )}
    </section>
  );
}
