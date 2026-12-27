import { useEffect, useRef, type ReactNode } from 'react'
import { X } from 'lucide-react'

export default function Modal({ title, children, close, busy = false }: {
  title: string, children: ReactNode, close: () => void, busy?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const el = ref.current!
    el.showModal()
    return () => el.close()
  }, [])
  return <dialog ref={ref} aria-label={title} onCancel={e => {e.preventDefault(); if (!busy) close()}}
    onClick={e => { if (e.target === ref.current && !busy) close() }}>
    <div className="modal-body">
      <div className="section-title"><h2>{title}</h2>
        <button className="icon" aria-label="Close" disabled={busy} onClick={close}><X/></button>
      </div>
      {children}
    </div>
  </dialog>
}
