import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import gsap from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import ThemeToggle from '../components/ThemeToggle'
import TideRuler from '../components/TideRuler'
import { ArrowIcon, RainIcon, MapIcon, RouteIcon, ChipIcon, DocIcon, ClockIcon } from '../components/Icons'
import { datasets, heroFacts, objectives, results, stages, team } from '../data/project'

gsap.registerPlugin(ScrollTrigger)

/* The Marine Drive scene becomes clear in the film at ~4.6 s. The content enters on that beat. */
const REVEAL_AT = 4.6
const FILM_SRC = '/media/marine-drive.mp4'

const NAV = [
  { href: '#problem', label: 'Problem' },
  { href: '#goal', label: 'Goal' },
  { href: '#method', label: 'Method' },
  { href: '#evidence', label: 'Evidence' },
  { href: '#data', label: 'Data' },
]

function RainRule() {
  const [rain, setRain] = useState(18)
  const THRESHOLD = 27
  const likely = rain >= THRESHOLD
  const pct = Math.min(100, (rain / 60) * 100)

  return (
    <div className="instrument" aria-label="3-hour rainfall rule">
      <div className="instrument-head">
        <span>3-hour rainfall rule</span>
        <span className="tag">Validated simple rule</span>
      </div>
      <label className="instrument-label" htmlFor="hero-rain">
        Max 3-hour rainfall, mm
      </label>
      <div className="instrument-value">
        <span>{rain}</span>
        <small>mm</small>
      </div>
      <input
        id="hero-rain"
        type="range"
        min={0}
        max={60}
        step={1}
        value={rain}
        onChange={(e) => setRain(Number(e.target.value))}
        className="slider"
        aria-valuetext={`${rain} mm in 3 hours`}
      />
      <div className="scale" aria-hidden="true">
        <div className="scale-fill" style={{ width: `${pct}%`, background: likely ? 'var(--red)' : 'var(--water)' }} />
        <div className="scale-mark" style={{ left: `${(THRESHOLD / 60) * 100}%` }}>
          <span>27 mm</span>
        </div>
      </div>
      <div className={`rule-status ${likely ? 'flood' : 'calm'}`} aria-live="polite">
        <b>{likely ? 'Flood likely' : 'Below alert threshold'}</b>
        <span>
          {likely
            ? 'This 3-hour rainfall meets the rule found on 2024–2025 test data.'
            : 'This 3-hour rainfall is below the rule threshold of 27 mm.'}
        </span>
      </div>
      <div className="instrument-stats">
        <div>
          <span>Test recall</span>
          <b>0.360</b>
        </div>
        <div>
          <span>False alarm</span>
          <b>0.021</b>
        </div>
        <div>
          <span>Precision</span>
          <b>0.186</b>
        </div>
      </div>
      <p className="instrument-note">
        This demo shows one simple rule from the validation report. It does not run the trained model and it is not a flood warning.
      </p>
    </div>
  )
}

type FilmMode = 'loading' | 'playing' | 'paused' | 'still' | 'fallback'

export default function Landing() {
  const rootRef = useRef<HTMLDivElement>(null)
  const videoRef = useRef<HTMLVideoElement>(null)
  const tlRef = useRef<gsap.core.Timeline | null>(null)
  const [mode, setMode] = useState<FilmMode>('loading')
  const [scrolled, setScrolled] = useState(false)

  /* Entrance timeline: it waits for the film, then plays once. Opacity and transform only. */
  useLayoutEffect(() => {
    const root = rootRef.current
    if (!root) return
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return

    const q = (name: string) => root.querySelectorAll(`[data-hero="${name}"]`)
    const tl = gsap.timeline({ paused: true, defaults: { ease: 'power3.out' } })
    tl.fromTo(q('nav'), { autoAlpha: 0, y: -8 }, { autoAlpha: 1, y: 0, duration: 0.6, stagger: 0.06 }, 0)
      .fromTo(q('kicker'), { autoAlpha: 0, y: 14 }, { autoAlpha: 1, y: 0, duration: 0.7 }, 0.12)
      .fromTo(q('title'), { autoAlpha: 0, y: 28 }, { autoAlpha: 1, y: 0, duration: 1.0 }, 0.24)
      .fromTo(q('lead'), { autoAlpha: 0, y: 18 }, { autoAlpha: 1, y: 0, duration: 0.8 }, 0.52)
      .fromTo(q('actions'), { autoAlpha: 0, y: 14 }, { autoAlpha: 1, y: 0, duration: 0.7 }, 0.74)
      .fromTo(q('meta'), { autoAlpha: 0, y: 12 }, { autoAlpha: 1, y: 0, duration: 0.7 }, 0.9)
      .fromTo(q('cue'), { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.6 }, 1.05)
    tlRef.current = tl
    return () => {
      tl.kill()
      tlRef.current = null
    }
  }, [])

  /* Start the film and reveal the page when Marine Drive is on screen. */
  useEffect(() => {
    const v = videoRef.current
    const tl = tlRef.current
    if (!v) return

    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      v.pause()
      setMode('still')
      return
    }

    let alive = true
    let raf = 0
    let lastT = -1
    let lastMove = performance.now()
    const started = performance.now()

    const stop = () => {
      alive = false
      cancelAnimationFrame(raf)
    }
    const reveal = (speed = 1) => {
      if (!alive) return
      stop()
      if (tl) {
        tl.timeScale(speed)
        tl.play(0)
      }
    }
    const fail = () => {
      if (!alive) return
      stop()
      setMode('fallback')
      if (tl) {
        tl.timeScale(1.6)
        tl.play(0)
      }
    }
    const tick = () => {
      if (!alive) return
      const now = performance.now()
      if (v.currentTime >= REVEAL_AT) {
        reveal()
        return
      }
      if (v.currentTime !== lastT) {
        lastT = v.currentTime
        lastMove = now
      } else if (lastT > 0 && now - lastMove > 1500) {
        fail()
        return
      } else if (lastT <= 0 && now - started > 6000) {
        fail()
        return
      }
      if (now - started > 15000) {
        reveal()
        return
      }
      raf = requestAnimationFrame(tick)
    }

    setMode('playing')
    const p = v.play()
    if (p && typeof p.then === 'function') p.catch(fail)
    raf = requestAnimationFrame(tick)

    const onError = () => fail()
    const source = v.querySelector('source')
    v.addEventListener('error', onError)
    source?.addEventListener('error', onError)
    return () => {
      stop()
      v.removeEventListener('error', onError)
      source?.removeEventListener('error', onError)
    }
  }, [])

  /* Quiet nav once the film scrolls away. */
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24)
    onScroll()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  /* One restrained rise for each block below the film. */
  useEffect(() => {
    const root = rootRef.current
    if (!root) return
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const ctx = gsap.context(() => {
      gsap.utils.toArray<HTMLElement>('[data-reveal]').forEach((el) => {
        gsap.fromTo(
          el,
          { autoAlpha: 0, y: 18 },
          {
            autoAlpha: 1,
            y: 0,
            duration: 0.7,
            ease: 'power2.out',
            scrollTrigger: { trigger: el, start: 'top 88%', once: true },
          },
        )
      })
    }, root)
    return () => ctx.revert()
  }, [])

  const toggleFilm = () => {
    const v = videoRef.current
    if (!v) return
    if (v.paused) {
      setMode('playing')
      v.play()
        .then(() => setMode('playing'))
        .catch(() => setMode('fallback'))
    } else {
      v.pause()
      setMode('paused')
    }
  }

  const filmPlaying = mode === 'playing'
  const showToggle = mode !== 'fallback'
  const rootClass = `landing${scrolled ? ' scrolled' : ''}${mode === 'fallback' ? ' is-fallback' : ''}${mode === 'still' ? ' is-still' : ''}`

  return (
    <div className={rootClass} ref={rootRef}>
      <TideRuler />

      <header className={`topnav${scrolled ? ' scrolled' : ''}`}>
        <a href="#top" className="brand" aria-label="Flood Intelligence, Mumbai flood risk" data-hero="nav">
          <span>
            <b className="brand-name">Flood Intelligence</b>
            <span className="brand-sub">Mumbai flood risk, three hours ahead</span>
          </span>
        </a>
        <nav className="navlinks" aria-label="Sections">
          {NAV.map((n) => (
            <a key={n.href} href={n.href} data-hero="nav">
              {n.label}
            </a>
          ))}
        </nav>
        <span className="nav-tool" data-hero="nav">
          <ThemeToggle />
        </span>
        <Link to="/dashboard" className="btn primary" data-hero="nav">
          Open dashboard <ArrowIcon size={15} />
        </Link>
      </header>

      <main id="top">
        <section className="hero" aria-label="Mumbai flood intelligence">
          <div className="film" aria-hidden="true">
            <div className="film-poster" />
            <video
              ref={videoRef}
              className="film-video"
              autoPlay
              muted
              loop
              playsInline
              preload="auto"
              tabIndex={-1}
              aria-hidden="true"
            >
              <source src={FILM_SRC} type="video/mp4" />
            </video>
            <div className="film-scrim" />
          </div>

          <div className="hero-inner">
            <div className="hero-copy">
              <p className="hero-kicker" data-hero="kicker">
                Machine learning for urban flood and waterlogging prediction in Mumbai
              </p>
              <h1 data-hero="title">Rainfall forecasts stop at rainfall. Mumbai needs to know where the water goes.</h1>
              <p className="hero-lead" data-hero="lead">
                Mumbai floods when extreme rain meets high tide, low ground and an old drainage system. Existing rainfall models
                stop at the rain. Hazard maps stay static. No reviewed paper turns a Mumbai rainfall forecast into waterlogging
                hotspots for the city.
              </p>
              <div className="hero-actions" data-hero="actions">
                <Link to="/dashboard" className="btn primary big">
                  Explore the dashboard <ArrowIcon size={15} />
                </Link>
                <a href="#problem" className="btn big secondary">
                  Read the problem
                </a>
              </div>
              <dl className="hero-meta" data-hero="meta">
                <div>
                  <dt>Scope</dt>
                  <dd>Mumbai only</dd>
                </div>
                <div>
                  <dt>Build</dt>
                  <dd>Software only, no hardware</dd>
                </div>
                <div>
                  <dt>Papers reviewed</dt>
                  <dd>35</dd>
                </div>
              </dl>
            </div>
          </div>

          <div className="hero-foot">
            <a href="#problem" className="scroll-cue" data-hero="cue">
              <span>Scroll</span>
              <i aria-hidden="true" />
            </a>
            {showToggle && (
              <button
                type="button"
                className="film-toggle"
                onClick={toggleFilm}
                aria-pressed={!filmPlaying}
                aria-label={filmPlaying ? 'Pause the background film' : 'Play the background film'}
                data-hero="cue"
              >
                {filmPlaying ? (
                  <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
                    <rect x="2" y="1.5" width="2.5" height="9" fill="currentColor" />
                    <rect x="7.5" y="1.5" width="2.5" height="9" fill="currentColor" />
                  </svg>
                ) : (
                  <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
                    <path d="M3 1.5 10.5 6 3 10.5Z" fill="currentColor" />
                  </svg>
                )}
                <span>{filmPlaying ? 'Pause film' : 'Play film'}</span>
              </button>
            )}
          </div>
        </section>

        <section id="problem" className="section">
          <div className="section-head" data-reveal>
            <span className="sec-num">01</span>
            <div>
              <h2>Why Mumbai floods</h2>
              <p>Four conditions turn a Mumbai rain event into standing water. Each one is measured in the reviewed papers.</p>
            </div>
          </div>
          <div className="facts">
            {heroFacts.map((f) => (
              <article key={f.label} className="fact" data-reveal>
                <div className="fact-value">{f.value}</div>
                <h3>{f.label}</h3>
                <p>{f.detail}</p>
              </article>
            ))}
          </div>
          <div className="problem-lower">
            <div className="challenge" data-reveal>
              <span className="challenge-label">Key challenge</span>
              <p>
                No paper in the reviewed set converts a rainfall forecast into inundation depth or waterlogging hotspots for Mumbai.
                Rainfall-only models ignore terrain, drainage and tide. Rainfall forecasts stop at rainfall. Hazard maps are static.
              </p>
            </div>
            <div data-reveal>
              <RainRule />
            </div>
          </div>
        </section>

        <section id="goal" className="section">
          <div className="section-head" data-reveal>
            <span className="sec-num">02</span>
            <div>
              <h2>Goal and vision</h2>
              <p>What the project sets out to do, and what the finished system should give the city.</p>
            </div>
          </div>
          <div className="goal-grid">
            <article className="card goal" data-reveal>
              <span className="card-label">Goal</span>
              <p className="goal-text">
                Design a model that detects and predicts waterlogging in Mumbai using Mumbai-related datasets only, and software alone, with no hardware.
              </p>
              <ul className="tick-list">
                {objectives.map((o) => (
                  <li key={o}>{o}</li>
                ))}
              </ul>
            </article>
            <article className="card vision" data-reveal>
              <span className="card-label">Vision</span>
              <h3>From a rainfall forecast to ward-level flood likelihood.</h3>
              <p>
                A Mumbai-only pipeline that reads rainfall, terrain, tide and drainage data, and reports where waterlogging is likely
                before the water arrives.
              </p>
              <ol className="chain">
                <li>
                  <ClockIcon size={16} />
                  <div>
                    <b>Rainfall forecast</b>
                    <span>Daily and hourly rain over Mumbai</span>
                  </div>
                </li>
                <li>
                  <RainIcon size={16} />
                  <div>
                    <b>Waterlogging likelihood</b>
                    <span>Ward-day risk from the rain signal</span>
                  </div>
                </li>
                <li>
                  <RouteIcon size={16} />
                  <div>
                    <b>Ward and route awareness</b>
                    <span>Where to look, and when to change a plan</span>
                  </div>
                </li>
              </ol>
            </article>
          </div>
        </section>

        <section id="method" className="section">
          <div className="section-head" data-reveal>
            <span className="sec-num">03</span>
            <div>
              <h2>Five-stage method</h2>
              <p>Every stage uses Mumbai data only and involves no hardware.</p>
            </div>
          </div>
          <ol className="stages">
            {stages.map((s) => (
              <li key={s.n} className="stage" data-reveal>
                <span className="stage-num">{s.n}</span>
                <div>
                  <h3>{s.name}</h3>
                  <p>{s.text}</p>
                  <small>{s.basis}</small>
                </div>
              </li>
            ))}
          </ol>
        </section>

        <section id="evidence" className="section">
          <div className="section-head" data-reveal>
            <span className="sec-num">04</span>
            <div>
              <h2>What the prototype found</h2>
              <p>Measured results on the 2024–2025 test split. Negative results are kept and reported.</p>
            </div>
          </div>
          <div className="results">
            {results.map((r) => (
              <article key={r.label} className="result-card" data-reveal>
                <div className="result-value">{r.value}</div>
                <h3>{r.label}</h3>
                <p>{r.detail}</p>
              </article>
            ))}
          </div>
          <div className="notice" data-reveal>
            <b>Reading these numbers.</b> Labels are coarse event polygons spread to ward-days over 24 BMC wards. After cleaning,
            the rainfall-only model ranks well, but terrain and land cover show no extra signal (AUC ≈ 0.50) because every ward
            floods at a similar rate. Ward-level flood records or Sentinel-1 SAR extents are the next fix. The full comparison is on the
            dashboard.
          </div>
        </section>

        <section id="data" className="section">
          <div className="section-head" data-reveal>
            <span className="sec-num">05</span>
            <div>
              <h2>Mumbai data plan</h2>
              <p>Sources were verified by running the download scripts. A source that is blocked or missing is recorded as such.</p>
            </div>
          </div>
          <div className="tablewrap" data-reveal>
            <table>
              <thead>
                <tr>
                  <th>Source</th>
                  <th>Role</th>
                  <th>Coverage</th>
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
        </section>

        <section id="scope" className="section">
          <div className="section-head" data-reveal>
            <span className="sec-num">06</span>
            <div>
              <h2>Scope and limits</h2>
              <p>Hard rules set at the project start, and known limits of the current prototype.</p>
            </div>
          </div>
          <div className="scope-grid">
            <article className="card" data-reveal>
              <span className="card-label">Scope</span>
              <div className="scope-row">
                <MapIcon size={16} />
                <div>
                  <b>Mumbai data only</b>
                  <span>No data from other cities or regions is used to build the model.</span>
                </div>
              </div>
              <div className="scope-row">
                <ChipIcon size={16} />
                <div>
                  <b>Software only</b>
                  <span>No embedded devices, physical sensors or IoT nodes.</span>
                </div>
              </div>
              <div className="scope-row">
                <DocIcon size={16} />
                <div>
                  <b>Method before results</b>
                  <span>Every claim traces to a script, a dataset or a report in the project.</span>
                </div>
              </div>
            </article>
            <article className="card" data-reveal>
              <span className="card-label">Known limits</span>
              <ul className="plain-list">
                <li>No ward-level flood records yet. Labels come from broad event polygons.</li>
                <li>Tide is astronomical only. No surge, waves or river discharge.</li>
                <li>Rainfall is city-wide reanalysis, not a station record.</li>
                <li>30 m elevation misses small road dips and culverts.</li>
                <li>2024 and 2025 differ in label completeness, so PR-AUC must not be compared across those years.</li>
              </ul>
            </article>
          </div>
        </section>

        <section className="cta-band" data-reveal>
          <div>
            <h2>See the city on the map.</h2>
            <p>The dashboard holds the flood map, rainfall analytics, the scenario rule, the route check and the full model comparison.</p>
          </div>
          <Link to="/dashboard" className="btn primary big">
            Open the dashboard <ArrowIcon size={16} />
          </Link>
        </section>
      </main>

      <footer className="footer">
        <div>
          <b>{team.title}</b>
          <p>
            {team.course}, {team.college}
          </p>
          <p>Guide: {team.guide}</p>
        </div>
        <div>
          <span className="card-label">Team</span>
          {team.members.map((m) => (
            <p key={m.roll}>
              {m.name} <span className="muted">({m.roll})</span>
            </p>
          ))}
        </div>
        <div className="footer-note">Academic prototype. Not an emergency warning service.</div>
      </footer>
    </div>
  )
}
