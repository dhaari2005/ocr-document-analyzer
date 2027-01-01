import { Download, Trash2, X } from 'lucide-react';
import { getCaseJsonUrl } from '../services/api.js';
import { formatDate, statusText } from '../utils/format.js';
import DocumentCard from './DocumentCard.jsx';

export default function CaseResults({ caseData, onClose, onDelete, isDeleting }) {
  if (!caseData) return null;

  const documents = Array.isArray(caseData.documents) ? caseData.documents : [];
  const types = Array.isArray(caseData.document_types) ? caseData.document_types : [];
  const metaParts = [
    caseData.reference ? `Reference: ${caseData.reference}` : null,
    caseData.created_at ? `Created ${formatDate(caseData.created_at)}` : null,
    `${caseData.completed_count} of ${caseData.document_count} documents analyzed`,
    statusText(caseData.status),
  ].filter(Boolean);

  return (
    <section className="panel case-panel">
      <div className="case-header">
        <div>
          <span className="eyebrow">Case results</span>
          <h2>{caseData.case_name}</h2>
          <p className="case-meta">{metaParts.join(' · ')}</p>
        </div>
        <div className="case-actions">
          <a
            className="btn btn-secondary btn-sm"
            href={getCaseJsonUrl(caseData.id)}
            download
          >
            <Download size={15} /> Download case JSON
          </a>
          <button
            type="button"
            className="btn btn-danger-ghost btn-sm"
            onClick={() => onDelete(caseData.id)}
            disabled={isDeleting}
          >
            <Trash2 size={15} /> {isDeleting ? 'Deleting…' : 'Delete case'}
          </button>
          <button
            type="button"
            className="icon-button"
            aria-label="Close case results"
            onClick={onClose}
          >
            <X size={17} />
          </button>
        </div>
      </div>

      {types.length > 0 && (
        <div className="type-chip-row">
          <span className="muted-label">Detected types</span>
          {types.map((type) => (
            <span key={type} className="type-chip">
              {type}
            </span>
          ))}
        </div>
      )}

      <div className="document-list">
        {documents.map((document) => (
          <DocumentCard key={document.id} document={document} caseId={caseData.id} />
        ))}
      </div>
    </section>
  );
}
