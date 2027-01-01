import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  Columns2,
  Cpu,
  Eye,
  PencilLine,
  RotateCcw,
  FileCheck2,
  FileText,
  Copy,
  Check,
  Download,
  KeyRound,
  Loader2,
  RefreshCw,
} from 'lucide-react';
import CleaningSummaryBar from './CleaningSummaryBar.jsx';

export default function CleanedTextPreview({
  rawText,
  cleanedText,
  autoCleanedText,
  stats,
  validation,
  onCleanedTextChange,
  onResetCleaned,
  // AI Processing -> human-readable plain text (no raw JSON in UI)
  providers = [],
  selectedProvider,
  onProviderChange,
  onRefreshProviders,
  aiResult,
  aiError,
  isGeneratingAi,
  onRunAi,
  activeTab,
  onTabChange,
}) {
  const [internalTab, setInternalTab] = useState('cleaned'); // 'cleaned' | 'extracted' | 'split' | 'original' | 'preview'
  const [copiedText, setCopiedText] = useState(false);

  const viewMode = activeTab ?? internalTab;
  const setViewMode = onTabChange ?? setInternalTab;

  const isManuallyEdited = autoCleanedText !== null && cleanedText !== autoCleanedText;
  const liveCharCount = cleanedText.length;
  const liveLineCount = cleanedText ? cleanedText.split(/\r?\n/).length : 0;

  const readableOutput = aiResult?.readable_text || '';
  const recommendation = aiResult?.document_recommendation || null;
  const isSupported = recommendation?.support_status === 'Supported Document';
  const showingExtracted = viewMode === 'extracted';

  const activeProvider = useMemo(
    () => providers.find((p) => p.id === selectedProvider) || null,
    [providers, selectedProvider]
  );

  const textForCopyOrDownload = showingExtracted ? readableOutput : cleanedText;
  const downloadPrefix = showingExtracted ? 'deed-details' : 'cleaned-deed';

  const handleCopyText = async () => {
    if (!textForCopyOrDownload) return;
    try {
      await navigator.clipboard.writeText(textForCopyOrDownload);
    } catch {
      const textarea = document.createElement('textarea');
      textarea.value = textForCopyOrDownload;
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand('copy');
      document.body.removeChild(textarea);
    }
    setCopiedText(true);
    setTimeout(() => setCopiedText(false), 1800);
  };

  const handleDownloadTxt = () => {
    if (!textForCopyOrDownload) return;
    const blob = new Blob([textForCopyOrDownload], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
    link.href = url;
    link.download = `${downloadPrefix}-${stamp}.txt`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const handleAiClick = () => {
    setViewMode('extracted');
    if (typeof onRunAi === 'function') {
      onRunAi();
    }
  };

  const needsConfig = activeProvider && !activeProvider.configured;

  return (
    <section className="card">
      <div className="card-header">
        <div className="card-title-group">
          {showingExtracted ? (
            <FileText size={17} color="#1d4ed8" />
          ) : (
            <FileCheck2 size={17} color="#059669" />
          )}
          <h2 className="card-title">
            {showingExtracted ? 'Extracted Deed Details' : 'Cleaned Plain Text Output'}
          </h2>
          <span className="card-badge valid">Plain Text Only</span>
          {showingExtracted && aiResult?.schema_validation?.matched_schema && (
            <span className="card-badge">{aiResult.schema_validation.matched_schema}</span>
          )}
          {!showingExtracted && isManuallyEdited && (
            <span className="card-badge edited">Manually Edited</span>
          )}
        </div>

        <div className="card-actions">
          <div className="segmented" role="tablist" aria-label="View mode">
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'cleaned'}
              className={viewMode === 'cleaned' ? 'active' : ''}
              onClick={() => setViewMode('cleaned')}
            >
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <PencilLine size={13} />
                Cleaned Text
              </span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'extracted'}
              className={viewMode === 'extracted' ? 'active' : ''}
              onClick={() => setViewMode('extracted')}
            >
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <FileText size={13} />
                Extracted Text
              </span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'split'}
              className={viewMode === 'split' ? 'active' : ''}
              onClick={() => setViewMode('split')}
            >
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <Columns2 size={13} />
                Compare Split
              </span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'original'}
              className={viewMode === 'original' ? 'active' : ''}
              onClick={() => setViewMode('original')}
            >
              Original OCR
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'preview'}
              className={viewMode === 'preview' ? 'active' : ''}
              onClick={() => setViewMode('preview')}
            >
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <Eye size={13} />
                Read-Only
              </span>
            </button>
          </div>

          {!showingExtracted && isManuallyEdited && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onResetCleaned}>
              <RotateCcw size={13} />
              Reset
            </button>
          )}
        </div>
      </div>

      <div className="card-body">
        <CleaningSummaryBar
          stats={stats}
          validation={validation}
          liveCleanedCharCount={liveCharCount}
          liveCleanedLineCount={liveLineCount}
          isManuallyEdited={isManuallyEdited}
        />

        {viewMode === 'extracted' && (
          <div>
            {needsConfig && (
              <div className="alert alert-warning" role="status">
                <KeyRound size={18} style={{ flexShrink: 0, marginTop: 1 }} />
                <div className="alert-content">
                  <div className="alert-title">Credentials Required for {activeProvider.name}</div>
                  <div>
                    {activeProvider.status} Configure the variable(s) below in{' '}
                    <code>backend/.env</code>, restart FastAPI, and click{' '}
                    <strong>Refresh Status</strong>:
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

            {aiError && (
              <div className="alert alert-error" role="alert">
                <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 1 }} />
                <div className="alert-content">
                  <div className="alert-title">
                    {aiError.errorType === 'invalid_json' && 'AI Model Returned an Invalid Response'}
                    {aiError.errorType === 'not_configured' && 'AI Provider Not Configured'}
                    {aiError.errorType === 'invalid_api_key' && 'Gemini API Key Rejected'}
                    {aiError.errorType === 'quota_exceeded' && 'AI Quota / Rate Limit Exceeded'}
                    {aiError.errorType === 'service_unavailable' && 'Gemini Temporarily Unavailable'}
                    {aiError.errorType === 'timeout' && 'AI Request Timed Out'}
                    {aiError.errorType === 'model_not_found' && 'Configured AI Model Unavailable'}
                    {aiError.errorType === 'empty_input' && 'No Cleaned Text Available'}
                    {![
                      'invalid_json',
                      'not_configured',
                      'invalid_api_key',
                      'quota_exceeded',
                      'service_unavailable',
                      'timeout',
                      'model_not_found',
                      'empty_input',
                    ].includes(aiError.errorType) && 'AI Processing Error'}
                  </div>
                  <div>{aiError.message}</div>
                  {aiError.requiredEnv?.length > 0 && (
                    <div className="env-pill-row">
                      {aiError.requiredEnv.map((envVar) => (
                        <code key={envVar} className="env-pill env-pill-danger">
                          {envVar}
                        </code>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {isGeneratingAi && (
              <div className="loading-panel" role="status" aria-live="polite">
                <Loader2 size={24} className="spin" color="#1d4ed8" />
                <div>
                  <strong>
                    Analysing cleaned deed with {activeProvider?.name || 'Gemini AI'}...
                  </strong>
                  <div className="muted-note">
                    Generating structured data internally and formatting it as readable plain text.
                  </div>
                </div>
              </div>
            )}

            {!isGeneratingAi && recommendation && (
              <div
                className={`alert ${isSupported ? '' : 'alert-warning'}`}
                style={{
                  marginBottom: 14,
                  background: isSupported ? 'var(--success-soft)' : 'var(--warning-soft)',
                  borderColor: isSupported ? 'var(--success-border)' : 'var(--warning-border)',
                  color: isSupported ? 'var(--text-primary)' : 'var(--text-primary)',
                }}
                role="region"
                aria-label="AI Document Type Detection and Recommendation"
              >
                <div className="alert-content">
                  <div
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 8,
                      marginBottom: 8,
                    }}
                  >
                    <strong style={{ fontSize: 13 }}>
                      AI Document Type Detection &amp; Recommendation
                    </strong>
                    <span className={`card-badge ${isSupported ? 'valid' : 'edited'}`}>
                      {recommendation.support_status}
                    </span>
                  </div>
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
                      gap: '6px 16px',
                      fontSize: 12.5,
                    }}
                  >
                    <div>
                      <span className="muted-note">Detected Document Type:</span>{' '}
                      <strong>{recommendation.detected_document_type}</strong>
                    </div>
                    <div>
                      <span className="muted-note">Recommended Supported Document:</span>{' '}
                      <strong>{recommendation.recommended_supported_document}</strong>
                    </div>
                  </div>
                  <div style={{ marginTop: 6, fontSize: 12.5 }}>
                    <span className="muted-note">AI Analysis / Reason:</span>{' '}
                    {recommendation.reason}
                  </div>
                </div>
              </div>
            )}

            {!isGeneratingAi && readableOutput && (
              <div>
                <div className="pane-header">
                  <span className="pane-label">
                    Formatted Deed Information (Plain Text Output)
                  </span>
                  <span className="pane-count">
                    {aiResult?.model ? `${aiResult.model} · ` : ''}
                    {aiResult?.processing_time_ms ?? 0} ms
                  </span>
                </div>
                <textarea
                  className="mono-textarea readonly tall"
                  value={readableOutput}
                  readOnly
                  spellCheck={false}
                  style={{ fontFamily: 'var(--font-sans)', fontSize: '13.5px', lineHeight: '1.75' }}
                />
              </div>
            )}

            {!isGeneratingAi && !readableOutput && !recommendation && !aiError && (
              <div className="empty-json-state">
                <FileText size={28} strokeWidth={1.5} color="#94a3b8" />
                <p>
                  Click <strong>AI Processing</strong> to analyse the cleaned deed with{' '}
                  <strong>{activeProvider?.name || 'Gemini AI'}</strong> and display the readable
                  deed details here as plain text.
                </p>
              </div>
            )}
          </div>
        )}

        {viewMode === 'split' && (
          <div className="split-panes">
            <div>
              <div className="pane-header">
                <span className="pane-label">Original OCR Text (Read-only)</span>
                <span className="pane-count">{rawText.length.toLocaleString()} chars</span>
              </div>
              <textarea
                className="mono-textarea readonly tall"
                value={rawText}
                readOnly
                spellCheck={false}
              />
            </div>

            <div>
              <div className="pane-header">
                <span className="pane-label">Cleaned Plain Text (Editable)</span>
                <span className="pane-count">{liveCharCount.toLocaleString()} chars</span>
              </div>
              <textarea
                className="mono-textarea tall"
                value={cleanedText}
                onChange={(e) => onCleanedTextChange(e.target.value)}
                placeholder="Cleaned plain text will appear here."
                spellCheck={false}
              />
            </div>
          </div>
        )}

        {viewMode === 'cleaned' && (
          <div>
            <div className="pane-header">
              <span className="pane-label">Cleaned Plain Text (Editable before AI Processing)</span>
              <span className="pane-count">
                {liveCharCount.toLocaleString()} chars · {liveLineCount.toLocaleString()} lines
              </span>
            </div>
            <textarea
              className="mono-textarea tall"
              value={cleanedText}
              onChange={(e) => onCleanedTextChange(e.target.value)}
              spellCheck={false}
            />
          </div>
        )}

        {viewMode === 'original' && (
          <div>
            <div className="pane-header">
              <span className="pane-label">Original OCR Text (Unmodified)</span>
              <span className="pane-count">{rawText.length.toLocaleString()} chars</span>
            </div>
            <textarea
              className="mono-textarea readonly tall"
              value={rawText}
              readOnly
              spellCheck={false}
            />
          </div>
        )}

        {viewMode === 'preview' && (
          <div>
            <div className="pane-header">
              <span className="pane-label">Read-Only Cleaned Plain Text Preview</span>
              <span className="pane-count">{liveCharCount.toLocaleString()} chars</span>
            </div>
            <pre className="plain-text-preview">
              {cleanedText.trim() ? (
                cleanedText
              ) : (
                <span className="preview-empty">No cleaned text available yet.</span>
              )}
            </pre>
          </div>
        )}
      </div>

      <div className="card-footer">
        <div className="card-actions">
          {providers.length > 0 && (
            <div className="provider-select-wrap">
              <span className="provider-select-label">AI Model</span>
              <select
                className="provider-select"
                value={selectedProvider}
                onChange={(e) => onProviderChange?.(e.target.value)}
                aria-label="Select configured AI provider"
              >
                {providers.map((prov) => (
                  <option key={prov.id} value={prov.id}>
                    {prov.name} ({prov.configured ? 'Configured' : 'Needs credentials'})
                  </option>
                ))}
              </select>
            </div>
          )}

          {typeof onRefreshProviders === 'function' && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={onRefreshProviders}
              title="Refresh AI provider configuration status"
            >
              <RefreshCw size={13} />
              Refresh Status
            </button>
          )}
        </div>

        <div className="card-actions">
          <button
            type="button"
            className={`btn btn-sm ${copiedText ? 'btn-success' : 'btn-secondary'}`}
            onClick={handleCopyText}
            disabled={!textForCopyOrDownload.trim()}
          >
            {copiedText ? <Check size={14} /> : <Copy size={14} />}
            {copiedText ? 'Copied Text' : 'Copy Text'}
          </button>

          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={handleDownloadTxt}
            disabled={!textForCopyOrDownload.trim()}
          >
            <Download size={14} />
            Download .txt
          </button>

          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={handleAiClick}
            disabled={isGeneratingAi || !cleanedText.trim()}
          >
            {isGeneratingAi ? <Loader2 size={14} className="spin" /> : <Cpu size={14} />}
            {isGeneratingAi ? 'Processing...' : 'AI Processing'}
          </button>
        </div>
      </div>
    </section>
  );
}
