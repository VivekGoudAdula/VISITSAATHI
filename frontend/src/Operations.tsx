import { CalendarDays, Check, ChevronRight, Clock3, FlaskConical, Headset, ListOrdered } from 'lucide-react'
import type { Board, Scenario, Visit } from './api'
import { pretty, timeRange } from './display'
import Modal from './Modal'
import { Appliance } from './Overview'

export function Operations({ board, page, open }: { board: Board, page: number, open: (visit: Visit) => void }) {
  function show(id: number) {
    const v = board.visits.find(row => row.id === id)
    if (v) open(v)
  }
  if (page === 1) {
    const team = [...new Set(board.visits.map(v => v.technician))].sort()
    return <div className="team">{team.map(name => {
      const slots = board.schedule.filter(row => row.technician === name)
      return <section className="card" key={name}>
        <div className="section-title"><CalendarDays/><h2>{name}</h2><span className="count">{slots.length}</span></div>
        {['09:00','11:00','14:00','16:00'].map(time => {
          const row = slots.find(s => s.slot_start.startsWith(time))
          const held = board.visits.find(v => v.status !== 'cancelled' && v.technician === name && v.slot_start.startsWith(time))
          return <div className="window" key={time}>
            <small><Clock3/>{timeRange(time)}</small>
            {row ? <button onClick={() => show(row.visit_id)}>{row.customer} · {row.appliance}<ChevronRight/></button>
              : held ? <button className="held" onClick={() => show(held.id)}>Held · {held.customer}<ChevronRight /></button> : 'Open'}
          </div>
        })}
      </section>
    })}</div>
  }
  if (page === 2) return <section className="card records">
    <div className="section-title"><ListOrdered/><h2>Waiting for a slot</h2><span className="count">{board.waitlist.length}</span></div>
    {board.waitlist.map((w, i) => <div key={w.id} className="waiting">
      <b>{i + 1}</b><strong>{w.customer}</strong><Appliance name={w.appliance}/><span>{timeRange(w.slot_start)}</span>
    </div>)}
    {!board.waitlist.length && <div className="empty">No customers waiting.</div>}
  </section>
  return <section className="card records">
    <div className="section-title"><Headset/><h2>Review queue</h2><span className="count">{board.handoffs.length}</span></div>
    {!board.handoffs.length && <div className="empty"><Check/>No visits need review.</div>}
    {board.handoffs.map(h => <button className="case" key={h.visit_id} onClick={() => show(h.visit_id)}>
      <span><strong>{h.customer}</strong> <b className={'tag ' + h.priority}>{pretty(h.priority)}</b>
        {h.do_not_call && <b className="tag urgent">Do not call</b>}
        <p>“{h.reply}”</p>{h.reason}</span><ChevronRight/>
    </button>)}
  </section>
}

export function Scenarios({ results, testing, testError }: {
  results: Scenario[], testing: boolean, testError: string
}) {
  return <section className="card lab">
    <div className="section-title"><FlaskConical/><h2>Agent scenarios</h2>
      {results.length > 0 && !testing && <strong>{results.filter(r => r.passed).length}/{results.length} passed</strong>}
    </div>
    <p>Eight local test calls use a separate set of visits. Your dispatch board stays unchanged.</p>
    {testError && <p className="error">{testError}</p>}
    <div aria-live="polite">
      {testing ? <div className="empty">Running all three agents…</div>
        : !results.length ? <div className="empty">Select Run scenarios to test the call flow.</div>
        : results.map((r, i) => <details key={r.name}>
          <summary><ChevronRight/>{i + 1}. {r.name}<span className={'tag ' + (r.passed ? 'pass' : 'urgent')}>{r.passed ? 'Passed' : 'Failed'}</span></summary>
          <div><p>{r.replies.join(' → ')}</p><p>{r.message}</p>
            Expected {pretty(r.expected)} · Received {pretty(r.actual)} · Route {pretty(r.route)}
          </div>
        </details>)}
    </div>
  </section>
}

export function Guide({close}: {close: () => void}) {
  return <Modal title="Quick guide" close={close}>
    <div className="guide">
      <h3>Simulate a repair call</h3>
      <p>Select a pending visit, start a simulation and choose 1 to confirm. Reply in English, Hindi or Hinglish. For the local parser, separate details with commas.</p>
      <blockquote>Fridge is not cooling, near Central Park, 2 to 4 pm</blockquote>
      <h3>Review the decision</h3>
      <p>Approve the read-back to check availability. The schedule shows held slots and confirmed jobs. Cancelling a visit can bring the first eligible customer off the waitlist.</p>
      <h3>Test without changing visits</h3>
      <p>Run scenarios to check all eight cases in isolation. These checks never dial a number.</p>
      <h3>Try voice</h3>
      <p>Record a reply with Sarvam, review the transcript and send it. Listen plays the latest prompt. To use Twilio, select Call my phone before the first reply and confirm the verified destination.</p>
    </div>
  </Modal>
}
