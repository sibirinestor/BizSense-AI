import { useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Icon } from './Icon.jsx'
import { useStore } from '../lib/store.jsx'

/* ---------------- En-tête de page ---------------- */

export function PageHeader({ eyebrow, title, subtitle, actions }) {
  return (
    <header className="page__head">
      {eyebrow && <div className="eyebrow page__eyebrow">{eyebrow}</div>}
      <div className="row row--between" style={{ alignItems: 'flex-end', gap: 24, flexWrap: 'wrap' }}>
        <div>
          <h1 className="page-title">{title}</h1>
          {subtitle && <p className="page-sub">{subtitle}</p>}
        </div>
        {actions && <div className="row" style={{ gap: 10 }}>{actions}</div>}
      </div>
    </header>
  )
}

/* ---------------- Indicateur ---------------- */

export function Stat({ label, value, unit, foot, footTone, tone, info }) {
  const [infoOpen, setInfoOpen] = useState(false)
  const valueMissing = value === '·' || value === null || value === undefined
  return (
    <article className={`stat${tone ? ` stat--${tone}` : ''}`}>
      <span className="stat__label">
        {label}
        {info && (
          <button
            type="button"
            className="stat__info"
            title={info}
            aria-label={`Explication : ${info}`}
            aria-expanded={infoOpen}
            onClick={() => setInfoOpen((open) => !open)}
          >
            i
          </button>
        )}
      </span>
      <span className="stat__value num">
        {value}
        {unit && !valueMissing && <small> {unit}</small>}
      </span>
      {info && infoOpen && (
        <span className="stat__info-pop" role="note">
          {info}
        </span>
      )}
      {foot && (
        <span className={`stat__foot${footTone ? ` stat__foot--${footTone}` : ''}`}>
          {footTone === 'up' && <Icon name="arrowUp" size={11} strokeWidth={2.4} />}
          {footTone === 'down' && <Icon name="arrowDown" size={11} strokeWidth={2.4} />}
          {foot}
        </span>
      )}
    </article>
  )
}

/* ---------------- Sélecteur segmenté ---------------- */

export function Segmented({ options, value, onChange, track = false, className = '', ariaLabel }) {
  return (
    <div
      className={`segmented${track ? ' segmented--track' : ''} ${className}`.trim()}
      role="group"
      aria-label={ariaLabel}
    >
      {options.map((opt) => (
        <button
          key={opt.value}
          type="button"
          className={`seg${opt.tone === 'cream' ? ' seg--cream' : ''}${value === opt.value ? ' is-active' : ''}`}
          aria-pressed={value === opt.value}
          onClick={() => onChange(opt.value)}
        >
          {opt.label}
          {typeof opt.count === 'number' && ` ${opt.count}`}
        </button>
      ))}
    </div>
  )
}

/* ---------------- Recherche ---------------- */

export function SearchField({ value, onChange, placeholder = 'Rechercher', label }) {
  return (
    <div className="search">
      <Icon name="search" size={16} />
      <input
        className="input"
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={label || placeholder}
      />
    </div>
  )
}

/* ---------------- Interrupteur ---------------- */

export function Toggle({ checked, onChange, label }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      className="switch"
      onClick={() => onChange(!checked)}
    />
  )
}

/* ---------------- Modale ---------------- */

export function Modal({ open, onClose, title, subtitle, children, footer, wide = false }) {
  const titleId = useId()
  const panelRef = useRef(null)

  useEffect(() => {
    if (!open) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = previous
    }
  }, [open, onClose])

  useEffect(() => {
    if (open && panelRef.current) {
      panelRef.current.focus({ preventScroll: true })
    }
  }, [open])

  if (!open) return null

  return createPortal(
    <div
      className="overlay"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <div
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        ref={panelRef}
        tabIndex={-1}
        style={wide ? { maxWidth: 600 } : undefined}
      >
        <div className="modal__head">
          <div>
            <h2 className="modal__title" id={titleId}>
              {title}
            </h2>
            {subtitle && <p className="page-sub" style={{ marginTop: 6 }}>{subtitle}</p>}
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Fermer">
            <Icon name="close" size={17} />
          </button>
        </div>
        <div className="modal__body">{children}</div>
        {footer && <div className="modal__foot">{footer}</div>}
      </div>
    </div>,
    document.body,
  )
}

/* ---------------- Notifications flottantes ---------------- */

export function Toasts() {
  const { toasts, dismissToast } = useStore()
  if (!toasts.length) return null
  return (
    <div className="toasts" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div className="toast" key={t.id}>
          <span className="toast__icon">
            <Icon name="check" size={16} strokeWidth={2.4} />
          </span>
          <div style={{ flex: 1 }}>
            <strong>{t.title}</strong>
            {t.text && <div style={{ opacity: 0.8, marginTop: 2 }}>{t.text}</div>}
          </div>
          <button
            type="button"
            onClick={() => dismissToast(t.id)}
            aria-label="Fermer la notification"
            style={{ color: 'rgba(255,255,255,.7)', padding: 2 }}
          >
            <Icon name="close" size={13} />
          </button>
        </div>
      ))}
    </div>
  )
}

/* ---------------- État vide ---------------- */

export function EmptyState({ icon = 'search', title, text, action }) {
  return (
    <div className="empty">
      <span className="empty__icon">
        <Icon name={icon} size={20} />
      </span>
      <p className="empty__title">{title}</p>
      {text && <p className="empty__text">{text}</p>}
      {action && <div style={{ marginTop: 8 }}>{action}</div>}
    </div>
  )
}

/* ---------------- Squelette ---------------- */

export function Skeleton({ width = '100%', height = 14, radius = 8, style }) {
  return <div className="skeleton" style={{ width, height, borderRadius: radius, ...style }} />
}

/* ---------------- Pagination ---------------- */

function pageItems(page, pages) {
  if (pages <= 5) return Array.from({ length: pages }, (_, i) => i + 1)
  const set = new Set([1, pages, page, page - 1, page + 1])
  const list = [...set].filter((n) => n >= 1 && n <= pages).sort((a, b) => a - b)
  const out = []
  list.forEach((n, i) => {
    if (i > 0 && n - list[i - 1] > 1) out.push('…')
    out.push(n)
  })
  return out
}

export function Pagination({ page, pages, onPage, from, to, total, noun = 'éléments' }) {
  if (total === 0) return null
  return (
    <div className="pagination">
      <span>
        Affichage de {from} à {to} sur {total} {noun}
      </span>
      <div className="pager">
        <button
          type="button"
          onClick={() => onPage(page - 1)}
          disabled={page === 1}
          aria-label="Page précédente"
        >
          <Icon name="chevronLeft" size={13} strokeWidth={2.2} />
        </button>
        {pageItems(page, pages).map((item, i) =>
          item === '…' ? (
            <button key={`gap-${i}`} type="button" disabled aria-hidden="true">
              …
            </button>
          ) : (
            <button
              key={item}
              type="button"
              onClick={() => onPage(item)}
              aria-current={item === page ? 'page' : undefined}
              aria-label={`Page ${item}`}
            >
              {item}
            </button>
          ),
        )}
        <button
          type="button"
          onClick={() => onPage(page + 1)}
          disabled={page === pages}
          aria-label="Page suivante"
        >
          <Icon name="chevronRight" size={13} strokeWidth={2.2} />
        </button>
      </div>
    </div>
  )
}

/* ---------------- Popover ---------------- */

export function Popover({ open, onClose, children, align = 'right', width = 260, top = 'calc(100% + 10px)' }) {
  const ref = useRef(null)

  useEffect(() => {
    if (!open) return undefined
    const onDown = (e) => {
      if (ref.current && !ref.current.contains(e.target)) onClose()
    }
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open, onClose])

  if (!open) return null

  return (
    <div
      className="pop"
      ref={ref}
      style={{ [align]: 0, top, width }}
      role="menu"
    >
      {children}
    </div>
  )
}
