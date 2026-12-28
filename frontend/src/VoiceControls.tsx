import { useEffect, useRef, useState } from 'react'
import { Mic, PhoneCall, Square, Volume2 } from 'lucide-react'
import { api, historyFor, type Turn } from './api'

type Phone = { enabled: boolean, suffix?: string, status?: string, live: boolean }
type Features = { sarvam: boolean, phone: Phone }
type Props = {
  last: Turn, busy: boolean, editable: boolean, draft: string
  write: (text: string) => void, update: (rows: Turn[]) => void, lock: (value: boolean) => void
}

async function checked(response: Response) {
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new Error(typeof data?.detail === 'string' ? data.detail : 'Voice request failed. Try again.')
  }
  return response
}

export default function VoiceControls({last, busy, editable, draft, write, update, lock}: Props) {
  const [features, setFeatures] = useState<Features>()
  const [mode, setMode] = useState('')
  const [error, setError] = useState('')
  const [panel, setPanel] = useState(false)
  const [language, setLanguage] = useState('en-IN')
  const recorder = useRef<MediaRecorder | null>(null)
  const sound = useRef<HTMLAudioElement | null>(null)
  const timer = useRef<number | undefined>(undefined)
  const alive = useRef(true)
  const path = '/voice/' + last.call_id
  const phone = features?.phone
  const waiting = busy || !!mode || phone?.live

  useEffect(() => {
    let disposed = false
    let timeout: number
    async function load() {
      try {
        const info = await api<Features>(path)
        if (disposed) return
        if (info.phone.status) {
          const rows = await historyFor(last.call_id)
          if (disposed) return
          update(rows)
        }
        setFeatures(info)
        setError(previous => previous === 'Voice status unavailable. Retrying…' ? '' : previous)
        if (info.phone.live) timeout = window.setTimeout(load, 2500)
      } catch {
        if (!disposed) {
          setError('Voice status unavailable. Retrying…')
          timeout = window.setTimeout(load, 5000)
        }
      }
    }
    load()
    return () => { disposed = true; clearTimeout(timeout) }
  }, [path, phone?.live, panel])

  function release() {
    clearTimeout(timer.current)
    recorder.current?.stream.getTracks().forEach(track => track.stop())
    recorder.current = null
    if (sound.current) {
      sound.current.pause()
      URL.revokeObjectURL(sound.current.src)
      sound.current = null
    }
    if (alive.current) setMode('')
  }

  useEffect(() => () => { alive.current = false; release(); lock(false) }, [])
  useEffect(() => { lock(!!mode || !!phone?.live) }, [mode, phone?.live])

  async function listen() {
    setError('')
    setMode('Loading audio')
    try {
      const res = await checked(await fetch('/api' + path + '/speak/' + last.turn,
        {method: 'POST', signal: AbortSignal.timeout(25000)}))
      const audio = await res.blob()
      if (!alive.current) return
      const player = new Audio(URL.createObjectURL(audio))
      sound.current = player
      player.onended = release
      player.onerror = release
      setMode('Playing')
      await player.play()
    } catch (err) { setError((err as Error).message); release() }
  }

  async function record() {
    setError('')
    setMode('Opening mic')
    try {
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
        throw new Error('Use a microphone-enabled browser on localhost or HTTPS.')
      }
      const stream = await navigator.mediaDevices.getUserMedia({audio: true})
      if (!alive.current) { stream.getTracks().forEach(t => t.stop()); return }
      let device
      try { device = new MediaRecorder(stream) }
      catch (err) { stream.getTracks().forEach(t => t.stop()); throw err }
      recorder.current = device
      const chunks: Blob[] = []
      device.ondataavailable = event => chunks.push(event.data)
      device.onstop = async () => {
        clearTimeout(timer.current)
        stream.getTracks().forEach(t => t.stop())
        if (!alive.current || recorder.current !== device) return
        setMode('Transcribing')
        try {
          const data = new FormData()
          data.append('file', new Blob(chunks, { type: device.mimeType }), 'reply')
          const res = await checked(await fetch('/api/voice/transcribe', {
            method: 'POST', body: data, signal: AbortSignal.timeout(25000),
          }))
          const {transcript} = await res.json()
          if (alive.current) write(transcript)
        } catch (err) { setError((err as Error).message) }
        finally { release() }
      }
      device.onerror = () => { setError('Recording failed. Try typing instead.'); release() }
      device.start()
      setMode('Recording')
      timer.current = window.setTimeout(() => device.state === 'recording' && device.stop(), 25000)
    } catch (err) { setError((err as Error).message); release() }
  }

  async function dial() {
    setError('')
    setMode('Dialing')
    try {
      const res = await checked(await fetch('/api' + path + '/dial', {
        method: 'POST', headers: {'Content-Type':'application/json', 'X-Visit-Action':'dial'},
        body: JSON.stringify({ confirmed: true, language }), signal: AbortSignal.timeout(30000),
      }))
      const state = await res.json()
      setFeatures({sarvam: !!features?.sarvam, phone: state})
      setPanel(false)
    } catch (err) { setError((err as Error).message) }
    finally { setMode('') }
  }

  const recording = mode === 'Recording'
  const playing = mode === 'Playing'
  return <div className="voice">
    <div className="voice-bar">
      {editable && <button onClick={recording ? () => recorder.current?.stop() : record}
        disabled={!recording && (waiting || !features?.sarvam || !!draft)}>
        {recording ? <Square/> : <Mic/>}{recording ? 'Stop recording' : 'Record reply'}
      </button>}
      {last.message && <button onClick={playing ? release : listen}
        disabled={!playing && (waiting || !features?.sarvam)}>
        {playing ? <Square/> : <Volume2/>}{playing ? 'Stop' : 'Listen'}
      </button>}
      {editable && !last.turn && !phone?.status && <button disabled={waiting}
        onClick={() => setPanel(!panel)} aria-expanded={panel}><PhoneCall/>Call my phone</button>}
    </div>
    {panel && !last.turn && <div className="dial">
      {phone?.enabled ? <>
        <span>Twilio trial · Verified phone ending in {phone.suffix}. Uses call minutes.</span>
        <select aria-label="Phone language" value={language} onChange={e => setLanguage(e.target.value)}>
          <option value="en-IN">English</option><option value="hi-IN">हिन्दी</option>
        </select>
        <button className="primary" disabled={waiting} onClick={dial}>Confirm call</button>
      </> : 'Phone unavailable. Check Twilio credentials, LIVE_CALLS_ENABLED and the callback tunnel.'}
    </div>}
    <small role="status">{error || mode || (phone?.status ? 'Twilio · ' + phone.status :
      features && !features.sarvam ? 'Set SARVAM_API_KEY to enable browser audio.' :
      editable ? 'Sarvam · Record up to 25s, then review and send.' : '')}</small>
  </div>
}
