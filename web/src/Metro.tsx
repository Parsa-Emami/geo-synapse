// SPDX-License-Identifier: MIT
import { useEffect, useMemo, useState } from 'react'
import { ArrowUpLeft, Camera, ChevronLeft, ChevronRight, TrainFront } from 'lucide-react'
import photos from '../../docs/open-data/metro-photos.json'
import streets from '../../docs/open-data/tehran-streets.json'
import { docs, fa, get } from './data'
import { railLayer, type Line, type MetroData } from './metro'
import { coord, distance, districtAt, type CityIndex, type Pin } from './tehran'
import type { Tile } from './tehranDraw'
import PhotoMask from './PhotoMask'
import TehranCanvas from './TehranCanvas'
import './metro.css'

type MapData = { data: CityIndex; base: Tile }
type Photo = (typeof photos.photos)[number] | (typeof streets.photos)[number]
const categories: Record<string,string> = {
  entrance:'ورودی', street:'معبر', platform:'سکو', train:'قطار', overview:'نمای کلی'
}
const date = (iso:string) => new Date(iso).toLocaleDateString('fa-IR', {
  timeZone: 'Asia/Tehran', day:'numeric', month:'long', year:'numeric'
})
function Gallery({ line, choose }: { line: Line; choose: (p:Pin) => void }) {
  const [street, setStreet] = useState(false)
  const [index, setIndex] = useState(0)
  const list: Photo[] = street ? streets.photos : photos.photos.filter(p => p.lines.includes(line.id))
    .sort((a,b) => b.captured.localeCompare(a.captured))
  const photo = list[index]
  const camera = 'lat' in photo && photo.lat != null && photo.lon != null ?
    {lat:photo.lat, lon:photo.lon, name:'محل دوربین · '+photo.station} : undefined
  return <section className="rail-gallery" aria-label="عکس‌های مستند">
    <div className="rail-tabs">
      <button aria-pressed={!street} onClick={() => {setStreet(false); setIndex(0)}}><TrainFront size={15}/>عکس‌های خط</button>
      <button aria-pressed={street} onClick={() => {setStreet(true); setIndex(0)}}><Camera size={15}/>معابر تهران</button>
    </div>
    {street && <p>تهران در باران · مکان دقیق این عکس‌ها مشخص نیست. آن‌ها را به خطوط مترو نسبت نداده‌ایم.</p>}
    <figure data-id={photo.id}>
      <PhotoMask key={photo.id} id={photo.id} caption={photo.caption}/>
      <div className="rail-controls">
        <button aria-label="عکس قبلی" disabled={list.length === 1}
          onClick={() => setIndex((index+list.length-1)%list.length)}><ChevronRight/></button>
        <span>{fa(index+1)} از {fa(list.length)}</span>
        <button aria-label="عکس بعدی" disabled={list.length === 1}
          onClick={() => setIndex((index+1)%list.length)}><ChevronLeft/></button>
      </div>
      <figcaption aria-live="polite">
        <strong>{photo.station} · {categories[photo.category]}</strong>
        <time dateTime={photo.captured}>{date(photo.captured)}</time>
        <p>{photo.caption}</p>
        {camera && <button className="rail-camera" onClick={() => choose(camera)}>نمایش محل دوربین روی نقشه</button>}
        <div className="rail-credit">
          <span>عکاس یا منبع · <bdi>{photo.credit}</bdi></span>
          <span>تاریخ {photo.date_basis === 'exif' ? 'دوربین' : 'اعلام‌شده'} · <bdi>{photo.captured}</bdi></span>
          <a href={photo.page} target="_blank" rel="noreferrer">ویکی‌انبار <ArrowUpLeft size={12}/></a>
          <a href={photo.license_url} target="_blank" rel="noreferrer" dir="ltr">{photo.license} · WebP</a>
        </div>
      </figcaption>
    </figure>
    <p>عکس‌ها آرشیوی‌اند. وضعیت امروزِ مسیر و شکستگی کف به بررسی میدانی نیاز دارد.</p>
  </section>
}

function Corridor({ data, base, network, line }: MapData & { network: MetroData; line: Line }) {
  const rail = useMemo(() => railLayer(line), [line])
  const [paths, show] = useState(true)
  const [pin, setPin] = useState<Pin>()
  const [reset, setReset] = useState(0)
  const focus = useMemo(() => pin ? { point:pin } : { ring:rail.ring }, [pin,rail,reset])
  const station = line.stations.findIndex(s => s === pin)
  const district = pin && districtAt(data.districts, pin)
  const nearby = pin ? data.candidates.filter(t => distance(t,pin) <= 300) : []
  const home = () => { setPin(undefined); setReset(n => n+1) }
  const choose = (p:Pin) => {
    setPin(p)
    document.querySelector('.rail-map .th-panel')?.scrollTo(0, 0)
    if (matchMedia('(max-width:800px)').matches) window.scrollTo(0, 0)
  }
  return <main className="th-map rail-map">
    <div className="th-stage">
      <TehranCanvas {...{base,data,rail,paths,pin,focus,home,choose}} district={0} targets={[]} toggle={() => show(!paths)}/>
      <div className="rail-legend"><i style={{background:line.color}}/><b>{line.name}</b>
        {line.stations[0].name} تا {line.stations.at(-1)!.name}</div>
      <div className="th-stamp">نسخهٔ خطوط <time dateTime={network.timestamp}>{date(network.timestamp)}</time></div>
    </div>
    <aside className="th-panel">
      <div className="th-heading"><div><span>هفت خط و سه شاخه</span><h1>متروی تهران و حومه</h1></div>
        <a href="#tehran">نقشهٔ شهر <ArrowUpLeft size={14}/></a>
      </div>
      <div className="rail-lines" aria-label="انتخاب مسیر مترو">
        {network.lines.map(l => <a href={'#metro/'+l.id} aria-current={l === line ? 'page' : undefined}
          key={l.id} aria-label={l.name} title={l.name}
          style={{borderBottomColor:l.color}}>{l.id.length > 1 ? l.name : fa(Number(l.id))}</a>)}
      </div>
      <div className="th-filter">
        <select aria-label="ایستگاه مترو" value={station} onChange={e => {
          const pos = Number(e.target.value)
          if (pos < 0) home()
          else choose(line.stations[pos])
        }}>
          <option value={-1}>{line.name} · {fa(line.stations.length)} توقف</option>
          {line.stations.map((s,i) => <option key={i} value={i}>{fa(i+1)} · {s.name}</option>)}
        </select>
        <button onClick={home}>کل خط</button>
      </div>
      {pin && <div className="th-card rail-pin">
        <h2>{pin.name || 'نقطهٔ انتخابی'}</h2>
        <bdi dir="ltr">{coord(pin)}</bdi>
        {district ? <>
          <p>منطقهٔ {fa(district)} · {fa(nearby.length)} نشان برای بررسی در ۳۰۰ متری نقطه</p>
          <a href={'#tehran/'+coord(pin).replace(' ','')}>بررسی پیاده‌رو و عکس محلی <ArrowUpLeft size={14}/></a>
        </> : <p>بیرون از محدودهٔ بررسی پیاده‌روهای ۲۲ منطقهٔ تهران</p>}
      </div>}
      <p>نقطه‌های سفید محل توقف قطارند. برای بررسی پیاده‌رو، ورودی موردنظر را روی نقشه انتخاب کنید. عکس‌های زیر مربوط به کل خط‌اند.</p>
      <Gallery line={line} choose={choose}/>
      <div className="th-refs">
        <a href={docs+'METRO_NETWORK.md'} target="_blank" rel="noreferrer">منبع خطوط</a>
        <a href={docs+'METRO_PHOTOS.md'} target="_blank" rel="noreferrer">منبع عکس‌ها</a>
        <a href="#field">بازبینی میدانی</a>
      </div>
    </aside>
  </main>
}

export default function Metro(map:MapData) {
  const [network, set] = useState<MetroData>()
  const [error, fail] = useState(false)
  const [route, change] = useState(location.hash)
  useEffect(() => {
    let active = true
    const update = () => change(location.hash)
    window.addEventListener('hashchange', update)
    get('tehran/metro.json').then(data => { if (active) set(data) }).catch(() => { if (active) fail(true) })
    return () => { active = false; window.removeEventListener('hashchange', update) }
  }, [])
  if (!network) return <main className="page">{error ? <button className="primary" onClick={() => location.reload()}>
    دریافت مسیرها ممکن نشد · تلاش دوباره</button> : 'بارگذاری خطوط…'}</main>
  const line = network.lines.find(l => l.id === route.split('/')[1]) || network.lines[0]
  return <Corridor key={line.id} {...map} line={line} network={network}/>
}
