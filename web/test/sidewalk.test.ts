// SPDX-License-Identifier: MIT
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { predict, type Way } from '../src/sidewalk.ts'

const point = (x: number, y: number) => ({ lat: 35.7 + y / 111000, lon: 51.4 + x / 90500 })
function way(id: number, points: [number, number][], tags: Way['tags'] = {}): Way {
  return {
    id, nodes: points.map((_, i) => 100 * id + i),
    geometry: points.map(([x, y]) => point(x, y)),
    tags: { highway: 'footway', footway: 'sidewalk', ...tags },
  }
}
const before = way(1, [[-20, 0], [0, 0]])
const after = way(2, [[10, 0], [20, 0]])
const road = (tags: Way['tags']) => way(3, [[0, 0], [20, 0], [20, 60]], {
  highway: 'residential', footway: '', ...tags,
})
const reverse = (w: Way) => ({ ...w, geometry: [...w.geometry].reverse(), nodes: [...w.nodes].reverse() })

test('a pair of facing loose ends yields one stable point independent of order and tracing direction', () => {
  const ways = [before, after]
  const original = structuredClone(ways)
  const result = predict(ways)
  assert.deepEqual(ways, original)
  assert.equal(result.length, 1)
  assert.deepEqual(result, predict([reverse(after), before, before]))
  const [p] = result
  assert.equal(p.kind, 'gap')
  assert.equal(p.id, 'gap-101-200')
  assert.deepEqual(p.ways, [1, 2])
  assert.equal(p.distance, 10)
  assert.deepEqual(p.endpoints?.[0], point(0,0))
  assert.equal(p.endpoints?.[1].lon, +point(10,0).lon.toFixed(7))
  assert.equal(p.lat, 35.7)
  assert.ok(Math.abs(p.lon - point(5, 0).lon) < 1e-7)
  assert.equal(p.priority, 79)
})

test('nearby paths still require distance, direction, isolated ends and unambiguous matching', () => {
  for (const other of [
    way(3, [[1, 0], [20, 0]]), way(3, [[19, 0], [30, 0]]),
    way(3, [[10, 0], [10, 20]]), way(3, [[0, 5], [10, 5]]),
    way(3, [[10, 0], [11, 0]]), way(3, [[10, 0], [30, 0], [10, 0]]),
  ]) assert.deepEqual(predict([before, other]), [])
  assert.deepEqual(predict([before]), [])
  assert.deepEqual(predict([before, after, way(4, [[9, 1], [19, 1]])]), [])
})

test('crossings, steps and T-junctions count even if they cannot be targets', () => {
  const steps = way(4, [[0, 3], [0, 0], [0, -4]], { highway: 'steps' })
  steps.nodes[1] = before.nodes[1]
  assert.deepEqual(predict([before, after, steps]), [])
  // A different node ID or an unsplit crossing through the gap still vetoes it.
  const crossing = way(4, [[3, 80], [3, -80]], { footway: 'crossing' })
  assert.deepEqual(predict([before, after, crossing]), [])
  const touching = way(4, [[0, 0], [0, -4]], { highway: 'steps' })
  assert.deepEqual(predict([before, after, touching]), [])
  assert.equal(predict([before, after, way(4, [[2, 3], [9, 3]], { highway: 'steps' })]).length, 1)
})

test('ignore incomplete, intentionally closed, restricted, elevated and non-sidewalk ends', () => {
  for (const tag of [
    { bridge: 'yes' }, { tunnel: 'yes' }, { layer: '-1' }, { level: '1' },
    { foot: 'no' }, { access: 'private' }, { 'access:conditional': 'yes @ (Mo)' },
    { footway: 'crossing' }, { crossing: 'unmarked' }, { noexit: 'yes' }, { area: 'yes' },
    { highway: 'cycleway' }, { highway: 'path', footway: '' }, { junction: 'roundabout' },
    { indoor: 'yes' }, { construction: 'yes' },
  ]) assert.deepEqual(predict([before, { ...after, tags: { ...after.tags, ...tag } }]), [])
  assert.deepEqual(predict([before, { ...after, nodes: [200] }]), [])
  assert.deepEqual(predict([before, { ...after, geometry: [point(10, 0), point(NaN, 0)] }]), [])
})

test('generic footways have lower priority and a shorter search radius', () => {
  const a = { ...before, tags: { highway: 'footway' } }
  const b = { ...after, tags: { highway: 'footway' } }
  assert.ok(predict([a, b])[0].priority < predict([a, after])[0].priority)
  const further = way(5, [[15, 0], [30, 0]], { footway: '' })
  assert.deepEqual(predict([a, further]), [])
  assert.equal(predict([before, further]).length, 1)
})

test('do not transfer roadway quality, mere surface materials or unknown tags to walkers', () => {
  for (const tags of [{}, { smoothness: 'impassable' }, { sidewalk: 'separate' },
    { 'sidewalk:left': 'no' }, { sidewalk: 'no', 'sidewalk:right': 'yes' },
    { 'sidewalk:both': 'separate', 'sidewalk:left:smoothness': 'bad' },
    { 'sidewalk:right:smoothness': 'intermediate' }, { 'sidewalk:surface': 'unpaved' },
    { 'sidewalk:both:smoothness': 'bad', 'sidewalk:left:smoothness': 'good', 'sidewalk:right': 'no' },
  ]) assert.deepEqual(predict([road(tags)]), [])
  assert.deepEqual(predict([way(4, [[0, 0], [4, 0]], { surface: 'gravel' })]), [])
})

test('explicit roughness keeps evidence and uses the along-way midpoint on a bend', () => {
  const [rough] = predict([road({ 'sidewalk:left:smoothness': 'bad', 'sidewalk:right:smoothness': 'horrible' })])
  assert.deepEqual(rough.evidence, ['sidewalk:left:smoothness=bad', 'sidewalk:right:smoothness=horrible'])
  assert.equal(rough.kind, 'rough')
  assert.equal(rough.priority, 86)
  assert.ok(Math.abs(rough.lat - point(20, 20).lat) < 1e-7)
  assert.ok(Math.abs(rough.lon - point(20, 20).lon) < 1e-7)
  const [foot] = predict([way(4, [[0, 0], [20, 0]], { smoothness: 'very_bad' })])
  assert.equal(foot.kind, 'rough')
  assert.equal(foot.priority, 80)
})

test('report explicit two-sided absence separately and exactly once per way', () => {
  for (const tags of [{ sidewalk: 'no' }, { sidewalk: 'none' }, { 'sidewalk:both': 'no' },
    { 'sidewalk:left': 'no', 'sidewalk:right': 'no' }]) {
    const w = road(tags)
    const result = predict([w, w])
    assert.equal(result.length, 1)
    assert.equal(result[0].kind, 'absent')
    assert.equal(result[0].id, 'absent-3')
  }
  assert.deepEqual(predict([road({ highway: 'motorway', sidewalk: 'no' })]), [])
})

test('the grid retains adjacent-cell matches across a large sparse input', () => {
  const ways: Way[] = []
  for (let i = 0; i < 1000; i++) {
    const x = i * 100
    ways.push(way(i * 2 + 1, [[x, 0], [x + 20, 0]]), way(i * 2 + 2, [[x + 30, 0], [x + 40, 0]]))
  }
  const result = predict(ways)
  assert.equal(result.length, 1000)
  assert.equal(new Set(result.map(p => p.id)).size, result.length)
})

test('overcrowded cells do not synthesize thousands of connections', () => {
  const pile = Array.from({ length: 3000 }, (_, i) => way(i + 4, [[10, 0], [20, 0]]))
  assert.deepEqual(predict([before, after, ...pile]), [])
})

test('ordinary untagged roads can veto apparent gaps at street crossings', () => {
  const roadAcross = way(3, [[5, 12], [5, -12]], { highway: 'residential', footway: '' })
  assert.deepEqual(predict([before, after, roadAcross]), [])
})

test('two differently named alleys are not assumed to continue through the gap', () => {
  const a = { ...before, tags: { highway: 'footway', name: 'نیک‌پی' } }
  const b = { ...after, tags: { highway: 'footway', name: 'چهارم' } }
  assert.deepEqual(predict([a, b]), [])
  assert.equal(predict([a, { ...b, tags: { ...b.tags, 'name:fa': 'نيك پي' } }]).length, 1)
  assert.equal(predict([a, { ...b, tags: { highway: 'footway' } }]).length, 1)
})

test('learned compatibility uses symmetric metre and angle inputs only on proposed gaps', () => {
  const [short] = predict([before, after])
  const [long] = predict([before, way(2, [[17,0],[23,0]])])
  assert.equal(short.linkScore, 94)
  assert.ok(long.linkScore! < short.linkScore!)
  assert.equal(predict([road({ sidewalk:'no' })])[0].linkScore, undefined)
})
