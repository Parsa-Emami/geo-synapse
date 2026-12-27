// SPDX-License-Identifier: MIT
// This import format deliberately has no free-text, URLs, filenames or observation identifiers.
export const MAX_REPORT_BYTES = 8 * 1024 * 1024
export const LEVELS = ['BASE', 'GUIDED', 'EXPERT'] as const
export const GROUPS = ['URBAN_EXPERT', 'CITIZEN'] as const
export const KEYS = [
  'effective_sidewalk_width',
  'route_continuity',
  'physical_obstacles',
  'surface_quality',
  'crossing_conditions',
  'vegetation_greenery',
  'route_legibility',
  'vitality_activity',
  'visual_enclosure',
  'visual_clutter',
  'overall_quality',
] as const
export type Level = (typeof LEVELS)[number]
export type Group = (typeof GROUPS)[number]
export type Key = (typeof KEYS)[number]
type Metric = number | null
export type Condition = {
  model: string
  level: Level
  completed: number
  judgeable: number
  missing: number
  invalid: number
  unjudgeable: number
  mean_score: Metric
}
type Sample = { image_count: number; cluster_count: number }
export type Panel = Sample & {
  reference_count: number
  left_mae: Metric
  right_mae: Metric
  delta_mae: Metric
  ci95: [number, number] | null
}
export type Pair = Sample & {
  left: [string, Level]
  right: [string, Level]
  left_mean: Metric
  right_mean: Metric
  delta_score: Metric
  mean_gap: Metric
  panels: Partial<Record<Group, Panel>>
}
export type Indicator = { conditions: Condition[]; pairs: Pair[] }
export type Report = Sample & {
  schema: 'geo-synapse-comparison-v1'
  technical_only: boolean
  models: string[]
  levels: Level[]
  bootstrap: { draws: number; seed: number; minimum_clusters: number }
  indicators: Record<Key, Indicator>
}

function check(ok: boolean): asserts ok {
  if (!ok) throw Error('Invalid comparison')
}

function fields(value: unknown, keys: readonly string[]) {
  check(
    typeof value === 'object' &&
      value !== null &&
      !Array.isArray(value) &&
      Object.keys(value).length === keys.length &&
      keys.every((key) => Object.hasOwn(value, key)),
  )
}

const same = (a: unknown, b: readonly string[]) =>
  Array.isArray(a) && a.length === b.length && b.every((v, i) => a[i] === v)
const count = (n: number, max: number) => Number.isSafeInteger(n) && n >= 0 && n <= max
const inRange = (n: number, min: number, max: number) => Number.isFinite(n) && n >= min && n <= max
const near = (a: number, b: number) => Math.abs(a - b) < 1e-7

// Every source score is an integer on a five-point scale. Validate its implied aggregate as well.
function sum(value: Metric, n: number, min: number, max: number) {
  if (!n) {
    check(value === null)
    return 0
  }
  check(value !== null && inRange(value, min, max))
  const total = Math.round(n * value)
  check(near(value, total / n))
  return total
}

function subset(part: Sample, source: Sample, lower: number, upper: number) {
  const n = part.image_count
  check(count(n, upper) && n >= lower)
  // Each excluded image can remove at most one of the source clusters.
  check(
    count(part.cluster_count, Math.min(n, source.cluster_count)) &&
      part.cluster_count >= Math.max(n > 0 ? 1 : 0, source.cluster_count - (source.image_count - n)),
  )
}

function checkPanel(panel: Panel, pair: Pair, total: number, gap: number) {
  fields(panel, [
    'image_count',
    'cluster_count',
    'reference_count',
    'left_mae',
    'right_mae',
    'delta_mae',
    'ci95',
  ])
  const n = panel.image_count
  check(count(panel.reference_count, total))
  subset(
    panel,
    pair,
    panel.reference_count + pair.image_count - total,
    Math.min(pair.image_count, panel.reference_count),
  )
  const a = sum(panel.left_mae, n, 0, 4)
  const b = sum(panel.right_mae, n, 0, 4)
  check(sum(panel.delta_mae, n, -4, 4) === b - a)
  // For three integer scores x, y and the human median h, the perimeter
  // |x-h| + |y-h| + |x-y| is twice their range. Each omitted view can
  // contribute 0..4 to the full gap, so the panel gap is not always known.
  const minGap = Math.max(Math.abs(a - b), gap - 4 * (pair.image_count - n))
  const maxGap = Math.min(gap, a + b, 8 * n - a - b)
  check(minGap + ((a + b + minGap) % 2) <= maxGap)
  const ci = panel.ci95
  if (panel.cluster_count < 5) check(ci === null)
  else {
    // A bootstrap mean cannot exceed any possible per-view error change.
    // Identical predictions (or two perfect fits) force every draw to zero.
    const limit = Math.min(4, maxGap)
    check(
      Array.isArray(ci) &&
        ci.length === 2 &&
        inRange(ci[0], -Math.min(a, limit), limit) &&
        inRange(ci[1], ci[0], Math.min(b, limit)),
    )
  }
}

function checkPair(
  pair: Pair,
  a: Condition,
  b: Condition,
  report: Report,
  references: Partial<Record<Group, number>>,
) {
  fields(pair, [
    'left',
    'right',
    'image_count',
    'cluster_count',
    'left_mean',
    'right_mean',
    'delta_score',
    'mean_gap',
    'panels',
  ])
  check(same(pair.left, [a.model, a.level]) && same(pair.right, [b.model, b.level]))
  subset(pair, report, a.judgeable + b.judgeable - report.image_count, Math.min(a.judgeable, b.judgeable))
  const n = pair.image_count
  const x = sum(pair.left_mean, n, 1, 5)
  const y = sum(pair.right_mean, n, 1, 5)
  for (const [condition, subtotal] of [
    [a, x],
    [b, y],
  ] as const) {
    const remaining = condition.judgeable - n
    check(inRange(sum(condition.mean_score, condition.judgeable, 1, 5) - subtotal, remaining, 5 * remaining))
  }
  const delta = sum(pair.delta_score, n, -4, 4)
  const gap = sum(pair.mean_gap, n, 0, 4)
  check(delta === y - x && gap >= Math.abs(delta) && (gap - delta) % 2 === 0)
  check(gap <= Math.min(x + y - 2 * n, 10 * n - x - y))
  fields(pair.panels, report.technical_only ? [] : GROUPS)
  if (!report.technical_only)
    for (const g of GROUPS) {
      const panel = pair.panels[g]!
      checkPanel(panel, pair, report.image_count, gap)
      references[g] ??= panel.reference_count
      check(references[g] === panel.reference_count)
    }
}

function validate(r: Report) {
  fields(r, [
    'schema',
    'technical_only',
    'image_count',
    'cluster_count',
    'models',
    'levels',
    'bootstrap',
    'indicators',
  ])
  check(r.schema === 'geo-synapse-comparison-v1' && typeof r.technical_only === 'boolean')
  check(count(r.image_count, Math.floor(Number.MAX_SAFE_INTEGER / 16)) && r.image_count > 0)
  check(count(r.cluster_count, r.image_count) && r.cluster_count > 0)
  if (r.technical_only) check(r.image_count === 2 && r.cluster_count === 1)
  check(same(r.levels, LEVELS) && Array.isArray(r.models) && r.models.length > 0)
  check(new Set(r.models).size === r.models.length)
  r.models.forEach((model, i) =>
    check(
      model === 'qwen3-vl:2b-instruct' ||
        model === 'qwen3-vl:8b-instruct' ||
        (!r.technical_only && model === 'model-' + (i + 1)),
    ),
  )
  fields(r.bootstrap, ['draws', 'seed', 'minimum_clusters'])
  check(r.bootstrap.draws === 2000 && r.bootstrap.seed === 42 && r.bootstrap.minimum_clusters === 5)
  fields(r.indicators, KEYS)
  const size = r.models.length * LEVELS.length
  for (const key of KEYS) {
    const indicator = r.indicators[key]
    fields(indicator, ['conditions', 'pairs'])
    const { conditions, pairs } = indicator
    check(Array.isArray(conditions) && conditions.length === size)
    check(Array.isArray(pairs) && pairs.length === (size * (size - 1)) / 2)
    conditions.forEach((c, idx) => {
      fields(c, [
        'model',
        'level',
        'completed',
        'judgeable',
        'missing',
        'invalid',
        'unjudgeable',
        'mean_score',
      ])
      check(c.model === r.models[Math.floor(idx / LEVELS.length)] && c.level === LEVELS[idx % LEVELS.length])
      check(count(c.completed, r.image_count) && c.missing === r.image_count - c.completed)
      check(count(c.invalid, r.technical_only ? c.missing : 0))
      check(count(c.judgeable, c.completed) && c.unjudgeable === c.completed - c.judgeable)
      const baseline = r.indicators[KEYS[0]].conditions[idx]
      check(c.completed === baseline.completed && c.invalid === baseline.invalid)
      sum(c.mean_score, c.judgeable, 1, 5)
    })
    const references: Partial<Record<Group, number>> = {}
    let k = 0
    for (let i = 0; i < size; i++)
      for (let j = i + 1; j < size; j++) {
        checkPair(pairs[k++], conditions[i], conditions[j], r, references)
      }
  }
}

export function parseReport(text: string): Report {
  try {
    // Generated reports use ASCII identifiers and no string escapes. Count property
    // delimiters before and after parsing to catch duplicate (silently replaced) keys.
    check(text.length <= MAX_REPORT_BYTES && !/[^\x09\x0a\x0d\x20-\x7e]|\\/.test(text))
    const report: Report = JSON.parse(text)
    validate(report)
    check(text.match(/"\s*:/g)?.length === JSON.stringify(report).match(/":/g)?.length)
    return report
  } catch {
    // Never echo user-supplied content in the UI.
    throw Error('گزارش مقایسه معتبر نیست. فایل خلاصهٔ نسخهٔ ۱ را انتخاب کنید.')
  }
}
