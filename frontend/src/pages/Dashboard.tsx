import { useMemo, useRef, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import L from 'leaflet'
import MapView, { type LayerKey } from '../components/MapView'
import LineChart from '../components/LineChart'
import ThemeToggle from '../components/ThemeToggle'
import {
  ArrowIcon,
  ChipIcon,
  ClockIcon,
  DocIcon,
  GridIcon,
  LogoIcon,
  MapIcon,
  MenuIcon,
  PulseIcon,
  RainIcon,
  RouteIcon,
} from '../components/Icons'
import {
  dailySample,
  datasets,
  eventSample,
  hotspots,
  modelRows,
  monthlySample,
  results,
  tideRows,
} from '../data/project'

type PageKey = 'overview' | 'map' | 'predictions' | 'waterlogging' | 'rainfall' | 'events' | 'model' | 'reports'

const PAGES: { key: PageKey; label: string; icon: ReactNode }[] = [
  { key: 'overview', label: 'Overview', icon: <GridIcon /> },
  { key: 'map', label: 'Flood Map', icon: <MapIcon /> },
  { key: 'predictions', label: 'Predictions', icon: <PulseIcon /> },
  { key: 'waterlogging', label: 'Route Waterlogging', icon: <RouteIcon /> },
  { key: 'rainfall', label: 'Rainfall Analytics', icon: <RainIcon /> },
  { key: 'events', label: 'Historical Events', icon: <ClockIcon /> },
  { key: 'model', label: 'Model Intelligence', icon: <ChipIcon /> },
  { key: 'reports', label: 'Reports & Sources', icon: <DocIcon /> },
]

const TITLES = Object.fromEntries(PAGES.map((p) => [p.key, p.label])) as Record<PageKey, string>

const THRESHOLD = 27

/* ------------------------------ Overview ------------------------------ */

function Overview({ go }: { go: (p: PageKey) => void }) {
  return (
    <>
      <div className="head">
        <div>
          <h1>Flood conditions, in focus.</h1>
          <p className="sub">
            A workspace for Mumbai's rainfall signals, terrain and tide context, waterlogging labels and model results.
          </p>
        </div>
        <button className="btn primary" onClick={() => go('predictions')}>
          Run a scenario <ArrowIcon size={14} />
        </button>
      </div>
      <div className="grid kpis">
        <div className="card">
          <div className="klabel">Study area</div>
          <div className="kvalue">24 wards</div>
          <div className="kfoot">BMC ward polygons · 96,432 ward-days</div>
        </div>
        <div className="card">
          <div className="klabel">Rainfall archive</div>
          <div className="kvalue">2015–2026</div>
          <div className="kfoot">Open-Meteo hourly and daily · 3 Mumbai points</div>
        </div>
        <div className="card">
          <div className="klabel">Best test ROC-AUC</div>
          <div className="kvalue accent">0.893</div>
          <div className="kfoot">Logistic on daily rainfall · 2024–2025</div>
        </div>
        <div className="card">
          <div className="klabel">PR lift over random</div>
          <div className="kvalue">15.3×</div>
          <div className="kfoot">PR-AUC 0.206 · positives 1.35%</div>
        </div>
      </div>
      <div className="grid two">
        <div className="card">
          <div className="cardtop">
            <h3 className="sectiontitle">Mumbai spatial overview</h3>
            <button className="btn" onClick={() => go('map')}>
              Open map <ArrowIcon size={13} />
            </button>
          </div>
          <MapView hotspots={hotspots} layers={['events', 'risk']} height={330} />
        </div>
        <div className="card">
          <div className="cardtop">
            <h3 className="sectiontitle">Daily rainfall</h3>
            <span className="tag">Sample series</span>
          </div>
          <LineChart labels={dailySample.labels} data={dailySample.data} height={230} />
          <p className="sub">
            Sampled daily values for July. Replace with the processed Open-Meteo or IMD series before reporting results.
          </p>
        </div>
      </div>
      <div className="grid three" style={{ marginTop: 16 }}>
        <div className="card">
          <h3 className="sectiontitle">Terrain context</h3>
          <p className="sub">
            SRTM elevation and slope mark low-lying ground. Ward mean elevation runs from 6.2 m to 82.7 m. It is ground elevation, not water depth.
          </p>
        </div>
        <div className="card">
          <h3 className="sectiontitle">Surface and drainage</h3>
          <p className="sub">
            OSM drainage (876 drains, 330 streams) and WorldCover land cover give the built, green and water share of each ward.
          </p>
        </div>
        <div className="card">
          <h3 className="sectiontitle">Tide context</h3>
          <p className="sub">
            FES2014b tide at 4 validated wet cells, checked against the INCOIS Mumbai gauge (r = 0.9725, RMSE 0.241 m).
          </p>
        </div>
      </div>
    </>
  )
}

/* ------------------------------ Flood Map ------------------------------ */

function FloodMap() {
  const [layers, setLayers] = useState<LayerKey[]>(['events', 'risk'])
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const [marker, setMarker] = useState<{ lat: number; lon: number; label: string } | null>(null)
  const [center, setCenter] = useState<[number, number]>([19.076, 72.8777])

  const toggle = (k: LayerKey) => setLayers((l) => (l.includes(k) ? l.filter((x) => x !== k) : [...l, k]))

  const search = async () => {
    const q = query.trim()
    if (!q) {
      setStatus('Enter a location to search.')
      return
    }
    setBusy(true)
    setStatus('Finding location…')
    try {
      const res = await fetch(
        `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&countrycodes=in&q=${encodeURIComponent(q + ', Mumbai')}`,
        { headers: { 'Accept-Language': 'en' } },
      )
      if (!res.ok) throw new Error('Location search service unavailable')
      const d = await res.json()
      if (!d.length) throw new Error(`Could not find: ${q}. Try a more specific Mumbai address.`)
      setMarker({ lat: Number(d[0].lat), lon: Number(d[0].lon), label: String(d[0].display_name) })
      setStatus(String(d[0].display_name))
    } catch (e) {
      setStatus(e instanceof Error ? e.message : 'Search failed')
    } finally {
      setBusy(false)
    }
  }

  const reset = () => {
    setMarker(null)
    setCenter([19.076, 72.8777])
    setStatus('')
    setQuery('')
  }

  const LAYERS: { k: LayerKey; label: string }[] = [
    { k: 'events', label: 'Illustrative sample points' },
    { k: 'risk', label: 'Conceptual risk zones' },
    { k: 'wards', label: 'Ward and corridor context' },
    { k: 'elevation', label: 'Elevation · SRTM' },
    { k: 'land', label: 'Land cover · WorldCover' },
  ]

  return (
    <>
      <div className="head">
        <div>
          <h1>Mumbai flood map.</h1>
          <p className="sub">
            Explore the city base map and switch conceptual overlays for sample points, terrain and land-cover context.
          </p>
        </div>
        <span className="tag">Layer preview</span>
      </div>
      <div className="maptools">
        <div className="searchrow">
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && search()}
            placeholder="Search a place in Mumbai, for example Dadar"
            aria-label="Search a location on the flood map"
          />
          <button className="btn primary" onClick={search} disabled={busy}>
            {busy ? 'Searching…' : 'Search location'}
          </button>
        </div>
        <button className="btn" onClick={reset}>
          Reset Mumbai view
        </button>
        <span className="status-text" aria-live="polite">
          {status}
        </span>
      </div>
      <div className="maprow">
        <div className="card">
          <MapView hotspots={hotspots} layers={layers} height={560} marker={marker} center={center} />
          <div className="legend">
            <span>
              <i className="dot red" />
              Illustrative sample point
            </span>
            <span>
              <i className="dot amber" />
              Conceptual risk zone
            </span>
            <span>
              <i className="dot aqua" />
              Ward and corridor context
            </span>
          </div>
        </div>
        <div className="card mapaside">
          <div className="cardtop">
            <h3 className="sectiontitle">Map layers</h3>
            <span className="tag">Toggle</span>
          </div>
          {LAYERS.map((l) => (
            <div className="layer" key={l.k}>
              <span>{l.label}</span>
              <button
                className={`switch ${layers.includes(l.k) ? 'on' : ''}`}
                onClick={() => toggle(l.k)}
                role="switch"
                aria-checked={layers.includes(l.k)}
                aria-label={l.label}
              />
            </div>
          ))}
          <p className="sub small">
            These overlays are sample shapes for layout review. They do not show current or verified flood extent.
          </p>
        </div>
      </div>
    </>
  )
}

/* ------------------------------ Predictions ------------------------------ */

function Predictions() {
  const [rain, setRain] = useState(85)
  const [duration, setDuration] = useState(6)
  const [region, setRegion] = useState('Greater Mumbai')
  const [date, setDate] = useState('2024-07-20')
  const [elevation, setElevation] = useState('')
  const [show, setShow] = useState(false)

  const valid = Number.isFinite(rain) && rain >= 0 && Number.isFinite(duration) && duration > 0

  return (
    <>
      <div className="head">
        <div>
          <h1>Prediction centre.</h1>
          <p className="sub">
            Check a rainfall scenario against the validated 3-hour rainfall rule and see the model results that sit behind it.
          </p>
        </div>
        <span className="tag">Simple rule, not the full model</span>
      </div>
      <div className="grid two">
        <div className="card">
          <div className="cardtop">
            <h3 className="sectiontitle">Scenario inputs</h3>
            <span className="tag">EDIT VALUES</span>
          </div>
          <div className="formgrid">
            <div className="field">
              <label htmlFor="p-region">Study region</label>
              <select id="p-region" value={region} onChange={(e) => setRegion(e.target.value)}>
                <option>Greater Mumbai</option>
                <option>Island City</option>
                <option>Eastern Suburbs</option>
                <option>Western Suburbs</option>
              </select>
            </div>
            <div className="field">
              <label htmlFor="p-date">Scenario date</label>
              <input id="p-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="p-rain">Max 3-hour rainfall (mm)</label>
              <input id="p-rain" type="number" min={0} max={300} value={rain} onChange={(e) => setRain(Number(e.target.value))} />
            </div>
            <div className="field">
              <label htmlFor="p-dur">Rainfall duration (hours)</label>
              <input id="p-dur" type="number" min={1} max={72} value={duration} onChange={(e) => setDuration(Number(e.target.value))} />
            </div>
            <div className="field">
              <label htmlFor="p-elev">Elevation (m, optional)</label>
              <input id="p-elev" type="number" placeholder="Add SRTM value" value={elevation} onChange={(e) => setElevation(e.target.value)} />
            </div>
          </div>
          <p className="sub">
            Average intensity: {valid && duration > 0 ? (rain / duration).toFixed(1) : '—'} mm per hour.
          </p>
          <button className="btn primary" onClick={() => setShow(true)} disabled={!valid}>
            Run rule check <ArrowIcon size={14} />
          </button>
          {show && valid && (
            <div className="result show">
              <div className="eyebrow">Rule result</div>
              <div className="risk" style={{ color: rain >= THRESHOLD ? 'var(--red)' : 'var(--green)' }}>
                {rain >= THRESHOLD ? 'Flood likely' : 'Below alert threshold'}
              </div>
              <p className="sub">
                {rain >= THRESHOLD
                  ? `The 3-hour rainfall of ${rain} mm meets or passes the validated threshold of 27 mm. On the test years, this rule reached recall 0.360 with a false-alarm rate of 0.021.`
                  : `The 3-hour rainfall of ${rain} mm is under the validated threshold of 27 mm. It sits in the lower band of the rule.`}
              </p>
              <div className="riskbar">
                <span style={{ width: `${Math.min(100, (rain / 60) * 100)}%` }} />
              </div>
              <div className="statline">
                <span>Region and date</span>
                <b>
                  {region} · {date}
                </b>
              </div>
              <div className="statline">
                <span>Rainfall and duration</span>
                <b>
                  {rain} mm · {duration} h
                </b>
              </div>
              <div className="statline">
                <span>Elevation input</span>
                <b>{elevation ? `${elevation} m` : 'Not given'}</b>
              </div>
              <div className="statline">
                <span>Model probability or confidence</span>
                <b>Not available here</b>
              </div>
            </div>
          )}
        </div>
        <div className="card">
          <div className="cardtop">
            <h3 className="sectiontitle">Where this rule comes from</h3>
            <span className="tag">Test years 2024–2025</span>
          </div>
          <div className="statline">
            <span>Rule</span>
            <b>3-hour rain ≥ 27 mm</b>
          </div>
          <div className="statline">
            <span>Recall</span>
            <b>0.360</b>
          </div>
          <div className="statline">
            <span>False alarm rate</span>
            <b>0.021</b>
          </div>
          <div className="statline">
            <span>Precision</span>
            <b>0.186</b>
          </div>
          <div className="statline">
            <span>ROC-AUC</span>
            <b>0.885</b>
          </div>
          <div className="statline">
            <span>PR lift over random</span>
            <b>10.4×</b>
          </div>
          <div className="notice warn">
            <b>Not a trained-model call.</b> The logistic model on daily rainfall ranks better (PR-AUC 0.206). The browser demo uses
            the simple rule because it needs one input and stays honest. Elevation and land cover added no signal in testing
            (AUC ≈ 0.50).
          </div>
        </div>
      </div>
    </>
  )
}

/* ------------------------------ Route Waterlogging ------------------------------ */

type Place = { lat: number; lon: number; label: string }

async function geocode(q: string): Promise<Place> {
  const res = await fetch(
    `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=1&countrycodes=in&q=${encodeURIComponent(q)}`,
    { headers: { 'Accept-Language': 'en' } },
  )
  if (!res.ok) throw new Error('Location search service unavailable')
  const d = await res.json()
  if (!d.length) throw new Error(`Could not find: ${q}. Try a more specific Mumbai address.`)
  return { lat: Number(d[0].lat), lon: Number(d[0].lon), label: String(d[0].display_name) }
}

function distanceToLine(p: [number, number], coords: [number, number][]) {
  let best = Infinity
  for (let i = 1; i < coords.length; i++) {
    const a = coords[i - 1]
    const b = coords[i]
    const [lat, lon] = p
    const x = (lon - a[1]) * Math.cos((lat * Math.PI) / 180)
    const y = lat - a[0]
    const dx = (b[1] - a[1]) * Math.cos((lat * Math.PI) / 180)
    const dy = b[0] - a[0]
    const t = Math.max(0, Math.min(1, (x * dx + y * dy) / (dx * dx + dy * dy || 1)))
    const d = Math.hypot(x - t * dx, y - t * dy) * 111
    best = Math.min(best, d)
  }
  return best
}

function RouteWaterlogging() {
  const mapEl = useRef<HTMLDivElement>(null)
  const mapRef = useRef<L.Map | null>(null)
  const routeLayer = useRef<L.LayerGroup | null>(null)
  const initRef = useRef(false)

  const [origin, setOrigin] = useState('Dadar Railway Station, Mumbai')
  const [destination, setDestination] = useState('Bandra Kurla Complex, Mumbai')
  const [status, setStatus] = useState<{ tone: '' | 'alert' | 'safe'; html: string }>({
    tone: '',
    html: 'Ready. Choose your locations and check the route.',
  })
  const [busy, setBusy] = useState(false)

  const ensureMap = () => {
    if (initRef.current || !mapEl.current) return
    const map = L.map(mapEl.current).setView([19.076, 72.8777], 11)
    L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
      attribution: 'Tiles &copy; Esri',
      maxZoom: 18,
    }).addTo(map)
    const group = L.layerGroup().addTo(map)
    hotspots.forEach((h) =>
      L.circleMarker([h.lat, h.lon], { radius: 7, color: '#FF6B5E', weight: 2, fillColor: '#FF6B5E', fillOpacity: 0.85 })
        .bindPopup(`<b>${h.name}</b><br><span class="map-pop-alert">Illustrative sample point</span>`)
        .addTo(group),
    )
    routeLayer.current = L.layerGroup().addTo(map)
    mapRef.current = map
    initRef.current = true
  }

  const checkRoute = async () => {
    ensureMap()
    const map = mapRef.current!
    setBusy(true)
    setStatus({ tone: '', html: 'Searching for both places and calculating a road route…' })
    try {
      const [a, b] = await Promise.all([geocode(origin), geocode(destination)])
      const res = await fetch(
        `https://router.project-osrm.org/route/v1/driving/${a.lon},${a.lat};${b.lon},${b.lat}?overview=full&geometries=geojson&steps=false`,
      )
      if (!res.ok) throw new Error('Routing service unavailable')
      const data = await res.json()
      if (data.code !== 'Ok' || !data.routes.length) throw new Error('No driving route found for these locations.')
      const route = data.routes[0]
      const coords: [number, number][] = route.geometry.coordinates.map((c: [number, number]) => [c[1], c[0]])
      routeLayer.current!.clearLayers()
      const line = L.polyline(coords, { color: '#3FD9E8', weight: 5, opacity: 0.9 }).addTo(routeLayer.current!)
      L.marker([a.lat, a.lon]).addTo(routeLayer.current!).bindPopup('Origin<br>' + a.label)
      L.marker([b.lat, b.lon]).addTo(routeLayer.current!).bindPopup('Destination<br>' + b.label)
      map.fitBounds(line.getBounds(), { padding: [35, 35] })
      const near = hotspots
        .map((h) => ({ ...h, d: distanceToLine([h.lat, h.lon], coords) }))
        .filter((h) => h.d < 0.75)
        .sort((x, y) => x.d - y.d)
      const km = (route.distance / 1000).toFixed(1)
      const mins = Math.round(route.duration / 60)
      if (near.length) {
        setStatus({
          tone: 'alert',
          html: `<b>${near.length} illustrative sample point(s) near this route</b><br>Route: ${km} km · estimated driving time ${mins} min.<br><br>${near
            .map((h) => '• ' + h.name)
            .join('<br>')}<br><br><b>These are sample markers only, not confirmed flood reports.</b>`,
        })
      } else {
        setStatus({
          tone: 'safe',
          html: `<b>No sample point matched this route.</b><br>Route: ${km} km · estimated driving time ${mins} min.<br><br>This does not mean the route is free of flooding. The sample list is not live.`,
        })
      }
    } catch (e) {
      setStatus({ tone: 'alert', html: (e instanceof Error ? e.message : 'Route check failed') + ' Check your internet connection and try again.' })
    } finally {
      setBusy(false)
    }
  }

  const swap = () => {
    setOrigin(destination)
    setDestination(origin)
  }

  return (
    <>
      <div className="head">
        <div>
          <h1>Check a route for waterlogging.</h1>
          <p className="sub">
            Enter an origin and destination in Mumbai. The page draws a road route and checks it against labelled sample points.
          </p>
        </div>
        <span className="tag">Route demo, not live alerts</span>
      </div>
      <div className="routegrid">
        <div className="card">
          <h3 className="sectiontitle">Plan your journey</h3>
          <p className="routeinfo">Use a full place name or address. Examples: Dadar Railway Station, Mumbai; BKC, Mumbai.</p>
          <div className="field">
            <label htmlFor="origin">Starting location</label>
            <input id="origin" value={origin} onChange={(e) => setOrigin(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="destination">Destination</label>
            <input id="destination" value={destination} onChange={(e) => setDestination(e.target.value)} />
          </div>
          <button className="btn primary full" onClick={checkRoute} disabled={busy}>
            {busy ? 'Finding route…' : 'Find route and check sample points'}
          </button>
          <button className="btn full" onClick={swap} style={{ marginTop: 8 }}>
            Swap origin and destination
          </button>
          <div className={`route-status ${status.tone}`} dangerouslySetInnerHTML={{ __html: status.html }} />
        </div>
        <div className="card">
          <div ref={mapEl} className="map" style={{ height: 560 }} />
          <div className="legend">
            <span>
              <i className="dot aqua" />
              Calculated road route
            </span>
            <span>
              <i className="dot red" />
              Illustrative sample point
            </span>
          </div>
        </div>
      </div>
    </>
  )
}

/* ------------------------------ Rainfall ------------------------------ */

function Rainfall() {
  return (
    <>
      <div className="head">
        <div>
          <h1>Rainfall analytics.</h1>
          <p className="sub">
            Compare daily and monthly rainfall, and see how event dates pair with the rain signal.
          </p>
        </div>
        <span className="tag">Sample series for preview</span>
      </div>
      <div className="grid two">
        <div className="card">
          <div className="cardtop">
            <h3 className="sectiontitle">Daily rainfall pattern</h3>
            <span className="tag">Interactive</span>
          </div>
          <LineChart labels={dailySample.labels} data={dailySample.data} height={240} />
          <p className="sub">Sample daily values for July. Hover or focus a point to read its value.</p>
        </div>
        <div className="card">
          <div className="cardtop">
            <h3 className="sectiontitle">Monthly rainfall comparison</h3>
            <span className="tag">Sample series</span>
          </div>
          <LineChart labels={monthlySample.labels} data={monthlySample.data} height={240} area={false} />
          <p className="sub">Sample monthly totals. The monsoon peak sits in June to September.</p>
        </div>
      </div>
      <div className="grid two" style={{ marginTop: 16 }}>
        <div className="card">
          <div className="cardtop">
            <h3 className="sectiontitle">Rainfall and flood-event pairing</h3>
            <span className="tag">Sample series</span>
          </div>
          <LineChart labels={eventSample.labels} data={eventSample.data} height={200} unit="rain index" />
          <p className="sub">Sample paired view. Use event dates and matched rainfall values to measure the real relationship.</p>
        </div>
        <div className="card">
          <h3 className="sectiontitle">What the archive holds</h3>
          <div className="statline">
            <span>Open-Meteo daily and hourly</span>
            <b>2015–2026 · 3 points</b>
          </div>
          <div className="statline">
            <span>IMD 0.25° gridded</span>
            <b>1901–2025 · 126 yearly files</b>
          </div>
          <div className="statline">
            <span>NWIC latest district rainfall</span>
            <b>Rolling window</b>
          </div>
          <div className="statline">
            <span>Top feature</span>
            <b>Max 3-hour rain (AUC 0.9355)</b>
          </div>
        </div>
      </div>
    </>
  )
}

/* ------------------------------ Events ------------------------------ */

function Events() {
  const features = [
    { b: '1 · Filter records', s: 'Filter by event date, ward, source and geometry availability.' },
    { b: '2 · Inspect geometry', s: 'Display the recorded polygon and its source metadata on the map.' },
    { b: '3 · Compare rainfall', s: 'Join event dates to daily rainfall for the matching grid or region.' },
    { b: '4 · Review imagery', s: 'Inspect Sentinel-1 or Sentinel-2 scenes where dates fit.' },
  ]
  const fields = [
    ['Event ID', 'Unique source record'],
    ['Date / period', 'Temporal reference'],
    ['Location / ward', 'Spatial grouping'],
    ['Geometry', 'Mapped event extent'],
    ['Source / confidence', 'Traceability and quality'],
  ]
  return (
    <>
      <div className="head">
        <div>
          <h1>Historical event explorer.</h1>
          <p className="sub">
            Review mapped event records, compare locations and connect event dates to rainfall and satellite imagery.
          </p>
        </div>
        <span className="tag">Connect verified event table</span>
      </div>
      <div className="grid two">
        <div className="card">
          <h3 className="sectiontitle">Event review workflow</h3>
          <div className="featurelist" style={{ marginTop: 14 }}>
            {features.map((f) => (
              <div className="feature" key={f.b}>
                <b>{f.b}</b>
                <span>{f.s}</span>
              </div>
            ))}
          </div>
          <div className="notice">
            <b>Label audit.</b> The label file has 4,500 rows and 710 distinct polygon shapes. 350 shapes repeat across years. Cleaning
            kept every row and added flags. Clean labels brought the positive rate from 22.31% down to 1.35% and raised ROC-AUC
            from 0.768 to 0.893.
          </div>
        </div>
        <div className="card">
          <h3 className="sectiontitle">Event record fields</h3>
          <div className="tablewrap">
            <table>
              <thead>
                <tr>
                  <th>Field</th>
                  <th>Purpose</th>
                </tr>
              </thead>
              <tbody>
                {fields.map(([a, b]) => (
                  <tr key={a}>
                    <td>{a}</td>
                    <td>{b}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </>
  )
}

/* ------------------------------ Model ------------------------------ */

function Model() {
  return (
    <>
      <div className="head">
        <div>
          <h1>Model intelligence.</h1>
          <p className="sub">Validation results, the rain-only versus rain and tide test, and the limits of the label data.</p>
        </div>
        <span className="tag">Test years 2024–2025</span>
      </div>
      <div className="grid three">
        <div className="card">
          <div className="klabel">Clean-label ROC-AUC</div>
          <div className="kvalue accent">0.893</div>
          <div className="kfoot">Was 0.768 before cleaning</div>
        </div>
        <div className="card">
          <div className="klabel">PR-AUC</div>
          <div className="kvalue">0.206</div>
          <div className="kfoot">15.3× over random · positives 1.35%</div>
        </div>
        <div className="card">
          <div className="klabel">Accuracy</div>
          <div className="kvalue">86.4%</div>
          <div className="kfoot">Was 71.2% before cleaning</div>
        </div>
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <div className="cardtop">
          <h3 className="sectiontitle">Model comparison on cleaned labels</h3>
          <span className="tag">At validation-tuned threshold</span>
        </div>
        <div className="tablewrap">
          <table>
            <thead>
              <tr>
                <th>Model</th>
                <th>Recall</th>
                <th>False alarm</th>
                <th>Precision</th>
                <th>F1</th>
                <th>ROC-AUC</th>
                <th>PR-AUC</th>
                <th>PR lift</th>
              </tr>
            </thead>
            <tbody>
              {modelRows.map((r) => (
                <tr key={r.model} className={r.best ? 'best' : ''}>
                  <td>
                    {r.model} {r.best && <span className="pill green">Best ranker</span>}
                  </td>
                  <td className="num">{r.recall}</td>
                  <td className="num">{r.fa}</td>
                  <td className="num">{r.prec}</td>
                  <td className="num">{r.f1}</td>
                  <td className="num">{r.roc}</td>
                  <td className="num">{r.pr}</td>
                  <td className="num">{r.lift}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="sub">Adding features hurt every tree model. With 24 wards and about 680 positive events, regularised logistic regression is the right choice.</p>
      </div>

      <div className="grid two" style={{ marginTop: 16 }}>
        <div className="card">
          <div className="cardtop">
            <h3 className="sectiontitle">Rain only vs rain + FES2014 tide</h3>
            <span className="tag">Logistic, same settings</span>
          </div>
          <div className="tablewrap">
            <table>
              <thead>
                <tr>
                  <th>Test metric</th>
                  <th>Rain only</th>
                  <th>Rain + tide</th>
                </tr>
              </thead>
              <tbody>
                {tideRows.map((r) => (
                  <tr key={r.metric}>
                    <td>{r.metric}</td>
                    <td className="num">{r.rain}</td>
                    <td className="num">{r.tide}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="sub">
            The tide block did not improve the rainfall-only baseline. The paired bootstrap interval on the PR-AUC difference is
            −0.0346 [−0.0812, −0.0039], so it excludes zero.
          </p>
        </div>
        <div className="card">
          <h3 className="sectiontitle">Why terrain adds nothing</h3>
          <div className="statline">
            <span>Max 3-hour rain · AUC</span>
            <b>0.9355</b>
          </div>
          <div className="statline">
            <span>Low-lying share (terrain) · AUC</span>
            <b>0.4959</b>
          </div>
          <div className="statline">
            <span>Built land cover · AUC</span>
            <b>0.4958</b>
          </div>
          <p className="sub">
            Positives per ward run from 22 to 73, and all 24 wards have at least one. Every ward floods at a similar rate, so the
            label polygons carry little spatial signal. Ward-level records or Sentinel-1 SAR extents are the fix.
          </p>
        </div>
      </div>

      <div className="grid three" style={{ marginTop: 16 }}>
        {results.slice(0, 3).map((r) => (
          <div className="card" key={r.label}>
            <div className="klabel">{r.label}</div>
            <div className="kvalue">{r.value}</div>
            <div className="kfoot">{r.detail}</div>
          </div>
        ))}
      </div>
    </>
  )
}

/* ------------------------------ Reports ------------------------------ */

function Reports() {
  return (
    <>
      <div className="head">
        <div>
          <h1>Reports and sources.</h1>
          <p className="sub">An index of the project's Mumbai inputs, their verified status and the outputs they feed.</p>
        </div>
        <button className="btn primary" onClick={() => window.print()}>
          Print or save this view
        </button>
      </div>
      <div className="card">
        <h3 className="sectiontitle">Data catalogue</h3>
        <div className="tablewrap">
          <table>
            <thead>
              <tr>
                <th>Source</th>
                <th>Role in analysis</th>
                <th>Coverage / resolution</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {datasets.map((d) => (
                <tr key={d.source}>
                  <td>{d.source}</td>
                  <td>{d.role}</td>
                  <td>{d.coverage}</td>
                  <td>
                    <span className={`pill ${d.tone}`}>{d.status}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <div className="grid two" style={{ marginTop: 16 }}>
        <div className="card">
          <h3 className="sectiontitle">Honesty rules</h3>
          <ul className="plain-list">
            <li>Mumbai data only. No other city or region is used.</li>
            <li>Software only. No hardware, sensors or IoT nodes.</li>
            <li>No accuracy figure is claimed without a test run.</li>
            <li>A blocked source is recorded as blocked, never faked.</li>
          </ul>
        </div>
        <div className="card">
          <h3 className="sectiontitle">Project report files</h3>
          <div className="statline">
            <span>Prototype v2 report</span>
            <b>prototype_v2_report.md</b>
          </div>
          <div className="statline">
            <span>Final project report</span>
            <b>outputs/reports/final_project_report.md</b>
          </div>
          <div className="statline">
            <span>Data sources registry</span>
            <b>data/data_sources.json</b>
          </div>
          <div className="statline">
            <span>Download manifest</span>
            <b>data/download_manifest.csv</b>
          </div>
        </div>
      </div>
    </>
  )
}

/* ------------------------------ Shell ------------------------------ */

export default function Dashboard() {
  const [params, setParams] = useSearchParams()
  const raw = params.get('page') as PageKey | null
  const page: PageKey = raw && raw in TITLES ? raw : 'overview'
  const [open, setOpen] = useState(false)

  const go = (p: PageKey) => {
    setParams(p === 'overview' ? {} : { page: p }, { replace: false })
    setOpen(false)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const body = useMemo(() => {
    switch (page) {
      case 'overview':
        return <Overview go={go} />
      case 'map':
        return <FloodMap />
      case 'predictions':
        return <Predictions />
      case 'waterlogging':
        return <RouteWaterlogging />
      case 'rainfall':
        return <Rainfall />
      case 'events':
        return <Events />
      case 'model':
        return <Model />
      case 'reports':
        return <Reports />
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page])

  return (
    <div className="shell">
      <aside className={`sidebar ${open ? 'open' : ''}`}>
        <Link to="/" className="brand" aria-label="Flood Intelligence dashboard">
          <span className="logo">
            <LogoIcon size={22} />
          </span>
          <span>
            <span className="brand-name">Flood Intelligence</span>
            <span className="brand-sub">Mumbai flood analytics</span>
          </span>
        </Link>
        <div className="navlabel">Workspace</div>
        <nav className="nav" aria-label="Dashboard pages">
          {PAGES.map((p) => (
            <button key={p.key} className={page === p.key ? 'active' : ''} onClick={() => go(p.key)}>
              <span className="ico">{p.icon}</span>
              {p.label}
            </button>
          ))}
        </nav>
        <div className="sidefoot">
          <Link to="/" className="backlink">
            <ArrowIcon size={14} style={{ transform: 'rotate(180deg)' }} /> Project overview
          </Link>
          <small>Academic prototype. Not an emergency warning service.</small>
        </div>
      </aside>

      <main>
        <header className="topbar">
          <div className="topbar-left">
            <button className="btn mobile" onClick={() => setOpen((o) => !o)} aria-label="Toggle menu">
              <MenuIcon />
            </button>
            <div className="crumb">
              Mumbai / <b>{TITLES[page]}</b>
            </div>
          </div>
          <div className="topright">
            <span className="chip">
              <MapIcon size={13} /> Greater Mumbai study region
            </span>
            <ThemeToggle />
            <span className="avatar" aria-hidden="true">FI</span>
          </div>
        </header>
        <div className="content" key={page}>
          {body}
        </div>
        <div className="footer-line">
          Flood Intelligence, Mumbai. Academic analysis prototype. Not an emergency warning service.
        </div>
      </main>
    </div>
  )
}
