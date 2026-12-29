// SPDX-License-Identifier: MIT
import { gunzipSync } from 'node:zlib'
import { readFileSync, writeFileSync } from 'node:fs'

const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8')
const { dependencies } = JSON.parse(read('package.json'))
const study = JSON.parse(read('public/data/study.json'))
const notices = [
  ...Object.values(study.attribution),
  read('../LICENSES/research-tools-MIT.txt').trim(),
  `GeoSynapse Atlas

Map data © OpenStreetMap contributors
https://www.openstreetmap.org/copyright
Open Database License (ODbL) 1.0
https://opendatacommons.org/licenses/odbl/1-0/`,
]

const crack = JSON.parse(read('src/crack-model.json'))
notices.push([crack.attribution, crack.source, crack.license,
  'Trained weights and evaluation results from regrouped, rescaled labeled images.'].join('\n'))
const trials = JSON.parse(read('../docs/open-data/tehran-cases.json')).crack
notices.push([crack.attribution, 'Supervisely Ecosystem, August 2023',
  'https://ecosystem.supervisely.com/projects/cracks-synthetic-dataset',
  crack.source, crack.license,
  'The following 70 PNG crops and corresponding reference masks retain CC BY 4.0.',
  'Photos resized where needed, cropped to 160 × 160, converted to RGB PNG and stripped of metadata.',
  'Reference annotations aligned by nearest-neighbor resizing, cropped identically and encoded as horizontal runs.',
  'Each image and its mask share an ID. Origins (x, y) use the resized validation image.',
  ...trials.map(row => `trials/${row.id}.png · project/validation/img/${row.image} · (${row.xy.join(', ')})`)
].join('\n'))
notices.push('Sidewalk masks derived with PP-MobileSeg (ADE20K) · Apache-2.0 · https://huggingface.co/srom5/pp-mobileseg-base-ade20k-onnx')
for (const name of ['metro-photos', 'tehran-streets', 'metro-extra']) {
  for (const p of JSON.parse(read('../docs/open-data/' + name + '.json')).photos) {
    notices.push([p.title, p.credit, p.source ?? 'Wikimedia Commons', p.page, p.license + ' ' + p.license_url,
      'evidence/' + p.id + '.webp · resized, metadata removed, converted to WebP.',
      'Optional model annotations are overlaid separately. Derivatives retain the stated image license.'].join('\n'))
  }
}

notices.push(`GeoSynapse experimental local models
CrackNJ156 by Zhengsen Xu, https://zenodo.org/records/6526409
SUT-Crack by Mohammadreza Sabouri and Alireza Sepidbar, https://doi.org/10.17632/gsbmknrhkv.6
COCO panoptic annotations, https://cocodataset.org/
CC BY 4.0 https://creativecommons.org/licenses/by/4.0/
CrackNJ156 training and SUT-Crack external evaluation use resized, tiled masks.
Pavement training uses COCO masks, CC BY 2.0 photos and sparse Tehran labels.
CC BY 2.0 https://creativecommons.org/licenses/by/2.0/
COCO Flickr sources (resized for research)\n` +
  JSON.parse(read('../docs/open-data/p6-coco.json')).images.map(p => p.source).join('\n'))

// Include both font families and React DOM's scheduler, without build tools or types.
for (const name of [...Object.keys(dependencies), 'scheduler'].sort()) {
  const { version } = JSON.parse(read(`node_modules/${name}/package.json`))
  const license = name === 'onnxruntime-web'
    ? read('licenses/onnxruntime.txt') + '\n' +
      gunzipSync(readFileSync(new URL('licenses/onnxruntime-third-party.txt.gz', import.meta.url))).toString()
    : read(`node_modules/${name}/LICENSE`)
  notices.push(`${name} ${version}\n\n${license.trim()}`)
}

// Vite injects its preload helper. Its other bundled tools do not ship to browsers.
const [vite] = read('node_modules/vite/LICENSE.md').split('# Licenses of bundled dependencies')
notices.push(vite.trim())

// Three.js embeds Earcut in ShapeUtils without shipping the separate ISC file.
// Source: https://registry.npmjs.org/earcut/-/earcut-3.0.2.tgz (package/LICENSE)
if (!read('node_modules/three/src/extras/lib/earcut.js').includes('mapbox/earcut version 3.0.2')) {
  throw new Error('Review the embedded Earcut license after upgrading Three.js')
}
notices.push(`earcut 3.0.2

ISC License

Copyright (c) 2024, Mapbox

Permission to use, copy, modify, and/or distribute this software for any purpose
with or without fee is hereby granted, provided that the above copyright notice
and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH
REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND
FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT,
INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS
OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER
TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF
THIS SOFTWARE.`)

writeFileSync(new URL('dist/notices.txt', import.meta.url), notices.join('\n\n-----\n\n') + '\n')
