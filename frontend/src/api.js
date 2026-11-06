// Cliente da CondoHub API (FastAPI). Contrato: http://localhost:8000/docs
// Erros chegam como {"error": {"code", "message"}}; o `code` decide a tela.

import { onSettingsChange, settings } from './config.js';
import { handleMock } from './mock.js';
import { setTimezone } from './format.js';

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function validationMessage(data) {
  const first = Array.isArray(data?.detail) ? data.detail[0] : null;
  if (!first) return null;
  const field = Array.isArray(first.loc) ? first.loc[first.loc.length - 1] : '';
  return `Dado inválido${field ? ` em "${field}"` : ''}: ${first.msg}`;
}

async function request(method, path, { body, query } = {}) {
  const s = settings();
  const fullPath = `/condominiums/${s.condominiumId}${path}`;

  if (s.mock) return handleMock({ method, path: fullPath, query: query || {}, body, userId: s.userId });

  const url = new URL(s.apiBase.replace(/\/+$/, '') + fullPath);
  for (const [key, value] of Object.entries(query || {})) {
    if (value === undefined || value === null) continue;
    (Array.isArray(value) ? value : [value]).forEach((v) => url.searchParams.append(key, v));
  }

  const headers = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (s.userId) headers['X-User-Id'] = s.userId;

  let res;
  try {
    res = await fetch(url, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  } catch {
    throw new ApiError(0, 'network_error', `Não foi possível conectar à API em ${s.apiBase}`);
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = data?.error;
    throw new ApiError(
      res.status,
      err?.code || (res.status === 422 ? 'validation_error' : 'http_error'),
      err?.message || validationMessage(data) || `A API respondeu com erro ${res.status}`,
    );
  }
  return data;
}

// Cache curto para o que quase não muda durante a navegação.
const cache = new Map();
function cached(key, loader) {
  if (!cache.has(key)) {
    cache.set(key, loader().catch((err) => {
      cache.delete(key);
      throw err;
    }));
  }
  return cache.get(key);
}
export function clearCache() {
  cache.clear();
}
onSettingsChange(clearCache);

export const api = {
  condominium: () => cached('condo', () => request('GET', '').then((c) => {
    setTimezone(c.timezone);
    return c;
  })),
  me: () => cached('me', () => request('GET', '/me')),
  members: () => request('GET', '/members'),
  notifications: (unread = false) => request('GET', '/notifications', { query: { unread } }),
  readNotification: (id) => request('POST', `/notifications/${id}/read`),

  spaces: (active) => request('GET', '/spaces', { query: { active } }),
  space: (id) => request('GET', `/spaces/${id}`),
  createSpace: (data) => request('POST', '/spaces', { body: data }),
  updateSpace: (id, data) => request('PATCH', `/spaces/${id}`, { body: data }),
  availability: (id, month) => request('GET', `/spaces/${id}/availability`, { query: { month } }),
  slots: (id, date) => request('GET', `/spaces/${id}/slots`, { query: { date } }),
  publishRules: (id, data) => request('POST', `/spaces/${id}/rules-documents`, { body: data }),

  reservations: (query) => request('GET', '/reservations', { query }),
  reservation: (id) => request('GET', `/reservations/${id}`),
  createReservation: (data) => request('POST', '/reservations', { body: data }),
  updateReservation: (id, data) => request('PATCH', `/reservations/${id}`, { body: data }),
  cancelReservation: (id, reason) => request('POST', `/reservations/${id}/cancel`, { body: { reason: reason || null } }),
  approveReservation: (id) => request('POST', `/reservations/${id}/approve`),
  rejectReservation: (id, reason) => request('POST', `/reservations/${id}/reject`, { body: { reason } }),

  // manutenção — cadastros
  maintenanceTypes: () => cached('mtypes', () => request('GET', '/maintenance-types', { query: { active: true } })),
  maintenanceLocations: () => cached('mlocs', () => request('GET', '/maintenance-locations', { query: { active: true } })),

  // manutenção — ocorrências
  incidents: (query) => request('GET', '/incidents', { query }),
  incidentsSummary: () => request('GET', '/incidents/summary'),
  incident: (id) => request('GET', `/incidents/${id}`),
  createIncident: (data) => request('POST', '/incidents', { body: data }),
  scheduleIncident: (data) => request('POST', '/incidents/scheduled', { body: data }),
  reviewIncident: (id) => request('POST', `/incidents/${id}/review`),
  approveIncident: (id, data) => request('POST', `/incidents/${id}/approve`, { body: data }),
  rejectIncident: (id, data) => request('POST', `/incidents/${id}/reject`, { body: data }),
  startIncident: (id) => request('POST', `/incidents/${id}/start`, { body: {} }),
  finishIncident: (id, data) => request('POST', `/incidents/${id}/finish`, { body: data }),
  rateIncident: (id, data) => request('POST', `/incidents/${id}/rating`, { body: data }),

  // manutenção — histórico, prestadores e preventivas
  historyGroups: (query) => request('GET', '/maintenance-history/groups', { query }),
  history: (query) => request('GET', '/maintenance-history', { query }),
  providers: (query) => request('GET', '/service-providers', { query }),
  provider: (id) => request('GET', `/service-providers/${id}`),
  createProvider: (data) => request('POST', '/service-providers', { body: data }),
  updateProvider: (id, data) => request('PATCH', `/service-providers/${id}`, { body: data }),
  preventives: () => request('GET', '/preventive-maintenances'),
  createPreventive: (data) => request('POST', '/preventive-maintenances', { body: data }),
  updatePreventive: (id, data) => request('PATCH', `/preventive-maintenances/${id}`, { body: data }),
  maintenanceCalendar: (month) => request('GET', '/maintenance-calendar', { query: { month } }),
  runPreventiveJob: () => request('POST', '/jobs/preventive-maintenance/run'),
};

/** Endereço público de um arquivo (regulamento). Caminhos relativos vêm da API. */
export function fileHref(fileUrl) {
  if (!fileUrl) return '#';
  if (/^https?:\/\//.test(fileUrl)) return fileUrl;
  return settings().apiBase.replace(/\/+$/, '') + fileUrl;
}
