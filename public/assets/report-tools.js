// SHERLOCK workspace compatibility module.
// Report / Explorer / CTA behavior now lives in cta-rescue.js.
// This file intentionally performs no MutationObserver work.

function normalizeNavLabelsOnce() {
  document.querySelectorAll('.investigation-nav__item[data-nav="pocket-watch"]').forEach((item) => {
    if (item.textContent !== 'EXPLORER') item.textContent = 'EXPLORER';
  });
  document.querySelectorAll('.investigation-nav__item[data-nav="chambers"]').forEach((item) => {
    if (item.textContent !== 'REPORTS') item.textContent = 'REPORTS';
  });
}

document.addEventListener('DOMContentLoaded', normalizeNavLabelsOnce);
document.addEventListener('click', () => setTimeout(normalizeNavLabelsOnce, 0), true);
normalizeNavLabelsOnce();
