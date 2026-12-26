import { useState } from 'react';
import { ChevronDown, ChevronUp } from 'lucide-react';

const SAMPLE_LABELS = {
  dataset_keywords: 'Matched Dataset Inline Keywords',
  hindi_noise: 'Removed Irrelevant Hindi Letters / Text',
  transcription_notes: 'Removed Transcription / Scanner Notes',
  transaction_notes: 'Removed Transaction Notes / Remarks',
  irrelevant_amounts: 'Removed Unrelated Monetary Values (e.g. fee ₹5,000)',
  headers_footers: 'Removed Unnecessary / Repeated Headers & Footers',
  page_numbers: 'Removed Page Numbers',
  noise_symbols: 'Removed Decorative / Noise Symbols',
  duplicates: 'Removed Duplicate Lines / Paragraphs',
};

export default function CleaningSummaryBar({
  stats,
  validation,
  liveCleanedCharCount,
  liveCleanedLineCount,
  isManuallyEdited,
}) {
  const [showAudit, setShowAudit] = useState(false);

  if (!stats) return null;

  const originalChars = stats.original_char_count ?? 0;
  const currentChars = liveCleanedCharCount ?? stats.cleaned_char_count ?? 0;
  const delta = originalChars - currentChars;
  const reductionPct = originalChars > 0 ? ((delta / originalChars) * 100).toFixed(1) : '0.0';
  const originalLines = stats.original_line_count ?? 0;
  const currentLines = liveCleanedLineCount ?? stats.cleaned_line_count ?? 0;
  const removedLines = stats.removed_lines_count ?? Math.max(0, originalLines - currentLines);
  const removedKeywords = stats.removed_keywords_count ?? 0;

  const matchedKeywords = stats.matched_keywords || {};
  const matchedEntries = Object.entries(matchedKeywords).sort((a, b) => b[1] - a[1]);
  const removedSamples = stats.removed_samples || {};
  const hasDetails =
    matchedEntries.length > 0 ||
    Object.values(removedSamples).some((arr) => Array.isArray(arr) && arr.length > 0);

  return (
    <div style={{ marginBottom: 16 }}>
      <div className="stats-grid">
        <div className="stat-card">
          <div className="stat-label">Removed Keywords</div>
          <div className="stat-value accent">{removedKeywords.toLocaleString()}</div>
          <div className="stat-sub">
            {matchedEntries.length} unique rule(s) matched · v{stats.dataset_version || '1.0.0'}
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-label">Removed Lines</div>
          <div className="stat-value success">{removedLines.toLocaleString()}</div>
          <div className="stat-sub">
            {originalLines.toLocaleString()} → {currentLines.toLocaleString()} lines
            {stats.removed_dataset_lines > 0 ? ` (${stats.removed_dataset_lines} via dataset)` : ''}
          </div>
        </div>

        <div className="stat-card">
          <div className="stat-label">Before Cleaning</div>
          <div className="stat-value">{originalChars.toLocaleString()}</div>
          <div className="stat-sub">original characters</div>
        </div>

        <div className="stat-card">
          <div className="stat-label">After Cleaning</div>
          <div className="stat-value accent">{currentChars.toLocaleString()}</div>
          <div className="stat-sub">
            {delta >= 0 ? `${reductionPct}% noise removed` : 'chars added manually'}
            {isManuallyEdited ? ' (edited)' : ''}
          </div>
        </div>
      </div>

      <div className="breakdown-row">
        <span className="breakdown-pill">
          Headers / footers: <strong>{stats.removed_headers_footers ?? 0}</strong>
        </span>
        <span className="breakdown-pill">
          Transcription notes: <strong>{stats.removed_transcription_notes ?? 0}</strong>
        </span>
        <span className="breakdown-pill">
          Transaction notes: <strong>{stats.removed_transaction_notes ?? 0}</strong>
        </span>
        <span className="breakdown-pill">
          Unrelated amounts: <strong>{stats.removed_irrelevant_amounts ?? 0}</strong>
        </span>
        <span className="breakdown-pill">
          Page numbers: <strong>{stats.removed_page_numbers ?? 0}</strong>
        </span>
        <span className="breakdown-pill">
          Hindi noise: <strong>{stats.removed_hindi_items ?? 0}</strong>
        </span>
        <span className="breakdown-pill">
          Duplicates: <strong>{(stats.removed_duplicate_lines ?? 0) + (stats.removed_duplicate_paragraphs ?? 0)}</strong>
        </span>
        {validation && (
          <span
            className={`breakdown-pill ${validation.passed ? 'preserved' : ''}`}
            title={validation.passed ? 'No remaining dataset noise patterns detected.' : validation.issues?.join(' ')}
          >
            Validation:{' '}
            <strong>{validation.passed ? 'Clean' : `${validation.issues?.length || 0} warning(s)`}</strong>
          </span>
        )}

        {hasDetails && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            style={{ marginLeft: 'auto' }}
            onClick={() => setShowAudit((prev) => !prev)}
          >
            {showAudit ? 'Hide Validation Details' : 'Inspect Matched Keywords & Samples'}
            {showAudit ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
        )}
      </div>

      {showAudit && hasDetails && (
        <div className="audit-drawer">
          {matchedEntries.length > 0 && (
            <div className="audit-group">
              <div className="audit-group-title">Matched Dataset Keywords / Patterns</div>
              <div className="breakdown-row">
                {matchedEntries.map(([kw, count]) => (
                  <span key={kw} className="breakdown-pill">
                    <code>{kw}</code> <strong>×{count}</strong>
                  </span>
                ))}
              </div>
            </div>
          )}

          {Object.entries(removedSamples).map(([bucket, items]) => {
            if (!Array.isArray(items) || items.length === 0) return null;
            return (
              <div key={bucket} className="audit-group">
                <div className="audit-group-title">{SAMPLE_LABELS[bucket] || bucket}</div>
                <ul className="audit-list">
                  {items.map((item, idx) => (
                    <li key={`${bucket}-${idx}`}>{item}</li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
