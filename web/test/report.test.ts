// SPDX-License-Identifier: MIT
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { GROUPS, KEYS, LEVELS, MAX_REPORT_BYTES, parseReport } from '../src/report.ts'
import type { Panel, Report } from '../src/report.ts'

const raw = readFileSync(new URL('../public/data/comparison.json', import.meta.url), 'utf8')
const small = 'qwen3-vl:2b-instruct'
const large = 'qwen3-vl:8b-instruct'

function reject(mutate: (r: Report) => void, source = fixture([small])) {
  const data = structuredClone(source)
  mutate(data)
  assert.throws(() => parseReport(JSON.stringify(data)), /گزارش/)
}

// Fixtures never depend on which model runs have been published.
function fixture(models: string[], technical = true): Report {
  const images = technical ? 2 : 6
  const clusters = technical ? 1 : 5
  const r: Report = {
    schema: 'geo-synapse-comparison-v1',
    technical_only: technical,
    models,
    levels: [...LEVELS],
    image_count: images,
    cluster_count: clusters,
    indicators: {} as Report['indicators'],
    bootstrap: { draws: 2000, seed: 42, minimum_clusters: 5 },
  }
  const panel = (n: number): Panel => ({
    reference_count: n,
    image_count: n,
    cluster_count: n ? clusters : 0,
    left_mae: n ? 1 : null,
    right_mae: n ? 1 : null,
    delta_mae: n ? 0 : null,
    ci95: n ? [0, 0] : null,
  })
  for (const key of KEYS) {
    const conditions = models.flatMap((model) =>
      r.levels.map((level) => {
        const abstained = technical && key === 'overall_quality' && level !== 'BASE'
        return {
          model,
          level,
          completed: images,
          judgeable: abstained ? 0 : images,
          missing: 0,
          invalid: 0,
          unjudgeable: abstained ? images : 0,
          mean_score: abstained ? null : 3,
        }
      }),
    )
    r.indicators[key] = { conditions, pairs: [] }
    for (const [i, a] of conditions.entries())
      for (const b of conditions.slice(i + 1)) {
        const n = Math.min(a.judgeable, b.judgeable)
        r.indicators[key].pairs.push({
          left: [a.model, a.level],
          right: [b.model, b.level],
          image_count: n,
          cluster_count: n ? clusters : 0,
          left_mean: n ? 3 : null,
          right_mean: n ? 3 : null,
          delta_score: n ? 0 : null,
          mean_gap: n ? 0 : null,
          panels: technical ? {} : { URBAN_EXPERT: panel(n), CITIZEN: panel(0) },
        })
      }
  }
  return r
}

const validation = () => fixture([small, large, 'model-3'], false)

test('published demo and both one- and two-model technical runs remain descriptive', () => {
  for (const source of [raw, JSON.stringify(fixture([small])), JSON.stringify(fixture([small, large]))]) {
    const demo = parseReport(source)
    assert.equal(demo.technical_only, true)
    assert.equal(demo.cluster_count, 1)
    assert.equal(demo.image_count, 2)
    const n = demo.models.length * demo.levels.length
    for (const { conditions, pairs } of Object.values(demo.indicators)) {
      assert.equal(conditions.length, n)
      assert.equal(pairs.length, (n * (n - 1)) / 2)
      for (const pair of pairs) assert.deepEqual(pair.panels, {})
    }
    assert.deepEqual(parseReport(JSON.stringify(demo, null, 2)), demo)
  }
})

test('accept a complete multi-model summary, including an empty citizen reference', () => {
  const demo = validation()
  const report = parseReport(JSON.stringify(demo))
  assert.equal(report.indicators.route_legibility.pairs.length, 36)
  assert.deepEqual(report.indicators.visual_clutter.pairs[0].panels.CITIZEN?.ci95, null)
  assert.deepEqual(report, demo)
})

test('reject unknown nested fields, malicious names, raw records and duplicate keys', () => {
  reject((r) => {
    Object.assign(r, { private: 'value' })
  })
  reject((r) => {
    Object.assign(r.indicators.route_continuity.pairs[0], { raw: 'private' })
  })
  reject((r) => {
    r.models[0] = '<script>private</script>'
  })
  reject((r) => {
    r.models[0] = 'model-1'
  })
  reject((r) => {
    r.models[2] = 'model-2'
  }, validation())
  reject((r) => {
    r.models.push(r.models[0])
  })
  for (const bad of [
    'null',
    '[]',
    '1',
    '{"__proto__":{"x":1}}',
    '{"models":false,' + raw.slice(1),
    '{"secret":"private"',
    ' '.repeat(MAX_REPORT_BYTES + 1),
    raw.replace('2000', '1e999'),
  ]) {
    assert.throws(
      () => parseReport(bad),
      (error: Error) => !error.message.includes('private'),
    )
  }
  assert.equal(Object.hasOwn({}, 'x'), false)
})

test('reject missing indicators, rows, duplicate or reordered pairs and protocol changes', () => {
  reject((r) => {
    Reflect.deleteProperty(r.indicators, 'surface_quality')
  })
  reject((r) => {
    r.levels.reverse()
  })
  reject((r) => {
    r.indicators.route_legibility.conditions.pop()
  })
  reject((r) => {
    r.indicators.overall_quality.pairs.pop()
  })
  reject((r) => {
    r.indicators.overall_quality.pairs[0] = r.indicators.overall_quality.pairs[1]
  })
  reject((r) => {
    r.indicators.vitality_activity.pairs[0].left = r.indicators.vitality_activity.pairs[0].right
  })
  reject((r) => {
    r.technical_only = false
  })
  reject((r) => {
    r.bootstrap.draws = 10
  })
  reject((r) => {
    r.cluster_count = 2
  })
})

test('reject impossible counts, scales, subset means and contradictory differences', () => {
  const key = 'effective_sidewalk_width'
  reject((r) => {
    r.indicators[key].conditions[0].judgeable = 0.5
  })
  reject((r) => {
    r.indicators[key].conditions[0].mean_score = 3.2
  })
  reject((r) => {
    r.indicators[key].conditions[0].invalid = 1
  })
  reject((r) => {
    r.indicators[key].pairs[0].image_count = 1
  })
  reject((r) => {
    r.indicators[key].pairs[0].cluster_count = 2
  })
  reject((r) => {
    r.indicators[key].pairs[0].delta_score = 4
  })
  reject((r) => {
    r.indicators[key].pairs[0].left_mean = 4
  })
  reject((r) => {
    r.indicators[key].pairs[0].mean_gap = -1
  })
  reject((r) => {
    r.indicators.overall_quality.pairs[0].delta_score = 0
  })
  reject((r) => {
    r.indicators.overall_quality.conditions[1].mean_score = 0
  })
  reject((r) => {
    r.indicators[key].conditions[0].completed = 1
  })
})

test('expert and citizen denominators, confidence intervals and error directions are independent', () => {
  const demo = validation()
  const panel = (r: Report) => r.indicators.route_continuity.pairs[0].panels.URBAN_EXPERT!
  for (const g of GROUPS)
    reject((r) => {
      delete r.indicators.visual_clutter.pairs[0].panels[g]
    }, demo)
  reject((r) => {
    panel(r).ci95 = [1, -1]
  }, demo)
  reject((r) => {
    panel(r).ci95 = null
  }, demo)
  reject((r) => {
    panel(r).ci95 = [-20, 1]
  }, demo)
  reject((r) => {
    panel(r).left_mae = 1.5
  }, demo)
  reject((r) => {
    panel(r).reference_count = 5
  }, demo)
  reject((r) => {
    panel(r).image_count = 7
  }, demo)
  reject((r) => {
    panel(r).cluster_count = 4
  }, demo)
  reject((r) => {
    r.indicators.route_legibility.pairs[0].panels.CITIZEN!.ci95 = [0, 0]
  }, demo)
})

test('a panel with no possible error change requires a zero-width interval at zero', () => {
  const data = validation()
  const first = (r: Report) => r.indicators.route_continuity.pairs[0]
  reject((r) => {
    first(r).panels.URBAN_EXPERT!.ci95 = [2, 3]
  }, data)
  // All disagreement can lie on the single view without a human reference.
  for (const pair of data.indicators.route_continuity.pairs) {
    Object.assign(pair.panels.URBAN_EXPERT!, {
      reference_count: 5,
      image_count: 5,
      left_mae: 0,
      right_mae: 0,
    })
  }
  // The first condition scores 5 on the omitted image and 3 on each retained image.
  const indicator = data.indicators.route_continuity
  indicator.conditions[0].mean_score = 20 / 6
  for (const pair of indicator.pairs.filter((p) => p.left[0] === small && p.left[1] === 'BASE')) {
    Object.assign(pair, { left_mean: 20 / 6, mean_gap: 2 / 6, delta_score: -2 / 6 })
  }
  assert.doesNotThrow(() => parseReport(JSON.stringify(data)))
  reject((r) => {
    first(r).panels.URBAN_EXPERT!.ci95 = [2, 3]
  }, data)
  reject((r) => {
    first(r).panels.URBAN_EXPERT!.ci95 = [-1, 0]
  }, data)
})

test('complete panels obey integer parity, both triangle bounds and the rating range', () => {
  const base = validation()
  const first = (r: Report) => r.indicators.route_continuity.pairs[0]
  first(base).mean_gap = 2 / 6
  // Every aggregate is an integer total over six rows, but the perimeter 6 + 7 + 2 is odd.
  reject((r) => {
    Object.assign(first(r).panels.URBAN_EXPERT!, { right_mae: 7 / 6, delta_mae: 1 / 6 })
  }, base)
  reject((r) => {
    Object.assign(first(r).panels.URBAN_EXPERT!, { right_mae: 10 / 6, delta_mae: 4 / 6 })
  }, base)
  reject((r) => {
    first(r).mean_gap = 14 / 6
  }, base)
  reject((r) => {
    Object.assign(first(r).panels.URBAN_EXPERT!, { left_mae: 4, right_mae: 4 })
  }, base)
  // On an incomplete panel the observed gap can have the opposite parity from the full gap.
  for (const pair of base.indicators.route_continuity.pairs) {
    Object.assign(pair.panels.URBAN_EXPERT!, { reference_count: 5, image_count: 5 })
  }
  // The first condition scores 4 once and 2 on the omitted row. The reference is 2.
  for (const pair of base.indicators.route_continuity.pairs.filter(
    (p) => p.left[0] === small && p.left[1] === 'BASE',
  )) {
    pair.mean_gap = 2 / 6
    Object.assign(pair.panels.URBAN_EXPERT!, { left_mae: 6 / 5, delta_mae: -1 / 5, ci95: [-1, 0] })
  }
  assert.doesNotThrow(() => parseReport(JSON.stringify(base)))
})
