import { useRef, useState } from 'react';
import { FileText, Upload, X } from 'lucide-react';
import { formatFileSize } from '../utils/format.js';

export default function CaseUploadForm({ onSubmit, isProcessing, error, onClearError }) {
  const inputRef = useRef(null);
  const [files, setFiles] = useState([]);
  const [caseName, setCaseName] = useState('');
  const [reference, setReference] = useState('');
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState('');

  function addFiles(incoming) {
    const list = Array.from(incoming || []);
    if (!list.length) return;
    onClearError?.();

    const textFiles = [];
    const rejected = [];
    for (const file of list) {
      if (/\.(txt|text)$/i.test(file.name)) textFiles.push(file);
      else rejected.push(file.name);
    }

    if (rejected.length > 0) {
      setLocalError(
        rejected.length === 1
          ? `"${rejected[0]}" is not a text file. Only .txt files can be processed.`
          : `${rejected.length} files are not text files. Only .txt files can be processed.`
      );
    } else {
      setLocalError('');
    }

    if (textFiles.length === 0) return;
    setFiles((prev) => {
      const seen = new Set(prev.map((file) => `${file.name}:${file.size}`));
      const merged = [...prev];
      for (const file of textFiles) {
        const key = `${file.name}:${file.size}`;
        if (!seen.has(key)) {
          seen.add(key);
          merged.push(file);
        }
      }
      return merged;
    });
  }

  function handleDrop(event) {
    event.preventDefault();
    setDragging(false);
    addFiles(event.dataTransfer?.files);
  }

  function removeFile(index) {
    onClearError?.();
    setFiles((prev) => prev.filter((_, i) => i !== index));
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (isProcessing) return;
    if (files.length === 0) {
      setLocalError('Please add at least one .txt file.');
      return;
    }
    setLocalError('');
    const succeeded = await onSubmit({ files, caseName, reference });
    if (succeeded) {
      setFiles([]);
      setCaseName('');
      setReference('');
      if (inputRef.current) inputRef.current.value = '';
    }
  }

  const shownError = localError || error;
  const submitLabel = isProcessing
    ? 'Analyzing documents…'
    : files.length > 0
      ? `Analyze ${files.length} document${files.length === 1 ? '' : 's'}`
      : 'Analyze documents';

  return (
    <form className="panel upload-panel" onSubmit={handleSubmit}>
      <div className="panel-heading">
        <h2>New Case</h2>
        <p>
          Add the raw OCR text files for one case. Every file is analyzed and saved as its own
          structured document.
        </p>
      </div>

      <input
        ref={inputRef}
        type="file"
        multiple
        accept=".txt,.text,text/plain"
        hidden
        onChange={(event) => {
          addFiles(event.target.files);
          event.target.value = '';
        }}
      />

      <div
        className={`dropzone${dragging ? ' dropzone-active' : ''}`}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        onClick={() => inputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            inputRef.current?.click();
          }
        }}
      >
        <Upload size={22} aria-hidden="true" />
        <div>
          <strong>Drop .txt files here or click to browse</strong>
          <span>Multiple files are processed together as one case.</span>
        </div>
      </div>

      {files.length > 0 && (
        <ul className="file-list">
          {files.map((file, index) => (
            <li key={`${file.name}-${file.size}-${index}`} className="file-row">
              <FileText size={16} aria-hidden="true" />
              <span className="file-name">{file.name}</span>
              <span className="file-size">{formatFileSize(file.size)}</span>
              <button
                type="button"
                className="icon-button"
                aria-label={`Remove ${file.name}`}
                onClick={() => removeFile(index)}
                disabled={isProcessing}
              >
                <X size={15} />
              </button>
            </li>
          ))}
        </ul>
      )}

      <div className="form-grid">
        <label className="field">
          <span>
            Case name <em>(optional)</em>
          </span>
          <input
            type="text"
            value={caseName}
            onChange={(event) => setCaseName(event.target.value)}
            placeholder="e.g. Chennai land documents"
            disabled={isProcessing}
            maxLength={140}
          />
        </label>
        <label className="field">
          <span>
            Reference <em>(optional)</em>
          </span>
          <input
            type="text"
            value={reference}
            onChange={(event) => setReference(event.target.value)}
            placeholder="File or client reference"
            disabled={isProcessing}
            maxLength={140}
          />
        </label>
      </div>

      {shownError && (
        <div className="alert alert-error" role="alert">
          {shownError}
        </div>
      )}

      <div className="form-actions">
        <button
          type="submit"
          className="btn btn-primary"
          disabled={isProcessing || files.length === 0}
        >
          {submitLabel}
        </button>
      </div>
    </form>
  );
}
