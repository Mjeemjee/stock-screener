import { useLayoutEffect, useRef, type ReactNode } from 'react'
import { X } from 'lucide-react'

/** Native modal isolates the workspace and restores the opener when the sheet closes. */
export default function DeskDialog({ title, onClose, children, className = '' }: {
  title: string
  onClose: () => void
  children: ReactNode
  className?: string
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    const el = dialog.current!
    const previous = document.activeElement
    el.showModal()
    el.querySelector<HTMLElement>('[data-initial-focus]')?.focus()
    return () => {
      el.close()
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus({ preventScroll: true })
    }
  }, [])
  return <dialog ref={dialog} className={`desk-dialog ${className}`} aria-label={title}
    onCancel={event => { event.preventDefault(); onClose() }}
    onClick={event => { if (event.target === dialog.current) onClose() }}>
    <div className="desk-sheet">
      <div className="desk-dialog-head">
        <h2>{title}</h2>
        <button className="desk-icon" type="button" onClick={onClose} aria-label="关闭" title="关闭 (Esc)"><X /></button>
      </div>
      {children}
    </div>
  </dialog>
}
