// Peças de interface compartilhadas entre as telas.
import { html } from './html.js';
import { icon } from './icons.js';
import { STATUS } from './format.js';
import { settings, updateSettings } from './config.js';

/**
 * Tela com estado local: `paint()` redesenha preservando a rolagem,
 * e `on()` registra cliques por data-action uma única vez.
 */
export function createScreen(root) {
  const el = document.createElement('div');
  el.className = 'screen';
  root.replaceChildren(el);
  const handlers = {};

  el.addEventListener('click', (event) => {
    const target = event.target.closest('[data-action]');
    if (!target || !el.contains(target) || target.disabled) return;
    const fn = handlers[target.dataset.action];
    if (fn) {
      event.preventDefault();
      fn(target.dataset, target, event);
    }
  });

  return {
    el,
    alive: () => el.isConnected,
    on(map) {
      Object.assign(handlers, map);
    },
    paint(markup) {
      if (!el.isConnected) return;
      const scroller = el.querySelector('.content, .result');
      const top = scroller ? scroller.scrollTop : 0;
      const focusedAction = document.activeElement?.closest?.('[data-action]');
      const focusKey = focusedAction && el.contains(focusedAction) ? focusedAction.dataset.focusKey : null;
      el.innerHTML = String(markup);
      const next = el.querySelector('.content, .result');
      if (next) next.scrollTop = top;
      if (focusKey) el.querySelector(`[data-focus-key="${CSS.escape(focusKey)}"]`)?.focus();
    },
  };
}

export function topbar({ back, title, subtitle, right }) {
  return html`
    <header class="topbar">
      ${back ? html`<a class="icon-btn" href="${back}" aria-label="Voltar">${icon('chevron-left', 18, 2)}</a>` : ''}
      <div class="topbar-spacer">
        <h1 class="topbar-title" style="margin:0">${title}</h1>
        ${subtitle ? html`<div class="topbar-sub">${subtitle}</div>` : ''}
      </div>
      ${right || ''}
    </header>`;
}

export function statusTag(status, extraClass = '') {
  const s = STATUS[status] || { label: status, tone: 'neutral' };
  return html`<span class="tag tag--${s.tone} ${extraClass}">${s.label}</span>`;
}

export function loadingView(label = 'Carregando') {
  return html`
    <div class="state" role="status">
      <div class="spinner"></div>
      <div class="state__text">${label}…</div>
    </div>`;
}

export function errorView(error, { back = '#/' } = {}) {
  const offline = error?.code === 'network_error' && !settings().mock;
  return html`
    ${topbar({ back, title: 'Algo deu errado' })}
    <div class="state">
      <div class="result__badge result__badge--error">${icon(offline ? 'wifi' : 'alert', 32)}</div>
      <div class="state__text">${error?.message || 'Erro inesperado.'}</div>
      <div style="width:100%;max-width:300px">
        <button type="button" class="btn btn--primary" data-action="retry">Tentar novamente</button>
        ${offline
          ? html`<button type="button" class="btn btn--ghost" data-action="use-mock">Usar dados de demonstração</button>`
          : html`<a class="btn btn--text" href="#/perfil">Ajustar conexão</a>`}
      </div>
    </div>`;
}

/** Liga os botões padrão da tela de erro. */
export function errorHandlers(retry) {
  return {
    retry,
    'use-mock': () => {
      updateSettings({ mock: true });
      retry();
    },
  };
}

export function tabbar(active) {
  const item = (key, href, label, name) => html`
    <a href="${href}" ${active === key ? html`aria-current="page"` : ''}>${icon(name, 20, 1.9)}<span>${label}</span></a>`;
  return html`
    <nav class="tabbar" aria-label="Navegação principal">
      ${item('home', '#/', 'Início', 'home')}
      ${item('reservas', '#/reservas', 'Reservas', 'calendar')}
      ${html`<button type="button" data-action="soon" data-label="Comunicados">${icon('chat', 20, 1.9)}<span>Comunicados</span></button>`}
      ${item('perfil', '#/perfil', 'Perfil', 'user')}
    </nav>`;
}

export function switchButton({ action, checked, label }) {
  return html`<button type="button" class="switch" role="switch" aria-checked="${checked ? 'true' : 'false'}" aria-label="${label}" data-action="${action}" data-focus-key="${action}"></button>`;
}

let toastTimer;
export function toast(message) {
  const el = document.getElementById('toast');
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.hidden = true;
  }, 2600);
}

export const comingSoon = (d) => toast(`${d.label || 'Este módulo'} chega numa próxima etapa.`);

export const wait = (ms) => new Promise((r) => setTimeout(r, ms));
