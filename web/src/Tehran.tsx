// SPDX-License-Identifier: MIT
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowUpLeft, Clock3, Download, LocateFixed, MapPin, RefreshCw, Search, TrainFront, ClipboardCheck, X } from 'lucide-react'
import { docs, fa, get } from './data'
import { refresh, sources, type Source } from './fresh'
import {
  coord, coordinates, distance, districtAt, exportMap, kinds, normalize,
  type CityIndex, type Fresh, type Pin, type Point, type Target
} from './tehran'
import { prepare, type Tile } from './tehranDraw'
import TehranCanvas from './TehranCanvas'
import { exportChanges, mapChanges, type Archive } from './mapChanges.ts'
import archive from '../../docs/open-data/tehran-baseline.json'
import './tehran.css'
import './mapChanges.css'

const Metro = lazy(() => import('./Metro'))
const SurfaceCheck = lazy(() => import('./SurfaceCheck'))
type Kind = Target['kind']
type MapData = { data: CityIndex; base: Tile }
const categories = Object.keys(kinds) as Kind[]
const date = (utc: string) => new Date(utc).toLocaleString('fa-IR', {
  timeZone:'Asia/Tehran', day:'numeric', month:'long', year:'numeric', hour:'2-digit', minute:'2-digit'
})
function download(name: string, geojson: object) {
  const result = JSON.stringify(geojson)
  const url = URL.createObjectURL(new Blob([result], {type:'application/geo+json'}))
  const link = document.createElement('a')
  link.href = url
  link.download = name + '.geojson'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}

function MapChanges({ data, fresh, choose }: {
  data: CityIndex; fresh?: Fresh; choose: (pin: Pin) => void
}) {
  const result = useMemo(() => mapChanges(archive as Archive, data, fresh), [data, fresh])
  const labels = { added: 'افزوده', revised: 'ویرایش', removed: 'حذف' }
  type Status = keyof typeof labels
  const [status, setStatus] = useState<Status>()
  const [limit, more] = useState(5)
  const diff = result.data
  const rows = diff?.rows.filter(r => !status || r.change === status) ?? []
  return <details className="th-changes" data-testid="map-changes">
    <summary>تغییر نشان‌های نقشه · {fresh ? 'محدودهٔ آنلاین' : 'کل تهران'}</summary>
    {result.error && <p role="status">{result.error}</p>}
    {diff && <>
      <p>از <time dateTime={diff.from}>{date(diff.from)}</time> · {fa(diff.before_count)} نشان
        <br />تا <time dateTime={diff.to}>{date(diff.to)}</time> · {fa(diff.after_count)} نشان</p>
      <p>{fresh ? 'فقط شعاع ۳۰۰ متر مقایسه می‌شود. خروجی شامل مرکز این محدوده است.' :
        'نسخهٔ بایگانی و نسخهٔ شهر در هر ۲۲ منطقه، مستقل از فیلتر بالا، مقایسه می‌شوند.'}
        {' '}تغییر شناسه، مرز یا پوشش نقشه می‌تواند نشان‌ها را تغییر دهد. حذف نشان، تعمیر پیاده‌رو را ثابت نمی‌کند.</p>
      {diff.rows.some(r => r.position_only) && <p>
        در {fa(diff.rows.filter(r => r.position_only).length)} نشان فقط مختصات تغییر کرده است.
      </p>}
      <div className="th-diff-tabs">
        {(Object.keys(labels) as Status[]).map(k => <button key={k} aria-pressed={status === k}
          onClick={() => { setStatus(status === k ? undefined : k); more(5) }}>
          {labels[k]} · {fa(diff.rows.filter(r => r.change === k).length)}
        </button>)}
      </div>
      {!rows.length && <p role="status">تفاوتی در این انتخاب پیدا نشد.</p>}
      {rows.slice(0, limit).map(({ id, before, after, change, position_only, offset_m }) => {
        const point = after ?? before!
        return <button className="th-diff-pin" key={id} onClick={() => choose(after
          ? { ...after, target: after }
          : { lat: point.lat, lon: point.lon, name: 'محل نشان پیشین · ' + kinds[point.kind].title })}>
          {labels[change]} · {kinds[point.kind].title} · منطقهٔ {fa(point.district)}
          {change === 'revised' && <small>{position_only ? 'فقط تغییر مختصات' : 'تغییر مشخصات'} ·
            {' '}جابجایی نشان {fa(offset_m, 2)} متر</small>}
          <small dir="ltr">{id}</small>
        </button>
      })}
      {rows.length > limit && <button className="th-more" onClick={() => more(limit + 10)}>تغییرهای بیشتر</button>}
      <button className="th-more" data-testid="map-diff-export" onClick={() =>
        download('Tehran-map-changes-' + diff.to.slice(0,10), exportChanges(diff))}>
        دریافت همهٔ تغییرها · {fa(diff.rows.length)}
      </button>
    </>}
  </details>
}

function SearchBox({ data, choose }: { data: CityIndex; choose: (pin:Pin)=>void }) {
  const [query, setQuery] = useState('')
  const [streets, setStreets] = useState<[string,number,number][]>()
  const [failure, failed] = useState(false)
  const [open, show] = useState(false)
  const q = normalize(query)
  const typed = coordinates(query)
  useEffect(() => {
    if (streets || q.length < 2 || typed || !open) return
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const res = await fetch('./tehran/streets.json?v=' + data.sha256.slice(0,12), {signal:controller.signal})
        if (!res.ok) throw Error()
        setStreets(await res.json())
        failed(false)
      } catch { if (!controller.signal.aborted) failed(true) }
    }, 180)
    return () => { controller.abort(); clearTimeout(timer) }
  }, [!!typed, streets, q.length >= 2, open, data])
  const places = useMemo(() => [
    ...data.labels.map(([k, name, lon, lat]) => ({name, lat, lon, type: k === 'metro' ? 'مترو' : 'محله'})),
    ...(streets ?? []).map(([name,lon,lat]) => ({name,lat,lon,type:'معبر'})),
  ].map(row => ({...row, key: normalize(row.name)})), [data, streets])
  const found = useMemo(() => {
    if (q.length < 2 || typed) return []
    const rows = places.filter(p => p.key.includes(q))
    const rank = (key:string) => key === q ? 0 : key.startsWith(q) ? 1 : 2
    return rows.sort((a,b) => rank(a.key)-rank(b.key)).slice(0,6)
  }, [places,q,typed?.lat,typed?.lon])
  function pick(p:Pin) {
    setQuery('')
    show(false)
    choose(p)
  }
  return <div className="th-search" onBlur={e => {if (!e.currentTarget.contains(e.relatedTarget)) show(false)}}>
    <Search size={18}/>
    <input type="search" autoComplete="off" aria-label="جستجوی تهران" placeholder="محله، مترو، خیابان یا مختصات"
      value={query} onChange={e => {setQuery(e.target.value); show(true)}} onFocus={() => show(true)}
      onKeyDown={e => {
        if (e.key === 'Escape') show(false)
        if (e.key === 'Enter' && (typed || found.length)) pick(typed ?? found[0])
      }}/>
    {open && q.length >= 2 && <div className="th-results">
      {typed ? <button onClick={() => pick(typed)}><bdi dir="ltr">{coord(typed)}</bdi> انتخاب</button>
        : found.length ? found.map((p,i) => <button key={i} onClick={() => pick(p)}>
          {p.name}<small>{p.type} · منطقه {fa(districtAt(data.districts, p))}</small>
        </button>) : <p>{failure ? 'دریافت فهرست خیابان‌ها ممکن نشد.' : streets
          ? 'مکانی پیدا نشد. نمونهٔ مختصات 35.70125,51.40527' : 'جستجو…'}</p>}
    </div>}
  </div>
}

function MapPage({ data, base }: MapData) {
  const [district, setDistrict] = useState(0)
  const [filter, setFilter] = useState<Kind>()
  const [pin, setPin] = useState<Pin>()
  const [source, setSource] = useState<Source>('Private.coffee')
  const [fresh, setFresh] = useState<Fresh>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [paths, setPaths] = useState(true)
  const [focus, setFocus] = useState<{point?:Point;ring?:number[]}>({})
  const [limit, setLimit] = useState(6)
  const request = useRef<AbortController | null>(null)
  const panel = useRef<HTMLElement>(null)
  const target = pin?.target
  const targets = useMemo(() => {
    if (!fresh) return data.candidates
    const ids = new Set(fresh.candidates.map(t => t.id))
    return [...data.candidates.filter(t => distance(t,fresh) > fresh.radius && !ids.has(t.id)), ...fresh.candidates]
      .sort((a,b) => b.priority - a.priority)
  }, [fresh, data])
  const scope = targets.filter(t => !district || t.district === district)
  const filtered = scope.filter(t => !filter || t.kind === filter)
  const nearby = pin ? filtered.slice().sort((a,b) => distance(a,pin)-distance(b,pin)) : filtered
  const inRange = pin ? targets.filter(t => distance(pin,t)<=300) : []
  const count = (kind:Kind) => scope.filter(t => t.kind === kind).length

  function stop() {
    request.current?.abort()
    request.current = null
    setBusy(false)
    setError('')
  }
  function clear() {
    stop()
    setPin(undefined)
    setLimit(6)
  }
  function area(n: number) {
    clear()
    setDistrict(n)
    setFocus({ring:data.districts[n-1]?.ring})
    panel.current?.scrollTo(0,0)
  }
  function choose(p:Pin) {
    stop()
    const n = districtAt(data.districts, p)
    if (!n) {
      setError('نقطه بیرون مرز تهران است. یک نقطه داخل شهر انتخاب کنید.')
      return
    }
    if (district && district !== n) setDistrict(0)
    setLimit(6)
    setPin(p)
    setFocus({point:p})
    panel.current?.scrollTo(0,0)
  }
  useEffect(() => {
    function open() {
      if (!location.hash.startsWith('#tehran/')) return
      const raw = location.hash.slice('#tehran/'.length)
      const candidate = data.candidates.find(t => t.id === raw)
      if (candidate) choose({...candidate, target:candidate})
      else {
        const p = coordinates(raw)
        if (p) choose(p)
      }
    }
    open()
    window.addEventListener('hashchange', open)
    return () => {window.removeEventListener('hashchange',open); request.current?.abort()}
  }, [data])
  async function online() {
    if (!pin) return
    stop()
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    try {
      const response = await refresh(pin.lat, pin.lon, controller.signal, source)
      if (controller.signal.aborted) return
      if (Date.parse(response.timestamp) < Date.parse(fresh?.timestamp ?? data.timestamp))
        throw Error('نسخهٔ آنلاین قدیمی‌تر است. دادهٔ فعلی حفظ شد.')
      const candidates = response.candidates.flatMap(p => {
        const n = districtAt(data.districts,p)
        return n ? [{...p,district:n}] : []
      })
      setFresh({...response, provider: source, lat:pin.lat,lon:pin.lon, candidates})
      setPin({...pin, target:candidates.find(p => p.id === pin.target?.id)})
      setPaths(true)
    } catch (e) {
      if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'ارتباط برقرار نشد.')
    } finally {
      if (!controller.signal.aborted) setBusy(false)
    }
  }
  const dd = pin && districtAt(data.districts, pin)
  return <main className="th-map">
    <div className="th-stage">
      <TehranCanvas {...{data,base,pin,district,fresh,paths,focus,choose}} targets={filtered}
        toggle={() => setPaths(!paths)} home={() => {area(0); setFilter(undefined)}}/>
      <SearchBox data={data} choose={choose}/>
      <div className="th-stamp"><Clock3 size={14}/> نسخهٔ نقشه <time dateTime={data.timestamp}>{date(data.timestamp)}</time></div>
    </div>
    <aside className="th-panel" ref={panel}>
      <div className="th-heading">
        <div><span>پایش مسیرهای پیاده</span><h1>نقشهٔ تهران</h1></div>
        <a href={docs+'TEHRAN_MAP.md'} target="_blank" rel="noreferrer">روش بررسی <ArrowUpLeft size={15}/></a>
      </div>
      <div className="th-links">
        <a href="#metro"><TrainFront size={16}/>مترو و عکس‌ها</a>
        <a href="#field"><ClipboardCheck size={16}/>بازبینی میدانی</a>
      </div>
      <div className="th-filter">
        <select aria-label="منطقهٔ تهران" value={district} onChange={e => area(Number(e.target.value))}>
          <option value={0}>هر ۲۲ منطقه</option>
          {data.districts.map(d => <option key={d.number} value={d.number}>منطقهٔ {fa(d.number)}</option>)}
        </select>
        <button className="th-export" disabled={!filtered.length} onClick={() =>
          download('Tehran-inspection-' + data.timestamp.slice(0,10), exportMap(filtered,data,fresh))}>
          <Download size={16}/> GeoJSON
        </button>
      </div>
      {error && <p role="alert" className="th-error">{error}</p>}
      {fresh && <div className="th-live">
        <span>بررسی آنلاین در شعاع ۳۰۰ متر · {fa(fresh.candidates.length)} نشان<br/>{date(fresh.timestamp)} · <bdi>{fresh.provider}</bdi></span>
        <button onClick={() => {clear(); setFresh(undefined)}}>بازگشت به نسخهٔ شهر</button>
      </div>}
      {pin && <section className="th-card">
        <button className="th-close" aria-label="بستن نقطه" onClick={clear}><X size={18}/></button>
        <div className="th-pin"><MapPin size={15}/> منطقهٔ {fa(dd)} <bdi dir="ltr">{coord(pin)}</bdi></div>
        <h2>{target ? kinds[target.kind].title : pin.name || 'نقطهٔ انتخابی'}</h2>
        {target ? <>
          <p>{target.distance && 'فاصلهٔ دو انتها ' + fa(target.distance,1) + ' متر · '}اولویت بازدید {fa(target.priority)} از ۱۰۰</p>
          {target.linkScore != null && <p>امتیاز مدل اتصال هندسی {fa(target.linkScore)} از ۱۰۰ · شباهت به قطعات متصل در نقشه</p>}
          <div className="th-evidence" dir="ltr">{target.evidence.map(e => <code key={e}>{e}</code>)}</div>
          <div className="th-refs">{target.ways.map(id => <a key={id} target="_blank" rel="noreferrer"
            href={'https://www.openstreetmap.org/way/'+id}>راه {id} <ArrowUpLeft size={13}/></a>)}</div>
          <p>{target.kind === 'gap' ? 'ممکن است اتصال در نقشه ثبت نشده باشد یا دو مسیر به هم نرسند.'
            : target.kind === 'absent' ? 'این نشان وسط معبر است. نبود پیاده‌رو در هر دو سوی آن ثبت شده است.'
            : 'برچسب کیفیت سطح برای بازبینی انتخاب شده است.'} اولویت، درصد احتمال خرابی نیست.</p>
        </> : <p>{inRange.length ? fa(inRange.length)+' نشان در ۳۰۰ متری این نقطه وجود دارد.' :
          'در ۳۰۰ متری این نقطه نشانه‌ای پیدا نشد. وضعیت واقعی مسیر نامشخص است.'}</p>}
        <label className="th-provider">سرویس نقشه
          <select dir="ltr" value={source} disabled={busy} onChange={e => setSource(e.target.value as Source)}>
            {Object.keys(sources).map(name => <option key={name}>{name}</option>)}
          </select>
        </label>
        <button className="th-online" onClick={busy ? stop : online}><RefreshCw size={15}/>
          {busy ? 'در حال بررسی… لغو' : 'بررسی آنلاین ۳۰۰ متر اطراف'}
        </button>
        <p className="th-privacy">با این دکمه مختصات به <bdi>{source}</bdi> ارسال می‌شود. فقط آخرین محدودهٔ آنلاین روی نقشه می‌ماند.</p>
        <Suspense fallback={null}><SurfaceCheck lat={pin.lat} lon={pin.lon}/></Suspense>
        <div className="th-refs">
          <a href={'#tehran/'+(target && data.candidates.some(t => t.id === target.id) ? target.id : coord(pin).replace(' ',''))}>پیوند نقطه</a>
          <a target="_blank" rel="noreferrer" href={'https://www.openstreetmap.org/?mlat='+pin.lat+'&mlon='+pin.lon+'#map=19/'+pin.lat+'/'+pin.lon}>نمای OSM <ArrowUpLeft size={14}/></a>
        </div>
      </section>}
      <div className="th-summary">
        <div className="th-count"><strong>{fa(scope.length)}</strong> نقطه برای بازدید</div>
        {categories.map(kind => <button key={kind} aria-pressed={filter === kind}
          onClick={() => {setFilter(filter === kind ? undefined : kind); setLimit(6); if (target && target.kind!==kind) clear()}}>
          <i style={{background:kinds[kind].color}}/>{kinds[kind].title}<b>{fa(count(kind))}</b>
        </button>)}
        <p>این نشان‌ها برای بازبینی‌اند. نقشه شکستگی کف را تأیید نمی‌کند. برای بررسی ترک، یک نقطه و عکس همان‌جا را انتخاب کنید.</p>
      </div>
      <MapChanges key={fresh?.timestamp ?? 'city'} data={data} fresh={fresh}
        choose={p => { setFilter(undefined); choose(p) }} />
      <div className="th-lists">
        <h2><LocateFixed size={16}/>{pin ? 'نزدیک‌ترین نشان‌ها' : 'اولویت بازدید'}</h2>
        <div className="th-list">
          {nearby.slice(0,limit).map(t => <button key={t.id} aria-pressed={t.id === target?.id}
            onClick={() => choose({...t,target:t})}>
            <i style={{background:kinds[t.kind].color}}/><span>{kinds[t.kind].title}
              <small>منطقه {fa(t.district)} · {pin ? fa(distance(t,pin))+' متر تا نقطه' : t.distance ?
                'فاصلهٔ دو سر '+fa(t.distance,1)+' متر' : 'اولویت '+fa(t.priority)}</small></span>
            <ArrowUpLeft size={15}/>
          </button>)}
          {!nearby.length && <p>در این انتخاب نشانی نداریم. کمبود داده می‌تواند علت آن باشد.</p>}
        </div>
        {nearby.length > limit && <button className="th-more" onClick={() => setLimit(limit+20)}>نمایش بیشتر</button>}
      </div>
      <p className="th-source">زمان‌ها به وقت تهران‌اند. تاریخ نقشه زمان بازدید میدانی نیست. دادهٔ پایه از <a href="https://download.geofabrik.de/asia/iran.html" target="_blank" rel="noreferrer">Geofabrik</a> · <a href="./tehran/index.json" download>دریافت فهرست شهر</a></p>
    </aside>
  </main>
}

export default function Tehran({ metro }: { metro: boolean }) {
  const [map,setMap] = useState<MapData>()
  const [error, failed] = useState(false)
  useEffect(() => {
    let active = true
    Promise.all([get('tehran/index.json'), get('tehran/overview.json')]).then(([data,items]) => {
      if (active) setMap({data,base:prepare(items)})
    }).catch(() => { if (active) failed(true) })
    return () => {active = false}
  },[])
  if (map && metro) return <Metro {...map}/>
  return map ? <MapPage {...map}/> : <main className="page">
    {error ? <><p>دریافت نقشهٔ شهر ممکن نشد.</p><button className="primary" onClick={() => location.reload()}>تلاش دوباره</button>
      <a className="out" href="#atlas">اطلس تئاتر شهر</a></> : 'در حال آماده‌سازی نقشهٔ تهران…'}
  </main>
}
