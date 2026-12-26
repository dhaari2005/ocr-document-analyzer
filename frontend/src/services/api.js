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
