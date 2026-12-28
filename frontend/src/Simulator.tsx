import { useEffect, useRef, useState } from 'react'
import { AudioLines, ChevronDown, Phone, Send } from 'lucide-react'
import { historyFor, replyTo, startCall, type Turn, type Visit } from './api'
import { canStart, pretty, status, timeRange, visitCode } from './display'
import Modal from './Modal'
import VoiceControls from './VoiceControls'
import './styles/voice.css'

const controls: Record<string, string[][]> = {
  menu: [['1','Confirm'], ['2','Cancel'], ['3','Reschedule'], ['7','Wrong key'], ['no_answer','No answer']],
  choice: [['2','Cancel'], ['3','Reschedule']],
  approval: [['1','Approve'], ['2','Correct details']],
  alternative: [['1','Accept'], ['2','Another time']],
  preferred_slot: ['9 to 11 am','11 am to 1 pm','2 to 4 pm','4 to 6 pm'].map(t => [t,t]),
}

export default function Simulator({visit, autoStart, close}: {visit: Visit, autoStart: boolean, close: () => void}) {
  const [turns, setTurns] = useState<Turn[]>([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(true)
  const [voiceBusy, lock] = useState(false)
  const [error, setError] = useState('')
  const [inspect, toggle] = useState(false)
  const log = useRef<HTMLDivElement>(null)
  const last = turns.at(-1)
  const ctx = last?.context
  const live = last && ['menu', 'details'].includes(last.route)
  const canRetry = last?.outcome === 'no_answer' || (!last && canStart(visit))
  const keys = controls[last?.route === 'menu' ? 'menu' : ctx?.expected ?? ''] ?? []

  async function request(work: () => Promise<Turn[]>) {
    setBusy(true)
    setError('')
    try {
      setTurns(await work())
      setText('')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function begin() {
    const opening = await startCall(visit)
    return opening.turn ? historyFor(opening.call_id) : [opening]
  }

  useEffect(() => {
    if (autoStart && canStart(visit) && !visit.active) request(begin)
    else if (visit.call_id) request(() => historyFor(visit.call_id!))
    else setBusy(false)
  }, [visit])

  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight
  }, [turns])

  function send(reply: string) {
    if (!last || !live || busy || voiceBusy || !reply.trim()) return
    request(async () => [...turns, await replyTo(last, reply.trim())])
  }

  return <Modal title="Visit call" close={close} busy={busy}>
    <div className="identity">
      <span>{visit.customer} · {visit.appliance}</span>
      <small>{visitCode(visit.id)} · {visit.technician} · {timeRange(visit.slot_start)}</small>
    </div>
    <div className="log" ref={log} role="log">
      {turns.map(turn => <div className="exchange" key={turn.turn}>
        {turn.reply && <span className="bubble mine">{turn.reply.replace('no_answer','No answer')}</span>}
        {turn.message && <div className="agent"><AudioLines/><span className="bubble">{turn.message}</span></div>}
        {turn.context.faq_id && <small>FAQ · {pretty(turn.context.faq_id)}</small>}
      </div>)}
      {!busy && !last && <p>{visit.reason ?? 'Start a simulation for text, browser voice or a verified phone call. Dialing requires confirmation.'}</p>}
      {busy && <small>Processing…</small>}
      {ctx?.decision && <div className="decision">
        <strong>{pretty(last!.outcome)}</strong>
        <p>{ctx.decision.reason}</p>{ctx.decision.refill?.reason}
      </div>}
    </div>
    {error && <div className="error" role="alert">{error}
      {(last || visit.call_id) && <button className="link" onClick={() => request(() => historyFor(last?.call_id ?? visit.call_id!))}>Reload</button>}
    </div>}
    {last && <div className="inspect">
      <button aria-expanded={inspect} onClick={() => toggle(!inspect)}>
        Agent data {ctx?.engine && '· ' + pretty(ctx.engine)}<ChevronDown/>
      </button>
      {inspect && <pre>{JSON.stringify(ctx, null, 2)}</pre>}
    </div>}
    {last && <VoiceControls key={last.call_id} last={last} busy={busy} editable={!!live}
      draft={text} write={setText} update={setTurns} lock={lock}/>}
    {live ? <div className="controls"><fieldset disabled={voiceBusy}>
      <div className="choices">
        {keys.map(([key, label]) => <button key={key} disabled={busy} onClick={() => send(key)}>
          {key.length === 1 && <b>{key}</b>}{label}</button>)}
        <button disabled={busy} onClick={() => send('silence')}>Silence</button>
      </div>
      <form onSubmit={e => { e.preventDefault(); send(text) }}>
        <input aria-label="Customer reply" placeholder="Type a customer reply…" maxLength={250} disabled={busy}
          value={text} onChange={e => setText(e.target.value)} />
        <button className="primary" aria-label="Send reply" disabled={!text.trim() || busy}><Send /></button>
      </form>
    </fieldset></div> : !busy && <div className="controls">
      {canRetry ? <button className="primary" onClick={() => request(begin)}><Phone/>{last ? 'Retry simulation' : 'Start simulation'}</button>
        : <button className="primary" onClick={close}>{last ? 'Back to dashboard' : status(visit) + ' · Close'}</button>}
    </div>}
  </Modal>
}
