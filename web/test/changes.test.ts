// SPDX-License-Identifier: MIT
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { compareRounds, fieldReport, followUp } from '../src/changes.ts'
import { parseKey, parseSheet, saveSheet, na, type Sheet } from '../src/fieldwork.ts'

const key = parseKey(JSON.stringify({
  type: 'FeatureCollection', timestamp: '2025-01-01T21:00:00Z', snapshot_sha256: 'a'.repeat(64),
  credit: '© OpenStreetMap contributors · ODbL 1.0', licence: 'https://opendatacommons.org/licenses/odbl/1-0/',
  features: [901, 902, 903, 904, 905, 906].map(n => ({
    type: 'Feature', id: 'TH-' + n, geometry: { type: 'Point', coordinates: [51.3, 35.6 + (n-900)/100] },
    properties: { review_id: 'TH-' + n, district: 2, kind: 'unmarked_sample', id: 'comparison-' + n,
      ways: [n], verified: false, note: 'SECRET' },
  })),
}))
function observed(role: 'A' | 'B', later: boolean) {
  const sheet = parseSheet(JSON.stringify(followUp(key)), role)
  for (const { id, properties } of sheet.features) {
    Object.assign(properties, { street_side: 'هر دو ضلع', visibility: 'کامل', sidewalk: 'دارد',
      visit_date: later ? '2025-02-12' : '2025-01-12', continuity: 'پیوسته',
      surface: 'سالم', obstacle: 'ندارد', notes: 'خصوصی', photo_code: 'PRIVATE' })
    if (id === 'TH-901') properties.surface = later ? 'شکستگی' : 'ترک'
    if (id === 'TH-902' && later) properties.continuity = 'قطع فیزیکی'
    if (id === 'TH-903') properties.obstacle = 'دارد'
    if (id === 'TH-904' && !later) Object.assign(properties, { sidewalk: 'ندارد', surface: na, continuity: na })
    if (id === 'TH-905') properties.continuity = later ? 'گذرگاه' : 'پایان طراحی‌شده'
    if (id === 'TH-906' && role === 'B' && later) properties.surface = 'ترک'
  }
  return parseSheet(saveSheet(sheet, true), role, true)
}
const campaign = (): [Sheet, Sheet, Sheet, Sheet] =>
  [observed('A', false), observed('B', false), observed('A', true), observed('B', true)]

test('stable frame, chronology and actionable causes drive the queue regardless of input order', () => {
  const sheets = campaign()
  sheets[2].features.reverse()
  const result = compareRounds(key, ...sheets)
  assert.deepEqual(result.rows.map(r => [r.id, r.change, r.tier]), [
    ['TH-902', 'emerged', 'access'], ['TH-903', 'persistent', 'access'],
    ['TH-901', 'shifted', 'surface'], ['TH-906', 'unresolved', 'revisit'],
    ['TH-904', 'cleared', 'monitor'], ['TH-905', 'none', 'monitor'],
  ])
  assert.deepEqual(result.rows[0].after, ['gap'])
  assert.deepEqual(result.rows[2].before, ['crack'])
  assert.deepEqual(result.rows[2].after, ['fracture'])
  assert.deepEqual(result.rows[4].before, ['absent'])
})

test('sharing sessions across rounds, mismatched geometry or a new frame fails closed', () => {
  const [a, b, c, d] = campaign()
  for (const changed of [{ session: b.session }, { snapshot_sha256: 'f'.repeat(64) }, { locked: false }])
    assert.throws(() => compareRounds(key, a, b, { ...c, ...changed }, d))
  c.features[2].geometry.coordinates[0] += 0.000001
  assert.throws(() => compareRounds(key, a, b, c, d))
})

test('unusable pairs are never evidence of disappearance or permission for referrals', () => {
  const [a, b, c, d] = campaign()
  for (const sheet of [a, b]) {
    const rows = sheet.features.map(r => r.properties)
    rows[0].visit_date = '2025-02-12'
    rows[1].visit_date = '2025-01-01' // preceding the local date of the map
    rows[2].street_side = 'شمالی'
    rows[3].street_side = 'جنوبی'
    rows[4].visibility = 'ناقص'
  }
  for (const sheet of [c, d]) sheet.features[3].properties.street_side = 'جنوبی'
  d.features[5].properties.visit_date = ''
  const result = compareRounds(key, a, b, c, d)
  const ids = new Set(result.rows.map(r => r.id))
  assert.ok(result.rows.every(r => r.reason && r.change === 'unresolved'))
  assert.equal(fieldReport(result, { independent: true, approved: ids, referralsOnly: true }).features.length, 0)
  assert.ok(fieldReport(result, { independent: true, approved: ids }).features.every(f => !('after' in f.properties)))
})

test('blank follow-ups and analyst exports strip notes, session IDs, photos and hidden key fields', () => {
  const result = compareRounds(key, ...campaign())
  const approved = new Set(['TH-902', 'TH-904', 'TH-906'])
  const options = { independent: true, approved, referralsOnly: true }
  assert.throws(() => fieldReport(result, { ...options, independent: false }))
  assert.deepEqual(fieldReport(result, { ...options, approved: new Set() }).features, [])
  assert.deepEqual(fieldReport(result, options).features.map(r => r.id), ['TH-902'])
  assert.doesNotMatch(JSON.stringify(fieldReport(result, { ...options, referralsOnly: false })), /خصوصی|session|SECRET|PRIVATE|ways|comparison-/)
  const empty = followUp(key)
  assert.doesNotMatch(JSON.stringify(empty), /session|SECRET|comparison-/)
  assert.ok(empty.features.every(r => !r.properties.sidewalk && !r.properties.visit_date))
})
