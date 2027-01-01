import { useCallback, useEffect, useRef, useState } from 'react';
import { FileSearch } from 'lucide-react';
import {
  deleteCaseApi,
  fetchCaseApi,
  fetchCasesApi,
  processCaseFilesApi,
} from './services/api.js';
import CaseUploadForm from './components/CaseUploadForm.jsx';
import CaseResults from './components/CaseResults.jsx';
import CaseHistory from './components/CaseHistory.jsx';

export default function App() {
  const [cases, setCases] = useState([]);
  const [casesTotal, setCasesTotal] = useState(0);
  const [search, setSearch] = useState('');
  const [isLoadingCases, setIsLoadingCases] = useState(false);
  const [casesError, setCasesError] = useState('');
  const [isProcessing, setIsProcessing] = useState(false);
  const [processError, setProcessError] = useState('');
  const [activeCase, setActiveCase] = useState(null);
  const [openingCaseId, setOpeningCaseId] = useState(null);
  const [deletingCaseId, setDeletingCaseId] = useState(null);
  const [historyError, setHistoryError] = useState('');
  const latestRequestRef = useRef(0);
  const resultsRef = useRef(null);

  const loadCases = useCallback(async (query = '') => {
    const requestId = ++latestRequestRef.current;
    setIsLoadingCases(true);
    setCasesError('');
    try {
      const data = await fetchCasesApi({ search: query, limit: 50 });
      if (requestId !== latestRequestRef.current) return;
      setCases(Array.isArray(data?.cases) ? data.cases : []);
      setCasesTotal(Number(data?.total || 0));
    } catch (err) {
      if (requestId !== latestRequestRef.current) return;
      setCasesError(err?.message || 'Unable to load saved cases right now.');
    } finally {
      if (requestId === latestRequestRef.current) setIsLoadingCases(false);
    }
  }, []);

  useEffect(() => {
    const timer = setTimeout(
      () => {
        loadCases(search);
      },
      search.trim() ? 250 : 0
    );
    return () => clearTimeout(timer);
  }, [search, loadCases]);

  const scrollToResults = useCallback(() => {
    requestAnimationFrame(() => {
      resultsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }, []);

  const handleProcess = useCallback(
    async ({ files, caseName, reference }) => {
      setIsProcessing(true);
      setProcessError('');
      try {
        const data = await processCaseFilesApi(files, { caseName, reference });
        const createdCase = data?.case;
        if (createdCase) {
          setHistoryError('');
          setActiveCase(createdCase);
          if (search) setSearch('');
          await loadCases('');
          scrollToResults();
        }
        return true;
      } catch (err) {
        setProcessError(
          err?.message || 'The documents could not be analyzed right now. Please try again.'
        );
        return false;
      } finally {
        setIsProcessing(false);
      }
    },
    [loadCases, scrollToResults, search]
  );

  const handleOpenCase = useCallback(
    async (caseId) => {
      setOpeningCaseId(caseId);
      setHistoryError('');
      try {
        const data = await fetchCaseApi(caseId);
        if (data?.case) {
          setActiveCase(data.case);
          scrollToResults();
        }
      } catch (err) {
        setHistoryError(err?.message || 'Unable to open this case right now.');
      } finally {
        setOpeningCaseId(null);
      }
    },
    [scrollToResults]
  );

  const handleDeleteCase = useCallback(
    async (caseId) => {
      if (!window.confirm('Delete this case and its saved documents?')) return;
      setDeletingCaseId(caseId);
      setHistoryError('');
      try {
        await deleteCaseApi(caseId);
        setActiveCase((prev) => (prev?.id === caseId ? null : prev));
        await loadCases(search);
      } catch (err) {
        setHistoryError(err?.message || 'Unable to delete this case right now.');
      } finally {
        setDeletingCaseId(null);
      }
    },
    [loadCases, search]
  );

  const historyBusyId = deletingCaseId || openingCaseId;

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand-group">
          <div className="brand-icon" aria-hidden="true">
            <FileSearch size={22} />
          </div>
          <div>
            <h1>Document Case Analyzer</h1>
            <p>
              Upload raw OCR text files to identify document types and review every document in a
              case.
            </p>
          </div>
        </div>
      </header>

      <main className="workspace">
        <div className="workspace-primary">
          <CaseUploadForm
            onSubmit={handleProcess}
            isProcessing={isProcessing}
            error={processError}
            onClearError={() => setProcessError('')}
          />

          <div ref={resultsRef}>
            <CaseResults
              caseData={activeCase}
              onClose={() => setActiveCase(null)}
              onDelete={handleDeleteCase}
              isDeleting={Boolean(activeCase && deletingCaseId === activeCase.id)}
            />
          </div>
        </div>

        <aside className="workspace-side">
          <CaseHistory
            cases={cases}
            total={casesTotal}
            search={search}
            onSearchChange={setSearch}
            isLoading={isLoadingCases}
            error={historyError || casesError}
            onOpen={handleOpenCase}
            onDelete={handleDeleteCase}
            onRefresh={() => loadCases(search)}
            activeCaseId={activeCase?.id}
            busyCaseId={historyBusyId}
          />
        </aside>
      </main>
    </div>
  );
}
