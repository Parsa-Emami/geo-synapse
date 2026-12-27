// SPDX-License-Identifier: MIT
import * as T from 'three'
import type { Building, View } from './terrain'
import type { P } from './data'

// All visible roofs and walls share one draw call. World Z is altitude in metres.
export function makeRenderer(canvas: HTMLCanvasElement, texture: HTMLCanvasElement, blocks: Building[]) {
  const renderer = new T.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: 'low-power' })
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2))
  const scene = new T.Scene()
  const camera = new T.OrthographicCamera(-1, 1, 1, -1, 1, 4000)
  const base = new T.CanvasTexture(texture)
  base.colorSpace = T.SRGBColorSpace
  base.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy())
  const earth = new T.Mesh(new T.PlaneGeometry(750, 750), new T.MeshBasicMaterial({ map: base }))
  scene.add(earth)
  const pos: number[] = [],
    rgb: number[] = [],
    rims: number[] = []
  const add = (p: P, z: number, color: T.Color) => {
    pos.push(...p, z)
    rgb.push(color.r, color.g, color.b)
  }
  for (const { p, h, roof, sides } of blocks) {
    const top = new T.Color(roof)
    const faces = T.ShapeUtils.triangulateShape(
      p.map(([x, y]) => new T.Vector2(x, y)),
      [],
    )
    for (const face of faces) for (const i of face) add(p[i], h, top)
    p.forEach((a, i) => {
      const b = p[(i + 1) % p.length]
      const color = new T.Color(sides[i])
      add(a, 0, color)
      add(b, 0, color)
      add(a, h, color)
      add(b, 0, color)
      add(b, h, color)
      add(a, h, color)
      rims.push(...a, h + 0.08, ...b, h + 0.08)
    })
  }
  const geo = new T.BufferGeometry()
  geo.setAttribute('position', new T.Float32BufferAttribute(pos, 3))
  geo.setAttribute('color', new T.Float32BufferAttribute(rgb, 3))
  const mesh = new T.Mesh(geo, new T.MeshBasicMaterial({ vertexColors: true, side: T.DoubleSide }))
  const edges = new T.BufferGeometry()
  edges.setAttribute('position', new T.Float32BufferAttribute(rims, 3))
  const outline = new T.LineSegments(
    edges,
    new T.LineBasicMaterial({ color: 0x94b9d8, transparent: true, opacity: 0.42 }),
  )
  scene.add(mesh, outline)
  let w = 0,
    h = 0
  return {
    render(v: View, solid: boolean) {
      if (w !== v.width || h !== v.height) {
        w = v.width
        h = v.height
        renderer.setSize(w, h, false)
      }
      camera.left = -v.cx / v.scale
      camera.right = (w - v.cx) / v.scale
      camera.top = v.cy / v.scale
      camera.bottom = -(h - v.cy) / v.scale
      const r = 1500 * Math.cos(v.pitch)
      camera.position.set(Math.sin(v.angle) * r, -Math.cos(v.angle) * r, 1500 * Math.sin(v.pitch))
      camera.up.set(0, 0, 1)
      camera.lookAt(0, 0, 0)
      camera.updateProjectionMatrix()
      mesh.scale.z = outline.scale.z = solid ? 1 : 0.001
      renderer.render(scene, camera)
    },
    dispose() {
      base.dispose()
      for (const obj of [mesh, earth, outline]) {
        obj.geometry.dispose()
        obj.material.dispose()
      }
      renderer.dispose()
    },
  }
}
