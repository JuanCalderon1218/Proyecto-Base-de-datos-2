'use strict';

const DEFAULT_URL = 'https://detector-anomalias-nosql.onrender.com';
const VERSION = require('../package.json').version;
// El servidor usa esta cabecera para anotar en la bitácora que la acción vino de VS Code.
const CLIENT_HEADER = `vscode-extension/${VERSION}`;
const STATUS_LABELS = {pending:'Pendiente', reviewed:'Revisada', resolved:'Resuelta'};
const SOURCE_LABELS = {web:'Web', vscode:'VS Code'};
// Editores basados en VS Code a los que el servidor puede devolver el inicio con Google.
const EDITOR_SCHEMES = ['vscode', 'vscode-insiders', 'vscodium', 'cursor', 'windsurf'];
const SEVERITY_RANK = {low:1, medium:2, high:3, critical:4};
// «-» es como el servidor llama a los eventos sin base registrada (simulador y eventos antiguos).
const NO_DATABASE = '-';
const MAX_COMMAND_LENGTH = 20000;

class ApiError extends Error {
  constructor(message, status, code) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

// Nombre de base válido para los filtros: el mismo patrón que acepta el servidor.
function validateDatabaseName(name) {
  const value = String(name ?? '').trim();
  if (value === NO_DATABASE) return value;
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(value)) throw new Error('Nombre de base no válido.');
  return value;
}

function databaseLabel(name) {
  return !name || name === NO_DATABASE ? '—' : String(name);
}

// Construye una ruta con parámetros codificados; se omiten los vacíos.
function withQuery(route, params={}) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') query.set(key, String(value));
  }
  const text = query.toString();
  return text ? `${route}?${text}` : route;
}

function severityRank(severity) {
  return SEVERITY_RANK[String(severity || '').toLowerCase()] || 0;
}

// Segundos entre actualizaciones automáticas: 0 las apaga; el resto queda entre 30 s y 1 h.
function autoRefreshMs(seconds) {
  const n = Number(seconds);
  if (!Number.isFinite(n) || n <= 0) return 0;
  return Math.round(Math.min(Math.max(n, 30), 3600) * 1000);
}

// Alertas pendientes nuevas que merecen aviso: no vistas antes y con severidad suficiente.
function alertsToNotify(alerts, seen, minSeverity) {
  const min = severityRank(minSeverity) || SEVERITY_RANK.high;
  return (Array.isArray(alerts) ? alerts : []).filter(a => a && a.alert_id && !seen.has(a.alert_id)
    && (a.status || 'pending') === 'pending' && severityRank(a.severity) >= min);
}

// Toma la consulta del editor: lo seleccionado o, si no hay selección, el bloque donde está el cursor.
function extractCommand(text, cursorLine=0) {
  const lines = String(text || '').split(/\r?\n/);
  let start = Math.min(Math.max(cursorLine, 0), Math.max(lines.length - 1, 0));
  if (!lines[start] || !lines[start].trim()) return '';
  let end = start;
  while (start > 0 && lines[start - 1].trim()) start--;
  while (end < lines.length - 1 && lines[end + 1].trim()) end++;
  return lines.slice(start, end + 1).join('\n');
}

function validateCommand(text) {
  const clean = String(text || '').split(/\r?\n/).filter(line => !line.trim().startsWith('//')).join('\n').trim();
  if (!clean) throw new Error('Selecciona una consulta, por ejemplo db.pedidos.find({}).');
  if (clean.length > MAX_COMMAND_LENGTH) throw new Error('La consulta es demasiado larga.');
  if (!/^(db\.|show\s+collections\b)/i.test(clean)) throw new Error('Las consultas empiezan con db., por ejemplo db.pedidos.find({}).');
  return clean;
}

function normalizeBaseUrl(raw) {
  let url;
  try { url = new URL(String(raw || '').trim()); }
  catch { throw new Error('La URL de FastAPI no es válida.'); }
  const isLocal = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if (!(url.protocol === 'https:' || (url.protocol === 'http:' && isLocal))) {
    throw new Error('Usa HTTPS; HTTP solo está permitido en localhost.');
  }
  if (url.username || url.password || url.search || url.hash) {
    throw new Error('La URL no puede incluir credenciales, parámetros ni fragmentos.');
  }
  if (url.pathname !== '/' && url.pathname !== '') {
    throw new Error('Utiliza la URL base de FastAPI, sin /docs, /events ni otras rutas.');
  }
  return url.origin;
}

function validateEvent(candidate) {
  const event = {
    user_id: String(candidate?.user_id || '').trim(),
    operation: String(candidate?.operation || '').toUpperCase().trim(),
    collection: String(candidate?.collection || '').trim(),
    records_affected: Number(candidate?.records_affected),
    success: candidate?.success === true || candidate?.success === 'true'
  };
  if (!event.user_id || event.user_id.length > 80) throw new Error('El usuario debe tener entre 1 y 80 caracteres.');
  if (!['READ', 'INSERT', 'UPDATE', 'DELETE'].includes(event.operation)) throw new Error('Operación no válida.');
  if (!event.collection || event.collection.length > 80) throw new Error('La colección debe tener entre 1 y 80 caracteres.');
  if (!Number.isSafeInteger(event.records_affected) || event.records_affected < 0 || event.records_affected > 1000000) {
    throw new Error('records_affected debe ser un entero entre 0 y 1 000 000.');
  }
  if (candidate?.timestamp) {
    const timestamp = String(candidate.timestamp).trim();
    if (!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(timestamp) || Number.isNaN(Date.parse(timestamp))) {
      throw new Error('La fecha debe ser ISO 8601 con zona horaria, por ejemplo 2026-11-27T02:30:00-05:00.');
    }
    event.timestamp = timestamp;
  }
  return event;
}

function preset(kind) {
  const base = { user_id: 'vscode_demo', collection: 'pruebas_vscode', success: true };
  if (kind === 'normal') return {...base, operation:'READ', records_affected:3};
  if (kind === 'mass-update') return {...base, operation:'UPDATE', records_affected:550};
  if (kind === 'high-delete') return {...base, operation:'DELETE', records_affected:550};
  if (kind === 'critical-delete') return {...base, operation:'DELETE', records_affected:1500};
  if (kind === 'unusual-hour') {
    const nowPeru = new Date(Date.now() - 5 * 3600 * 1000);
    const localDay = nowPeru.toISOString().slice(0,10);
    return {...base, operation:'UPDATE', records_affected:25, timestamp:`${localDay}T02:30:00-05:00`};
  }
  throw new Error('Escenario no reconocido.');
}

function formatDetail(detail) {
  if (typeof detail === 'string') return detail.slice(0,250);
  if (Array.isArray(detail)) return 'Verifica los datos enviados.';
  if (detail && typeof detail.message === 'string') return detail.message.slice(0,250);
  return 'Error de la API.';
}

function validateJustification(text) {
  const clean = String(text || '').split(/\s+/).filter(Boolean).join(' ');
  if (clean.length < 5) throw new Error('La justificación debe tener al menos 5 caracteres.');
  if (clean.length > 500) throw new Error('La justificación no puede superar 500 caracteres.');
  return clean;
}

function statusText(status, source) {
  const label = STATUS_LABELS[status] || status || '—';
  return status && status !== 'pending' && SOURCE_LABELS[source] ? `${label} · ${SOURCE_LABELS[source]}` : label;
}

async function apiRequest(baseUrl, route, {method='GET', headers={}, body, timeout=16000, fetchImpl=globalThis.fetch}={}) {
  const base = normalizeBaseUrl(baseUrl);
  if (!/^\/[a-z0-9/?=&_.%~+-]+$/i.test(route) || route.startsWith('//')) throw new Error('Ruta no permitida.');
  const endpoint = base + route;
  let response;
  try {
    response = await fetchImpl(endpoint, {
      method, headers: {Accept:'application/json', 'X-Client':CLIENT_HEADER, ...headers},
      body: body === undefined ? undefined : (typeof body === 'string' ? body : JSON.stringify(body)),
      signal: AbortSignal.timeout(timeout),
      redirect: 'error'
    });
  } catch (error) {
    if (error?.name === 'TimeoutError') throw new Error('La API no respondió a tiempo. Render Free puede estar iniciándose; vuelve a intentar.');
    throw new Error('No se pudo conectar con FastAPI. Revisa la URL y tu conexión.');
  }
  const raw = await response.text();
  let data;
  try { data = raw ? JSON.parse(raw) : {}; } catch { data = {}; }
  if (!response.ok) {
    const code = data?.detail && typeof data.detail === 'object' && !Array.isArray(data.detail) ? data.detail.code : undefined;
    if (code === 'account_disabled') {
      throw new ApiError('Tu cuenta está desactivada. Un administrador debe reactivarla; puedes pedirlo desde la web.', 403, code);
    }
    if (code === 'confirm_required') {
      throw new ApiError(formatDetail(data.detail), 409, code);
    }
    const reason = response.status === 401
      ? 'Credenciales inválidas o sesión vencida. Vuelve a iniciar sesión o revisa la API Key.'
      : formatDetail(data?.detail);
    throw new ApiError(`HTTP ${response.status}: ${reason}`, response.status, code);
  }
  return data;
}

module.exports = {
  DEFAULT_URL, CLIENT_HEADER, STATUS_LABELS, EDITOR_SCHEMES, NO_DATABASE, ApiError,
  normalizeBaseUrl, validateEvent, validateJustification, statusText, preset, apiRequest,
  validateDatabaseName, databaseLabel, withQuery, severityRank, autoRefreshMs, alertsToNotify,
  extractCommand, validateCommand
};
