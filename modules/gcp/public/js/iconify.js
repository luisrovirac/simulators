// Convierte <span class="ms">nombre</span> en el SVG local de Iconsax (sin internet).
// Un MutationObserver procesa también lo que se renderiza después, y si el texto de un
// ícono cambia (p. ej. chevron_right → expand_more) se vuelve a dibujar.
import { ICONS } from './icons.js';

const FALLBACK = 'info';
const svg = (inner, cls) => `<svg class="${cls}" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">${inner}</svg>`;

function draw(el) {
  const name = el.textContent.trim();
  if (!name) return; // ya dibujado (solo contiene el SVG)
  const [lin, bold] = ICONS[name] || ICONS[FALLBACK];
  el.dataset.icon = name;
  el.innerHTML = svg(lin, bold ? 'il hb' : 'il') + (bold ? svg(bold, 'ib') : '');
}

export function iconify(root = document.body) {
  if (root.nodeType !== 1) return;
  if (root.classList.contains('ms')) draw(root);
  for (const el of root.querySelectorAll('.ms')) draw(el);
}

export function startIcons() {
  iconify(document.body);
  new MutationObserver((muts) => {
    for (const m of muts) {
      const tg = m.target.nodeType === 1 ? m.target : m.target.parentElement;
      if (tg?.classList?.contains('ms')) { draw(tg); continue; }
      for (const n of m.addedNodes) iconify(n);
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true });
}

// textContent de un ícono ya dibujado devuelve '' — para leer su nombre usa iconName(el)
export const iconName = (el) => el?.dataset.icon || el?.textContent.trim() || '';
