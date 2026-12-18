'use strict';

const { runs, documents, case: example } = window.reviewDesk;
const [original, seen, fresh] = runs;
const find = id => document.getElementById(id);
const show = (id, value) => { find(id).textContent = String(value); };
const dollars = cents => cents === null ? 'Unreadable' : new Intl.NumberFormat('en-US', {
  style: 'currency', currency: 'USD'
}).format(cents / 100);

show('eligible-result', fresh.exact_clears + '/' + fresh.eligible);
show('hold-result', fresh.safely_held_exceptions + '/' + fresh.exceptions);
show('false-result', fresh.false_clears);
show('population', fresh.pages + ' pages across ' + Object.keys(fresh.families).length + ' independently built layouts');
show('scan-page', 'Page ' + example.page + ' · Line ' + example.row);
show('scan-source', example.source + ' · Initial blind test');
show('case-ids', 'Invoice ' + example.invoice + ' · PO ' + example.po + ' · SKU ' + example.sku);
show('invoice-qty', example.qty);
show('po-qty', example.po_qty);
show('invoice-unit', dollars(example.unit_cents));
show('po-unit', dollars(example.po_unit_cents));
show('invoice-line', dollars(example.amount_cents));
const [x, y, width, height] = example.inkRegion;
Object.assign(find('scan-marker').style, { left: x + '%', top: y + '%', width: width + '%', height: height + '%' });

for (const run of runs) {
  const card = document.createElement('article');
  const label = document.createElement('span');
  const metric = document.createElement('strong');
  label.textContent = run.label;
  metric.textContent = run.exact_clears + '/' + run.eligible + ' eligible cleared';
  card.append(label, metric);
  find('run-cards').append(card);
}
const firstMoraine = original.families.moraine;
const seenMoraine = seen.families.moraine;
show('limit-note', 'Moraine layout cleared ' + firstMoraine.exact_clears + '/' + firstMoraine.eligible +
  ' eligible on V1 and ' + seenMoraine.exact_clears + '/' + seenMoraine.eligible +
  ' on the V2 retest of the same pages. The new batch used three different layouts.');

function renderQueue(selection) {
  const visible = documents.filter(item => selection === 'all' || item.status === selection);
  const cards = visible.map(item => {
    const article = document.createElement('article');
    const status = document.createElement('header');
    const source = document.createElement('p');
    const filename = document.createElement('small');
    const details = document.createElement('p');
    article.dataset.status = item.status;
    status.textContent = item.status === 'CLEAR' ? 'Clear' : 'Hold';
    source.textContent = item.invoice === null ? 'Invoice ID unreadable' : 'Invoice ' + item.invoice;
    filename.textContent = item.file + ' · p.' + item.page;
    source.append(filename);
    details.textContent = item.issues.length ? item.issues.join(' · ') : 'Printed fields, line arithmetic and PO match';
    article.append(status, source, details);
    return article;
  });
  find('queue-items').replaceChildren(...cards);
  show('queue-count', visible.length + ' pages shown');
}
find('queue-filter').addEventListener('change', event => renderQueue(event.target.value));
for (const view of ['case', 'queue']) {
  find('show-' + view).addEventListener('click', () => {
    for (const name of ['case', 'queue']) {
      find(name).hidden = name !== view;
      find('show-' + name).setAttribute('aria-pressed', String(name === view));
    }
  });
}
renderQueue('all');
