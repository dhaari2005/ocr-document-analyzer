import { useEffect, useState } from 'react';
import { AlertCircle } from 'lucide-react';
import { cleanOcrTextApi } from '../services/api.js';
import { SAMPLE_GIFT_DEED, SAMPLE_SALE_DEED } from '../utils/sampleDeed.js';
import RawTextInput from './RawTextInput.jsx';
import CleanedTextPreview from './CleanedTextPreview.jsx';

const DEFAULT_OPTIONS = {
  use_keyword_dataset: true,
  remove_unwanted_hindi: true,
  hindi_mode: 'smart',
  remove_transaction_notes: true,
  remove_unnecessary_headers_footers: true,
  remove_repeated_headers_footers: true,
  keep_first_header_occurrence: true,
  min_header_footer_repeats: 2,
  remove_page_numbers: true,
  remove_noise_symbols: true,
  remove_duplicates: true,
  normalize_formatting: true,
  fix_hyphenated_line_breaks: true,
};

/**
 * OCR Dataset-Based Cleaning + unified plain-text output card hosting:
 *   - "Cleaned Text" tab (dataset-cleaned plain text, editable)
 *   - "Extracted Text" tab (readable plain text formatted from Gemini's internal JSON)
 */
export default function OcrTextCleaner({
  initialRawText = '',
  apiBaseUrl = '',
  onRawTextChange,
  onCleanedText,
  onCleaningStateChange,
  onBackendOnline,
  providers = [],
  selectedProvider,
  onProviderChange,
  onRefreshProviders,
  aiResult,
  aiError,
  isGeneratingAi,
  onRunAi,
  resultTab,
  onResultTabChange,
  onPdfAnalysisResult,
}) {
  const [rawText, setRawText] = useState(initialRawText);
  const [options, setOptions] = useState(DEFAULT_OPTIONS);

  const [cleanedText, setCleanedText] = useState('');
  const [autoCleanedText, setAutoCleanedText] = useState(null);
  const [cleaningStats, setCleaningStats] = useState(null);
  const [validation, setValidation] = useState(null);

  const [isCleaning, setIsCleaning] = useState(false);
  const [cleanError, setCleanError] = useState(null);
  const [pdfInfo, setPdfInfo] = useState(null);

  useEffect(() => {
    if (initialRawText) {
      setRawText(initialRawText);
    }
  }, [initialRawText]);

  const updateRawText = (next) => {
    setRawText(next);
    if (typeof onRawTextChange === 'function') {
      onRawTextChange(next);
    }
  };

  const setCleaning = (value) => {
    setIsCleaning(value);
    if (typeof onCleaningStateChange === 'function') {
      onCleaningStateChange(value);
    }
  };

  const handleClean = async () => {
    setCleanError(null);

    if (!rawText.trim()) {
      setCleanError('Please enter or upload plain OCR text before cleaning.');
      return;
    }

    setCleaning(true);
    try {
      const result = await cleanOcrTextApi(rawText, options, apiBaseUrl);
      setCleanedText(result.cleaned_text);
      setAutoCleanedText(result.cleaned_text);
      setCleaningStats(result.stats);
      setValidation(result.validation || null);
      if (typeof onResultTabChange === 'function') {
        onResultTabChange('cleaned');
      }
      if (typeof onBackendOnline === 'function') {
        onBackendOnline();
      }
      if (typeof onCleanedText === 'function') {
        onCleanedText(result.cleaned_text, result.stats);
      }
      // Only run single-text AI extraction automatically if we don't already have per-document PDF results
      if (pdfInfo && !pdfInfo.documents?.length && typeof onRunAi === 'function' && result.cleaned_text?.trim()) {
        onRunAi(result.cleaned_text);
      }
    } catch (err) {
      setCleanError(err.message || 'Failed to clean OCR text.');
    } finally {
      setCleaning(false);
    }
  };

  const handleCleanedTextChange = (nextText) => {
    setCleanedText(nextText);
    if (typeof onCleanedText === 'function') {
      onCleanedText(nextText, cleaningStats);
    }
  };

  const handleLoadSaleSample = () => {
    setPdfInfo(null);
    onPdfAnalysisResult?.(null);
    updateRawText(SAMPLE_SALE_DEED);
    setCleanError(null);
  };

  const handleLoadGiftSample = () => {
    setPdfInfo(null);
    onPdfAnalysisResult?.(null);
    updateRawText(SAMPLE_GIFT_DEED);
    setCleanError(null);
  };

  const handleClear = () => {
    setPdfInfo(null);
    onPdfAnalysisResult?.(null);
    updateRawText('');
    setCleanedText('');
    setAutoCleanedText(null);
    setCleaningStats(null);
    setValidation(null);
    setCleanError(null);
    if (typeof onResultTabChange === 'function') {
      onResultTabChange('cleaned');
    }
    if (typeof onCleanedText === 'function') {
      onCleanedText('', null);
    }
  };

  const handleResetCleaned = () => {
    if (autoCleanedText !== null) {
      setCleanedText(autoCleanedText);
      if (typeof onCleanedText === 'function') {
        onCleanedText(autoCleanedText, cleaningStats);
      }
    }
  };

  const hasCleanedSection = cleaningStats !== null || cleanedText.length > 0;

  return (
    <div className="stage-block">
      {cleanError && (
        <div className="alert alert-error" role="alert">
          <AlertCircle size={18} style={{ flexShrink: 0, marginTop: 1 }} />
          <div className="alert-content">
            <div className="alert-title">Cleaning Error</div>
            <div>{cleanError}</div>
          </div>
        </div>
      )}

      <RawTextInput
        rawText={rawText}
        onRawTextChange={updateRawText}
        options={options}
        onOptionsChange={setOptions}
        onClean={handleClean}
        onLoadSaleSample={handleLoadSaleSample}
        onLoadGiftSample={handleLoadGiftSample}
        onClear={handleClear}
        isCleaning={isCleaning}
        selectedProvider={selectedProvider}
        apiBaseUrl={apiBaseUrl}
        pdfInfo={pdfInfo}
        onPdfExtracted={(info) => {
          setPdfInfo(info);
          setCleanError(null);
          if (info?.documents?.length) {
            onPdfAnalysisResult?.(info);
            setTimeout(() => {
              document
                .getElementById('multi-doc-results')
                ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }, 150);
          } else {
            onPdfAnalysisResult?.(null);
          }
        }}
      />

      {hasCleanedSection && (
        <CleanedTextPreview
          rawText={rawText}
          cleanedText={cleanedText}
          autoCleanedText={autoCleanedText}
          stats={cleaningStats}
          validation={validation}
          onCleanedTextChange={handleCleanedTextChange}
          onResetCleaned={handleResetCleaned}
          providers={providers}
          selectedProvider={selectedProvider}
          onProviderChange={onProviderChange}
          onRefreshProviders={onRefreshProviders}
          aiResult={aiResult}
          aiError={aiError}
          isGeneratingAi={isGeneratingAi}
          onRunAi={onRunAi}
          activeTab={resultTab}
          onTabChange={onResultTabChange}
        />
      )}
    </div>
  );
}
