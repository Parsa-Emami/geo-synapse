// SPDX-License-Identifier: MIT
type Score = number | null | undefined

/** Keep marginal coverage separate from agreement. Both numbers must describe the same view. */
export function paired(rows: [Score, Score][]) {
  const common = rows.flatMap(([a, b]) => (a == null || b == null ? [] : [b - a]))
  const n = common.length
  return {
    first: rows.filter(([a]) => a != null).length,
    second: rows.filter(([, b]) => b != null).length,
    shared: n,
    mad: n ? common.reduce((sum, d) => sum + Math.abs(d), 0) / n : null,
    delta: n ? common.reduce((sum, d) => sum + d, 0) / n : null,
  }
}
