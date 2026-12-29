'use strict';

// The radio controls work in CSS alone; storage is optional.
const appearance = document.querySelectorAll('input[name="theme"]');
const preferenceKey = 'romland.appearance';
let saved;
try {
  saved = localStorage.getItem(preferenceKey);
} catch { /* Storage is disabled in some browsers. */ }

for (const radio of appearance) {
  if (radio.id === saved) radio.checked = true;
  radio.addEventListener('change', () => {
    try {
      localStorage.setItem(preferenceKey, radio.id);
    } catch { /* The in-page selection still works. */ }
  });
}
