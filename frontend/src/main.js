// Ponto de entrada: roteador por hash (#/caminho?query).
import { api } from './api.js';
import home from './views/home.js';
import areas from './views/areas.js';
import calendar from './views/calendar.js';
import terms from './views/terms.js';
import confirm from './views/confirm.js';
import myReservations from './views/my-reservations.js';
import reservationDetail from './views/reservation-detail.js';
import notifications from './views/notifications.js';
import profile from './views/profile.js';
import adminAreas from './views/admin-areas.js';
import adminEditArea from './views/admin-edit-area.js';

const ROUTES = [
  [/^\/$/, home],
  [/^\/areas$/, areas],
  [/^\/reservar\/([\w-]+)$/, calendar],
  [/^\/reservar\/([\w-]+)\/regras$/, terms],
  [/^\/confirmar$/, confirm],
  [/^\/reservas$/, myReservations],
  [/^\/reservas\/([\w-]+)$/, reservationDetail],
  [/^\/notificacoes$/, notifications],
  [/^\/perfil$/, profile],
  [/^\/admin\/areas$/, adminAreas],
  [/^\/admin\/areas\/([\w-]+)$/, adminEditArea],
];

const root = document.getElementById('app');

function parseHash() {
  const hash = location.hash.replace(/^#/, '') || '/';
  const [path, qs = ''] = hash.split('?');
  return { path: path || '/', query: Object.fromEntries(new URLSearchParams(qs)) };
}

function route() {
  const { path, query } = parseHash();
  for (const [pattern, view] of ROUTES) {
    const match = path.match(pattern);
    if (match) {
      view(root, { params: match.slice(1), query });
      return;
    }
  }
  location.replace('#/');
}

// O fuso do condomínio vale para todas as datas (api.condominium() o registra em format.js).
api.condominium().catch(() => {});

window.addEventListener('hashchange', route);
route();
