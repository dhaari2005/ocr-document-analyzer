/**
 * API client for the Flask OCR Deed Processing backend.
 * Backend internally generates and validates Gemini JSON, then converts it
 * into human-readable plain text before returning it to this UI.
 */

export class ApiError extends Error {
  constructor(
    message,
    { status = 0, errorType = 'api_error', requiredEnv = [] } = {}
  ) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.errorType = errorType;
    this.requiredEnv = requiredEnv;
  }
}

async function requestJson(url, options = {}) {
  let response;
  try {
    response = await fetch(url, {
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
      ...options,
    });
  } catch {
    throw new ApiError(
      'Unable to reach the Flask backend server. Make sure it is running on http://127.0.0.1:5000.',
      { errorType: 'network_error' }
    );
  }

  let data = null;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      throw new ApiError(`Unexpected non-JSON server response (HTTP ${response.status}).`, {
        status: response.status,
        errorType: 'invalid_server_response',
      });
    }
  }

  if (!response.ok) {
    throw new ApiError(data?.error || `Request failed with HTTP ${response.status}.`, {
      status: response.status,
      errorType: data?.error_type || 'api_error',
      requiredEnv: Array.isArray(data?.required_env) ? data.required_env : [],
    });
  }

  return data;
}

export function fetchHealth(baseUrl = '') {
  return requestJson(`${baseUrl}/api/health`);
}

export function fetchDatasetSummary(baseUrl = '') {
  return requestJson(`${baseUrl}/api/dataset`);
}

export function fetchAiProviders(baseUrl = '') {
  return requestJson(`${baseUrl}/api/ai/providers`);
}

export function cleanOcrTextApi(rawText, options, baseUrl = '') {
  return requestJson(`${baseUrl}/api/clean`, {
    method: 'POST',
    body: JSON.stringify({ raw_text: rawText, options }),
  });
}

/**
 * Sends cleaned plain text to the backend Gemini AI endpoint.
 * The backend generates & validates JSON internally and returns `readable_text`.
 */
export function processWithAiApi(cleanedText, provider, baseUrl = '') {
  return requestJson(`${baseUrl}/api/ai/extract-json`, {
    method: 'POST',
    body: JSON.stringify({
      cleaned_text: cleanedText,
      provider: provider || undefined,
    }),
  });
}

/**
 * Sends complete extracted (or cleaned) document text to the backend analyzer.
 * Reuses the existing Gemini provider and returns human-readable analysis +
 * Required / Recommended / Optional supporting document recommendations.
 */
export function analyzeDocumentApi(text, provider, baseUrl = '') {
  return requestJson(`${baseUrl}/api/ai/analyze`, {
    method: 'POST',
    body: JSON.stringify({
      text,
      provider: provider || undefined,
    }),
  });
}

/* ------------------------------------------------------------------
 * Additive: Multi-Document PDF & Image Upload API Helpers
 * ------------------------------------------------------------------ */

async function requestMultipart(url, formData) {
  let response;
  try {
    response = await fetch(url, {
      method: 'POST',
      body: formData,
    });
  } catch {
    throw new ApiError(
      'Unable to reach the Flask backend server. Make sure it is running on http://127.0.0.1:5000.',
      { errorType: 'network_error' }
    );
  }

  let data = null;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      throw new ApiError(`Unexpected non-JSON server response (HTTP ${response.status}).`, {
        status: response.status,
        errorType: 'invalid_server_response',
      });
    }
  }

  if (!response.ok) {
    throw new ApiError(data?.error || `Request failed with HTTP ${response.status}.`, {
      status: response.status,
      errorType: data?.error_type || 'api_error',
      requiredEnv: Array.isArray(data?.required_env) ? data.required_env : [],
    });
  }

  return data;
}

export function fetchUploadCapabilities(baseUrl = '') {
  return requestJson(`${baseUrl}/api/upload/capabilities`);
}

export function extractPdfTextApi(file, { provider, password } = {}, baseUrl = '') {
  const formData = new FormData();
  formData.append('file', file);
  if (provider) formData.append('provider', provider);
  if (password) formData.append('password', password);
  return requestMultipart(`${baseUrl}/api/pdf/extract-text`, formData);
}

export function inspectPdfApi(file, { provider, password } = {}, baseUrl = '') {
  const formData = new FormData();
  formData.append('file', file);
  if (provider) formData.append('provider', provider);
  if (password) formData.append('password', password);
  return requestMultipart(`${baseUrl}/api/pdf/inspect`, formData);
}

export function analyzePdfApi(
  file,
  { provider, password, segments, cleanText = true } = {},
  baseUrl = ''
) {
  const formData = new FormData();
  formData.append('file', file);
  if (provider) formData.append('provider', provider);
  if (password) formData.append('password', password);
  formData.append('clean_text', cleanText ? 'true' : 'false');
  if (Array.isArray(segments) && segments.length > 0) {
    formData.append('segments', JSON.stringify(segments));
  }
  return requestMultipart(`${baseUrl}/api/pdf/analyze`, formData);
}

export function reanalyzePdfBoundariesApi(
  { pages, segments, filename, provider, cleanText = true },
  baseUrl = ''
) {
  return requestJson(`${baseUrl}/api/pdf/reanalyze-boundaries`, {
    method: 'POST',
    body: JSON.stringify({
      pages,
      segments,
      filename,
      provider: provider || undefined,
      clean_text: cleanText,
    }),
  });
}

export function analyzeImageApi(file, { provider, cleanText = true } = {}, baseUrl = '') {
  const formData = new FormData();
  formData.append('file', file);
  if (provider) formData.append('provider', provider);
  formData.append('clean_text', cleanText ? 'true' : 'false');
  return requestMultipart(`${baseUrl}/api/image/analyze`, formData);
}

/* ------------------------------------------------------------------
 * Additive: Doc Library API Helpers (individual generated PDFs)
 * ------------------------------------------------------------------ */

export function fetchLibraryDocumentsApi({ search, sourceSha256 } = {}, baseUrl = '') {
  const params = new URLSearchParams();
  if (search && search.trim()) params.set('search', search.trim());
  if (sourceSha256) params.set('source_sha256', sourceSha256);
  const qs = params.toString();
  return requestJson(`${baseUrl}/api/library/documents${qs ? `?${qs}` : ''}`);
}

export function deleteLibraryDocumentApi(docId, baseUrl = '') {
  return requestJson(`${baseUrl}/api/library/documents/${encodeURIComponent(docId)}`, {
    method: 'DELETE',
  });
}

export function getLibraryFileUrl(docId, download = false, baseUrl = '') {
  return `${baseUrl}/api/library/documents/${encodeURIComponent(docId)}/file${
    download ? '?download=1' : ''
  }`;
}

export function getLibraryOriginalFileUrl(sha256, download = false, baseUrl = '') {
  return `${baseUrl}/api/library/originals/${encodeURIComponent(sha256)}/file${
    download ? '?download=1' : ''
  }`;
}

/**
 * Exports the exact already-displayed processed document results into ONE PDF download.
 * Never sends raw OCR text or triggers new AI calls.
 */
export async function exportResultsPdfApi(
  { filename, documents, saveToLibrary = false },
  baseUrl = ''
) {
  // Send ONLY the fields displayed in the existing final result cards
  const sanitizedDocs = (documents || []).map((doc) => ({
    document_index: doc.document_index,
    detected_document_type: doc.detected_document_type,
    page_range_label: doc.page_range_label,
    page_count: doc.page_count,
    status: doc.status,
    error: doc.error,
    warnings: doc.warnings,
    boundary_uncertain: doc.boundary_uncertain,
    boundary_reason: doc.boundary_reason,
    schema_validation: doc.schema_validation?.matched_schema
      ? { matched_schema: doc.schema_validation.matched_schema }
      : null,
    deed_readable_text: doc.deed_readable_text,
    missing_or_unreadable_fields: doc.missing_or_unreadable_fields,
    analysis: doc.analysis
      ? {
          detected_document_type: doc.analysis.detected_document_type,
          document_purpose: doc.analysis.document_purpose,
          complete_text_analysis: doc.analysis.complete_text_analysis,
          key_information: doc.analysis.key_information,
          required_supporting_documents: doc.analysis.required_supporting_documents,
          recommended_supporting_documents: doc.analysis.recommended_supporting_documents,
          optional_supporting_documents: doc.analysis.optional_supporting_documents,
        }
      : null,
  }));

  if (saveToLibrary) {
    return requestJson(`${baseUrl}/api/export/results-pdf`, {
      method: 'POST',
      body: JSON.stringify({
        filename,
        documents: sanitizedDocs,
        save_to_library: true,
      }),
    });
  }

  let response;
  try {
    response = await fetch(`${baseUrl}/api/export/results-pdf`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filename, documents: sanitizedDocs }),
    });
  } catch {
    throw new ApiError(
      'Unable to reach the Flask backend server. Make sure it is running on http://127.0.0.1:5000.',
      { errorType: 'network_error' }
    );
  }

  if (!response.ok) {
    let message = `Failed to export PDF (HTTP ${response.status}).`;
    try {
      const errData = await response.json();
      if (errData?.error) message = errData.error;
    } catch {
      // ignore non-JSON error
    }
    throw new ApiError(message, { status: response.status, errorType: 'export_pdf_error' });
  }

  return response.blob();
}
