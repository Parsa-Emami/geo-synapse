// SPDX-License-Identifier: MIT
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { coordinates, districtAt, exportMap, fit, normalize, project, unproject, visibleTiles, zoom, type CityIndex, type Target } from '../src/tehran.ts'

test('Persian, Arabic and LTR search use one local coordinate convention', () => {
  assert.equal(normalize('آزادي كيان'), normalize('آزادی کیان'))
  assert.deepEqual(coordinates('۳۵٫۷۰۱۲۵۵، ۵۱٫۴۰۵۲۶۹'), {lat:35.701255, lon:51.405269})
  assert.deepEqual(coordinates('35.71 51.41'), {lat:35.71, lon:51.41})
  for (const query of ['51.4,35.7', '35,51.1', 'NaN,51', '35.7,51.4,4', '']) assert.equal(coordinates(query), undefined)
})
test('projected polygon, cursor zoom and inverse coordinates remain aligned', () => {
  const center = { lat:35.7,lon:51.4 }
  const {x,y}=project(center)
  assert.deepEqual(unproject(x,y),center)
  const ring = [360000,330000,370000,330000,370000,340000,360000,340000,360000,330000]
  const districts=[{ring,number:6,relation:1,center:[51.4,35.7] as [number,number]}]
  assert.equal(districtAt(districts,center),6)
  assert.equal(districtAt(districts,{...center,lon:51.7}), undefined)
  const view=fit(ring,{width:600,height:400})
  const next=zoom(view,2,.01,100,-50)
  assert.ok(Math.abs(view.x+100/view.scale-next.x-100/next.scale) < 1e-8)
  assert.ok(Math.abs(view.y-50/view.scale-next.y+50/next.scale) < 1e-8)
})
test('overview requests no detail, while crossing a seam loads both neighbours', () => {
  const data = {tiles:['0-0','1-0','2-0'],tileSize:3000} as CityIndex
  const size={width:500,height:400}
  assert.deepEqual(visibleTiles(data,{x:3000,y:1200,scale:.01},size),[])
  assert.deepEqual(visibleTiles(data,{x:3000,y:1200,scale:2},size),['0-0','1-0'])
})
test('GeoJSON retains source per point and never embeds raw online responses', () => {
  const a: Target={lat:35.7,lon:51.4,id:'rough-7',priority:72,kind:'rough',ways:[7],evidence:['smoothness=bad'],district:6}
  const b={...a,id:'rough-8',ways:[8]}
  const data={timestamp:'2026-12-26T05:00:00Z',sha256:'abcd',attribution:'ODbL'} as CityIndex
  const out=exportMap([a,b],data,{lat:a.lat,lon:a.lon,candidates:[b],timestamp:'2026-12-28T05:00:00Z',radius:300,ways:[]})
  assert.deepEqual(out.features[0].geometry.coordinates,[51.4,35.7])
  assert.deepEqual(out.features.map(r=>r.properties.source),['OSM Geofabrik','OSM Overpass'])
  assert.equal(out.features[0].properties.verified,false)
  assert.equal('ways' in out.refresh!,false)
})
