import { FolderOpen, RefreshCw, Search, Trash2 } from 'lucide-react';
import { formatDate, statusText } from '../utils/format.js';

export default function CaseHistory({
  cases,
  total,
  search,
  onSearchChange,
  isLoading,
  error,
  onOpen,
  onDelete,
  onRefresh,
  activeCaseId,
  busyCaseId,
}) {
  return (
    <section className="panel history-panel">
      <div className="history-header">
        <div>
          <h2>Saved Cases</h2>
          <p className="history-count">
            {total === 1 ? '1 case' : `${total} cases`}
            {search.trim() ? ` matching "${search.trim()}"` : ''}
          </p>
        </div>
        <button
          type="button"
          className="icon-button"
          aria-label="Refresh saved cases"
          onClick={onRefresh}
          disabled={isLoading}
        >
          <RefreshCw size={16} />
        </button>
      </div>

      <label className="history-search">
        <Search size={15} aria-hidden="true" />
        <input
          type="search"
          value={search}
          onChange={(event) => onSearchChange(event.target.value)}
          placeholder="Search cases or document types"
          aria-label="Search saved cases"
        />
      </label>

      {error && (
        <div className="alert alert-error" role="alert">
          {error}
        </div>
      )}

      {isLoading && cases.length === 0 ? (
        <div className="empty-state">Loading saved cases…</div>
      ) : cases.length === 0 ? (
        <div className="empty-state">
          {search.trim()
            ? 'No cases match your search.'
            : 'No cases yet. Upload text files to create your first case.'}
        </div>
      ) : (
        <ul className="history-list">
          {cases.map((item) => {
            const isActive = activeCaseId === item.id;
            const isBusy = busyCaseId === item.id;
            const types = Array.isArray(item.document_types) ? item.document_types : [];
            const visibleTypes = types.slice(0, 3);
            const extraTypes = types.length - visibleTypes.length;
            return (
              <li key={item.id} className={`history-item${isActive ? ' history-item-active' : ''}`}>
                <button
                  type="button"
                  className="history-main"
                  onClick={() => onOpen(item.id)}
                  disabled={isBusy}
                >
                  <span className="history-name">{item.case_name}</span>
                  <span className="history-meta">
                    {[
                      formatDate(item.created_at),
                      item.document_count === 1
                        ? '1 document'
                        : `${item.document_count} documents`,
                      statusText(item.status),
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                  {types.length > 0 && (
                    <span className="history-types">
                      {visibleTypes.map((type) => (
                        <span key={type} className="type-chip type-chip-sm">
                          {type}
                        </span>
                      ))}
                      {extraTypes > 0 && (
                        <span className="type-chip type-chip-sm type-chip-more">
                          +{extraTypes}
                        </span>
                      )}
                    </span>
                  )}
                </button>
                <div className="history-actions">
                  <button
                    type="button"
                    className="icon-button"
                    aria-label={`Open ${item.case_name}`}
                    onClick={() => onOpen(item.id)}
                    disabled={isBusy}
                  >
                    <FolderOpen size={16} />
                  </button>
                  <button
                    type="button"
                    className="icon-button icon-danger"
                    aria-label={`Delete ${item.case_name}`}
                    onClick={() => onDelete(item.id)}
                    disabled={isBusy}
                  >
                    <Trash2 size={16} />
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
