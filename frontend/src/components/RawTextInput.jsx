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
} from 'lucide-react';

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
}) {
  const [showOptions, setShowOptions] = useState(false);
  const fileInputRef = useRef(null);

  const handleFileUpload = (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        onRawTextChange(reader.result);
      }
    };
    reader.readAsText(file);
    event.target.value = '';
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
            className="btn btn-ghost btn-sm"
            onClick={onClear}
            disabled={!rawText && !isCleaning}
          >
            <Trash2 size={14} />
            Clear
          </button>
        </div>
      </div>

      <div className="card-body">
        <textarea
          id="ocr-raw-text"
          className="mono-textarea"
          value={rawText}
          onChange={(e) => onRawTextChange(e.target.value)}
          placeholder="Paste plain OCR text here, upload a .txt file, or click 'Load Sample Deed' to test..."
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
