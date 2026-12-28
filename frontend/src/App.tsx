import { useCallback, useEffect, useRef, useState } from 'react'
import {
  CalendarDays, ChevronRight, CircleHelp, FlaskConical, Headset, LayoutGrid, ListOrdered,
  Menu, PanelLeft, Play, Radio, RefreshCw, X,
} from 'lucide-react'
import { api, fetchBoard, type Board, type Scenario, type Visit } from './api'
import { dayLabel } from './display'
import Overview from './Overview'
import { Guide, Operations, Scenarios } from './Operations'
import Simulator from './Simulator'

const pages = [
  { name: 'Overview', icon: LayoutGrid, title: 'Dispatch overview' },
  { name: 'Schedule', icon: CalendarDays, title: 'Technician schedule' },
  { name: 'Waitlist', icon: ListOrdered, title: 'Customer waitlist' },
  { name: 'Human review', icon: Headset, title: 'Human review' },
  { name: 'Scenario lab', icon: FlaskConical, title: 'Scenario lab' },
]

export default function App() {
  const [page, change] = useState(0)
  const [brief, setBrief] = useState(false)
  const [mobileNav, setMobileNav] = useState(false)
  const [guide, setGuide] = useState(false)
  const [board, setBoard] = useState<Board>()
  const [failed, setFailed] = useState('')
  const [loading, setLoading] = useState(true)
  const [selected, select] = useState(0)
  const [call, setCall] = useState<Visit>()
  const [results, setResults] = useState<Scenario[]>([])
  const [testing, setTesting] = useState(false)
  const [testError, setTestError] = useState('')
  const request = useRef(0)

  const refresh = useCallback(async (manual = false) => {
    const token = ++request.current
    if (manual) setLoading(true)
    try {
      const data = await fetchBoard()
      if (token === request.current) { setBoard(data); setFailed('') }
    } catch (err) {
      if (token === request.current) setFailed((err as Error).message)
    } finally {
      if (token === request.current) setLoading(false)
    }
  }, [])

  useEffect(() => {
    refresh()
    const timer = setInterval(() => { if (!document.hidden && !call) refresh() }, 30000)
    return () => clearInterval(timer)
  }, [refresh, call])

  function navigate(i: number) {
    change(i)
    setMobileNav(false)
    window.scrollTo(0, 0)
  }

  async function run() {
    navigate(4)
    setTesting(true)
    setTestError('')
    try {
      setResults(await api<Scenario[]>('/scenarios', {}))
    } catch (err) {
      setTestError((err as Error).message)
    } finally {
      setTesting(false)
    }
  }

  const counts = [0, 0, board?.waitlist.length, board?.handoffs.length, 0]
  return <div className={'shell' + (brief ? ' compact' : '')}>
    {mobileNav && <button className="shade" aria-label="Close navigation" onClick={() => setMobileNav(false)} />}
    <aside className={mobileNav ? 'visible' : ''}>
      <div className="brand">
        <img src="/mark.svg" alt="" width="35" /><span>Visit<span>Saathi</span></span>
        <button className="icon mobile" aria-label="Close menu" onClick={() => setMobileNav(false)}><X /></button>
      </div>
      <nav aria-label="Main">
        {pages.map(({ name, icon: Icon }, i) => <div key={name}>
          {i === 0 && <div className="nav-label">Workspace</div>}
          {i === 4 && <div className="nav-label">Testing</div>}
          <button title={name} aria-current={page === i ? 'page' : undefined} onClick={() => navigate(i)}>
            <Icon /><span>{name}</span>{!!counts[i] && <small>{counts[i]}</small>}
          </button>
        </div>)}
      </nav>
      <div className="side-bottom">
        <div className="mode"><Radio /><strong>Demo workspace</strong>
          <p>Mock visits. Live calls only to your verified phone.</p>
        </div>
        <div className="profile"><b>VG</b><span>Vivek Goud<small>Dispatcher</small></span></div>
      </div>
    </aside>
    <div className="workspace">
      <header>
        <button className="icon desktop" title="Toggle sidebar" aria-label="Toggle sidebar" onClick={() => setBrief(!brief)}><PanelLeft /></button>
        <button className="icon mobile" aria-label="Open menu" onClick={() => setMobileNav(true)}><Menu /></button>
        <i className="rule"/><span className="crumb">Workspace <ChevronRight /></span>
        <strong>{pages[page].name}</strong>
        <div className={'connection' + (failed ? ' offline' : '')}><i />{failed ? 'Offline' : board ? 'System online' : 'Connecting'}</div>
        <i className="rule"/>
        <button className="icon" disabled={loading} aria-label="Refresh data" title="Refresh data" onClick={() => refresh(true)}>
          <RefreshCw className={loading ? 'spin' : ''} />
        </button>
        <button className="icon" aria-label="Quick guide" title="Quick guide" onClick={() => setGuide(true)}><CircleHelp /></button>
      </header>
      <main>
        <div className="page-title">
          <div><h1>{pages[page].title}</h1><div className="date"><CalendarDays />{dayLabel(board?.visits[0]?.visit_date)}</div></div>
          <button className="primary run" onClick={run} disabled={testing}>
            {testing ? <RefreshCw className="spin"/> : <Play/>}{testing ? 'Running…' : 'Run scenarios'}
          </button>
        </div>
        {failed && <div className="error" role="alert">{failed} {board && 'Showing last saved data.'}
          <button className="link" onClick={() => refresh(true)}>Retry</button></div>}
        {!board && !failed && <div className="empty"><RefreshCw className="spin"/>Loading visits…</div>}
        {board && page === 0 && <Overview {...{board, selected, select, open: setCall}} />}
        {board && page > 0 && page < 4 && <Operations {...{board, page, open: setCall}} />}
        {page === 4 && <Scenarios {...{results, testing, testError}}/>}
      </main>
    </div>
    {guide && <Guide close={() => setGuide(false)} />}
    {call && <Simulator visit={call} autoStart={page === 0 && matchMedia('(min-width: 961px)').matches}
      close={() => setCall(undefined)} />}
  </div>
}
