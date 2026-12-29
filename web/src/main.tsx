// SPDX-License-Identifier: MIT
import { lazy, Suspense, useState, useEffect, useRef, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowDownToLine,
  ArrowLeft,
  ArrowUpLeft,
  ArrowUpRight,
  BookOpenText,
  Box,
  ChartColumn,
  ChevronDown,
  CircleDot,
  Database,
  DoorOpen,
  Download,
  FileJson,
  Footprints,
  GitCompareArrows,
  Info,
  Layers3,
  Map as MapIcon,
  MapPin,
  Navigation2,
  Route,
  ScanLine,
  TrainFront,
  BusFront,
  Search,
  FileSpreadsheet,
  Landmark,
  Crosshair,
} from 'lucide-react'
import { get, repo, docs, fa, type AtlasData, type City, type MapLayers } from './data'
import { MapScene } from './MapScene'
import { parseReport, type Report, type Key } from './report'
import './styles.css'
import Study from './Study'
import type { Probe } from './ProbeDetails'
type Data = { probe: Probe; atlas: AtlasData; city: City; report: Report; names: Record<Key, string> }
const Compare = lazy(() => import('./Compare'))
const Tehran = lazy(() => import('./Tehran'))
const FieldReview = lazy(() => import('./FieldReview'))
type Tab = 'field' | 'metro' | 'tehran' | 'study' | 'atlas' | 'comparison' | 'research'
const tabs = [
  ['tehran', 'تهران', MapIcon],
  ['atlas', 'تئاتر شهر', TrainFront],
  ['study', 'پژوهش', ChartColumn],
  ['comparison', 'مدل‌ها', GitCompareArrows],
  ['research', 'داده‌ها', Database],
] as const
function getTab(): Tab {
  if (location.hash === '#field') return 'field'
  if (location.hash.split('/')[0] === '#metro') return 'metro'
  return tabs.find((t) => '#' + t[0] === location.hash.split('/')[0])?.[0] ?? 'tehran'
}
function External({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a className="out" href={href} rel="noreferrer" target="_blank">
      {children}
      <ArrowUpLeft size={16} />
    </a>
  )
}
function Github() {
  return (
    <a
      className="github"
      href={repo}
      rel="noreferrer"
      target="_blank"
      title="مخزن گیت‌هاب"
      aria-label="مخزن گیت‌هاب"
    >
      <svg viewBox="0 0 24 24" width="21" fill="currentColor" aria-hidden="true">
        <path d="M12 .7a11.6 11.6 0 0 0-3.66 22.61c.57.1.79-.25.79-.56l-.01-2.2c-3.24.71-3.92-1.37-3.92-1.37-.53-1.35-1.3-1.71-1.3-1.71-1.05-.72.08-.71.08-.71 1.17.08 1.79 1.2 1.79 1.2 1.03 1.78 2.72 1.27 3.39.97.1-.75.41-1.26.74-1.55-2.58-.29-5.29-1.3-5.29-5.75 0-1.27.45-2.31 1.2-3.12-.12-.3-.52-1.48.12-3.08 0 0 .98-.31 3.19 1.19a11 11 0 0 1 5.82 0c2.21-1.5 3.18-1.19 3.18-1.19.65 1.6.25 2.78.12 3.08.75.81 1.2 1.85 1.2 3.12 0 4.46-2.72 5.45-5.31 5.74.42.37.79 1.07.79 2.15l-.02 3.23c0 .31.22.67.8.56A11.6 11.6 0 0 0 12 .7Z" />
      </svg>
    </a>
  )
}
const downloads = [
  ['GeoSynapse-GIS.zip', 'لایه‌های نقشه و ایستگاه‌ها', 'ZIP', Layers3],
  ['fieldwork.csv', 'برگهٔ خالی برداشت میدانی', 'CSV', FileSpreadsheet],
  ['study.json', 'نتایج پژوهش و مرجع انسانی', 'JSON', FileJson],
  ['comparison.json', 'گزارش مقایسهٔ عمومی', 'JSON', FileJson],
] as const
function Downloads({ close }: { close?: () => void }) {
  return downloads.map(([file, label, format, Icon]) => (
    <a className="download" key={file} href={'./data/' + file} download onClick={close}>
      <Icon size={19} />
      <span>{label}</span>
      <small>{format}</small>
      <ArrowDownToLine size={16} />
    </a>
  ))
}
function Header({ tab }: { tab: Tab }) {
  const [show, set] = useState(false)
  const menu = useRef<HTMLDivElement>(null)
  useEffect(() => set(false), [tab])
  useEffect(() => {
    const click = (e: Event) => {
      if (!menu.current?.contains(e.target as Node)) set(false)
    }
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') set(false)
    }
    document.addEventListener('pointerdown', click)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', click)
      document.removeEventListener('keydown', key)
    }
  }, [])
  return (
    <header className="top">
      <a href="#tehran" className="brand">
        <img src="./brand.svg" alt="" />
        <span dir="ltr">
          Geo<b>Synapse</b>
        </span>
      </a>
      <nav aria-label="بخش‌ها">
        {tabs.map(([id, label, Icon]) => (
          <a key={id} href={'#' + id} aria-current={tab === id ? 'page' : undefined}>
            <Icon size={18} />
            {label}
          </a>
        ))}
      </nav>
      <div className="actions">
        <Github />
        <div className="download-wrap" ref={menu}>
          <button className="primary" aria-expanded={show} onClick={() => set(!show)}>
            <Download size={17} />
            دریافت داده‌ها
            <ChevronDown size={15} />
          </button>
          {show && (
            <div className="glass menu">
              <Downloads close={() => set(false)} />
            </div>
          )}
        </div>
      </div>
    </header>
  )
}
const layerList = [
  ['route', 'مسیر قابل دسترس', Route],
  ['gates', 'ورودی‌های ایستگاه', DoorOpen],
  ['samples', 'نقاط برداشت', Crosshair],
  ['buildings', 'حجم ساختمان‌ها', Box],
] as const
function Atlas({ data }: { data: Data }) {
  const { scenarios, gates } = data.atlas
  const [index, setIndex] = useState(2)
  const [layers, setLayers] = useState<MapLayers>({
    route: true,
    gates: true,
    samples: true,
    buildings: true,
  })
  const [help, setHelp] = useState(false)
  const range = scenarios[index]
  return (
    <main className="atlas">
      <MapScene s={range} gates={gates} layers={layers} city={data.city} range={index} />
      <section className="sidebar glass">
        <div className="place">
          <div className="row">
            <div className="kicker">
              <MapPin size={15} /> تهران، منطقهٔ ۱۱
            </div>
            <span className="category">
              <TrainFront size={14} />
              مترو
            </span>
          </div>
          <h1>ایستگاه تئاتر شهر</h1>
          <p>تقاطع خیابان ولیعصر و انقلاب</p>
        </div>
        <div className="metrics">
          <div className="row">
            <span className="title">
              <Footprints size={18} />
              فاصلهٔ پیاده‌روی
            </span>
            <button
              className="help"
              aria-expanded={help}
              aria-label="توضیح فاصلهٔ پیاده‌روی"
              onClick={() => setHelp(!help)}
            >
              <Info size={17} />
            </button>
          </div>
          {help && (
            <div className="note">
              فاصله روی شبکه از نزدیک‌ترین ورودی محاسبه شده است. نشان قرمز مربوط به ورودی تأییدنشده است. برای
              یافتن یک نقطه، نام ایستگاه را روی نقشه انتخاب کنید. دایره‌ها فقط مقیاس فاصلهٔ مستقیم از مرکز
              ایستگاه را نشان می‌دهند. اتصال‌ها نیاز به بررسی میدانی دارند.
            </div>
          )}
          <div className="choices" role="group" aria-label="فاصلهٔ پیاده‌روی">
            {scenarios.map((s, i) => (
              <button aria-pressed={i === index} key={i} onClick={() => setIndex(i)}>
                {fa(s.radius_m)} متر
              </button>
            ))}
          </div>
          <div className="metric-main" aria-live="polite">
            <div>
              <span>طول مسیرهای قابل دسترس</span>
              <strong>
                {fa(range.reachable_m, 1)} <small>متر</small>
              </strong>
            </div>
            <svg
              viewBox="0 0 94 72"
              width="94"
              height="72"
              aria-label="طول تجمعی مسیر در سه محدوده"
              role="img"
            >
              {scenarios.map((s, i) => {
                const height = (49 * s.reachable_m) / scenarios[2].reachable_m
                return (
                  <g key={i} transform={'translate(' + (i * 31 + 6) + ' 0)'}>
                    <rect x="0" y="4" width="19" height="51" rx="4" fill="#273b4e" />
                    <rect
                      x="0"
                      y={55 - height}
                      width="19"
                      height={height}
                      rx="4"
                      fill={i === index ? '#44ebc8' : '#347270'}
                    />
                    <text
                      x="9.5"
                      y="69"
                      textAnchor="middle"
                      fill={i === index ? '#68f8d8' : '#9aafc0'}
                      fontSize="10"
                    >
                      {fa(s.radius_m)}
                    </text>
                  </g>
                )
              })}
            </svg>
          </div>
          <div className="pair">
            <div>
              <span>
                <CircleDot size={16} />
                نقطهٔ برداشت
              </span>
              <strong>{fa(range.samples.length)}</strong>
            </div>
            <div>
              <span>
                <DoorOpen size={16} />
                ورودی متصل
              </span>
              <strong>
                {fa(gates.filter((g) => g.included).length)} <small>از {fa(gates.length)}</small>
              </strong>
            </div>
          </div>
        </div>
        <div className="layers">
          <h2 className="title">
            <Layers3 size={18} />
            لایه‌های نقشه
          </h2>
          {layerList.map(([id, name, Icon]) => (
            <button
              key={id}
              role="switch"
              aria-checked={layers[id]}
              className={'layer ' + id}
              onClick={() => setLayers((o) => ({ ...o, [id]: !o[id] }))}
            >
              <Icon size={17} />
              {name}
              <span className="switch" />
            </button>
          ))}
        </div>
        <a className="next" href="#study">
          <ChartColumn size={18} />
          نتایج ارزیابی مدل‌ها
          <ArrowLeft size={17} />
        </a>
      </section>
    </main>
  )
}

function Research({ data }: { data: Data }) {
  const [mode, setMode] = useState('all'),
    [query, setQuery] = useState('')
  const clean = (s: string) => s.replace(/[یي]/g, 'ی').replace(/[کك]/g, 'ک').replace(/[\s‌]/g, '')
  const list = data.atlas.stations.filter(
    (s) => (mode === 'all' || s.mode === mode) && clean(s.name).includes(clean(query)),
  )
  return (
    <main className="page">
      <div className="intro">
        <div>
          <span className="kicker">
            <BookOpenText size={16} />
            روش پژوهش
          </span>
          <h1>داده‌ها و ایستگاه‌ها</h1>
          <p>منابع نقشه، نقاط پیشنهادی و ضوابط ورود تصاویر به مطالعه</p>
        </div>
        <External href={docs + 'RESEARCH_PLAN_FA.md'}>برنامهٔ پژوهش</External>
      </div>
      <div className="research-grid">
        <section className="sheet">
          <h2>
            <Navigation2 />
            ایستگاه‌های پیشنهادی برای بازدید
          </h2>
          <p>
            از بین ۱۲۰ نامزد مترو و ۲۸۲ نامزد اتوبوس تندرو، برای هر گروه پنج ایستگاه انتخاب شد. موقعیت‌ها
            تقریبی‌اند و اتصال به مسیر پیاده هنوز تأیید میدانی نشده است.
          </p>
          <div className="row searchbar">
            <label className="search">
              <Search size={16} />
              <input
                type="search"
                aria-label="جست‌وجوی ایستگاه"
                placeholder="نام ایستگاه"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <div className="choices">
              {[
                ['all', 'همه'],
                ['metro', 'مترو'],
                ['brt', 'BRT'],
              ].map(([id, title]) => (
                <button key={id} aria-pressed={mode === id} onClick={() => setMode(id)}>
                  {title}
                </button>
              ))}
            </div>
          </div>
          <table className="stops">
            <thead>
              <tr>
                <th>ایستگاه</th>
                <th>خط</th>
                <th>راه‌های ثبت‌شده</th>
                <th>نقشه</th>
              </tr>
            </thead>
            <tbody>
              {list.map((s) => (
                <tr key={s.name + s.mode}>
                  <td>
                    {s.mode === 'metro' ? <TrainFront /> : <BusFront />} {s.name}
                  </td>
                  <td>{fa(Number(s.lines))}</td>
                  <td>{fa(s.ways)}</td>
                  <td>
                    <a
                      aria-label={'موقعیت ' + s.name}
                      href={
                        'https://www.openstreetmap.org/?mlat=' +
                        s.lat +
                        '&mlon=' +
                        s.lon +
                        '#map=18/' +
                        s.lat +
                        '/' +
                        s.lon
                      }
                      target="_blank"
                      rel="noreferrer"
                    >
                      <ArrowUpRight />
                    </a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!list.length && <p role="status">ایستگاهی با این نام و نوع پیدا نشد.</p>}
          <div>
            <a className="out" href="#study/stops">
              طول مسیرهای متصل در ۱۰ برش ایستگاهی <ArrowUpLeft size={16} />
            </a>
          </div>
          <External href={docs + 'STOP_AUDIT.md'}>جزئیات تطبیق ایستگاه‌ها</External>
        </section>
        <aside>
          <section className="sheet">
            <h2>
              <Download />
              فایل‌های عمومی
            </h2>
            <Downloads />
          </section>
          <section className="sheet">
            <h2>
              <Landmark />
              دربارهٔ نقشه
            </h2>
            <p>
              دادهٔ ۲۷ دسامبر ۲۰۲۶ از OpenStreetMap شامل ۸ ورودی و ۹۲ قطعهٔ مسیر است. ۴۰ قطعه به ورودی‌های
              انتخابی متصل نیستند. هنوز هیچ مسیری نمرهٔ تأییدشده ندارد.
            </p>
            <p>
              از ۲۱۶ ساختمان، ارتفاع ۲ مورد در نقشه ثبت شده، ۱۸ مورد از تعداد طبقات به دست آمده و ۱۹۶ مورد فقط
              برای نمایش حجم تخمین زده شده است.
            </p>
            <External href={docs + 'CITY_CONTEXT.md'}>ساخت نمای سه‌بعدی</External>
            <External href="https://www.openstreetmap.org/copyright">
              © OpenStreetMap contributors · ODbL
            </External>
          </section>
          <section className="sheet">
            <h2>
              <ScanLine />
              اعتبارسنجی انسانی
            </h2>
            <p>
              برای هر عکس سه شهروند و سه کارشناس جداگانه پاسخ می‌دهند. عکس‌های پایلوت، اعتبارسنجی و مطالعهٔ
              اصلی جدا نگه داشته می‌شوند.
            </p>
            <External href={docs + 'HUMAN_PANELS.md'}>راهنمای ارزیابی</External>
          </section>
          <a className="out notices" href="./notices.txt" target="_blank" rel="noreferrer">
            مجوز داده‌ها، ابزارها و قلم‌ها
            <ArrowUpLeft size={15} />
          </a>
        </aside>
      </div>
    </main>
  )
}
function App() {
  const [data, setData] = useState<Data>()
  const [error, setError] = useState(false)
  const [tab, setTab] = useState(getTab)
  useEffect(() => {
    if (tab === 'tehran' || tab === 'field' || tab === 'metro' || data) return
    let active = true
    Promise.all([get('data/atlas.json'), get('city.json'), get('data/comparison.json'),
      get('data/names.json'), get('data/public-views.json')])
      .then(([atlas, city, report, names, probe]) => {
        if (active) setData({ atlas, city, report: parseReport(JSON.stringify(report)), names, probe })
      })
      .catch(() => { if (active) setError(true) })
    return () => { active = false }
  }, [tab, data])
  const [uploaded, upload] = useState<Report | null>(null)
  useEffect(() => {
    const change = () => {
      setTab(getTab())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])
  return (
    <>
      <Header tab={tab === 'metro' || tab === 'field' ? 'tehran' : tab} />
      {tab === 'field' ? (
        <Suspense fallback={<main className="page">در حال بارگذاری فرم…</main>}><FieldReview /></Suspense>
      ) : tab === 'tehran' || tab === 'metro' ? (
        <Suspense fallback={<main className="page">در حال بارگذاری نقشه…</main>}><Tehran metro={tab === 'metro'} /></Suspense>
      ) : !data ? (
        <main className="page">{error ? <button className="primary" onClick={() => location.reload()}>خطا در دریافت داده‌ها · تلاش دوباره</button> : 'در حال بارگذاری…'}</main>
      ) : tab === 'atlas' ? (
        <Atlas data={data} />
      ) : tab === 'study' ? (
        <Study names={data.names} />
      ) : tab === 'research' ? (
        <Research data={data} />
      ) : (
        <Suspense fallback={<main className="page">در حال بارگذاری نتایج…</main>}>
          <Compare probe={data.probe} names={data.names} demo={data.report} uploaded={uploaded} upload={upload}/>
        </Suspense>
      )}
    </>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
