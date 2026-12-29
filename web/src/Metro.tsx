// SPDX-License-Identifier: MIT
import { useEffect, useMemo, useState } from 'react'
import { ArrowUpLeft, Camera, ChevronLeft, ChevronRight, Download, MapPin, Search, TrainFront } from 'lucide-react'
import photos from '../../docs/open-data/metro-photos.json'
import links from '../../docs/open-data/metro-stop-links.json'
import extra from '../../docs/open-data/metro-extra.json'
import streets from '../../docs/open-data/tehran-streets.json'
import { docs, fa, get } from './data'
import {
  captureSheet, catalogue, directory, exportCoverage, visits, linePhotos, nearbyOnly, nearbyPhoto, railLayer, type Catalogue, type CoverageFilter,
  type Line, type MetroData, type Photo, type Stop,
} from './metro'
import { coord, distance, districtAt, type CityIndex, type Pin } from './tehran'
import type { Tile } from './tehranDraw'
import PhotoMask from './PhotoMask'
import TehranCanvas from './TehranCanvas'
import './metro.css'

type MapData = { data: CityIndex; base: Tile }
type Archive = { network: MetroData; archive: Catalogue }
type Scope = 'station' | 'line' | 'street'
const categories: Record<string, string> = {
  entrance: 'ورودی', street: 'معبر', platform: 'سکو', train: 'قطار', overview: 'نمای کلی',
  interior: 'داخل ایستگاه', exterior: 'نمای بیرونی',
}
const date = (iso: string) => new Date(iso).toLocaleDateString('fa-IR', {
  timeZone: 'Asia/Tehran', day: 'numeric', month: 'long', year: 'numeric',
})

function Gallery({ stop, rows, choose }: { stop?: Stop; rows: Stop[]; choose: (p: Pin) => void }) {
  const [scope, change] = useState<Scope>(stop ? 'station' : 'line')
  const [index, setIndex] = useState(0)
  const list: Photo[] = scope === 'street' ? streets.photos :
    scope === 'station' && stop ? stop.photos : linePhotos(rows)
  const photo = list[index]
  const camera = photo?.lat != null && photo.lon != null ?
    { lat: photo.lat, lon: photo.lon, name: 'محل دوربین · ' + photo.station } : undefined
  const tab = (key: Scope, title: string, Icon: typeof Camera) =>
    <button aria-pressed={scope === key} onClick={() => { change(key); setIndex(0) }}>
      <Icon size={14}/>{title}
    </button>
  return <section className="rail-gallery" aria-label="عکس‌های مستند" data-scope={scope}>
    <div className="rail-tabs">
      {stop && tab('station', 'ایستگاه', MapPin)}
      {tab('line', 'عکس‌های خط', TrainFront)}
      {tab('street', 'معابر تهران', Camera)}
    </div>
    {scope === 'station' && stop && <h2>{stop.station.name} · {fa(list.length)} عکس</h2>}
    {scope === 'station' && nearbyOnly(list) &&
      <p className="rail-nearby">فقط عکس اطراف ایستگاه موجود است. وضعیت ورودی ایستگاه مشخص نیست.</p>}
    {scope === 'line' && <p>آرشیو کل مسیر · {fa(list.length)} عکس از ایستگاه‌ها و اطراف آن‌ها</p>}
    {scope === 'street' && <p>تهران در باران · محل دقیق این عکس‌ها مشخص نیست. این قاب‌ها به هیچ ایستگاهی نسبت داده نشده‌اند.</p>}
    {photo ? <figure data-id={photo.id}>
      <PhotoMask key={photo.id} id={photo.id} caption={photo.caption}/>
      <div className="rail-controls">
        <button aria-label="عکس قبلی" disabled={list.length === 1}
          onClick={() => setIndex((index+list.length-1)%list.length)}><ChevronRight/></button>
        <span>{fa(index+1)} از {fa(list.length)}</span>
        <button aria-label="عکس بعدی" disabled={list.length === 1}
          onClick={() => setIndex((index+1)%list.length)}><ChevronLeft/></button>
      </div>
      <figcaption aria-live="polite">
        <strong>{photo.station} · {categories[photo.category] || 'نمای ایستگاه'}
          {scope !== 'street' && nearbyPhoto(photo) && <span className="rail-context"> · اطراف ایستگاه</span>}
        </strong>
        {photo.captured ? <time dateTime={photo.captured}>{date(photo.captured)}</time>
          : <span className="rail-undated">تاریخ عکاسی نامشخص</span>}
        <p>{photo.caption}</p>
        {camera && <button className="rail-camera" onClick={() => choose(camera)}>نمایش محل دوربین روی نقشه</button>}
        <div className="rail-credit">
          <span>عکاس یا منبع · <bdi>{photo.credit}</bdi></span>
          {photo.captured && <span>تاریخ {photo.date_basis === 'exif' ? 'دوربین' : 'اعلام‌شده'} · <bdi>{photo.captured_at || photo.captured}</bdi>
            {!photo.captured_at && ' · ساعت نامشخص'}</span>}
          {photo.published && <span>تاریخ انتشار · <time dateTime={photo.published}>{date(photo.published)}</time>
            {' · '}<bdi>{photo.published}</bdi></span>}
          <a href={photo.page} target="_blank" rel="noreferrer">{photo.source || 'ویکی‌انبار'} <ArrowUpLeft size={12}/></a>
          <a href={photo.license_url} target="_blank" rel="noreferrer" dir="ltr">{photo.license} · WebP</a>
        </div>
      </figcaption>
    </figure> : <div className="rail-empty" role="status">
      <Camera size={22}/><strong>عکس مستند در آرشیو موجود نیست</strong>
      <p>وضعیت مسیر نامشخص است. برای دیدن نقاط دیگر «عکس‌های خط» را انتخاب کنید.</p>
    </div>}
    {photo && <p>عکس آرشیوی است. وضعیت امروزِ مسیر و شکستگی کف به بررسی میدانی نیاز دارد.</p>}
  </section>
}

const filters: [CoverageFilter, string][] = [['all', 'همه'], ['covered', 'عکس‌دار'], ['missing', 'بدون عکس']]
function Directory({ archive, network, navigate }: Archive & { navigate: (row: Stop) => void }) {
  const [open, toggle] = useState(false)
  const [query, search] = useState('')
  const [since, dateFrom] = useState('')
  const [choice, filter] = useState<CoverageFilter>()
  const mode = choice ?? (since ? 'covered' : 'all')
  const result = useMemo(() => open ? directory(archive.rows, query, mode, since) : undefined,
    [archive, query, mode, since, open])
  const cutoff = since || '2026-01-01'
  const plan = visits(result?.entries.map(row => row.stop) ?? [], cutoff)
  function period(day: string) {
    dateFrom(day)
    if (choice === 'all') filter(undefined)
  }
  function save(sheet: boolean) {
    const content = sheet ? captureSheet(plan, cutoff, network.attribution) : JSON.stringify(exportCoverage(network, archive))
    const url = URL.createObjectURL(new Blob([content], { type: sheet ? 'text/csv;charset=utf-8' : 'application/geo+json' }))
    const a = document.createElement('a')
    a.download = sheet ? 'Tehran-Visits.csv' : 'Tehran-Metro-Coverage.geojson'
    a.href = url
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 30000)
  }
  return <div className="rail-directory">
    <button aria-expanded={open} className="rail-find" onClick={() => toggle(!open)}>
      <Search size={15}/>جست‌وجو در {fa(archive.rows.length)} توقف
    </button>
    <button className="rail-save" aria-label="دریافت پوشش کامل مترو GeoJSON" onClick={() => save(false)}>
      <Download size={15}/>GeoJSON
    </button>
    {result && <div className="rail-lookup">
      <input type="search" value={query} onChange={e => search(e.target.value)}
        aria-label="جست‌وجوی ایستگاه در همهٔ خطوط" placeholder="نام ایستگاه یا خط"/>
      <div className="rail-period">
        <label>از تاریخ عکاسی (میلادی)
          <input type="date" dir="ltr" value={since} onChange={e => period(e.target.value)}/>
        </label>
        <button onClick={() => period(since ? '' : '2026-01-01')}>
          {since ? 'پاک کردن تاریخ' : 'از ۲۰۲۶'}
        </button>
      </div>
      <div className="rail-tabs">{filters.map(([id, title]) =>
        <button key={id} aria-pressed={id === mode} onClick={() => filter(id)}>{title}</button>)}</div>
      <small role="status" data-covered={result.covered} data-missing={result.missing} data-photos={result.unique}>
        {since ? 'در بازهٔ انتخابی' : 'در آرشیو'} · {fa(result.covered)} توقف عکس‌دار و {fa(result.missing)} بدون عکس
        <br/>{fa(result.unique)} عکس یکتا · نمایش {fa(result.entries.length)} توقف
      </small>
      {since && <p>فقط تاریخ عکاسی معلوم از روز انتخابی به بعد شمرده می‌شود. نمای ایستگاه و فایل GeoJSON تمام آرشیو را نشان می‌دهند.</p>}
      <div className="rail-plan">
        <button type="button" disabled={!plan.length} onClick={() => save(true)}>
          <Download size={14}/> برنامهٔ بازدید · CSV
        </button>
        <p>از میان نتایج، {fa(plan.filter(r => r.reason !== 'review_surface').length)} توقف از <bdi>{cutoff}</bdi> عکس مستقیم و تاریخ‌دار ورودی ندارند.
          {' '}ابتدا توقف‌های بدون عکس را بررسی کنید. مختصات ایستگاه تنها راهنمای بازدید است. محل دوربین و زمان ثبت را جداگانه بنویسید.</p>
      </div>
      <div className="rail-results" key={query + mode + since}>
        {result.entries.map(({ stop: r, photos }) => <button key={r.line.id + '/' + r.ordinal}
          onClick={() => { toggle(false); navigate(r) }}>
          <span>{r.station.name}<small>{r.line.name}</small></span>
          <b>{photos.length ? fa(photos.length) + ' عکس' : since ? 'بدون عکس در بازه' : 'بدون عکس'}
            {nearbyOnly(photos) && <small>فقط اطراف</small>}
            {since && photos[0]?.captured && <small dir="ltr">{photos[0].captured}</small>}
          </b>
        </button>)}
      </div>
    </div>}
  </div>
}

function Corridor({ data, base, network, archive, line, stop }: MapData & Archive & { line: Line; stop?: Stop }) {
  const rows = archive.byLine.get(line.id)!
  const covered = rows.filter(r => r.photos.length).length
  const adjacent = rows.filter(r => nearbyOnly(r.photos)).length
  const rail = useMemo(() => railLayer(line), [line])
  const [paths, show] = useState(true)
  const [other, setOther] = useState<Pin>()
  const [reset, setReset] = useState(0)
  const pin = other ?? stop?.station
  const focus = useMemo(() => pin ? { point: pin } : { ring: rail.ring }, [pin, rail, reset])
  const district = pin && districtAt(data.districts, pin)
  const nearby = pin ? data.candidates.filter(t => distance(t, pin) <= 300) : []
  const center = () => {
    document.querySelector('.rail-map .th-panel')?.scrollTo(0, 0)
    if (matchMedia('(max-width:800px)').matches) window.scrollTo(0, 0)
  }
  useEffect(() => { setOther(undefined); center() }, [stop])
  function navigate(row?: Stop) {
    // Hash changes already refocus the canvas and reset the gallery. Only
    // force a redraw when explicitly reselecting the current stop or overview.
    if (row === stop) {
      setOther(undefined)
      setReset(n => n + 1)
      center()
    }
    location.hash = row ? '#metro/' + row.line.id + '/' + row.ordinal : '#metro/' + line.id
  }
  function choose(p: Pin) {
    const station = rows.find(r => r.station === p)
    if (station) navigate(station)
    else { setOther(p); center() }
  }
  const home = () => navigate()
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
      <div className="rail-coverage" data-covered={covered} data-missing={rows.length-covered}>
        <span>عکس‌دار <b>{fa(covered)} از {fa(rows.length)}</b></span>
        <span>بدون عکس <b>{fa(rows.length-covered)}</b></span>
        <progress aria-label="پوشش تصویری خط" value={covered} max={rows.length}/>
        {adjacent > 0 && <small>فقط عکس اطراف ایستگاه · {fa(adjacent)} توقف از {fa(covered)} توقف عکس‌دار</small>}
      </div>
      <Directory {...{ archive, network, navigate }}/>
      <div className="th-filter">
        <select aria-label="ایستگاه مترو" value={stop?.ordinal ?? 0}
          onChange={e => navigate(rows[Number(e.target.value) - 1])}>
          <option value={0}>{line.name} · {fa(rows.length)} توقف</option>
          {rows.map(r => <option key={r.ordinal} value={r.ordinal}>
            {fa(r.ordinal)} · {r.station.name} · {r.photos.length ? fa(r.photos.length) + ' عکس' : 'بدون عکس'}
            {nearbyOnly(r.photos) && ' از اطراف'}
          </option>)}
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
        {other && stop && <button className="rail-camera" onClick={() => navigate(stop)}>بازگشت به {stop.station.name}</button>}
      </div>}
      <p>نقطه‌های سفید محل توقف قطارند. برای بررسی پیاده‌رو، ورودی موردنظر را روی نقشه انتخاب کنید.</p>
      <Gallery key={(stop?.ordinal ?? 0) + '/' + reset} {...{ stop, rows, choose }}/>
      <div className="th-refs">
        <a href={docs+'METRO_NETWORK.md'} target="_blank" rel="noreferrer">منبع خطوط</a>
        <a href={docs+'METRO_COVERAGE.md'} target="_blank" rel="noreferrer">پوشش عکس‌ها</a>
        <a href="#field">بازبینی میدانی</a>
      </div>
    </aside>
  </main>
}

export default function Metro(map: MapData) {
  const [data, set] = useState<Archive>()
  const [error, fail] = useState(false)
  const [route, change] = useState(location.hash)
  useEffect(() => {
    let active = true
    const update = () => change(location.hash)
    window.addEventListener('hashchange', update)
    get('tehran/metro.json').then(network => {
      if (active) set({ network, archive: catalogue(network, photos.photos, links, extra.photos) })
    }).catch(() => { if (active) fail(true) })
    return () => { active = false; window.removeEventListener('hashchange', update) }
  }, [])
  if (!data) return <main className="page">{error ? <button className="primary" onClick={() => location.reload()}>
    دریافت مسیرها ممکن نشد · تلاش دوباره</button> : 'بارگذاری خطوط…'}</main>
  const [, id, ordinal] = route.split('/')
  const line = data.network.lines.find(l => l.id === id) || data.network.lines[0]
  const stop = line.id === id ? data.archive.byLine.get(id)?.find(r => String(r.ordinal) === ordinal) : undefined
  return <Corridor key={line.id} {...map} {...data} line={line} stop={stop}/>
}
