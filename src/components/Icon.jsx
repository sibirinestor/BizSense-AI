/* Jeu d'icônes au trait — 24 px, trait 1,7, extrémités arrondies. */

const paths = {
  overview: (
    <>
      <rect x="3.2" y="3.2" width="7.2" height="7.2" rx="1.8" />
      <rect x="13.6" y="3.2" width="7.2" height="7.2" rx="1.8" />
      <rect x="3.2" y="13.6" width="7.2" height="7.2" rx="1.8" />
      <rect x="13.6" y="13.6" width="7.2" height="7.2" rx="1.8" />
    </>
  ),
  transactions: (
    <>
      <path d="M4 8.2h13.4m0 0-3.1-3.1m3.1 3.1-3.1 3.1" />
      <path d="M20 15.8H6.6m0 0 3.1-3.1m-3.1 3.1 3.1 3.1" />
    </>
  ),
  users: (
    <>
      <circle cx="9.4" cy="7.4" r="3.4" />
      <path d="M3 20v-1.4a4.4 4.4 0 0 1 4.4-4.4h4a4.4 4.4 0 0 1 4.4 4.4V20" />
      <path d="M16.6 4.4a3.4 3.4 0 0 1 0 6.4" />
      <path d="M18.2 14.4a4.4 4.4 0 0 1 2.8 4.1V20" />
    </>
  ),
  reconcile: (
    <>
      <rect x="3.2" y="5" width="17.6" height="14" rx="2.4" />
      <path d="m8 12 2.6 2.6L16.4 9" />
    </>
  ),
  sparkle: (
    <>
      <path d="M12 3.4 13.7 9l5.4 1.7-5.4 1.7L12 18l-1.7-5.6L4.9 10.7 10.3 9z" />
      <path d="M18.6 3.2v2.6M17.3 4.5h2.6" />
    </>
  ),
  reports: (
    <>
      <path d="M4.5 20V10.4M9.5 20V4.6M14.5 20v-6.2M19.5 20V7.8" />
    </>
  ),
  whatsapp: (
    <>
      <path d="M20.4 11.7a8.4 8.4 0 0 1-12.5 7.4L3.6 20.4l1.3-4.2A8.4 8.4 0 1 1 20.4 11.7Z" />
      <path d="M8.9 8.5c.3-.1.6 0 .8.3l.6 1.1c.1.2.1.5 0 .7l-.5.6c.5 1 1.3 1.8 2.3 2.3l.6-.5c.2-.2.5-.2.7-.1l1.1.6c.3.2.4.5.3.8-.2.8-.9 1.4-1.8 1.4-2.8-.2-5-2.4-5.2-5.2 0-.9.6-1.7 1.1-2Z" />
    </>
  ),
  settings: (
    <>
      <path d="M3.5 7.5h4M12.5 7.5h8M3.5 16.5h8M16.5 16.5h4" />
      <circle cx="10" cy="7.5" r="2.4" />
      <circle cx="14" cy="16.5" r="2.4" />
    </>
  ),
  bell: (
    <>
      <path d="M18 8.8a6 6 0 1 0-12 0c0 5.4-2 6.8-2 6.8h16s-2-1.4-2-6.8Z" />
      <path d="M10.2 19.4a2 2 0 0 0 3.6 0" />
    </>
  ),
  calendar: (
    <>
      <rect x="3.5" y="5" width="17" height="15.5" rx="2.4" />
      <path d="M3.5 9.6h17M8.2 3.5v3M15.8 3.5v3" />
    </>
  ),
  chevronDown: <path d="m6.5 9.5 5.5 5.5 5.5-5.5" />,
  chevronRight: <path d="m9.5 6.5 5.5 5.5-5.5 5.5" />,
  chevronLeft: <path d="m14.5 6.5-5.5 5.5 5.5 5.5" />,
  arrowRight: <path d="M4.5 12h14m0 0-5.2-5.2M18.5 12l-5.2 5.2" />,
  arrowUpRight: <path d="M7 17 17 7M9.2 7H17v7.8" />,
  arrowUp: <path d="M12 19V5m0 0-5.2 5.2M12 5l5.2 5.2" />,
  arrowDown: <path d="M12 5v14m0 0 5.2-5.2M12 19l-5.2-5.2" />,
  plus: <path d="M12 5.2v13.6M5.2 12h13.6" />,
  search: (
    <>
      <circle cx="10.8" cy="10.8" r="6.3" />
      <path d="m15.5 15.5 4.3 4.3" />
    </>
  ),
  download: (
    <>
      <path d="M12 4v11.2m0 0 4.2-4.2M12 15.2 7.8 11" />
      <path d="M4.5 19.5h15" />
    </>
  ),
  filter: <path d="M4 7h16M7 12h10M10 17h4" />,
  check: <path d="m5 12.8 4.4 4.4L19 7.2" />,
  checkDouble: (
    <>
      <path d="m2.5 13 3.4 3.4L13 9.3" />
      <path d="m9 13 3.4 3.4L20.4 8.4" />
    </>
  ),
  close: <path d="M6.2 6.2 17.8 17.8M17.8 6.2 6.2 17.8" />,
  menu: <path d="M4 7.2h16M4 12h16M4 16.8h16" />,
  store: (
    <>
      <path d="M4.2 9.8V19.2a.8.8 0 0 0 .8.8h14a.8.8 0 0 0 .8-.8V9.8" />
      <path d="M3 9.8 5.2 4.5h13.6L21 9.8a2.4 2.4 0 0 1-4.5 1.2 2.4 2.4 0 0 1-4.5 0 2.4 2.4 0 0 1-4.5 0A2.4 2.4 0 0 1 3 9.8Z" />
      <path d="M9.6 20v-5.4h4.8V20" />
    </>
  ),
  more: (
    <>
      <circle cx="5.5" cy="12" r="1.4" fill="currentColor" stroke="none" />
      <circle cx="12" cy="12" r="1.4" fill="currentColor" stroke="none" />
      <circle cx="18.5" cy="12" r="1.4" fill="currentColor" stroke="none" />
    </>
  ),
  home: (
    <>
      <path d="m3.4 10.2 8.6-6.7 8.6 6.7V19a1.6 1.6 0 0 1-1.6 1.6H5a1.6 1.6 0 0 1-1.6-1.6Z" />
      <path d="M9.6 20.6v-6.2h4.8v6.2" />
    </>
  ),
  help: (
    <>
      <circle cx="12" cy="12" r="8.6" />
      <path d="M9.6 9.4a2.5 2.5 0 1 1 3.4 2.3c-.6.3-1 .8-1 1.5v.4" />
      <circle cx="12" cy="16.6" r="0.9" fill="currentColor" stroke="none" />
    </>
  ),
  shield: (
    <>
      <path d="M12 3.2 5 6.1v5.8c0 4.2 3 7.7 7 8.9 4-1.2 7-4.7 7-8.9V6.1Z" />
      <path d="m9 11.8 2.2 2.2 3.9-4" />
    </>
  ),
  history: (
    <>
      <circle cx="12" cy="12" r="8.6" />
      <path d="M12 7.2v5.2l3.4 2" />
    </>
  ),
  logout: (
    <>
      <path d="M10 4H5.5A1.5 1.5 0 0 0 4 5.5v13A1.5 1.5 0 0 0 5.5 20H10" />
      <path d="M14 8.5 17.5 12 14 15.5M9.5 12H17" />
    </>
  ),
  chat: (
    <>
      <path d="M4 5.5h16v10.5H8.5L4 19.5V5.5Z" />
      <path d="M8 10h8M8 13h5" />
    </>
  ),
  mail: (
    <>
      <rect x="3.2" y="5" width="17.6" height="14" rx="2.4" />
      <path d="m4.4 6.6 7.6 6 7.6-6" />
    </>
  ),
  mic: (
    <>
      <rect x="9.2" y="3" width="5.6" height="10.4" rx="2.8" />
      <path d="M5.8 11.2a6.2 6.2 0 0 0 12.4 0" />
      <path d="M12 17.4V21M9 21h6" />
    </>
  ),
  stop: <rect x="6.4" y="6.4" width="11.2" height="11.2" rx="2" />,
  volume: (
    <>
      <path d="M4.4 9.6h3.2L12.6 6v12l-5-3.6H4.4z" />
      <path d="M16.2 9.2a4 4 0 0 1 0 5.6" />
      <path d="M18.8 6.6a7.6 7.6 0 0 1 0 10.8" />
    </>
  ),
  volumeOff: (
    <>
      <path d="M4.4 9.6h3.2L12.6 6v12l-5-3.6H4.4z" />
      <path d="m16.4 9.6 4.4 4.8M20.8 9.6l-4.4 4.8" />
    </>
  ),
}

export function Icon({ name, size = 18, strokeWidth = 1.7, className, style }) {
  const content = paths[name]
  if (!content) return null
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style}
      aria-hidden="true"
      focusable="false"
    >
      {content}
    </svg>
  )
}

export function Logo({ tone = 'dark', compact = false }) {
  const asset = compact
    ? tone === 'light' ? 'bizsense-symbole-blanc.svg' : 'bizsense-symbole.svg'
    : tone === 'light' ? 'bizsense-logo-horizontal-blanc.svg' : 'bizsense-logo-horizontal.svg'

  return (
    <span className={`brand brand--logo${compact ? ' brand--compact' : ''}`}>
      <img
        src={`/brand/${asset}`}
        alt="BizSense AI"
        width={compact ? 32 : 160}
        height={compact ? 32 : 42}
      />
    </span>
  )
}
