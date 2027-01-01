import { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  FileImage,
  FileSearch,
  FileStack,
  FileText,
  Info,
  KeyRound,
  Layers,
  Loader2,
  Lock,
  Plus,
  Scissors,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react';
import {
  analyzeImageApi,
  analyzePdfApi,
  exportResultsPdfApi,
  inspectPdfApi,
  reanalyzePdfBoundariesApi,
} from '../services/api.js';

const KEY_INFO_LABELS = [
  ['names_and_parties', 'Names and Parties'],
  ['dates', 'Dates'],
  ['amounts_and_financial_details', 'Amounts and Financial Details'],
  ['important_clauses', 'Important Clauses'],
  ['requirements_and_conditions', 'Requirements and Conditions'],
  ['other_supporting_details', 'Other Supporting Details'],
];

const ACCEPTED_TYPES = '.pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png';

function isPdfFile(file) {
  if (!file) return false;
  return file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf');
}

function isImageFile(file) {
  if (!file) return false;
  const lower = file.name.toLowerCase();
  return (
    ['image/jpeg', 'image/png'].includes(file.type) ||
    lower.endsWith('.jpg') ||
    lower.endsWith('.jpeg') ||
    lower.endsWith('.png')
  );
}

function downloadTextFile(content, filename) {
  const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

function formatRange(start, end) {
  return start === end ? `${start}` : `${start}–${end}`;
}

function validateSegmentsLocal(segments, totalPages) {
  if (!Array.isArray(segments) || segments.length === 0) {
    return 'At least one document boundary is required.';
  }
  const sorted = [...segments]
    .map((s) => ({
      start: Number(s.start_page),
      end: Number(s.end_page),
    }))
    .sort((a, b) => a.start - b.start || a.end - b.end);

  for (let i = 0; i < sorted.length; i += 1) {
    const seg = sorted[i];
    if (!Number.isInteger(seg.start) || !Number.isInteger(seg.end)) {
      return 'Start and end pages must be whole numbers.';
    }
    if (seg.start < 1 || seg.end > totalPages || seg.start > seg.end) {
      return `Invalid page range ${seg.start}–${seg.end}. Pages must be within 1–${totalPages}.`;
    }
    if (i > 0 && seg.start <= sorted[i - 1].end) {
      return `Overlapping ranges detected around page ${seg.start}. Each page should belong to one document.`;
    }
    if (i > 0 && seg.start > sorted[i - 1].end + 1) {
      return `Gap detected between pages ${sorted[i - 1].end} and ${seg.start}. All pages 1–${totalPages} must be assigned.`;
    }
  }
  if (sorted[0].start !== 1 || sorted[sorted.length - 1].end !== totalPages) {
    return `Boundaries must cover all pages from 1 to ${totalPages} (currently ${sorted[0].start}–${sorted[sorted.length - 1].end}).`;
  }
  return null;
}

function SupportingDocMiniList({ title, subtitle, items, badgeClass }) {
  return (
    <div
      style={{
        padding: '10px 12px',
        borderRadius: 'var(--radius-md)',
        border: '1px solid var(--border)',
        background: 'var(--bg-subtle)',
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 6,
          marginBottom: 4,
        }}
      >
        <strong style={{ fontSize: 12.5, color: 'var(--text-primary)' }}>{title}</strong>
        <span className={`card-badge ${badgeClass || ''}`}>
          {Array.isArray(items) ? items.length : 0}
        </span>
      </div>
      {subtitle && (
        <div className="muted-note" style={{ fontSize: 11, marginBottom: 6 }}>
          {subtitle}
        </div>
      )}
      {!Array.isArray(items) || items.length === 0 ? (
        <div className="muted-note" style={{ fontSize: 12, fontStyle: 'italic' }}>
          None identified for this document.
        </div>
      ) : (
        <ul style={{ margin: 0, paddingLeft: 16, display: 'flex', flexDirection: 'column', gap: 5 }}>
          {items.map((item, idx) => (
            <li key={`${item.document}-${idx}`} style={{ fontSize: 12.5 }}>
              <div style={{ fontWeight: 600, color: 'var(--text-primary)' }}>{item.document}</div>
              <div className="muted-note" style={{ fontSize: 11.5 }}>
                Reason: {item.reason}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function IndividualDocumentCard({ doc, isExpanded, onToggle, filename }) {
  const [copied, setCopied] = useState(false);
  const [showRawText, setShowRawText] = useState(false);
  const [showJson, setShowJson] = useState(false);

  const analysis = doc.analysis || null;
  const hasError = doc.status === 'error' || doc.status === 'unreadable';
  const pageLabel =
    doc.page_range_label === 'Image'
      ? 'Uploaded Image'
      : `Original PDF Pages: ${doc.page_range_label}`;

  const handleCopy = async () => {
    const content = doc.readable_report || '';
    if (!content) return;
    try {
      await navigator.clipboard.writeText(content);
    } catch {
      const ta = document.createElement('textarea');
      ta.value = content;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const handleDownload = () => {
    if (!doc.readable_report) return;
    const baseName = (filename || 'document').replace(/\.[^/.]+$/, '');
    const safeType = (doc.detected_document_type || 'document')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-|-$/g, '');
    downloadTextFile(
      doc.readable_report,
      `${baseName}-doc${doc.document_index || 1}-${safeType || 'analysis'}.txt`
    );
  };

  return (
    <div
      style={{
        border: `1px solid ${
          hasError
            ? 'var(--danger-border)'
            : doc.boundary_uncertain
            ? 'var(--warning-border)'
            : 'var(--border-strong)'
        }`,
        borderRadius: 'var(--radius-md)',
        background: 'var(--bg-surface)',
        overflow: 'hidden',
      }}
    >
      <div
        role="button"
        tabIndex={0}
        onClick={onToggle}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            onToggle();
          }
        }}
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 10,
          padding: '12px 14px',
          background: hasError
            ? 'var(--danger-soft)'
            : doc.boundary_uncertain
            ? 'var(--warning-soft)'
            : 'var(--bg-subtle)',
          cursor: 'pointer',
        }}
      >
        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8 }}>
          <strong style={{ fontSize: 13.5, color: 'var(--text-primary)' }}>
            Document {doc.document_index}
          </strong>
          <span className={`card-badge ${hasError ? '' : 'valid'}`}>
            {doc.detected_document_type || 'Unknown Document'}
          </span>
          <span className="card-badge mono">{pageLabel}</span>
          {Array.isArray(doc.sources) && doc.sources.length > 0 && (
            <span className="card-badge">{doc.sources.join(' + ').toUpperCase()}</span>
          )}
          {doc.boundary_uncertain && (
            <span className="card-badge edited">Uncertain Boundary</span>
          )}
          {doc.schema_validation?.matched_schema && (
            <span className="card-badge valid">
              13-Field {doc.schema_validation.matched_schema}
            </span>
          )}
          {hasError && (
            <span
              className="card-badge"
              style={{
                background: 'var(--danger-soft)',
                borderColor: 'var(--danger-border)',
                color: 'var(--danger)',
              }}
            >
              {doc.status === 'unreadable' ? 'Unreadable' : 'Error'}
            </span>
          )}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          {typeof doc.processing_time_ms === 'number' && (
            <span className="muted-note" style={{ fontSize: 11.5 }}>
              {doc.processing_time_ms} ms
            </span>
          )}
          {isExpanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </div>
      </div>

      {isExpanded && (
        <div style={{ padding: '14px 16px', display: 'flex', flexDirection: 'column', gap: 12 }}>
          {Array.isArray(doc.warnings) && doc.warnings.length > 0 && (
            <div className="alert alert-warning" style={{ margin: 0 }}>
              <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="alert-content">
                <div className="alert-title">Warnings for Document {doc.document_index}</div>
                <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>
                  {doc.warnings.map((w, idx) => (
                    <li key={idx} style={{ fontSize: 12.5 }}>
                      {w}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          {hasError && (
            <div className="alert alert-error" style={{ margin: 0 }}>
              <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              <div className="alert-content">
                <div className="alert-title">
                  Could not fully analyze Document {doc.document_index}
                </div>
                <div>{doc.error || 'Insufficient readable text or AI processing error.'}</div>
              </div>
            </div>
          )}

          {analysis && (
            <>
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))',
                  gap: 10,
                }}
              >
                <div className="stat-card">
                  <div className="stat-label">Document Type</div>
                  <div className="stat-value" style={{ fontSize: 17 }}>
                    {analysis.detected_document_type}
                  </div>
                  <div className="stat-sub">
                    {doc.boundary_reason
                      ? doc.boundary_reason
                      : `${doc.page_count} page(s) analyzed independently`}
                  </div>
                </div>
                <div className="stat-card">
                  <div className="stat-label">Document Purpose</div>
                  <div style={{ marginTop: 4, fontSize: 13, color: 'var(--text-primary)' }}>
                    {analysis.document_purpose}
                  </div>
                </div>
              </div>

              <div
                style={{
                  padding: '10px 12px',
                  borderRadius: 'var(--radius-md)',
                  border: '1px solid var(--border)',
                  background: '#fcfdff',
                }}
              >
                <strong style={{ fontSize: 12.5, color: 'var(--text-primary)' }}>
                  AI Analysis
                </strong>
                <div
                  style={{
                    marginTop: 4,
                    fontSize: 13,
                    lineHeight: 1.6,
                    whiteSpace: 'pre-wrap',
                    color: 'var(--text-primary)',
                  }}
                >
                  {analysis.complete_text_analysis}
                </div>
              </div>

              <div
                style={{
                  padding: '10px 12px',
                  borderRadius: 'var(--radius-md)',
                  border: '1px solid var(--border)',
                  background: 'var(--bg-subtle)',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 8,
                  }}
                >
                  <strong style={{ fontSize: 12.5, color: 'var(--text-primary)' }}>
                    Extracted Information
                  </strong>
                  {!doc.extracted_json && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => setShowJson((prev) => !prev)}
                    >
                      {showJson ? 'Hide JSON' : 'View JSON'}
                    </button>
                  )}
                </div>
                <div
                  style={{
                    marginTop: 8,
                    display: 'grid',
                    gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))',
                    gap: 10,
                  }}
                >
                  {KEY_INFO_LABELS.map(([key, label]) => {
                    const items = analysis.key_information?.[key] || [];
                    return (
                      <div key={key} style={{ fontSize: 12.5 }}>
                        <div
                          style={{
                            fontWeight: 600,
                            color: 'var(--text-secondary)',
                            marginBottom: 3,
                          }}
                        >
                          {label}
                        </div>
                        {items.length === 0 ? (
                          <div className="muted-note" style={{ fontStyle: 'italic' }}>
                            None identified
                          </div>
                        ) : (
                          <ul style={{ margin: 0, paddingLeft: 16 }}>
                            {items.map((item, idx) => (
                              <li key={`${key}-${idx}`} style={{ marginBottom: 2 }}>
                                {item}
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    );
                  })}
                </div>
                {!doc.extracted_json && showJson && (
                  <pre
                    className="json-pre"
                    style={{
                      marginTop: 10,
                      borderRadius: 'var(--radius-sm)',
                      background: 'var(--bg-code)',
                      maxHeight: 280,
                    }}
                  >
                    {JSON.stringify(
                      {
                        document_index: doc.document_index,
                        original_pdf_pages: doc.page_range_label,
                        detected_document_type: doc.detected_document_type,
                        document_purpose: analysis.document_purpose,
                        key_information: analysis.key_information,
                        missing_or_unreadable_fields: doc.missing_or_unreadable_fields || [],
                        supporting_documents: {
                          required: analysis.required_supporting_documents || [],
                          recommended: analysis.recommended_supporting_documents || [],
                          optional: analysis.optional_supporting_documents || [],
                        },
                      },
                      null,
                      2
                    )}
                  </pre>
                )}
              </div>

              {doc.deed_readable_text && (
                <div
                  style={{
                    padding: '10px 12px',
                    borderRadius: 'var(--radius-md)',
                    border: '1px solid var(--accent-border)',
                    background: 'var(--accent-soft)',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 8,
                      marginBottom: 6,
                    }}
                  >
                    <strong style={{ fontSize: 12.5, color: '#1e3a8a' }}>
                      Structured Deed Extraction (Existing Schema)
                    </strong>
                    {doc.extracted_json && (
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => setShowJson((prev) => !prev)}
                      >
                        {showJson ? 'Hide JSON' : 'View JSON'}
                      </button>
                    )}
                  </div>
                  <pre
                    style={{
                      margin: 0,
                      fontSize: 12.5,
                      lineHeight: 1.65,
                      whiteSpace: 'pre-wrap',
                      fontFamily: 'var(--font-sans)',
                      color: 'var(--text-primary)',
                    }}
                  >
                    {doc.deed_readable_text}
                  </pre>
                  {showJson && doc.extracted_json && (
                    <pre
                      className="json-pre"
                      style={{
                        marginTop: 10,
                        borderRadius: 'var(--radius-sm)',
                        background: 'var(--bg-code)',
                        maxHeight: 280,
                      }}
                    >
                      {JSON.stringify(doc.extracted_json, null, 2)}
                    </pre>
                  )}
                </div>
              )}

              <div>
                <div
                  style={{
                    fontSize: 12.5,
                    fontWeight: 600,
                    color: 'var(--text-primary)',
                    marginBottom: 6,
                  }}
                >
                  Supporting Documents
                </div>
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))',
                    gap: 10,
                  }}
                >
                  <SupportingDocMiniList
                    title="Required"
                    subtitle="Explicitly mentioned in this document."
                    items={analysis.required_supporting_documents}
                    badgeClass="valid"
                  />
                  <SupportingDocMiniList
                    title="Recommended"
                    subtitle="AI-suggested for this document type & content."
                    items={analysis.recommended_supporting_documents}
                    badgeClass="edited"
                  />
                  <SupportingDocMiniList
                    title="Optional"
                    subtitle="Conditionally useful records."
                    items={analysis.optional_supporting_documents}
                  />
                </div>
              </div>
            </>
          )}

          {Array.isArray(doc.missing_or_unreadable_fields) &&
            doc.missing_or_unreadable_fields.length > 0 && (
              <div
                style={{
                  padding: '8px 12px',
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--border)',
                  background: 'var(--bg-subtle)',
                  fontSize: 12,
                  color: 'var(--text-secondary)',
                }}
              >
                <strong>Missing or Unreadable Information:</strong>{' '}
                {doc.missing_or_unreadable_fields.join(', ')}
              </div>
            )}

          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 8,
              paddingTop: 6,
              borderTop: '1px solid var(--border)',
            }}
          >
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => setShowRawText((prev) => !prev)}
            >
              <FileText size={13} />
              {showRawText ? 'Hide Extracted Page Text' : 'View Extracted Page Text'}
            </button>

            <div className="card-actions">
              {doc.library_document?.status === 'saved' && doc.library_document?.id && (
                <>
                  <a
                    href={doc.library_document.view_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn btn-secondary btn-sm"
                  >
                    View PDF
                  </a>
                  <a
                    href={doc.library_document.download_url}
                    download={doc.library_document.filename}
                    className="btn btn-secondary btn-sm"
                  >
                    <Download size={13} />
                    {doc.library_document.filename}
                  </a>
                </>
              )}
              <button
                type="button"
                className={`btn btn-sm ${copied ? 'btn-success' : 'btn-secondary'}`}
                onClick={handleCopy}
                disabled={!doc.readable_report}
              >
                {copied ? <Check size={13} /> : <Copy size={13} />}
                {copied ? 'Copied' : 'Copy Document Analysis'}
              </button>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={handleDownload}
                disabled={!doc.readable_report}
              >
                <Download size={13} />
                Download .txt
              </button>
            </div>
          </div>

          {showRawText && (
            <pre
              className="plain-text-preview"
              style={{ minHeight: 120, maxHeight: 300, fontSize: 12 }}
            >
              {doc.traceable_text || doc.raw_text || '(No readable text extracted)'}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}

/**
 * Additive feature section:
 *  - Multi-Document PDF Upload (any number of documents, automatic boundary detection & splitting,
 *    digital + scanned + mixed pages, manual boundary correction)
 *  - Image Upload (JPG, JPEG, PNG with OCR + independent AI analysis)
 */
export default function MultiDocUploadSection({
  providers = [],
  selectedProvider,
  onProviderChange,
  apiBaseUrl = '',
  externalResult = null,
  onLibrarySaved,
}) {
  const fileInputRef = useRef(null);
  const [selectedFile, setSelectedFile] = useState(null);
  const [isDragging, setIsDragging] = useState(false);

  const [pdfPassword, setPdfPassword] = useState('');
  const [needsPassword, setNeedsPassword] = useState(false);

  const [isProcessing, setIsProcessing] = useState(false);
  const [processingMode, setProcessingMode] = useState(''); // 'analyze' | 'inspect' | 'reanalyze'
  const [error, setError] = useState(null);

  const [result, setResult] = useState(null);
  const [inspectResult, setInspectResult] = useState(null);
  const [showBoundaryEditor, setShowBoundaryEditor] = useState(false);
  const [editableSegments, setEditableSegments] = useState([]);
  const [boundaryError, setBoundaryError] = useState(null);

  const [expandedDocs, setExpandedDocs] = useState({});
  const [copiedAll, setCopiedAll] = useState(false);
  const [isExportingPdf, setIsExportingPdf] = useState(false);
  const [isSavingPdf, setIsSavingPdf] = useState(false);

  const activeProvider = useMemo(
    () => providers.find((p) => p.id === selectedProvider) || null,
    [providers, selectedProvider]
  );
  const needsConfig = activeProvider && !activeProvider.configured;

  useEffect(() => {
    if (activeProvider?.configured) {
      setError((prev) => (prev?.errorType === 'not_configured' ? null : prev));
    }
  }, [activeProvider]);

  // Sync automatic PDF analysis results triggered from the Original OCR Raw Text "Upload .pdf" button
  useEffect(() => {
    if (!externalResult) return;
    setError(null);
    setInspectResult(null);
    setBoundaryError(null);
    setNeedsPassword(false);
    setResult(externalResult);
    setEditableSegments(
      (externalResult.segments || []).map((s) => ({
        start_page: s.start_page,
        end_page: s.end_page,
        detected_type_hint: s.detected_type_hint || 'Document',
      }))
    );
    const nextExpanded = {};
    (externalResult.documents || []).forEach((d, idx) => {
      nextExpanded[d.document_index] = externalResult.documents.length <= 5 || idx < 3;
    });
    setExpandedDocs(nextExpanded);
  }, [externalResult]);

  const activePages = result?.pages || inspectResult?.pages || [];
  const totalPages = result?.page_count || inspectResult?.page_count || 0;
  const activeFilename = result?.filename || inspectResult?.filename || selectedFile?.name || '';
  const allWarnings = result?.warnings || inspectResult?.warnings || [];

  const handleFileChosen = (file) => {
    if (!file) return;
    if (!isPdfFile(file) && !isImageFile(file)) {
      setError({
        errorType: 'unsupported_file',
        message: 'Please select a PDF (.pdf) or image (.jpg, .jpeg, .png) file.',
        requiredEnv: [],
      });
      return;
    }
    setSelectedFile(file);
    setError(null);
    setResult(null);
    setInspectResult(null);
    setEditableSegments([]);
    setShowBoundaryEditor(false);
    setBoundaryError(null);
    setNeedsPassword(false);
    setPdfPassword('');
    setExpandedDocs({});
  };

  const handleRunAutoAnalyze = async () => {
    if (!selectedFile) return;
    setError(null);
    setBoundaryError(null);
    setIsProcessing(true);
    setProcessingMode('analyze');

    try {
      let data;
      if (isPdfFile(selectedFile)) {
        data = await analyzePdfApi(
          selectedFile,
          { provider: selectedProvider, password: pdfPassword || undefined },
          apiBaseUrl
        );
        setInspectResult(null);
        setEditableSegments(
          (data.segments || []).map((s) => ({
            start_page: s.start_page,
            end_page: s.end_page,
            detected_type_hint: s.detected_type_hint || 'Document',
          }))
        );
      } else {
        data = await analyzeImageApi(
          selectedFile,
          { provider: selectedProvider },
          apiBaseUrl
        );
        setInspectResult(null);
        setEditableSegments([]);
      }

      setResult(data);
      setNeedsPassword(false);
      // Automatically expand the first 3 documents (or all if <= 5) for immediate clarity
      const nextExpanded = {};
      (data.documents || []).forEach((d, idx) => {
        nextExpanded[d.document_index] = data.documents.length <= 5 || idx < 3;
      });
      setExpandedDocs(nextExpanded);
      if (data.upload_type === 'pdf' && (data.library_saved_count > 0 || data.library_failed_count > 0)) {
        onLibrarySaved?.(data);
      }
    } catch (err) {
      if (err.errorType === 'password_protected') {
        setNeedsPassword(true);
      }
      setError({
        errorType: err.errorType || 'api_error',
        message: err.message || 'Failed to analyze uploaded file.',
        requiredEnv: err.requiredEnv || [],
      });
    } finally {
      setIsProcessing(false);
      setProcessingMode('');
    }
  };

  const handleInspectBoundariesOnly = async () => {
    if (!selectedFile || !isPdfFile(selectedFile)) return;
    setError(null);
    setBoundaryError(null);
    setResult(null);
    setIsProcessing(true);
    setProcessingMode('inspect');

    try {
      const data = await inspectPdfApi(
        selectedFile,
        { provider: selectedProvider, password: pdfPassword || undefined },
        apiBaseUrl
      );
      setInspectResult(data);
      setEditableSegments(
        (data.segments || []).map((s) => ({
          start_page: s.start_page,
          end_page: s.end_page,
          detected_type_hint: s.detected_type_hint || 'Document',
        }))
      );
      setShowBoundaryEditor(true);
      setNeedsPassword(false);
    } catch (err) {
      if (err.errorType === 'password_protected') {
        setNeedsPassword(true);
      }
      setError({
        errorType: err.errorType || 'api_error',
        message: err.message || 'Failed to inspect PDF boundaries.',
        requiredEnv: err.requiredEnv || [],
      });
    } finally {
      setIsProcessing(false);
      setProcessingMode('');
    }
  };

  const handleReanalyzeWithBoundaries = async () => {
    if (!activePages.length || !totalPages) return;
    const validationErr = validateSegmentsLocal(editableSegments, totalPages);
    if (validationErr) {
      setBoundaryError(validationErr);
      return;
    }

    setBoundaryError(null);
    setError(null);
    setIsProcessing(true);
    setProcessingMode('reanalyze');

    try {
      const data = await reanalyzePdfBoundariesApi(
        {
          pages: activePages,
          segments: editableSegments.map((s) => ({
            start_page: Number(s.start_page),
            end_page: Number(s.end_page),
            detected_type_hint: s.detected_type_hint || 'Document',
          })),
          filename: activeFilename,
          provider: selectedProvider,
        },
        apiBaseUrl
      );
      setResult(data);
      setInspectResult(null);
      setEditableSegments(
        (data.segments || []).map((s) => ({
          start_page: s.start_page,
          end_page: s.end_page,
          detected_type_hint: s.detected_type_hint || 'Document',
        }))
      );
      const nextExpanded = {};
      (data.documents || []).forEach((d) => {
        nextExpanded[d.document_index] = true;
      });
      setExpandedDocs(nextExpanded);
    } catch (err) {
      setError({
        errorType: err.errorType || 'api_error',
        message: err.message || 'Failed to re-analyze with updated boundaries.',
        requiredEnv: err.requiredEnv || [],
      });
    } finally {
      setIsProcessing(false);
      setProcessingMode('');
    }
  };

  const updateSegmentField = (idx, field, value) => {
    setEditableSegments((prev) =>
      prev.map((seg, i) => (i === idx ? { ...seg, [field]: value } : seg))
    );
    setBoundaryError(null);
  };

  const handleSplitSegment = (idx) => {
    setEditableSegments((prev) => {
      const seg = prev[idx];
      const sp = Number(seg.start_page);
      const ep = Number(seg.end_page);
      if (!Number.isInteger(sp) || !Number.isInteger(ep) || ep <= sp) return prev;
      const mid = Math.floor((sp + ep) / 2);
      const next = [...prev];
      next.splice(
        idx,
        1,
        { ...seg, start_page: sp, end_page: mid },
        { start_page: mid + 1, end_page: ep, detected_type_hint: 'New Document' }
      );
      return next;
    });
    setBoundaryError(null);
  };

  const handleMergeWithNext = (idx) => {
    setEditableSegments((prev) => {
      if (idx >= prev.length - 1) return prev;
      const current = prev[idx];
      const nextSeg = prev[idx + 1];
      const updated = [...prev];
      updated.splice(idx, 2, {
        ...current,
        end_page: nextSeg.end_page,
      });
      return updated;
    });
    setBoundaryError(null);
  };

  const handleAddSegment = () => {
    setEditableSegments((prev) => {
      if (prev.length === 0) {
        return [{ start_page: 1, end_page: totalPages || 1, detected_type_hint: 'Document' }];
      }
      const last = prev[prev.length - 1];
      const nextStart = Math.min(totalPages, Number(last.end_page) + 1);
      return [
        ...prev,
        {
          start_page: nextStart,
          end_page: totalPages,
          detected_type_hint: 'Document',
        },
      ];
    });
    setBoundaryError(null);
  };

  const handleRemoveSegment = (idx) => {
    setEditableSegments((prev) => prev.filter((_, i) => i !== idx));
    setBoundaryError(null);
  };

  const toggleAllDocs = (expanded) => {
    const next = {};
    (result?.documents || []).forEach((d) => {
      next[d.document_index] = expanded;
    });
    setExpandedDocs(next);
  };

  const handleCopyAll = async () => {
    if (!result?.combined_report) return;
    try {
      await navigator.clipboard.writeText(result.combined_report);
    } catch {
      const ta = document.createElement('textarea');
      ta.value = result.combined_report;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
    }
    setCopiedAll(true);
    setTimeout(() => setCopiedAll(false), 1800);
  };

  const handleDownloadAll = () => {
    if (!result?.combined_report) return;
    const baseName = (result.filename || 'analysis').replace(/\.[^/.]+$/, '');
    downloadTextFile(result.combined_report, `${baseName}-all-documents-analysis.txt`);
  };

  const handleSaveResultsPdfToLibrary = async () => {
    if (!result?.documents?.length) return;
    setError(null);
    setIsSavingPdf(true);
    try {
      const saved = await exportResultsPdfApi(
        {
          filename: result.filename,
          documents: result.documents,
          saveToLibrary: true,
        },
        apiBaseUrl
      );
      if (saved?.document) {
        onLibrarySaved?.({
          upload_type: 'pdf',
          filename: result.filename,
          detected_document_count: result.documents.length,
          library_saved_count: 1,
          library_failed_count: 0,
          library_all_saved: true,
          library_documents: [saved.document],
          library_errors: [],
        });
      }
    } catch (err) {
      setError({
        errorType: err.errorType || 'export_pdf_error',
        message: err.message || 'Failed to save PDF to Doc Library.',
        requiredEnv: [],
      });
    } finally {
      setIsSavingPdf(false);
    }
  };

  const handleDownloadResultsPdf = async () => {
    if (!result?.documents?.length) return;
    setError(null);
    setIsExportingPdf(true);
    try {
      const blob = await exportResultsPdfApi(
        {
          filename: result.filename,
          documents: result.documents,
        },
        apiBaseUrl
      );
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      const baseName = (result.filename || 'analysis').replace(/\.[^/.]+$/, '');
      link.href = url;
      link.download = `${baseName}-analysis-results.pdf`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
    } catch (err) {
      setError({
        errorType: err.errorType || 'export_pdf_error',
        message: err.message || 'Failed to download analysis results PDF.',
        requiredEnv: [],
      });
    } finally {
      setIsExportingPdf(false);
    }
  };

  const handleClear = () => {
    setSelectedFile(null);
    setResult(null);
    setInspectResult(null);
    setEditableSegments([]);
    setShowBoundaryEditor(false);
    setError(null);
    setBoundaryError(null);
    setNeedsPassword(false);
    setPdfPassword('');
    setExpandedDocs({});
  };

  const fileIsPdf = isPdfFile(selectedFile);
  const fileIsImage = isImageFile(selectedFile);

  return (
    <section id="multi-doc-results" className="card" style={{ marginTop: 18 }}>
      <div className="card-header">
        <div className="card-title-group">
          <FileStack size={17} color="#1d4ed8" />
          <h2 className="card-title">Multi-Document PDF &amp; Image Upload</h2>
          <span className="card-badge">PDF · JPG · JPEG · PNG</span>
          {result && (
            <span className="card-badge valid">
              {result.detected_document_count} Document
              {result.detected_document_count === 1 ? '' : 's'} Detected
            </span>
          )}
        </div>

        <div className="card-actions">
          {providers.length > 0 && (
            <div className="provider-select-wrap">
              <span className="provider-select-label">AI Model</span>
              <select
                className="provider-select"
                value={selectedProvider}
                onChange={(e) => {
                  onProviderChange?.(e.target.value);
                  setError(null);
                }}
                aria-label="Select AI model for multi-document analysis"
              >
                {providers.map((prov) => (
                  <option key={prov.id} value={prov.id}>
                    {prov.name} ({prov.configured ? 'Configured' : 'Needs credentials'})
                  </option>
                ))}
              </select>
            </div>
          )}

          {selectedFile && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={handleClear}
              disabled={isProcessing}
            >
              <Trash2 size={14} />
              Clear
            </button>
          )}
        </div>
      </div>

      <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        {needsConfig && (
          <div className="alert alert-warning" role="status" style={{ margin: 0 }}>
            <KeyRound size={18} style={{ flexShrink: 0, marginTop: 1 }} />
            <div className="alert-content">
              <div className="alert-title">Credentials Required for {activeProvider.name}</div>
              <div>
                {activeProvider.status} Configure credentials in <code>backend/.env</code> and
                restart FastAPI to enable AI boundary detection, OCR (for scans/images), and
                per-document analysis.
              </div>
              {Array.isArray(activeProvider.required_env) &&
                activeProvider.required_env.length > 0 && (
                  <div className="env-pill-row">
                    {activeProvider.required_env.map((envVar) => (
                      <code key={envVar} className="env-pill">
                        {envVar}
                      </code>
                    ))}
                  </div>
                )}
            </div>
          </div>
        )}

        {/* Dropzone */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDragging(false);
            const dropped = e.dataTransfer.files?.[0];
            handleFileChosen(dropped);
          }}
          onClick={() => fileInputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              fileInputRef.current?.click();
            }
          }}
          style={{
            border: `2px dashed ${isDragging ? 'var(--accent)' : 'var(--border-strong)'}`,
            background: isDragging ? 'var(--accent-soft)' : 'var(--bg-subtle)',
            borderRadius: 'var(--radius-md)',
            padding: '20px 18px',
            textAlign: 'center',
            cursor: 'pointer',
            transition: 'all 0.15s ease',
          }}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept={ACCEPTED_TYPES}
            className="file-input-hidden"
            onChange={(e) => {
              handleFileChosen(e.target.files?.[0]);
              e.target.value = '';
            }}
          />
          <div
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              width: 40,
              height: 40,
              borderRadius: '999px',
              background: 'var(--accent-soft)',
              color: 'var(--accent)',
              marginBottom: 8,
            }}
          >
            {fileIsImage ? <FileImage size={20} /> : <Upload size={20} />}
          </div>
          {selectedFile ? (
            <div>
              <strong style={{ fontSize: 13.5, color: 'var(--text-primary)' }}>
                {selectedFile.name}
              </strong>
              <div className="muted-note" style={{ marginTop: 2 }}>
                {fileIsPdf ? 'PDF document bundle' : 'Image document'} ·{' '}
                {(selectedFile.size / 1024).toFixed(1)} KB — Click or drop to replace
              </div>
            </div>
          ) : (
            <div>
              <strong style={{ fontSize: 13.5, color: 'var(--text-primary)' }}>
                Drop a multi-document PDF or an image (JPG / JPEG / PNG) here
              </strong>
              <div className="muted-note" style={{ marginTop: 3 }}>
                One PDF can contain 1, 2, 5, 10, 20, or more documents — digital, scanned, or
                mixed pages. Boundaries are detected and analyzed automatically.
              </div>
            </div>
          )}
        </div>

        {/* Password input (shown automatically when a PDF is password-protected) */}
        {needsPassword && fileIsPdf && (
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              gap: 10,
              padding: '10px 14px',
              borderRadius: 'var(--radius-md)',
              border: '1px solid var(--warning-border)',
              background: 'var(--warning-soft)',
            }}
          >
            <Lock size={16} color="#b45309" />
            <label htmlFor="pdf-password-input" style={{ fontSize: 13, fontWeight: 600 }}>
              PDF Password:
            </label>
            <input
              id="pdf-password-input"
              type="password"
              value={pdfPassword}
              onChange={(e) => setPdfPassword(e.target.value)}
              placeholder="Enter password to unlock PDF"
              style={{
                flex: '1 1 200px',
                padding: '6px 10px',
                borderRadius: 'var(--radius-sm)',
                border: '1px solid var(--border-strong)',
                background: '#fff',
              }}
            />
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={handleRunAutoAnalyze}
              disabled={isProcessing || !pdfPassword}
            >
              Unlock &amp; Analyze
            </button>
          </div>
        )}

        {/* Action buttons */}
        {selectedFile && (
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 10,
            }}
          >
            <span className="muted-note">
              {fileIsPdf
                ? 'Every page is read in original order, grouped into distinct documents, and analyzed independently.'
                : 'Runs OCR on the uploaded image, cleans the text, classifies it, extracts details, and recommends supporting documents.'}
            </span>
            <div className="card-actions">
              {fileIsPdf && (
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={handleInspectBoundariesOnly}
                  disabled={isProcessing}
                >
                  {isProcessing && processingMode === 'inspect' ? (
                    <Loader2 size={14} className="spin" />
                  ) : (
                    <Scissors size={14} />
                  )}
                  Detect Boundaries First
                </button>
              )}
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={handleRunAutoAnalyze}
                disabled={isProcessing}
              >
                {isProcessing && processingMode === 'analyze' ? (
                  <Loader2 size={14} className="spin" />
                ) : (
                  <Sparkles size={14} />
                )}
                {isProcessing && processingMode === 'analyze'
                  ? 'Analyzing...'
                  : 'Upload & Analyze Automatically'}
              </button>
            </div>
          </div>
        )}

        {error && (
          <div className="alert alert-error" role="alert" style={{ margin: 0 }}>
            <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 1 }} />
            <div className="alert-content">
              <div className="alert-title">
                {error.errorType === 'password_protected' && 'Password-Protected PDF'}
                {error.errorType === 'corrupted_pdf' && 'Corrupted or Invalid PDF'}
                {error.errorType === 'corrupted_image' && 'Corrupted or Invalid Image'}
                {error.errorType === 'ocr_unavailable' && 'OCR Engine Unavailable'}
                {error.errorType === 'not_configured' && 'AI Provider Not Configured'}
                {error.errorType === 'invalid_api_key' && 'Gemini API Key Rejected'}
                {error.errorType === 'quota_exceeded' && 'AI Quota / Rate Limit Exceeded'}
                {error.errorType === 'model_not_found' && 'Configured AI Model Unavailable'}
                {![
                  'password_protected',
                  'corrupted_pdf',
                  'corrupted_image',
                  'ocr_unavailable',
                  'not_configured',
                  'invalid_api_key',
                  'quota_exceeded',
                  'model_not_found',
                ].includes(error.errorType) && 'Upload / Analysis Error'}
              </div>
              <div>{error.message}</div>
            </div>
          </div>
        )}

        {isProcessing && (
          <div className="loading-panel" role="status" aria-live="polite">
            <Loader2 size={24} className="spin" color="#1d4ed8" />
            <div>
              <strong>
                {processingMode === 'inspect' && 'Reading all PDF pages & detecting document boundaries...'}
                {processingMode === 'reanalyze' && 'Re-analyzing documents using your updated boundaries...'}
                {processingMode === 'analyze' &&
                  (fileIsPdf
                    ? 'Extracting pages, splitting documents, and analyzing each document independently...'
                    : 'Running OCR and analyzing uploaded image...')}
              </strong>
              <div className="muted-note">
                Large or scanned PDFs may take longer while each page is extracted and analyzed.
              </div>
            </div>
          </div>
        )}

        {/* Warnings Banner */}
        {!isProcessing && allWarnings.length > 0 && (
          <div className="alert alert-warning" style={{ margin: 0 }}>
            <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
            <div className="alert-content">
              <div className="alert-title">Processing &amp; Boundary Warnings</div>
              <ul style={{ margin: '4px 0 0', paddingLeft: 18 }}>
                {allWarnings.map((w, idx) => (
                  <li key={idx} style={{ fontSize: 12.5 }}>
                    {w}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}

        {/* PDF Summary & Boundary Editor */}
        {!isProcessing && (result?.upload_type === 'pdf' || inspectResult) && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div
              className="stats-grid"
              style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', margin: 0 }}
            >
              <div className="stat-card">
                <div className="stat-label">Uploaded File</div>
                <div
                  style={{
                    marginTop: 4,
                    fontSize: 13.5,
                    fontWeight: 600,
                    wordBreak: 'break-word',
                  }}
                >
                  {activeFilename}
                </div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Total PDF Pages</div>
                <div className="stat-value">{totalPages}</div>
                <div className="stat-sub">
                  Digital: {(result || inspectResult).digital_page_count ?? 0} · OCR:{' '}
                  {(result || inspectResult).ocr_page_count ?? 0} · Mixed:{' '}
                  {(result || inspectResult).mixed_page_count ?? 0}
                </div>
              </div>
              <div className="stat-card">
                <div className="stat-label">Detected Documents</div>
                <div className="stat-value accent">
                  {(result || inspectResult).detected_document_count}
                </div>
                <div className="stat-sub">
                  Method: {(result || inspectResult).boundary_method || 'auto'}
                </div>
              </div>
              {(result || inspectResult).unreadable_page_count > 0 && (
                <div className="stat-card">
                  <div className="stat-label">Unreadable / Blank Pages</div>
                  <div className="stat-value" style={{ color: 'var(--warning)' }}>
                    {(result || inspectResult).unreadable_page_count}
                  </div>
                  <div className="stat-sub">Preserved with warnings</div>
                </div>
              )}
            </div>

            {editableSegments.length > 0 && (
              <div
                style={{
                  border: '1px solid var(--border)',
                  borderRadius: 'var(--radius-md)',
                  background: 'var(--bg-subtle)',
                  overflow: 'hidden',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    flexWrap: 'wrap',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 8,
                    padding: '10px 14px',
                  }}
                >
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 13 }}>
                    <Scissors size={14} color="#1d4ed8" />
                    <strong>Document Boundaries</strong>
                    <span className="muted-note">
                      ({editableSegments.length} document{editableSegments.length === 1 ? '' : 's'}{' '}
                      across pages 1–{totalPages})
                    </span>
                  </span>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setShowBoundaryEditor((prev) => !prev)}
                  >
                    {showBoundaryEditor ? 'Hide Editor' : 'Edit Document Boundaries'}
                    {showBoundaryEditor ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                  </button>
                </div>

                {showBoundaryEditor && (
                  <div
                    style={{
                      padding: '12px 14px',
                      borderTop: '1px solid var(--border)',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 10,
                    }}
                  >
                    <div className="muted-note" style={{ fontSize: 12 }}>
                      Adjust start/end pages, split a multi-page range, or merge adjacent documents.
                      Re-analysis reuses the already extracted page text (no re-OCR required).
                    </div>

                    {editableSegments.map((seg, idx) => (
                      <div
                        key={idx}
                        style={{
                          display: 'flex',
                          flexWrap: 'wrap',
                          alignItems: 'center',
                          gap: 8,
                          padding: '8px 10px',
                          background: 'var(--bg-surface)',
                          borderRadius: 'var(--radius-sm)',
                          border: '1px solid var(--border)',
                        }}
                      >
                        <strong style={{ minWidth: 92, fontSize: 12.5 }}>
                          Document {idx + 1}
                        </strong>
                        <input
                          type="text"
                          value={seg.detected_type_hint || ''}
                          onChange={(e) =>
                            updateSegmentField(idx, 'detected_type_hint', e.target.value)
                          }
                          placeholder="Label / Type hint"
                          style={{
                            flex: '1 1 160px',
                            padding: '4px 8px',
                            borderRadius: 'var(--radius-sm)',
                            border: '1px solid var(--border-strong)',
                            fontSize: 12.5,
                          }}
                        />
                        <label style={{ fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                          From
                          <input
                            type="number"
                            min={1}
                            max={totalPages}
                            value={seg.start_page}
                            onChange={(e) =>
                              updateSegmentField(idx, 'start_page', e.target.value)
                            }
                            style={{
                              width: 58,
                              padding: '4px 6px',
                              borderRadius: 'var(--radius-sm)',
                              border: '1px solid var(--border-strong)',
                              fontSize: 12.5,
                            }}
                          />
                        </label>
                        <label style={{ fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                          To
                          <input
                            type="number"
                            min={1}
                            max={totalPages}
                            value={seg.end_page}
                            onChange={(e) =>
                              updateSegmentField(idx, 'end_page', e.target.value)
                            }
                            style={{
                              width: 58,
                              padding: '4px 6px',
                              borderRadius: 'var(--radius-sm)',
                              border: '1px solid var(--border-strong)',
                              fontSize: 12.5,
                            }}
                          />
                        </label>
                        <span className="card-badge mono" style={{ fontSize: 11 }}>
                          {formatRange(Number(seg.start_page), Number(seg.end_page))}
                        </span>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => handleSplitSegment(idx)}
                          disabled={Number(seg.end_page) <= Number(seg.start_page)}
                          title="Split this range in half"
                        >
                          Split
                        </button>
                        {idx < editableSegments.length - 1 && (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => handleMergeWithNext(idx)}
                            title="Merge with next document"
                          >
                            Merge Next
                          </button>
                        )}
                        {editableSegments.length > 1 && (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => handleRemoveSegment(idx)}
                            title="Remove boundary"
                          >
                            <Trash2 size={13} />
                          </button>
                        )}
                      </div>
                    ))}

                    {boundaryError && (
                      <div style={{ color: 'var(--danger)', fontSize: 12.5, fontWeight: 500 }}>
                        {boundaryError}
                      </div>
                    )}

                    <div
                      style={{
                        display: 'flex',
                        flexWrap: 'wrap',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 8,
                      }}
                    >
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={handleAddSegment}
                      >
                        <Plus size={13} />
                        Add Document Segment
                      </button>

                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={handleReanalyzeWithBoundaries}
                        disabled={isProcessing}
                      >
                        {isProcessing && processingMode === 'reanalyze' ? (
                          <Loader2 size={14} className="spin" />
                        ) : (
                          <Sparkles size={14} />
                        )}
                        {inspectResult ? 'Analyze Documents with These Boundaries' : 'Re-analyze with Updated Boundaries'}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* Individual Document Results */}
        {!isProcessing && result && Array.isArray(result.documents) && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: 8,
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Layers size={16} color="#1d4ed8" />
                <strong style={{ fontSize: 14 }}>
                  Uploaded File: {result.filename} — Detected Documents:{' '}
                  {result.detected_document_count}
                </strong>
                {result.ocr_engine && (
                  <span className="card-badge">OCR: {result.ocr_engine}</span>
                )}
              </div>

              <div className="card-actions">
                {result.library_documents?.[0]?.original_pdf_view_url && (
                  <a
                    href={result.library_documents[0].original_pdf_view_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn btn-ghost btn-sm"
                  >
                    Original PDF
                  </a>
                )}
                {result.documents.length > 1 && (
                  <>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => toggleAllDocs(true)}
                    >
                      Expand All
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => toggleAllDocs(false)}
                    >
                      Collapse All
                    </button>
                  </>
                )}
              </div>
            </div>

            {result.documents.map((doc) => (
              <IndividualDocumentCard
                key={`${doc.document_index}-${doc.page_range_label}`}
                doc={doc}
                filename={result.filename}
                isExpanded={Boolean(expandedDocs[doc.document_index])}
                onToggle={() =>
                  setExpandedDocs((prev) => ({
                    ...prev,
                    [doc.document_index]: !prev[doc.document_index],
                  }))
                }
              />
            ))}

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                fontSize: 12,
                color: 'var(--text-muted)',
              }}
            >
              <Info size={14} style={{ flexShrink: 0 }} />
              <span>
                Each detected document is analyzed independently — data from one document is never
                used to fill missing fields in another document. Original page numbers are preserved
                for traceability.
              </span>
            </div>
          </div>
        )}

        {!isProcessing && !result && !inspectResult && !error && !selectedFile && (
          <div className="empty-json-state" style={{ padding: '16px 20px' }}>
            <FileSearch size={24} strokeWidth={1.5} color="#94a3b8" />
            <p>
              Upload a single PDF containing any combination of Sale Deed, Gift Deed, Encumbrance
              Certificate, Patta &amp; Chitta, Tax Receipts, Previous Ownership Deeds, Court
              Documents, or upload a JPG/JPEG/PNG image directly.
            </p>
          </div>
        )}
      </div>

      {result?.combined_report && (
        <div className="card-footer">
          <span className="muted-note">
            Processed {result.detected_document_count} document
            {result.detected_document_count === 1 ? '' : 's'}
            {typeof result.processing_time_ms === 'number' ? ` in ${result.processing_time_ms} ms` : ''}
            {result.provider_name ? ` · Provider: ${result.provider_name}` : ''}
          </span>
          <div className="card-actions">
            <button
              type="button"
              className={`btn btn-sm ${copiedAll ? 'btn-success' : 'btn-secondary'}`}
              onClick={handleCopyAll}
            >
              {copiedAll ? <Check size={14} /> : <Copy size={14} />}
              {copiedAll ? 'Copied All' : 'Copy All Results'}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleDownloadAll}>
              <Download size={14} />
              Download All (.txt)
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleDownloadResultsPdf}
              disabled={isExportingPdf || isSavingPdf || !result?.documents?.length}
            >
              {isExportingPdf ? <Loader2 size={14} className="spin" /> : <Download size={14} />}
              {isExportingPdf ? 'Generating PDF...' : 'Download PDF'}
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={handleSaveResultsPdfToLibrary}
              disabled={isSavingPdf || isExportingPdf || !result?.documents?.length}
            >
              {isSavingPdf ? <Loader2 size={14} className="spin" /> : <Download size={14} />}
              {isSavingPdf ? 'Saving...' : 'Save PDF to Doc Library'}
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
