/**
 * Client for the document case workspace.
 */

export class ApiError extends Error {
  constructor(message, { status = 0, errorType = 'api_error' } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.errorType = errorType;
  }
}

const CONNECTION_MESSAGE =
  'Unable to connect right now. Please check your connection and try again.';
const GENERIC_MESSAGE = 'Something went wrong. Please try again.';

const TECH_MARKERS = [
  'fastapi',
  'backend',
  'gemini',
  'api endpoint',
  'http ',
  'env',
  'provider',
  'traceback',
];

function networkError() {
  return new ApiError(CONNECTION_MESSAGE, { errorType: 'network_error' });
}

function friendlyMessage(message, fallback = GENERIC_MESSAGE) {
  const text = typeof message === 'string' ? message.trim() : '';
  if (!text) return fallback;
  const lower = text.toLowerCase();
  if (TECH_MARKERS.some((marker) => lower.includes(marker))) return fallback;
  return text;
}

async function parseResponse(response) {
  let data = null;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      throw new ApiError(
        response.ok
          ? 'The service returned an unexpected response. Please try again.'
          : GENERIC_MESSAGE,
        { status: response.status, errorType: 'invalid_response' }
      );
    }
  }

  if (!response.ok) {
    throw new ApiError(friendlyMessage(data?.error), {
      status: response.status,
      errorType: data?.error_type || 'api_error',
    });
  }

  return data;
}

async function requestJson(url, options = {}) {
  let response;
  try {
    response = await fetch(url, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
    });
  } catch {
    throw networkError();
  }
  return parseResponse(response);
}

export function fetchCasesApi({ search, limit = 50, offset = 0 } = {}, baseUrl = '') {
  const params = new URLSearchParams();
  if (search && search.trim()) params.set('search', search.trim());
  if (limit != null) params.set('limit', String(limit));
  if (offset) params.set('offset', String(offset));
  const qs = params.toString();
  return requestJson(`${baseUrl}/api/cases${qs ? `?${qs}` : ''}`);
}

export function fetchCaseApi(caseId, baseUrl = '') {
  return requestJson(`${baseUrl}/api/cases/${encodeURIComponent(caseId)}`);
}

export function deleteCaseApi(caseId, baseUrl = '') {
  return requestJson(`${baseUrl}/api/cases/${encodeURIComponent(caseId)}`, {
    method: 'DELETE',
  });
}

export async function processCaseFilesApi(files, { caseName, reference } = {}, baseUrl = '') {
  const formData = new FormData();
  for (const file of files || []) {
    formData.append('files', file, file.name);
  }
  if (caseName && caseName.trim()) formData.append('case_name', caseName.trim());
  if (reference && reference.trim()) formData.append('reference', reference.trim());

  let response;
  try {
    response = await fetch(`${baseUrl}/api/cases/process`, {
      method: 'POST',
      body: formData,
    });
  } catch {
    throw networkError();
  }
  return parseResponse(response);
}

export function getCaseJsonUrl(caseId, baseUrl = '') {
  return `${baseUrl}/api/cases/${encodeURIComponent(caseId)}/json`;
}

export function getDocumentJsonUrl(caseId, documentId, baseUrl = '') {
  return `${baseUrl}/api/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(
    documentId
  )}/json`;
}
