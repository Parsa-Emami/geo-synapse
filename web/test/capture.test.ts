// SPDX-License-Identifier: MIT
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { visits, captureSheet, type Photo, type Stop } from '../src/metro.ts'

test('field queue gives priority to missing views, keeps capture and publication separate', () => {
  const base = { captured: '2026-01-01', category: 'entrance' }
  const stops = [[base], [{ ...base, nearby: true }], [], [{ ...base, category: 'platform' }],
    [{ ...base, captured: null, published: '2026-02-10' }], [{ ...base, captured: '2025-12-31' }]]
    .map((photos, i) => ({ photos: photos as Photo[], station: { lat: 35, lon: 51, name: '=1,"test"' },
      line: { id: '1' }, ordinal: i + 1 }) as Stop)
  const plan = visits(stops, '2026-01-01')
  assert.deepEqual(plan.map(p => p.reason), ['missing', 'vicinity_only', 'no_entrance_view',
    'undated', 'outdated', 'review_surface'])
  assert.equal(plan[3].latest, '')
  const out = captureSheet(plan, '2026-01-01', 'OSM')
  assert.ok(out.includes(`"'=1,""test"""`))
  assert.equal(out.split('\r\n').length, 8)
  assert.ok(out.includes('"camera_lat","camera_lon"'))
  assert.ok(!out.includes('2026-02-10'))
})
