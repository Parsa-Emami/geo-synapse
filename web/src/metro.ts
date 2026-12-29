// SPDX-License-Identifier: MIT
import { project, type Point } from './tehran.ts'

export type Station = Point & { name: string }
export type Line = {
  id: string; name: string; color: string; relations: number[]
  stations: Station[]; paths: [number, number][][]
}
export type MetroData = { timestamp: string; lines: Line[] }

export function railLayer(line: Line) {
  const path = new Path2D()
  const ring: number[] = []
  for (const segment of line.paths) {
    segment.forEach(([lon, lat], i) => {
      const { x, y } = project({ lon, lat })
      ring.push(x * 10, y * 10)
      if (i === 0) path.moveTo(x, y)
      else path.lineTo(x, y)
    })
  }
  return { path, ring, stations: line.stations, color: line.color }
}
