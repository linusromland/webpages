'use strict';

const search = document.querySelector('.appsearch');
if (search) {
  const input = search.querySelector('input');
  const groups = Array.from(document.querySelectorAll('.appgroup'), section => ({
    section,
    count: section.querySelector('.groupcount'),
    rows: Array.from(section.querySelectorAll('li'), row => {
      const a = row.querySelector('a');
      return {row, text: [a.querySelector('b').textContent, a.querySelector('small')?.textContent, a.title].join(' ').toLowerCase()};
    })
  }));
  function filter() {
    const query = input.value.trim().toLowerCase();
    let total = 0;
    for (const {section, count, rows} of groups) {
      let matches = 0;
      for (const {row, text} of rows) {
        row.hidden = !text.includes(query);
        if (!row.hidden) matches++;
      }
      section.hidden = matches === 0;
      count.textContent = matches;
      total += matches;
    }
    document.querySelector('#no-matches').hidden = total !== 0;
  }
  search.hidden = false;
  input.addEventListener('input', filter);
  filter();
}
