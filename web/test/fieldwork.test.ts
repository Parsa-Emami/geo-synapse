// SPDX-License-Identifier: MIT
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  compareReviews, MAX_FIELD_BYTES, na, parseKey, parseSheet, saveSheet, thirdOpinions, validateVisit,
  type Role, type Visit,
} from '../src/fieldwork.ts'

const json = JSON.stringify
const visit = {
  visit_date: '2025-01-15', street_side: 'هر دو ضلع', visibility: 'کامل',
  sidewalk: 'دارد', surface: 'ترک', continuity: 'پیوسته', obstacle: 'ندارد',
  notes: 'مشاهدهٔ ساختگی', photo_code: 'LOCAL_A-4',
}

function synthetic(key = false) {
  return {
    type: 'FeatureCollection', timestamp: '2025-01-12T20:00:00Z', snapshot_sha256: 'c'.repeat(64),
    credit: '© OpenStreetMap contributors · ODbL 1.0', licence: 'https://opendatacommons.org/licenses/odbl/1-0/',
    features: [901, 902].map(n => ({
      type: 'Feature', id: 'TH-' + n, geometry: { type: 'Point', coordinates: [51.3, 35.6 + (n - 900) / 100] },
      properties: { review_id: 'TH-' + n, district: 2,
        ...(key ? { kind: 'unmarked_sample', id: 'comparison-' + n, ways: [n], verified: false } :
          Object.fromEntries(Object.keys(visit).map(k => [k, '']))) },
    })),
  }
}
const key = parseKey(json(synthetic(true)))
function final(role: Role) {
  const draft = parseSheet(json(synthetic()), role)
  Object.assign(draft.features[0].properties, visit)
  return parseSheet(saveSheet(draft, true), role, true)
}

test('a blind draft round trips its role, local session and progress without carrying key fields', () => {
  const sheet = parseSheet(json(synthetic()), 'A')
  sheet.features[1].properties.notes = 'گزارش «آزمایشی» و "کلمه": نمونه'
  const draft = saveSheet(sheet, false)
  assert.deepEqual(parseSheet(draft, 'A'), sheet)
  assert.throws(() => parseSheet(draft, 'B'))
  assert.throws(() => parseSheet(draft, 'A', true))
  assert.throws(() => parseSheet(json(synthetic(true)), 'A'))
  assert.throws(() => parseKey(draft))
  assert.throws(() => parseSheet(json(synthetic()), 'A', true))
  assert.ok(parseSheet(saveSheet(final('A'), false), 'A').locked)
})

test('reject duplicate keys, duplicates by id, hidden predictions, bad coordinates and oversized input', () => {
  const text = json(synthetic())
  assert.throws(() => parseSheet(text.replace('{"type"', '{"type":"bad","type"'), 'A'))
  assert.throws(() => parseSheet(text.replaceAll('TH-902', 'TH-901'), 'A'))
  assert.throws(() => parseSheet(text.replace('"notes":""', '"notes":"","priority":42'), 'A'))
  assert.throws(() => parseSheet(text.replace('51.3', '35.4'), 'A'))
  assert.throws(() => parseSheet(' '.repeat(MAX_FIELD_BYTES + 1), 'A'))
  assert.throws(() => parseKey(json(synthetic(true)).replace('"verified":false', '"verified":true')))
})

test('invalid visit dates, personal identifiers, inconsistent surface and forbidden values fail validation', () => {
  const v = final('A').features[0].properties
  for (const invalid of [
    { visit_date: '2025-02-29' }, { visit_date: '2099-12-31' }, { photo_code: 'upload.jpg' },
    { photo_code: 'D123456789' }, { notes: 'https://invalid.local/' }, { notes: '۰۹۱۲۱۲۳۴۵۶۷' },
    { sidewalk: 'ندارد' }, { continuity: na }, { visibility: 'ok' },
  ]) assert.throws(() => validateVisit({ ...v, ...invalid }))
  validateVisit({ ...v, sidewalk: 'ندارد', surface: na, continuity: na })
})

test('matching depends on stable ids, independent sessions, exact positions, district and provenance', () => {
  const a = final('A'), b = final('B')
  b.features.reverse()
  assert.deepEqual(compareReviews(a, b, key).counts, { pending: 1, agreed: 1, conflict: 0, unknown: 0 })
  for (const override of [
    { session: a.session }, { locked: false }, { timestamp: '2024-01-01T00:00:00Z' },
    { snapshot_sha256: 'b'.repeat(64) }, { credit: 'different' }, { features: b.features.slice(0, 1) },
  ]) assert.throws(() => compareReviews(a, { ...b, ...override }, key))
  assert.throws(() => compareReviews(b, a, key))
  b.features[0].properties.district = 4
  assert.throws(() => compareReviews(a, b, key))
  b.features[0].properties.district = 2
  b.features[0].geometry.coordinates[0] += 0.000001
  assert.throws(() => compareReviews(a, b, key))
})

test('missing, partial, unknown, differently dated and opposite-side evidence cannot count as a match', () => {
  for (const fields of [
    { street_side: 'شمالی' }, { visibility: 'ناقص' }, { surface: 'نامشخص' },
    { visit_date: '2025-01-14' }, { visibility: 'نامشخص' },
  ]) {
    const a = final('A'), b = final('B')
    Object.assign(b.features[0].properties, fields)
    const result = compareReviews(a, b, key)
    assert.deepEqual(result.counts, { pending: 1, unknown: 1, agreed: 0, conflict: 0 })
    assert.equal(result.queue.features.length, 0)
  }
})

test('the third-review sheet excludes predictions, prior answers, evidence, sessions and nonconflicts', () => {
  const a = final('A'), b = final('B')
  const other: Visit = b.features[0].properties
  other.surface = 'شکستگی'
  const result = compareReviews(a, b, key)
  assert.deepEqual(result.counts, { pending: 1, agreed: 0, conflict: 1, unknown: 0 })
  const third = parseSheet(json(result.queue), 'C')
  assert.deepEqual(third.features, synthetic().features.slice(0, 1))
  assert.notEqual(third.session, a.session)
})

test('field confirmation uses distinct, conditional denominators, never counts unmarked as negative', () => {
  const a = final('A'), b = final('B')
  const k = structuredClone(key)
  k.features[0].properties.kind = 'absent'
  for (const s of [a, b]) {
    Object.assign(s.features[0].properties, { sidewalk: 'ندارد', continuity: na, surface: na })
    Object.assign(s.features[1].properties, visit)
  }
  const { summary } = compareReviews(a, b, k)
  assert.equal(summary.absent.interval?.rate, 1)
  assert.ok(Math.abs(summary.absent.interval!.low - 0.20655) < 0.00001)
  assert.equal(summary.gap.interval, null)
  assert.deepEqual(summary.controls, { agreed: 1, total: 1 })
  for (const s of [a, b]) s.features[0].properties.street_side = 'شمالی'
  assert.equal(compareReviews(a, b, k).summary.absent.interval, null)
  k.features[0].properties.kind = 'gap'
  assert.equal(compareReviews(a, b, k).summary.gap.interval, null)
  for (const s of [a, b]) Object.assign(s.features[0].properties, visit, { continuity: 'پایان طراحی‌شده' })
  const intentional = compareReviews(a, b, k).summary
  assert.equal(intentional.intentional, 1)
  assert.equal(intentional.gap.interval?.rate, 0)
  assert.ok(Math.abs(intentional.gap.interval!.high - 0.79345) < 0.00001)
  for (const s of [a, b]) s.features[0].properties.continuity = 'قطع فیزیکی'
  assert.equal(compareReviews(a, b, k).summary.gap.interval?.rate, 1)
  b.features[0].properties.continuity = 'گذرگاه'
  assert.equal(compareReviews(a, b, k).summary.gap.interval, null)
})

test('third opinion is independent, restricted to the exact queue and leaves original results unchanged', () => {
  const a = final('A'), b = final('B')
  b.features[0].properties.surface = 'شکستگی'
  const original = compareReviews(a, b, key)
  const queue = original.queue
  const c = parseSheet(json(queue), 'C')
  Object.assign(c.features[0].properties, visit)
  assert.throws(() => thirdOpinions(queue, c, a, b))
  c.locked = true
  assert.throws(() => thirdOpinions(queue, { ...c, session: a.session }, a, b))
  assert.throws(() => thirdOpinions(queue, final('C'), a, b))
  assert.equal(thirdOpinions(queue, c, a, b).get('TH-901')?.surface, visit.surface)
  assert.deepEqual(compareReviews(a, b, key), original)
})
