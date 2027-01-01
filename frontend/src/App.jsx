import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Database, FileSearch, FolderOpen, ShieldCheck } from 'lucide-react';
import {
  fetchAiProviders,
  fetchDatasetSummary,
  fetchHealth,
  fetchLibraryDocumentsApi,
  processWithAiApi,
} from './services/api.js';
import StepIndicator from './components/StepIndicator.jsx';
import OcrTextCleaner from './components/OcrTextCleaner.jsx';
import DocumentAnalysisSection from './components/DocumentAnalysisSection.jsx';
import MultiDocUploadSection from './components/MultiDocUploadSection.jsx';
import DocLibrarySection from './components/DocLibrarySection.jsx';

export default function App() {
  const [hasRawText, setHasRawText] = useState(false);
  const [rawText, setRawText] = useState('');
  const [cleanedText, setCleanedText] = useState('');
  const [isCleaning, setIsCleaning] = useState(false);

  const [backendStatus, setBackendStatus] = useState('checking'); // 'checking' | 'online' | 'offline'
  const [datasetInfo, setDatasetInfo] = useState(null);
  const [providers, setProviders] = useState([]);
  const [selectedProvider, setSelectedProvider] = useState('gemini');

  const [isGeneratingAi, setIsGeneratingAi] = useState(false);
  const [aiResult, setAiResult] = useState(null);
  const [aiError, setAiError] = useState(null);
  const [resultTab, setResultTab] = useState('cleaned'); // 'cleaned' | 'extracted' | 'split' | 'original' | 'preview'
  const [autoPdfResult, setAutoPdfResult] = useState(null);

  // Additive: Doc Library state & view navigation ('analyzer' | 'library')
  const [activeView, setActiveView] = useState('analyzer');
  const [libraryDocs, setLibraryDocs] = useState([]);
  const [isLoadingLibrary, setIsLoadingLibrary] = useState(false);
  const [libraryError, setLibraryError] = useState(null);
  const [lastLibraryBatch, setLastLibraryBatch] = useState(null);

  const loadLibrary = useCallback(async () => {
    setIsLoadingLibrary(true);
    setLibraryError(null);
    try {
      const data = await fetchLibraryDocumentsApi();
      setLibraryDocs(Array.isArray(data?.documents) ? data.documents : []);
    } catch (err) {
      setLibraryError(err.message || 'Failed to load Doc Library.');
    } finally {
      setIsLoadingLibrary(false);
    }
  }, []);

  const handleLibrarySaved = useCallback(
    async (pdfResult) => {
      if (!pdfResult || pdfResult.upload_type !== 'pdf') return;
      const savedDocs = Array.isArray(pdfResult.library_documents)
        ? pdfResult.library_documents
        : [];
      const failedCount = Number(pdfResult.library_failed_count || 0);
      const batchInfo = {
        originalFilename: pdfResult.filename,
        detectedDocumentCount: Number(
          pdfResult.detected_document_count || pdfResult.documents?.length || 1
        ),
        savedCount: Number(pdfResult.library_saved_count || savedDocs.length),
        failedCount,
        savedIds: savedDocs.map((d) => d.id),
        errors: Array.isArray(pdfResult.library_errors) ? pdfResult.library_errors : [],
      };
      setLastLibraryBatch(batchInfo);
      await loadLibrary();

      // Only auto-navigate to Doc Library when ALL generated PDFs were saved successfully
      if (pdfResult.library_all_saved) {
        setActiveView('library');
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }
    },
    [loadLibrary]
  );

  const loadBackendStatus = useCallback(async () => {
    try {
      const [health, ds, providerData] = await Promise.all([
        fetchHealth(),
        fetchDatasetSummary(),
        fetchAiProviders(),
      ]);
      setBackendStatus(health?.status === 'ok' ? 'online' : 'offline');
      setDatasetInfo(ds?.summary || null);
      if (Array.isArray(providerData?.providers)) {
        setProviders(providerData.providers);
      }
      if (providerData?.default_provider) {
        setSelectedProvider((prev) =>
          providerData.providers?.some((p) => p.id === prev) ? prev : providerData.default_provider
        );
      }
    } catch {
      setBackendStatus('offline');
    }
  }, []);

  // Clear any stale "not_configured" error once the selected provider reports configured: true
  useEffect(() => {
    const activeMeta = providers.find((p) => p.id === selectedProvider);
    if (activeMeta?.configured) {
      setAiError((prev) => (prev?.errorType === 'not_configured' ? null : prev));
    }
  }, [providers, selectedProvider]);

  useEffect(() => {
    loadBackendStatus();
    loadLibrary();
  }, [loadBackendStatus, loadLibrary]);

  const handleCleanedTextChange = useCallback((text) => {
    setCleanedText(text);
    setAiResult(null);
    setAiError(null);
  }, []);

  const handleRunAi = useCallback(async (overrideText) => {
    setAiError(null);
    setAiResult(null);

    const textToProcess = typeof overrideText === 'string' ? overrideText : cleanedText;
    if (!textToProcess || !textToProcess.trim()) {
      setAiError({
        errorType: 'empty_input',
        message: 'Clean the OCR text first before running AI Processing.',
        requiredEnv: [],
      });
      setResultTab('extracted');
      return;
    }

    setResultTab('extracted');
    setIsGeneratingAi(true);
    try {
      const result = await processWithAiApi(textToProcess, selectedProvider);
      setAiResult(result);
      setResultTab('extracted');
      setBackendStatus('online');
    } catch (err) {
      setAiError({
        errorType: err.errorType || 'api_error',
        message: err.message || 'Failed to process cleaned text with AI.',
        requiredEnv: err.requiredEnv || [],
      });
      setResultTab('extracted');
    } finally {
      setIsGeneratingAi(false);
    }
  }, [cleanedText, selectedProvider]);

  const handleProviderChange = useCallback((providerId) => {
    setSelectedProvider(providerId);
    setAiError(null);
  }, []);

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand-group">
          <div className="brand-icon" aria-hidden="true">
            <FileSearch size={22} />
          </div>
          <div>
            <h1 className="brand-title">OCR Deed Processing</h1>
            <p className="brand-subtitle">
              Dataset-based cleaning and Gemini AI extraction — displayed as readable plain text
              only.
            </p>
          </div>
        </div>

        <div className="header-controls">
          <div className="segmented" role="tablist" aria-label="Application view">
            <button
              type="button"
              role="tab"
              aria-selected={activeView === 'analyzer'}
              className={activeView === 'analyzer' ? 'active' : ''}
              onClick={() => setActiveView('analyzer')}
            >
              Analyzer
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeView === 'library'}
              className={activeView === 'library' ? 'active' : ''}
              onClick={() => {
                setActiveView('library');
                loadLibrary();
              }}
            >
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <FolderOpen size={13} />
                Doc Library ({libraryDocs.length})
              </span>
            </button>
          </div>
          {datasetInfo && (
            <div className="status-pill" title={datasetInfo.path}>
              <Database size={13} />
              Dataset v{datasetInfo.version}
            </div>
          )}
          <div className={`status-pill ${backendStatus}`}>
            <span className="status-dot" />
            {backendStatus === 'online' && 'FastAPI Connected'}
            {backendStatus === 'offline' && 'Backend Offline'}
            {backendStatus === 'checking' && 'Connecting...'}
          </div>
        </div>
      </header>

      <div className="principle-banner">
        <ShieldCheck size={16} style={{ flexShrink: 0 }} />
        <span>
          <strong>Plain Text Output:</strong> OCR text is cleaned via{' '}
          <code>backend/data/unwanted_keywords.json</code>. Gemini AI generates and validates
          structured JSON internally on the backend, then converts it into readable plain text with
          no raw JSON shown.
        </span>
      </div>

      {activeView === 'library' && (
        <DocLibrarySection
          documents={libraryDocs}
          isLoading={isLoadingLibrary}
          error={libraryError}
          lastBatchInfo={lastLibraryBatch}
          onRefresh={loadLibrary}
          onBackToAnalyzer={() => setActiveView('analyzer')}
          onDocumentDeleted={(id) =>
            setLibraryDocs((prev) => prev.filter((item) => item.id !== id))
          }
        />
      )}

      <div style={{ display: activeView === 'analyzer' ? 'block' : 'none' }}>
        <StepIndicator
          hasRawText={hasRawText}
          hasCleanedText={cleanedText.trim().length > 0}
          isCleaning={isCleaning}
          isGeneratingAi={isGeneratingAi}
          hasReadableOutput={Boolean(aiResult?.readable_text || aiResult?.document_recommendation)}
        />

        {backendStatus === 'offline' && (
          <div className="alert alert-warning" role="alert">
            <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} />
            <div className="alert-content">
              <div className="alert-title">Backend server is not reachable</div>
              <div>
                Start the FastAPI server (<code>uvicorn app:app --reload</code> inside <code>backend/</code>) and
                click Retry.
              </div>
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={loadBackendStatus}>
              Retry
            </button>
          </div>
        )}

        <OcrTextCleaner
          onRawTextChange={(text) => {
            setRawText(text);
            setHasRawText(text.trim().length > 0);
          }}
          onCleanedText={handleCleanedTextChange}
          onCleaningStateChange={setIsCleaning}
          onBackendOnline={() => setBackendStatus('online')}
          providers={providers}
          selectedProvider={selectedProvider}
          onProviderChange={handleProviderChange}
          onRefreshProviders={loadBackendStatus}
          aiResult={aiResult}
          aiError={aiError}
          isGeneratingAi={isGeneratingAi}
          onRunAi={handleRunAi}
          resultTab={resultTab}
          onResultTabChange={setResultTab}
          onPdfAnalysisResult={(info) => {
            setAutoPdfResult(info);
            if (info) handleLibrarySaved(info);
          }}
        />

        {/* Additive feature: AI Document Understanding & Supporting Document Recommendations */}
        <DocumentAnalysisSection
          rawText={rawText}
          cleanedText={cleanedText}
          providers={providers}
          selectedProvider={selectedProvider}
          onProviderChange={handleProviderChange}
        />

        {/* Additive feature: Multi-Document PDF & Image Upload with Auto Boundary Detection */}
        <MultiDocUploadSection
          providers={providers}
          selectedProvider={selectedProvider}
          onProviderChange={handleProviderChange}
          externalResult={autoPdfResult}
          onLibrarySaved={handleLibrarySaved}
        />
      </div>
    </div>
  );
}
