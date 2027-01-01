import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Check,
  Copy,
  Download,
  FileSearch,
  Info,
  KeyRound,
  Loader2,
  Sparkles,
} from 'lucide-react';
import { analyzeDocumentApi } from '../services/api.js';

const KEY_INFO_LABELS = [
  ['names_and_parties', 'Names and Parties'],
  ['dates', 'Dates'],
  ['amounts_and_financial_details', 'Amounts and Financial Details'],
  ['important_clauses', 'Important Clauses'],
  ['requirements_and_conditions', 'Requirements and Conditions'],
  ['other_supporting_details', 'Other Supporting Details'],
];

function SupportingDocList({ title, subtitle, items, badgeText, badgeClass }) {
  return (
    <div
      style={{
        padding: '12px 14px',
        borderRadius: 'var(--radius-md)',
        border: '1px solid var(--border)',
        background: 'var(--bg-subtle)',
      }}
    >
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
          marginBottom: subtitle ? 4 : 8,
        }}
      >
        <strong style={{ fontSize: 13, color: 'var(--text-primary)' }}>{title}</strong>
        <span className={`card-badge ${badgeClass || ''}`}>{badgeText}</span>
      </div>
      {subtitle && (
        <div className="muted-note" style={{ marginBottom: 8 }}>
          {subtitle}
        </div>
      )}

      {!Array.isArray(items) || items.length === 0 ? (
        <div className="muted-note" style={{ fontStyle: 'italic' }}>
          None identified for this document.
        </div>
      ) : (
        <ul style={{ margin: 0, paddingLeft: 18, display: 'flex', flexDirection: 'column', gap: 8 }}>
          {items.map((item, idx) => (
            <li key={`${item.document}-${idx}`} style={{ fontSize: 13, color: 'var(--text-primary)' }}>
              <div style={{ fontWeight: 600 }}>{item.document}</div>
              <div className="muted-note" style={{ marginTop: 2 }}>
                Reason: {item.reason}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/**
 * Additive UI section: AI Document Analysis & Supporting Document Recommendations.
 * Displays complete document understanding and categorized supporting documents
 * in human-readable plain text (NO raw JSON shown).
 */
export default function DocumentAnalysisSection({
  rawText = '',
  cleanedText = '',
  providers = [],
  selectedProvider,
  onProviderChange,
  apiBaseUrl = '',
}) {
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);

  const sourceText = cleanedText.trim() ? cleanedText : rawText;
  const sourceLabel = cleanedText.trim() ? 'Using Cleaned Text' : 'Using Raw OCR Text';
  const hasText = Boolean(sourceText && sourceText.trim());

  const activeProvider = useMemo(
    () => providers.find((p) => p.id === selectedProvider) || null,
    [providers, selectedProvider]
  );

  useEffect(() => {
    if (activeProvider?.configured) {
      setError((prev) => (prev?.errorType === 'not_configured' ? null : prev));
    }
  }, [activeProvider]);

  const needsConfig = activeProvider && !activeProvider.configured;
  const analysis = result?.analysis || null;
  const readableText = result?.readable_text || '';

  const handleAnalyze = async () => {
    setError(null);
    setResult(null);

    if (!hasText) {
      setError({
        errorType: 'empty_input',
        message: 'Paste or upload document text above before running AI Document Analysis.',
        requiredEnv: [],
      });
      return;
    }

    setIsAnalyzing(true);
    try {
      const response = await analyzeDocumentApi(sourceText, selectedProvider, apiBaseUrl);
      setResult(response);
    } catch (err) {
      setError({
        errorType: err.errorType || 'api_error',
        message: err.message || 'Failed to analyze document.',
        requiredEnv: err.requiredEnv || [],
      });
    } finally {
      setIsAnalyzing(false);
    }
  };

  const handleCopy = async () => {
    if (!readableText) return;
    try {
      await navigator.clipboard.writeText(readableText);
    } catch {
      const textarea = document.createElement('textarea');
      textarea.value = readableText;
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand('copy');
      document.body.removeChild(textarea);
    }
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const handleDownload = () => {
    if (!readableText) return;
    const blob = new Blob([readableText], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
    link.href = url;
    link.download = `document-analysis-${stamp}.txt`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  return (
    <section className="card" style={{ marginTop: 18 }}>
      <div className="card-header">
        <div className="card-title-group">
          <FileSearch size={17} color="#1d4ed8" />
          <h2 className="card-title">AI Document Analysis &amp; Recommendations</h2>
          <span className="card-badge">{hasText ? sourceLabel : 'Waiting for text'}</span>
          {analysis?.detected_document_type && (
            <span className="card-badge valid">{analysis.detected_document_type}</span>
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
                aria-label="Select AI model for document analysis"
              >
                {providers.map((prov) => (
                  <option key={prov.id} value={prov.id}>
                    {prov.name} ({prov.configured ? 'Configured' : 'Needs credentials'})
                  </option>
                ))}
              </select>
            </div>
          )}

          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={handleAnalyze}
            disabled={isAnalyzing || !hasText}
          >
            {isAnalyzing ? <Loader2 size={14} className="spin" /> : <Sparkles size={14} />}
            {isAnalyzing ? 'Analyzing Full Document...' : 'Analyze Document'}
          </button>
        </div>
      </div>

      <div className="card-body">
        {needsConfig && (
          <div className="alert alert-warning" role="status">
            <KeyRound size={18} style={{ flexShrink: 0, marginTop: 1 }} />
            <div className="alert-content">
              <div className="alert-title">Credentials Required for {activeProvider.name}</div>
              <div>
                {activeProvider.status} Configure credentials in <code>backend/.env</code> and
                restart FastAPI.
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

        {error && (
          <div className="alert alert-error" role="alert">
            <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 1 }} />
            <div className="alert-content">
              <div className="alert-title">
                {error.errorType === 'unreadable_document' && 'Document Unreadable or Too Short'}
                {error.errorType === 'invalid_json' && 'AI Returned an Invalid Response'}
                {error.errorType === 'not_configured' && 'AI Provider Not Configured'}
                {error.errorType === 'invalid_api_key' && 'Gemini API Key Rejected'}
                {error.errorType === 'quota_exceeded' && 'AI Quota / Rate Limit Exceeded'}
                {error.errorType === 'service_unavailable' && 'Gemini Temporarily Unavailable'}
                {error.errorType === 'timeout' && 'AI Request Timed Out'}
                {error.errorType === 'model_not_found' && 'Configured AI Model Unavailable'}
                {![
                  'unreadable_document',
                  'invalid_json',
                  'not_configured',
                  'invalid_api_key',
                  'quota_exceeded',
                  'service_unavailable',
                  'timeout',
                  'model_not_found',
                ].includes(error.errorType) && 'Analysis Error'}
              </div>
              <div>{error.message}</div>
            </div>
          </div>
        )}

        {isAnalyzing && (
          <div className="loading-panel" role="status" aria-live="polite">
            <Loader2 size={24} className="spin" color="#1d4ed8" />
            <div>
              <strong>
                Reading complete document ({sourceText.length.toLocaleString()} chars) with{' '}
                {activeProvider?.name || 'Gemini AI'}...
              </strong>
              <div className="muted-note">
                Long documents are automatically split into overlapping chunks so every page is
                analyzed.
              </div>
            </div>
          </div>
        )}

        {!isAnalyzing && analysis && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            {/* 1. Detected Type & Purpose */}
            <div className="stats-grid" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
              <div className="stat-card">
                <div className="stat-label">Detected Document Type</div>
                <div className="stat-value" style={{ fontSize: 18 }}>
                  {analysis.detected_document_type}
                </div>
                <div className="stat-sub">
                  {result.chunks_processed > 1
                    ? `Analyzed across ${result.chunks_processed} chunks · ${result.processing_time_ms ?? 0} ms`
                    : `${(result.input_char_count ?? 0).toLocaleString()} chars · ${result.processing_time_ms ?? 0} ms`}
                </div>
              </div>

              <div className="stat-card">
                <div className="stat-label">Document Purpose</div>
                <div style={{ marginTop: 6, fontSize: 13.5, color: 'var(--text-primary)' }}>
                  {analysis.document_purpose}
                </div>
              </div>
            </div>

            {/* 2. Complete Text Analysis */}
            <div
              style={{
                padding: '12px 14px',
                borderRadius: 'var(--radius-md)',
                border: '1px solid var(--border)',
                background: '#fcfdff',
              }}
            >
              <strong style={{ fontSize: 13, color: 'var(--text-primary)' }}>
                Complete Text Analysis
              </strong>
              <div
                style={{
                  marginTop: 6,
                  fontSize: 13.5,
                  lineHeight: 1.65,
                  color: 'var(--text-primary)',
                  whiteSpace: 'pre-wrap',
                }}
              >
                {analysis.complete_text_analysis}
              </div>
            </div>

            {/* 3. Key Information Identified */}
            <div
              style={{
                padding: '12px 14px',
                borderRadius: 'var(--radius-md)',
                border: '1px solid var(--border)',
                background: 'var(--bg-subtle)',
              }}
            >
              <strong style={{ fontSize: 13, color: 'var(--text-primary)' }}>
                Key Information Identified
              </strong>
              <div
                style={{
                  marginTop: 10,
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
                  gap: 12,
                }}
              >
                {KEY_INFO_LABELS.map(([key, label]) => {
                  const items = analysis.key_information?.[key] || [];
                  return (
                    <div key={key} style={{ fontSize: 12.5 }}>
                      <div style={{ fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 4 }}>
                        {label}
                      </div>
                      {items.length === 0 ? (
                        <div className="muted-note" style={{ fontStyle: 'italic' }}>
                          None identified
                        </div>
                      ) : (
                        <ul style={{ margin: 0, paddingLeft: 16, color: 'var(--text-primary)' }}>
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
            </div>

            {/* 4. Categorized Supporting Document Recommendations */}
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
                gap: 12,
              }}
            >
              <SupportingDocList
                title="Required Supporting Documents"
                subtitle="Explicitly mentioned in the uploaded document text."
                items={analysis.required_supporting_documents}
                badgeText={`${analysis.required_supporting_documents?.length || 0} required`}
                badgeClass="valid"
              />

              <SupportingDocList
                title="Recommended Supporting Documents"
                subtitle="AI-suggested based on document type and actual content."
                items={analysis.recommended_supporting_documents}
                badgeText={`${analysis.recommended_supporting_documents?.length || 0} suggested`}
                badgeClass="edited"
              />

              <SupportingDocList
                title="Optional Supporting Documents"
                subtitle="Conditionally useful or optional supporting records."
                items={analysis.optional_supporting_documents}
                badgeText={`${analysis.optional_supporting_documents?.length || 0} optional`}
              />
            </div>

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
                Note: AI-recommended and optional documents are verification suggestions based on
                this document&apos;s content and are not asserted as legally mandatory unless
                explicitly stated in the document or applicable verified rules.
              </span>
            </div>
          </div>
        )}

        {!isAnalyzing && !analysis && !error && (
          <div className="empty-json-state">
            <FileSearch size={28} strokeWidth={1.5} color="#94a3b8" />
            <p>
              Works with any document type (Sale Deed, Gift Deed, Loan Application, Rental
              Agreement, Resume, Medical Report, Employment Agreement, Bank Statement, Insurance
              Document, etc.). Click <strong>Analyze Document</strong> to identify the document and
              get supporting document recommendations in plain text.
            </p>
          </div>
        )}
      </div>

      {readableText && (
        <div className="card-footer">
          <span className="muted-note">
            Output formatted as readable plain text (no raw JSON).
            {result?.model ? ` Model: ${result.model}` : ''}
          </span>
          <div className="card-actions">
            <button
              type="button"
              className={`btn btn-sm ${copied ? 'btn-success' : 'btn-secondary'}`}
              onClick={handleCopy}
            >
              {copied ? <Check size={14} /> : <Copy size={14} />}
              {copied ? 'Copied Analysis' : 'Copy Analysis'}
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={handleDownload}>
              <Download size={14} />
              Download .txt
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
