// The Excel writer: a real .xlsx (a zip with the right parts), numbers kept as numbers, text escaped.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { writeFileSync } from 'node:fs'
import { xlsx, xlsxFiles } from '../src/lib/xlsx.ts'

const book = [
  { name: 'Money', rows: [['Day', 'In', 'Out', 'What'], ['2026-12-01', 1200, null, 'Coffee <cherry> & "beans"'], ['2026-12-02', null, 350.5, 'ಗೊಬ್ಬರ']] },
  { name: 'Work: days?', rows: [['Day', 'Person'], ['2026-12-03', 'Ravi']] },
]

test('a zip with the parts Excel needs, and the sheets as written', () => {
  const z = xlsx(book)
  assert.equal(new DataView(z.buffer).getUint32(0, true), 0x04034b50)        // a zip
  const f = xlsxFiles(book)
  assert.deepEqual(Object.keys(f).sort(), ['[Content_Types].xml', '_rels/.rels', 'xl/_rels/workbook.xml.rels', 'xl/styles.xml', 'xl/workbook.xml', 'xl/worksheets/sheet1.xml', 'xl/worksheets/sheet2.xml'])
  assert.match(f['xl/worksheets/sheet1.xml'], /<c r="B2"><v>1200<\/v><\/c>/)              // a number stays a number
  assert.match(f['xl/worksheets/sheet1.xml'], /Coffee &lt;cherry&gt; &amp; &quot;beans&quot;/)
  assert.match(f['xl/workbook.xml'], /name="Work  days"/)                                   // : and ? are not allowed in a sheet name
  if (process.env.XLSX_OUT) writeFileSync(process.env.XLSX_OUT, z)
})
