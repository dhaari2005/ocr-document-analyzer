import { useState } from 'react';
import { ChevronDown, ChevronUp, Download } from 'lucide-react';
import { getDocumentJsonUrl } from '../services/api.js';
import { formatValue, hasValue, humanizeKey } from '../utils/format.js';

function hasRows(rows) {
  return rows.some(([, value]) => hasValue(value));
}

function entryRows(entries) {
  if (!Array.isArray(entries)) return [];
  return entries
    .filter((entry) => entry && hasValue(entry.value))
    .map((entry, index) => [
      entry.label ? humanizeKey(entry.label) : `Entry ${index + 1}`,
      entry.value,
    ]);
}

function partyRows(parties) {
  if (!Array.isArray(parties)) return [];
  return parties
    .filter((party) => party && (hasValue(party.name) || hasValue(party.details)))
    .map((party, index) => {
      const role = hasValue(party.role) ? humanizeKey(party.role) : `Party ${index + 1}`;
      const parts = [party.name, party.details].filter(hasValue);
      return [role, parts.join(' — ')];
    });
}

function keyFacts(json) {
  const property = json.property || {};
  const location = [property.location, property.village, property.taluk, property.district]
    .filter(hasValue)
    .join(', ');
  const parties = Array.isArray(json.parties)
    ? json.parties
        .filter((party) => party && hasValue(party.name))
        .map((party) =>
          hasValue(party.role) ? `${party.name} (${humanizeKey(party.role)})` : party.name
        )
        .join(', ')
    : '';
  const amounts = Array.isArray(json.amounts)
    ? json.amounts
        .filter((entry) => entry && hasValue(entry.value))
        .map((entry) =>
          hasValue(entry.label)
            ? `${humanizeKey(entry.label)}: ${formatValue(entry.value)}`
            : formatValue(entry.value)
        )
        .join('; ')
    : '';
  const survey = [property.survey_number, property.patta_number]
    .filter(hasValue)
    .map((value) => formatValue(value))
    .join(' / ');

  return [
    ['Owner', json.owner_name],
    ['Document number', json.document_number],
    ['Parties', parties],
    ['Property', [property.description, location].filter(hasValue).join(' — ')],
    ['Survey / Patta no.', survey],
    ['Extent', property.extent],
    ['Registration date', json.registration_date],
    ['Document date', json.document_date],
    ['Amount', amounts],
  ].filter(([, value]) => hasValue(value));
}

function DetailGrid({ rows }) {
  const visible = rows.filter(([, value]) => hasValue(value));
  if (visible.length === 0) return null;
  return (
    <dl className="detail-grid">
      {visible.map(([label, value]) => (
        <div className="detail-row" key={label}>
          <dt>{label}</dt>
          <dd>{formatValue(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

function DetailSection({ title, rows }) {
  if (!hasRows(rows)) return null;
  return (
    <section className="detail-section">
      <h4>{title}</h4>
      <DetailGrid rows={rows} />
    </section>
  );
}

export default function DocumentCard({ document, caseId }) {
  const [expanded, setExpanded] = useState(false);
  const json = document.document_json || {};
  const failed = document.status === 'failed';
  const typeLabel = failed ? 'Not identified' : json.document_type || document.document_type || 'Other';
  const facts = failed ? [] : keyFacts(json);

  const property = json.property || {};
  const propertyRows = [
    ['Description', property.description],
    ['Location', property.location],
    ['Village', property.village],
    ['Taluk', property.taluk],
    ['District', property.district],
    ['Survey number', property.survey_number],
    ['Patta number', property.patta_number],
    ['Extent', property.extent],
    ['Boundaries', property.boundaries],
  ];
  const otherRows = hasValue(json.other_details)
    ? Object.entries(json.other_details)
        .filter(([, value]) => hasValue(value))
        .map(([key, value]) => [humanizeKey(key), value])
    : [];

  return (
    <article className={`document-card${failed ? ' document-card-failed' : ''}`}>
      <header className="document-header">
        <div className="document-title-group">
          <span className="doc-index">Document {document.document_index}</span>
          <h3>{document.filename}</h3>
        </div>
        <div className="document-badges">
          <span className={`type-badge${failed ? ' type-badge-muted' : ''}`}>{typeLabel}</span>
          {failed && <span className="status-pill status-failed">Needs attention</span>}
        </div>
      </header>

      {failed ? (
        <div className="alert alert-error" role="alert">
          {document.error || 'This document could not be processed.'}
        </div>
      ) : (
        <>
          {json.summary && <p className="document-summary">{json.summary}</p>}

          <dl className="detail-grid detail-grid-key">
            {facts.map(([label, value]) => (
              <div className="detail-row" key={label}>
                <dt>{label}</dt>
                <dd>{formatValue(value)}</dd>
              </div>
            ))}
          </dl>

          {expanded && (
            <div className="document-extra">
              <DetailSection title="Parties" rows={partyRows(json.parties)} />
              <DetailSection title="Property" rows={propertyRows} />
              <DetailSection title="Amounts" rows={entryRows(json.amounts)} />
              <DetailSection title="Identifiers" rows={entryRows(json.identifiers)} />
              <DetailSection title="Dates" rows={entryRows(json.dates)} />
              <DetailSection title="Other details" rows={otherRows} />
            </div>
          )}

          {Array.isArray(document.warnings) && document.warnings.length > 0 && (
            <ul className="warning-list">
              {document.warnings.map((warning, index) => (
                <li key={index}>{warning}</li>
              ))}
            </ul>
          )}

          <div className="document-actions">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setExpanded((value) => !value)}
              aria-expanded={expanded}
            >
              {expanded ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
              {expanded ? 'Hide details' : 'View details'}
            </button>
            <a
              className="btn btn-ghost btn-sm"
              href={getDocumentJsonUrl(caseId, document.id)}
              download
            >
              <Download size={15} /> Download JSON
            </a>
          </div>
        </>
      )}
    </article>
  );
}
