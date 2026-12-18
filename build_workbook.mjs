import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import { FileBlob, SpreadsheetFile, Workbook } from '@oai/artifact-tool';

const [input, output, previewDir] = process.argv.slice(2);
if (!input || !output || !previewDir)
  throw new Error('Usage: node build_workbook.mjs review-input.json output.xlsx preview-directory');
const data = JSON.parse(await fs.readFile(input, 'utf8'));
const wb = Workbook.create({ defaultFont: 'Aptos' });
const summary = wb.worksheets.add('Summary');
const invoices = wb.worksheets.add('Invoices');
const lines = wb.worksheets.add('Line readings');
const exceptions = wb.worksheets.add('Review queue');
const font = { name: 'Aptos', size: 10, color: '#2c2430' };
const shade = '#eee7eb';
const dollars = '"$"#,##0.00;("$"#,##0.00);"$"0.00';
const number = '#,##0;(#,##0);0';
const usd = cents => cents === null ? null : cents / 100;
const idx = index => String.fromCharCode(66 + index);

function setup(sheet, title, tab, widths, rows) {
  const end = idx(widths.length - 1);
  sheet.showGridLines = false;
  sheet.getRange('A:A').format.columnWidth = 2;
  widths.forEach((width, index) => sheet.getRange(idx(index) + ':' + idx(index)).format.columnWidth = width);
  sheet.getRange('B2:' + end + rows).format = { font, rowHeight: 18, verticalAlignment: 'center' };
  sheet.getRange('A2').values = [['x']];
  sheet.getRange('A2').format.font = { ...font, color: '#aa9caa' };
  sheet.getRange('B2').values = [[title]];
  sheet.getRange('B2:' + end + '2').format.borders = { bottom: { style: 'thin', color: '#bcacbc' } };
  sheet.getRange('B2').format.font = { ...font, bold: true, size: 25, color: '#3c253d' };
  sheet.getRange('B2').format.rowHeight = 36;
  sheet.getRange('B3').values = [[tab]];
  sheet.getRange('B3').format.font = { ...font, color: '#635064' };
  return end;
}

function header(sheet, address) {
  sheet.getRange(address).format = {
    fill: shade, font: { ...font, bold: true }, rowHeight: 22,
    horizontalAlignment: 'center', verticalAlignment: 'center',
  };
}

function table(sheet, end, names, values, name) {
  const last = 6 + values.length;
  sheet.getRange('B6:' + end + last).values = [names, ...values];
  const control = sheet.tables.add('B6:' + end + last, true, name);
  control.style = 'TableStyleLight1';
  control.showFilterButton = true;
  header(sheet, 'B6:' + end + '6');
  sheet.freezePanes.freezeRows(6);
  return last;
}

const pages = data.documents;
const held = pages.filter(page => page.status === 'HOLD');
const rowCount = pages.reduce((sum, page) => sum + page.lines.length, 0);
const clearCents = pages.filter(page => page.status === 'CLEAR').reduce((sum, page) => sum + page.total_cents, 0);
setup(summary, 'Invoice review desk', 'Summary', [29,13,16,16,18,14], 22);
summary.getRange('B5').values = [['Fictional scans. Currency values in USD.']];
summary.getRange('B5').format.font = { ...font, italic: true, color: '#635064' };
summary.getRange('B6:G9').values = [
  ['Test run', 'Pages', 'Eligible', 'Exact clears', 'Exceptions held', 'False clears'],
  ...data.runs.map(run => [run.label, run.pages, run.eligible, run.exact_clears, run.safely_held_exceptions, run.false_clears]),
];
header(summary, 'B6:G6');
summary.getRange('C7:G9').format.horizontalAlignment = 'right';
summary.getRange('B9:G9').format.fill = '#e8dce7';

const invEnd = setup(invoices, 'New invoice register', 'Invoices', [24,8,14,14,15,12,13,14,15], 7 + pages.length);
const invoiceLast = table(invoices, invEnd,
  ['Source PNG','Page','Invoice ID','PO ID','Date (ISO)','Status','Freight','Printed total','Layout'],
  pages.map(page => [page.file, page.page, page.invoice, page.po, page.date, page.status,
    usd(page.freight_cents), usd(page.total_cents), page.layout]), 'InvoiceRegister');
invoices.getRange('D7:F' + invoiceLast).setNumberFormat('@');
invoices.getRange('H7:I' + invoiceLast).setNumberFormat(dollars);
invoices.getRange('H7:I' + invoiceLast).format.horizontalAlignment = 'right';

const endLines = setup(lines, 'Printed line readings', 'Line readings', [24,8,13,14,11,12,13,14,12], 7 + rowCount);
const lineLast = table(lines, endLines,
  ['Source PNG','Page','Invoice ID','PO ID','Line #','SKU','Quantity','Unit price','Amount'],
  pages.flatMap(page => page.lines.map((line, position) => [page.file, page.page, page.invoice, page.po,
    position + 1, line.sku, line.qty, usd(line.unit_cents), usd(line.amount_cents)])), 'PrintedLineRegister');
lines.getRange('D7:E' + lineLast).setNumberFormat('@');
lines.getRange('G7:G' + lineLast).setNumberFormat('@');
lines.getRange('H7:H' + lineLast).setNumberFormat(number);
lines.getRange('I7:J' + lineLast).setNumberFormat(dollars);
lines.getRange('H7:J' + lineLast).format.horizontalAlignment = 'right';

const endHolds = setup(exceptions, 'Invoices requiring review', 'Review queue', [24,8,14,14,29,33,36], 7 + held.length);
const exceptionLast = table(exceptions, endHolds,
  ['Source PNG','Page','Invoice ID','PO ID','Primary reason','Other reasons','Review action'],
  held.map(page => [page.file, page.page, page.invoice, page.po, page.issues[0], page.issues.slice(1).join(' / ') || null,
    page.issues[0] === 'Invoice line differs from PO' ? 'Compare the original line to the PO' : 'Review the original scan']), 'HoldQueue');
exceptions.getRange('D7:E' + exceptionLast).setNumberFormat('@');
exceptions.getRange('F7:H' + exceptionLast).format.wrapText = true;
exceptions.getRange('B7:H' + exceptionLast).format.rowHeight = 28;

summary.getRange('A12').values = [['x']];
summary.getRange('A12').format.font = { ...font, color: '#aa9caa' };
summary.getRange('B12:F12').values = [['New invoice batch','Workbook','Frozen result','Difference','Check']];
header(summary, 'B12:F12');
const fresh = data.runs.at(-1);
summary.getRange('B13:B17').values = [['Source pages'], ['Clear pages'], ['Held pages'], ['Printed line records'], ['Cleared invoice USD']];
summary.getRange('C13:C17').formulas = [
  ['=COUNTA(Invoices!B7:B' + invoiceLast + ')'],
  ['=COUNTIF(Invoices!G7:G' + invoiceLast + ',"CLEAR")'],
  ["=COUNTA('Review queue'!B7:B" + exceptionLast + ')'],
  ["=COUNTA('Line readings'!B7:B" + lineLast + ')'],
  ['=ROUND(SUMIF(Invoices!G7:G' + invoiceLast + ',"CLEAR",Invoices!I7:I' + invoiceLast + '),2)'],
];
summary.getRange('D13:D17').values = [[fresh.pages],[fresh.exact_clears],[fresh.holds],[rowCount],[clearCents / 100]];
for (let row = 13; row <= 17; row++) {
  summary.getRange('E' + row).formulas = [['=ROUND(C' + row + '-D' + row + ',2)']];
  summary.getRange('F' + row).formulas = [['=IF(E' + row + '=0,"MATCH","REVIEW")']];
}
summary.getRange('C13:E17').format.horizontalAlignment = 'right';
summary.getRange('C17:E17').setNumberFormat(dollars);
summary.getRange('F13:F17').format.horizontalAlignment = 'right';
summary.getRange('F13:F17').conditionalFormats.addCustom('$E13<>0', { fill: '#f6dfe2', font: { color: '#842734', bold: true } });

const saved = await SpreadsheetFile.exportXlsx(wb);
await saved.save(output);
const reopened = await SpreadsheetFile.importXlsx(await FileBlob.load(output));
assert.deepEqual(reopened.worksheets.items.map(sheet => sheet.name), ['Summary','Invoices','Line readings','Review queue']);
const readSummary = reopened.worksheets.getItem('Summary');
assert.deepEqual(readSummary.getRange('C13:F17').values, [
  [fresh.pages, fresh.pages, 0, 'MATCH'],
  [fresh.exact_clears, fresh.exact_clears, 0, 'MATCH'],
  [fresh.holds, fresh.holds, 0, 'MATCH'],
  [rowCount, rowCount, 0, 'MATCH'],
  [clearCents / 100, clearCents / 100, 0, 'MATCH'],
]);
const checkPage = reopened.worksheets.getItem('Invoices');
for (const [offset, page] of pages.entries()) {
  const stored = checkPage.getRange('B' + (7+offset) + ':I' + (7+offset)).values[0];
  assert.deepEqual(stored, [page.file,page.page,page.invoice,page.po,page.date,page.status,usd(page.freight_cents),usd(page.total_cents)]);
}
const found = pages.find(page => page.status === 'CLEAR');
const editRow = 7 + pages.indexOf(found);
checkPage.getRange('G' + editRow).values = [['HOLD']];
assert.equal(readSummary.getRange('F14').values[0][0], 'REVIEW');
assert.equal(readSummary.getRange('F17').values[0][0], 'REVIEW');
await fs.mkdir(previewDir, { recursive: true });
for (const [sheet, range, slug] of [
  ['Summary','A1:G19','summary'], ['Invoices','A1:J13','invoices'],
  ['Line readings','A1:J13','lines'], ['Review queue','A1:H12','holds'],
]) {
  const image = await wb.render({ sheetName: sheet, range, scale: 1.2, format: 'png' });
  await fs.writeFile(path.join(previewDir, slug + '.png'), new Uint8Array(await image.arrayBuffer()));
}
console.log(JSON.stringify({ sheets: 4, invoiceRows: pages.length, lineRows: rowCount, heldRows: held.length,
  clearedUsdCents: clearCents, reconciliations: 5, reopened: true, negativeStatusControl: true }));
