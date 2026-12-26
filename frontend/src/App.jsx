import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Database, FileSearch, ShieldCheck } from 'lucide-react';
import {
  fetchAiProviders,
  fetchDatasetSummary,
  fetchHealth,
  processWithAiApi,
} from './services/api.js';
import StepIndicator from './components/StepIndicator.jsx';
import OcrTextCleaner from './components/OcrTextCleaner.jsx';
import DocumentAnalysisSection from './components/DocumentAnalysisSection.jsx';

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

  useEffect(() => {
    loadBackendStatus();
  }, [loadBackendStatus]);

  const handleCleanedTextChange = useCallback((text) => {
    setCleanedText(text);
    setAiResult(null);
    setAiError(null);
  }, []);

  const handleRunAi = useCallback(async () => {
    setAiError(null);
    setAiResult(null);

    if (!cleanedText || !cleanedText.trim()) {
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
      const result = await processWithAiApi(cleanedText, selectedProvider);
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
          {datasetInfo && (
            <div className="status-pill" title={datasetInfo.path}>
              <Database size={13} />
              Dataset v{datasetInfo.version}
            </div>
          )}
          <div className={`status-pill ${backendStatus}`}>
            <span className="status-dot" />
            {backendStatus === 'online' && 'Flask API Connected'}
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
              Start the Flask API (<code>python app.py</code> inside <code>backend/</code>) and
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
      />

      {/* Additive feature: AI Document Understanding & Supporting Document Recommendations */}
      <DocumentAnalysisSection
        rawText={rawText}
        cleanedText={cleanedText}
        providers={providers}
        selectedProvider={selectedProvider}
        onProviderChange={handleProviderChange}
      />
    </div>
  );
}
