import { useEffect, useRef, useState } from 'react'
import { RECORDED } from './api'
import { PAGES, useApp, type Page } from './app-state'
import { GuideBar } from './components/GuideBar'
import { ArchitecturePage } from './pages/Architecture'
import { BriefingPage } from './pages/Briefing'
import { CertificatePage } from './pages/Certificate'
import { EvaluationPage } from './pages/Evaluation'
import { LineagePage } from './pages/Lineage'
import { OverviewPage } from './pages/Overview'
import { ProbesPage } from './pages/Probes'
import { RunPage } from './pages/Run'

const VIEWS: Record<Page, () => React.JSX.Element> = {
  overview: OverviewPage,
  lineage: LineagePage,
  run: RunPage,
  probes: ProbesPage,
  evaluation: EvaluationPage,
  certificate: CertificatePage,
  briefing: BriefingPage,
  architecture: ArchitecturePage,
}

function Mark() {
  return (
    <svg className="mark" viewBox="0 0 26 26" aria-hidden="true">
      <rect x="1" y="1" width="10" height="10" rx="2" className="mark-left" />
      <rect x="15" y="1" width="10" height="10" rx="2" />
      <rect x="1" y="15" width="10" height="10" rx="2" />
      <rect x="15" y="15" width="10" height="10" rx="2" />
    </svg>
  )
}

export function App() {
  const { page, go, error, dismissError, guide } = useApp()
  const [menu, setMenu] = useState(false)
  const main = useRef<HTMLElement>(null)
  const first = useRef(true)
  const View = VIEWS[page]

  // Move focus with the page, so keyboard and screen-reader users land on the new content.
  useEffect(() => {
    document.title = `${PAGES.find(([id]) => id === page)?.[1]} | ErasureProof`
    if (first.current) first.current = false
    else main.current?.focus({ preventScroll: true })
  }, [page])

  return (
    <div className={guide ? 'app guided' : 'app'}>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); main.current?.focus() }}>
        Skip to content
      </a>
      <header className="nav">
        <button className="brand" onClick={() => { setMenu(false); go('overview') }}>
          <Mark />
          ErasureProof
        </button>
        <button
          className="menu-button"
          aria-expanded={menu}
          aria-controls="nav-links"
          onClick={() => setMenu(!menu)}
        >
          {menu ? 'Close' : 'Menu'}
        </button>
        <nav id="nav-links" aria-label="Main" className={menu ? 'open' : ''}>
          {PAGES.map(([id, name]) => (
            <a
              key={id}
              href={`#/${id}`}
              aria-current={page === id ? 'page' : undefined}
              onClick={() => setMenu(false)}
            >
              {name}
            </a>
          ))}
        </nav>
        <p className="nav-note">
          {RECORDED
            ? 'Recorded run. Every figure came from the real backend; nothing is computed here.'
            : 'Northstar and everyone in it are invented. All data is synthetic.'}
        </p>
      </header>
      <main id="main" ref={main} tabIndex={-1}>
        {error && (
          <div className="alert" role="alert">
            <p>{error}</p>
            <button className="quiet" onClick={dismissError}>Dismiss</button>
          </div>
        )}
        <View />
      </main>
      {guide && <GuideBar />}
    </div>
  )
}
