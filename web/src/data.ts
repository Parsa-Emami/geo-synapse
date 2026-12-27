// SPDX-License-Identifier: MIT
export type P = [number, number]
export type City = {
  origin: P
  halfExtent: number
  buildings: { p: P[]; h: number; s: string }[]
  roads: { p: P[]; kind: string }[]
  parks: P[][]
  treeRows: P[][]
  water: P[][]
  blocks: P[][]
  plazas: P[][]
}
export type Sample = { id: string; pos: P; coord: P; crossing: boolean; segment: string }
export type Gate = {
  id: string
  pos: P
  coord: P
  included: boolean
  distances: (number | null)[]
  name: string
}
export type Scenario = {
  radius_m: number
  reachable_m: number
  mapped_crossing_m: number
  samples: Sample[]
  paths: { p: P[]; crossing: boolean }[]
}
export type Station = { mode: string; lat: number; lon: number; name: string; ways: number; lines: string }
export type AtlasData = { scenarios: Scenario[]; gates: Gate[]; stations: Station[] }
export type MapLayers = { route: boolean; gates: boolean; samples: boolean; buildings: boolean }
export const repo = 'https://github.com/Parsa-Emami/geo-synapse'
export const docs = repo + '/blob/main/docs/'
export const fa = (n: number | null | undefined, digits = 0) =>
  n == null ? '—' : n.toLocaleString('fa-IR', { maximumFractionDigits: digits })
export const num = (n: number | null | undefined) => fa(n, 2)
export const get = async (path: string) => {
  const r = await fetch('./' + path)
  if (!r.ok) throw Error('Atlas asset unavailable')
  return r.json()
}
