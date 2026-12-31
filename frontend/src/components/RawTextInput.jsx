import { useRef, useState } from 'react';
import {
  FileText,
  Upload,
  Trash2,
  SlidersHorizontal,
  Sparkles,
  Loader2,
  ChevronDown,
  ChevronUp,
  BookOpen,
  FileUp,
  Lock,
  AlertTriangle,
} from 'lucide-react';
import { analyzePdfApi } from '../services/api.js';

export default function RawTextInput({
  rawText,
  onRawTextChange,
  options,
  onOptionsChange,
  onClean,
  onLoadSaleSample,
  onLoadGiftSample,
  onClear,
  isCleaning,
  selectedProvider,
  apiBaseUrl = '',
  onPdfExtracted,
  pdfInfo = null,
}) {
  const [showOptions, setShowOptions] = useState(false);
  const fileInputRef = useRef(null);
  const pdfInputRef = useRef(null);

  const [isExtractingPdf, setIsExtractingPdf] = useState(false);
  const [pdfError, setPdfError] = useState(null);
  const [pendingPdfFile, setPendingPdfFile] = useState(null);
  const [pdfPassword, setPdfPassword] = useState('');
  const [needsPassword, setNeedsPassword] = useState(false);

  const handleFileUpload = (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        setPdfError(null);
        setNeedsPassword(false);
        setPendingPdfFile(null);
        setPdfPassword('');
        onPdfExtracted?.(null);
        onRawTextChange(reader.result);
      }
    };
    reader.readAsText(file);
    event.target.value = '';
  };

  const runPdfExtraction = async (file, passwordValue = '') => {
    if (!file) return;
    setPdfError(null);
    setIsExtractingPdf(true);
    try {
      // Run the COMPLETE automatic pipeline:
      // PDF Upload -> Text Extraction -> Document Detection -> Splitting -> Cleaning ->
      // Classification -> JSON Extraction -> AI Analysis -> Supporting Document Recommendations
      const data = await analyzePdfApi(
        file,
        {
          provider: selectedProvider,
          password: passwordValue || undefined,
        },
        apiBaseUrl
      );
      setNeedsPassword(false);
      setPendingPdfFile(null);
      setPdfPassword('');

      const pages = Array.isArray(data.pages) ? data.pages : [];
      const pageCount = data.page_count || pages.length;
      const orderedText = pages
        .filter((p) => (p.text || '').trim().length > 0)
        .map((p) =>
          pageCount > 1
            ? `--- Original PDF Page ${p.page_number} ---\n${p.text.trim()}`
            : p.text.trim()
        )
        .join('\n\n');

      onRawTextChange(orderedText);
      onPdfExtracted?.(data);
    } catch (err) {
      if (err.errorType === 'password_protected') {
        setNeedsPassword(true);
        setPendingPdfFile(file);
      } else {
        setNeedsPassword(false);
        setPendingPdfFile(null);
      }
      setPdfError({
        errorType: err.errorType || 'pdf_error',
        message: err.message || 'Failed to analyze PDF.',
      });
    } finally {
      setIsExtractingPdf(false);
    }
  };

  const handlePdfUpload = (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf')) {
      setPdfError({
        errorType: 'invalid_file',
        message: 'Invalid file type. Please select a .pdf file.',
      });
      return;
    }
    setPdfPassword('');
    runPdfExtraction(file, '');
  };

  const handleClearClick = () => {
    setPdfError(null);
    setNeedsPassword(false);
    setPendingPdfFile(null);
    setPdfPassword('');
    onClear();
  };

  const toggleOption = (key) => {
    onOptionsChange({ ...options, [key]: !options[key] });
  };

  const charCount = rawText.length;
  const lineCount = rawText ? rawText.split(/\r?\n/).length : 0;

  return (
    <section className="card">
      <div className="card-header">
        <div className="card-title-group">
          <FileText size={17} color="#1d4ed8" />
          <h2 className="card-title">Original OCR Raw Text</h2>
          <span className="card-badge mono">
            {charCount.toLocaleString()} chars · {lineCount.toLocaleString()} lines
          </span>
        </div>

        <div className="card-actions">
          <button type="button" className="btn btn-secondary btn-sm" onClick={onLoadSaleSample}>
            <BookOpen size={14} />
            Sale Deed Sample
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onLoadGiftSample}>
            <BookOpen size={14} />
            Gift Deed Sample
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => fileInputRef.current?.click()}
            disabled={isExtractingPdf}
          >
            <Upload size={14} />
            Upload .txt
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".txt,.ocr,.md,text/plain"
            className="file-input-hidden"
            onChange={handleFileUpload}
          />
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => pdfInputRef.current?.click()}
            disabled={isExtractingPdf}
          >
            {isExtractingPdf ? <Loader2 size={14} className="spin" /> : <FileUp size={14} />}
            {isExtractingPdf ? 'Detecting & Analyzing PDF...' : 'Upload .pdf'}
          </button>
          <input
            ref={pdfInputRef}
            type="file"
            accept=".pdf,application/pdf"
            className="file-input-hidden"
            onChange={handlePdfUpload}
          />
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={handleClearClick}
            disabled={!rawText && !isCleaning && !isExtractingPdf && !pdfError}
          >
            <Trash2 size={14} />
            Clear
          </button>
        </div>
      </div>

      <div className="card-body">
        {pdfError && (
          <div className="alert alert-error" role="alert" style={{ marginBottom: 12 }}>
            <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
            <div className="alert-content">
              <div className="alert-title">
                {pdfError.errorType === 'password_protected' && 'Password-Protected PDF'}
                {pdfError.errorType === 'corrupted_pdf' && 'Corrupted or Invalid PDF'}
                {pdfError.errorType === 'empty_pdf' && 'Empty or Unreadable PDF'}
                {pdfError.errorType === 'ocr_unavailable' && 'OCR Engine Unavailable'}
                {pdfError.errorType === 'not_configured' && 'AI Provider Not Configured'}
                {pdfError.errorType === 'service_unavailable' && 'Gemini Temporarily Unavailable'}
                {pdfError.errorType === 'quota_exceeded' && 'AI Quota / Rate Limit Exceeded'}
                {![
                  'password_protected',
                  'corrupted_pdf',
                  'empty_pdf',
                  'ocr_unavailable',
                  'not_configured',
                  'service_unavailable',
                  'quota_exceeded',
                ].includes(pdfError.errorType) && 'PDF Upload Error'}
              </div>
              <div>{pdfError.message}</div>
            </div>
          </div>
        )}

        {needsPassword && pendingPdfFile && (
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              gap: 10,
              padding: '10px 12px',
              marginBottom: 12,
              borderRadius: 'var(--radius-md)',
              border: '1px solid var(--warning-border)',
              background: 'var(--warning-soft)',
            }}
          >
            <Lock size={15} color="#b45309" />
            <label htmlFor="raw-pdf-password" style={{ fontSize: 12.5, fontWeight: 600 }}>
              Password for {pendingPdfFile.name}:
            </label>
            <input
              id="raw-pdf-password"
              type="password"
              value={pdfPassword}
              onChange={(e) => setPdfPassword(e.target.value)}
              placeholder="Enter PDF password"
              style={{
                flex: '1 1 180px',
                padding: '5px 9px',
                borderRadius: 'var(--radius-sm)',
                border: '1px solid var(--border-strong)',
                background: '#fff',
                fontSize: 12.5,
              }}
            />
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => runPdfExtraction(pendingPdfFile, pdfPassword)}
              disabled={isExtractingPdf || !pdfPassword}
            >
              Unlock &amp; Extract
            </button>
          </div>
        )}

        {pdfInfo && (
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: 8,
              padding: '8px 12px',
              marginBottom: 10,
              borderRadius: 'var(--radius-sm)',
              border: '1px solid var(--accent-border)',
              background: 'var(--accent-soft)',
              fontSize: 12,
              color: '#1e3a8a',
            }}
          >
            <span>
              <strong>PDF Analyzed Automatically:</strong> {pdfInfo.filename} · {pdfInfo.page_count}{' '}
              page{pdfInfo.page_count === 1 ? '' : 's'} ·{' '}
              <strong>
                {pdfInfo.detected_document_count ?? 1} Document
                {(pdfInfo.detected_document_count ?? 1) === 1 ? '' : 's'} Detected
              </strong>{' '}
              (Digital: {pdfInfo.digital_page_count ?? 0}, OCR: {pdfInfo.ocr_page_count ?? 0},
              Mixed: {pdfInfo.mixed_page_count ?? 0}
              {pdfInfo.unreadable_page_count > 0
                ? `, Blank/Unreadable: ${pdfInfo.unreadable_page_count}`
                : ''}
              )
            </span>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() =>
                document
                  .getElementById('multi-doc-results')
                  ?.scrollIntoView({ behavior: 'smooth', block: 'start' })
              }
            >
              View {pdfInfo.detected_document_count ?? 1} Document Result
              {(pdfInfo.detected_document_count ?? 1) === 1 ? '' : 's'}
            </button>
          </div>
        )}

        {Array.isArray(pdfInfo?.warnings) && pdfInfo.warnings.length > 0 && (
          <div className="alert alert-warning" style={{ marginBottom: 10 }}>
            <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
            <div className="alert-content">
              <div className="alert-title">PDF Extraction Warnings</div>
              <ul style={{ margin: '2px 0 0', paddingLeft: 16 }}>
                {pdfInfo.warnings.map((w, idx) => (
                  <li key={idx} style={{ fontSize: 12 }}>
                    {w}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        )}

        <textarea
          id="ocr-raw-text"
          className="mono-textarea"
          value={rawText}
          onChange={(e) => onRawTextChange(e.target.value)}
          placeholder="Paste plain OCR text here, upload a .txt or .pdf file, or click 'Load Sample Deed' to test..."
          spellCheck={false}
        />

        <div className="options-panel">
          <div className="options-toggle-row">
            <span className="helper-inline">
              <SlidersHorizontal size={14} />
              <strong>Noise Removal Rules</strong>
              <span className="muted-note">— Conservative defaults preserve all legal details</span>
            </span>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => setShowOptions((prev) => !prev)}
            >
              {showOptions ? 'Hide Rules' : 'Customize Rules'}
              {showOptions ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
            </button>
          </div>

          {showOptions && (
            <div className="options-grid">
              <label className="option-check">
                <input
                  type="checkbox"
                  checked={options.use_keyword_dataset}
                  onChange={() => toggleOption('use_keyword_dataset')}
                />
                <span>
                  <strong>JSON keyword dataset rules</strong>
                  <span className="option-hint">
                    Uses editable Tamil &amp; English rules from unwanted_keywords.json.
                  </span>
                </span>
              </label>

              <label className="option-field">
                <span>
                  <strong>Irrelevant Hindi Text</strong>
                </span>
                <select
                  value={options.remove_unwanted_hindi ? options.hindi_mode : 'preserve'}
                  onChange={(e) => {
                    const val = e.target.value;
                    if (val === 'preserve') {
                      onOptionsChange({
                        ...options,
                        remove_unwanted_hindi: false,
                        hindi_mode: 'preserve',
                      });
                    } else {
                      onOptionsChange({
                        ...options,
                        remove_unwanted_hindi: true,
                        hindi_mode: val,
                      });
                    }
                  }}
                >
                  <option value="smart">Smart (remove irrelevant boilerplate only)</option>
                  <option value="all_hindi">Remove all Devanagari script</option>
                  <option value="preserve">Preserve all Hindi text</option>
                </select>
                <span className="option-hint">
                  Smart mode preserves substantive Hindi clauses &amp; numbers.
                </span>
              </label>

              <label className="option-check">
                <input
                  type="checkbox"
                  checked={options.remove_transaction_notes}
                  onChange={() => toggleOption('remove_transaction_notes')}
                />
                <span>
                  <strong>Transaction notes &amp; unrelated charges</strong>
                  <span className="option-hint">
                    Drops fee remarks / standalone ₹5,000 notes, keeps actual sale amount.
                  </span>
                </span>
              </label>

              <label className="option-check">
                <input
                  type="checkbox"
                  checked={options.remove_unnecessary_headers_footers}
                  onChange={() => toggleOption('remove_unnecessary_headers_footers')}
                />
                <span>
                  <strong>Unnecessary headers &amp; footers</strong>
                  <span className="option-hint">Drops boilerplate banners, URLs &amp; print notes.</span>
                </span>
              </label>

              <label className="option-check">
                <input
                  type="checkbox"
                  checked={options.remove_repeated_headers_footers}
                  onChange={() => toggleOption('remove_repeated_headers_footers')}
                />
                <span>
                  <strong>Repeated headers &amp; footers</strong>
                  <span className="option-hint">Skips lines with legal terms or amounts.</span>
                </span>
              </label>

              <label className="option-check">
                <input
                  type="checkbox"
                  checked={options.keep_first_header_occurrence}
                  disabled={!options.remove_repeated_headers_footers}
                  onChange={() => toggleOption('keep_first_header_occurrence')}
                />
                <span>
                  <strong>Keep first header occurrence</strong>
                  <span className="option-hint">Retains initial office / title line once.</span>
                </span>
              </label>

              <label className="option-check">
                <input
                  type="checkbox"
                  checked={options.remove_page_numbers}
                  onChange={() => toggleOption('remove_page_numbers')}
                />
                <span>
                  <strong>Page numbers</strong>
                  <span className="option-hint">Removes standalone Page X of Y markers only.</span>
                </span>
              </label>

              <label className="option-check">
                <input
                  type="checkbox"
                  checked={options.remove_noise_symbols}
                  onChange={() => toggleOption('remove_noise_symbols')}
                />
                <span>
                  <strong>Unwanted symbols &amp; OCR noise</strong>
                  <span className="option-hint">Preserves currency, dates, IDs &amp; punctuation.</span>
                </span>
              </label>

              <label className="option-check">
                <input
                  type="checkbox"
                  checked={options.remove_duplicates}
                  onChange={() => toggleOption('remove_duplicates')}
                />
                <span>
                  <strong>Duplicate lines &amp; paragraphs</strong>
                  <span className="option-hint">Protects lines differing in digits or dates.</span>
                </span>
              </label>

              <label className="option-check">
                <input
                  type="checkbox"
                  checked={options.normalize_formatting}
                  onChange={() => toggleOption('normalize_formatting')}
                />
                <span>
                  <strong>Normalize OCR whitespace</strong>
                  <span className="option-hint">Collapses stray spaces &amp; extra blank lines.</span>
                </span>
              </label>

              <label className="option-check">
                <input
                  type="checkbox"
                  checked={options.fix_hyphenated_line_breaks}
                  disabled={!options.normalize_formatting}
                  onChange={() => toggleOption('fix_hyphenated_line_breaks')}
                />
                <span>
                  <strong>Fix hyphenated line wraps</strong>
                  <span className="option-hint">Joins lowercase words split across lines.</span>
                </span>
              </label>
            </div>
          )}
        </div>
      </div>

      <div className="card-footer">
        <span className="muted-note">
          Input: plain OCR text. Output: cleaned plain text only (no JSON or summary).
        </span>
        <button
          type="button"
          className="btn btn-primary btn-lg"
          onClick={onClean}
          disabled={isCleaning || !rawText.trim()}
        >
          {isCleaning ? <Loader2 size={16} className="spin" /> : <Sparkles size={16} />}
          {isCleaning ? 'Cleaning Text...' : 'Clean Text'}
        </button>
      </div>
    </section>
  );
}
