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

const nextQuip = document.getElementById('next-quip');
if (nextQuip) {
  const quip = document.getElementById('quip');
  const lines = [quip.textContent, 'The pixels waved. The lock did not.', 'Even the welcome mat needs a badge here.'];
  let index = 0;
  nextQuip.hidden = false;
  nextQuip.addEventListener('click', () => {
    index = (index + 1) % lines.length;
    quip.textContent = lines[index];
  });
}
