// Small DOM helpers shared by the interface modules.

/** Element by id. */
export const $ = (id) => document.getElementById(id);

/** Escape text for use inside HTML, including attribute values. */
export const esc = (text) => String(text).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

/** Markup for an icon from the sprite at the top of index.html. */
export const icon = (name) => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`;

/** Set an element's text only when it differs, so unchanged frames cost no layout. */
export function setText(el, text) {
  if (el.textContent !== text) el.textContent = text;
}
