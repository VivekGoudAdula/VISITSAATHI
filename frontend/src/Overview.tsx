import { useState } from 'react'
import {
  AudioLines, CalendarDays, ChevronLeft, ChevronRight, CircleCheck, Clock3, Headset,
  History, ListFilter, Microwave, Phone, Refrigerator, Search, Snowflake, UserRound, WashingMachine,
} from 'lucide-react'
import type { Board, Visit } from './api'
import { canStart, status, timeRange, visitCode } from './display'

const appliances = { Refrigerator, Washer: WashingMachine, Microwave, AC: Snowflake }
export function Appliance({ name }: {name: string}) {
  const Icon = appliances[name as keyof typeof appliances] ?? Microwave
  return <span className="equipment"><Icon />{name}</span>
}

export function Avatar({ visit }: { visit: Visit }) {
  return <span className={'avatar tone' + (visit.id - 1) % 6}>{visit.customer[0]}</span>
}

function Stats({ board }: {board: Board}) {
  const cards = [
    { label: 'Total visits', icon: CalendarDays, value: board.visits.length },
    { label: 'Confirmed', icon: CircleCheck, value: board.schedule.length },
    { label: 'Pending', icon: Clock3, value: board.visits.filter(v => canStart(v)).length },
    { label: 'Needs review', icon: Headset, value: board.handoffs.length },
  ]
  return <div className="stats">{cards.map(({ label, value, icon: Icon }) =>
    <div className="card metric" key={label}>
      <div><span>{label}</span><strong>{value}</strong></div>
      <div className="symbol"><Icon /></div>
    </div>)}
  </div>
}

function Signal() {
  return <div className="signal" aria-hidden="true">
    <svg viewBox="0 0 400 132" preserveAspectRatio="none">
      {Array.from({length: 32}, (_, i) =>
        <path key={i} d={`M-5 ${75-i*.75} C50 ${15+i*3.1}, 77 ${157-i*4.1}, 129 ${65-i*.9}
        S204 ${96+i*1.7}, 259 ${76+i*.35} S323 ${-35+i*4.7}, 405 ${76-i*.7}`} />)}
    </svg>
    <div><AudioLines strokeWidth={2.1} /></div>
  </div>
}

function Preview({ visit, open }: {visit: Visit, open: (visit: Visit) => void}) {
  const Device = appliances[visit.appliance as keyof typeof appliances] ?? Microwave
  const start = canStart(visit)
  const label = !start ? 'View visit' : visit.active ? 'Resume simulation' :
    visit.status === 'no_answer' ? 'Retry simulation' : 'Start simulation'
  return <section className="card preview">
    <div className="section-title"><h2>Call simulator</h2><span className="tag">Demo</span></div>
    <Signal />
    <div className="who"><h3>{visit.customer}</h3><span>{visitCode(visit.id)}</span></div>
    <dl>
      <div><dt><Device />Appliance</dt><dd>{visit.appliance}</dd></div>
      <div><dt><Clock3/>Time slot</dt><dd>{timeRange(visit.slot_start)}</dd></div>
      <div><dt><UserRound/>Technician</dt><dd>{visit.technician}</dd></div>
    </dl>
    <button className="primary start" onClick={() => open(visit)}>{start ? <Phone /> : <History />}{label}</button>
  </section>
}

type Props = { board: Board, selected: number, select: (id: number) => void, open: (v: Visit) => void }
export default function Overview({board, selected, select, open}: Props) {
  const [query, search] = useState('')
  const [filter, setFilter] = useState('')
  const [offset, setOffset] = useState(0)
  const size = 6
  const matches = board.visits.filter(v => {
    const text = [v.customer, v.technician, visitCode(v.id), v.appliance].join(' ').toLowerCase()
    return (!filter || status(v) === filter) && text.includes(query.trim().toLowerCase())
  })
  const begin = offset >= matches.length ? 0 : offset
  const rows = matches.slice(begin, begin + size)
  const current = rows.find(v => v.id === selected) ?? rows[0]
  return <>
    <Stats board={board}/>
    <div className="split">
      <section className="card queue">
        <div className="section-title">
          <h2>Visit queue</h2><span className="count">{matches.length}</span>
          <label className="search"><Search/><input type="search" aria-label="Search visits" placeholder="Search visits"
            value={query} onChange={e => {search(e.target.value); setOffset(0)}} /></label>
          <label className={'filter' + (filter ? ' applied' : '')} title={filter || 'Filter by status'}>
            <ListFilter/><select aria-label="Filter by status" value={filter} onChange={e => {setFilter(e.target.value); setOffset(0)}}>
              <option value="">All statuses</option>
              {[...new Set([...board.visits.map(status), filter])].filter(Boolean).map(s => <option key={s}>{s}</option>)}
            </select>
          </label>
        </div>
        {filter && <button className="tag clear" onClick={() => setFilter('')}>{filter} ×</button>}
        <div className="queue-row columns"><span>Customer</span><span>Appliance</span><span>Time slot</span><span>Status</span></div>
        {rows.map(v => <button key={v.id} className="queue-row item" aria-pressed={v.id === current.id}
          onClick={() => {select(v.id); if (matchMedia('(max-width: 960px)').matches) open(v)}}>
          <span className="person"><Avatar visit={v}/><strong>{v.customer}</strong></span>
          <Appliance name={v.appliance}/><span className="slot">{timeRange(v.slot_start)}</span>
          <span className="pill" data-status={status(v)}>{status(v)}</span>
          <ChevronRight className="arrow"/>
        </button>)}
        {!rows.length && <div className="empty">No matching visits
          <button className="link" onClick={() => {search(''); setFilter('')}}>Clear filters</button></div>}
        <div className="pagination">
          <span>Showing <strong>{matches.length ? begin + 1 : 0}–{begin + rows.length}</strong> of <strong>{matches.length}</strong> visits</span>
          <button aria-label="Previous page" disabled={!begin} onClick={() => setOffset(begin - size)}><ChevronLeft/></button>
          <button aria-label="Next page" disabled={begin + size >= matches.length} onClick={() => setOffset(begin + size)}><ChevronRight/></button>
        </div>
      </section>
      {current && <Preview visit={current} open={open} />}
    </div>
  </>
}
