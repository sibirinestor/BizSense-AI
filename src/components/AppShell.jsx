import { useState } from 'react'
import { Icon, Logo } from './Icon.jsx'
import { ModeSwitch } from './ModeSwitch.jsx'
import { Modal, Popover } from './ui.jsx'
import { useStore } from '../lib/store.jsx'
import { useRouter, ROUTES } from '../lib/router.jsx'
import { formatRange, formatRangeCompact } from '../lib/format.js'
import {
  CONTACT_EMAIL,
  SUPPORT_PHONE,
  SUPPORT_PHONE_DISPLAY,
  WHATSAPP_NUMBER_DISPLAY,
  mailtoLink,
  supportPhoneLink,
} from '../lib/siteConfig.js'

const NAV = [
  { to: '/', label: 'Vue d’ensemble', icon: 'overview' },
  { to: '/transactions', label: 'Opérations', icon: 'transactions' },
  { to: '/catalogue', label: 'Produits', icon: 'store' },
  { to: '/credits', label: 'Crédits', icon: 'users' },
  { to: '/rapprochement', label: 'Clôture', icon: 'reconcile' },
  { to: '/analyses', label: 'Analyses', icon: 'sparkle' },
  { to: '/rapports', label: 'Rapports', icon: 'reports' },
  { to: '/whatsapp', label: 'Assistant WhatsApp', icon: 'whatsapp' },
  { to: '/assistant-texte', label: 'Assistant texte', icon: 'chat' },
  { to: '/parametres', label: 'Paramètres', icon: 'settings' },
]

const MOBILE_NAV = [
  { to: '/', label: 'Accueil', icon: 'home' },
  { to: '/transactions', label: 'Opérations', icon: 'transactions' },
  { to: '/credits', label: 'Crédits', icon: 'users' },
  { to: '/analyses', label: 'Analyses', icon: 'sparkle' },
]

export function AppShell({ children, drawerOpen, setDrawerOpen }) {
  const {
    business,
    user,
    notifications,
    unreadNotifications,
    markNotificationRead,
    markAllNotificationsRead,
    refreshNotifications,
    dataStatus,
    dataError,
    week,
    weeks,
    notify,
    lastSaved,
    isLive,
    isAuthenticated,
    enterLive,
    enterDemo,
    logout,
  } = useStore()
  const { path, navigate } = useRouter()
  const [periodOpen, setPeriodOpen] = useState(false)
  const [bellOpen, setBellOpen] = useState(false)
  const [profileOpen, setProfileOpen] = useState(false)
  const [helpOpen, setHelpOpen] = useState(false)

  const navItems = isLive ? NAV : NAV.filter((item) => item.to !== '/catalogue')

  const go = (to) => {
    navigate(to)
    setDrawerOpen(false)
    setBellOpen(false)
    setProfileOpen(false)
  }

  const periodMenu = () => (
    <Popover open={periodOpen} onClose={() => setPeriodOpen(false)} width={286}>
      <div className="pop__label">Période affichée</div>
      {weeks.map((w) => (
        <button
          key={w.key}
          type="button"
          className={`pop__item${w.key === week.key ? ' is-active' : ''}`}
          onClick={() => {
            dispatch({ type: 'set-week', payload: w.key })
            setPeriodOpen(false)
            if (w.key !== week.key) {
              notify('Période mise à jour', `${w.label} · ${formatRange(w.start, w.end)}`)
            }
          }}
        >
          <div style={{ flex: 1 }}>
            <div style={{ fontWeight: 700 }}>{formatRange(w.start, w.end)}</div>
            <div style={{ fontSize: 11, color: 'var(--muted)', marginTop: 1 }}>
              {w.label}
              {w.current ? ' · en cours' : ' · archivée'}
            </div>
          </div>
          {w.current && <span className="badge badge--ok">En cours</span>}
        </button>
      ))}
    </Popover>
  )

  const sidebar = (
    <aside className="sidebar" aria-label="Navigation principale">
      <div>
        <Logo tone="light" />
        <p className="brand__tag">Votre allié au quotidien</p>
      </div>

      <button
        type="button"
        className="workspace"
        onClick={() => go('/parametres')}
        aria-label="Espace de travail : ouvrir les paramètres"
      >
        <span className="workspace__icon">
          <Icon name="store" size={18} />
        </span>
        <span>
          <span className="workspace__name" style={{ display: 'block' }}>{business.name}</span>
          <span className="workspace__loc" style={{ display: 'block' }}>
            {isLive ? 'Mon commerce' : 'Aperçu'}
          </span>
        </span>
        <Icon name="chevronDown" size={14} className="workspace__chev" />
      </button>

      <ModeSwitch value="classic" className="sidebar__mode" />

      <nav className="nav">
        {navItems.map((item) => (
          <button
            key={item.to}
            type="button"
            className={`nav__item${path === item.to ? ' is-active' : ''}`}
            aria-current={path === item.to ? 'page' : undefined}
            onClick={() => go(item.to)}
          >
            <Icon name={item.icon} size={19} />
            <span className="nav__label">{item.label}</span>
          </button>
        ))}
      </nav>

      <div className="sidebar__foot">
        <div className="help-card">
          <p className="help-card__title">Un coup de main ?</p>
          <p className="help-card__text">Des vraies personnes, un soutien local.</p>
          <button type="button" className="btn btn--block" onClick={() => setHelpOpen(true)}>
            Parler à l’équipe
            <Icon name="arrowRight" size={13} />
          </button>
        </div>
        <div className="sync">
          <span className={`dot ${isLive ? (lastSaved ? 'dot--ok' : 'dot--warn') : 'dot--ok'}`} />
          {isLive
            ? !lastSaved
              ? 'Mise à jour en cours…'
              : `Tout est à jour · ${lastSaved}`
            : 'Aperçu · données d’exemple'}
        </div>
      </div>
    </aside>
  )

  return (
    <div className={`app${drawerOpen ? ' is-drawer-open' : ''}`}>
      {sidebar}
      <div
        className="drawer-scrim"
        onClick={() => setDrawerOpen(false)}
        aria-hidden="true"
      />

      <div className="main">
        {/* En-tête bureau */}
        <header className="topbar">
          <div className="topbar__context">
            <span className="topbar__crumb">Mon commerce</span>
            <span className="topbar__title">{ROUTES[path] || 'Vue d’ensemble'}</span>
          </div>

          <div className="topbar__right">
            <div className="period-wrap">
              <button
                type="button"
                className="period"
                onClick={() => setPeriodOpen((v) => !v)}
                aria-expanded={periodOpen}
                aria-haspopup="menu"
              >
                <Icon name="calendar" size={16} />
                <span>{formatRange(week.start, week.end)}</span>
                <Icon name="chevronDown" size={13} />
              </button>
              {periodMenu()}
            </div>

            <div style={{ position: 'relative' }}>
              <button
                type="button"
                className="icon-btn bell"
                onClick={() => setBellOpen((v) => !v)}
                aria-label={`Notifications${unreadNotifications ? ` (${unreadNotifications} non lues)` : ''}`}
                aria-expanded={bellOpen}
              >
                <Icon name="bell" size={19} />
                {unreadNotifications > 0 && <span className="bell__dot" />}
              </button>
              <Popover open={bellOpen} onClose={() => setBellOpen(false)} width={330}>
                <div className="row row--between" style={{ padding: '8px 10px 6px' }}>
                  <span className="pop__label" style={{ padding: 0 }}>Notifications</span>
                  <div className="row" style={{ gap: 8 }}>
                    {isLive && (
                      <button type="button" className="btn--link" onClick={() => refreshNotifications()}>
                        Actualiser
                      </button>
                    )}
                    {unreadNotifications > 0 && (
                      <button
                        type="button"
                        className="btn--link"
                        onClick={() => markAllNotificationsRead()}
                      >
                        Tout marquer comme lu
                      </button>
                    )}
                  </div>
                </div>
                {isLive && dataStatus === 'loading' && notifications.length === 0 ? (
                  <p style={{ padding: '14px 12px 16px', fontSize: 12.5, color: 'var(--muted)' }}>
                    Chargement des notifications…
                  </p>
                ) : isLive && dataError ? (
                  <p style={{ padding: '14px 12px 16px', fontSize: 12.5, color: 'var(--muted)' }}>
                    Impossible de charger les notifications.
                  </p>
                ) : notifications.length === 0 ? (
                  <p style={{ padding: '14px 12px 16px', fontSize: 12.5, color: 'var(--muted)' }}>
                    Vous êtes à jour. Aucune notification.
                  </p>
                ) : (
                  notifications.map((n) => (
                    <button
                      key={n.id}
                      type="button"
                      className="pop__item"
                      style={{ alignItems: 'flex-start', padding: '10px 12px' }}
                      onClick={() => {
                        markNotificationRead(n.id)
                        setBellOpen(false)
                      }}
                    >
                      <span className="dot" style={{ marginTop: 5 }} />
                      <span>
                        <span style={{ display: 'block', fontWeight: 700, color: 'var(--ink)' }}>
                          {n.title}
                        </span>
                        <span style={{ display: 'block', fontSize: 11.5, color: 'var(--muted)', marginTop: 2 }}>
                          {n.text}
                        </span>
                        <span style={{ display: 'block', fontSize: 10, color: 'var(--muted-2)', marginTop: 4 }}>
                          {n.category || 'notification'}{n.priority ? ` · ${n.priority}` : ''} · {n.time}
                          {n.status === 'read' ? ' · lu' : ' · non lu'}
                        </span>
                      </span>
                    </button>
                  ))
                )}
              </Popover>
            </div>

            <span className="topbar__sep" />

            <div style={{ position: 'relative' }}>
              <button
                type="button"
                className="profile"
                onClick={() => setProfileOpen((v) => !v)}
                aria-expanded={profileOpen}
                aria-haspopup="menu"
              >
                <span>
                  <span className="profile__name" style={{ display: 'block' }}>{user.name}</span>
                  <span className="profile__role" style={{ display: 'block' }}>{user.role}</span>
                </span>
                <Icon name="chevronDown" size={14} />
              </button>
              <Popover open={profileOpen} onClose={() => setProfileOpen(false)} width={236}>
                <div className="pop__label">Compte</div>
                <button type="button" className="pop__item" onClick={() => go('/assistant')}>
                  <Icon name="mic" size={15} />
                  Passer en mode vocal
                </button>
                <button type="button" className="pop__item" onClick={() => go('/parametres')}>
                  <Icon name="store" size={15} />
                  Profil de la boutique
                </button>
                <button type="button" className="pop__item" onClick={() => go('/whatsapp')}>
                  <Icon name="whatsapp" size={15} />
                  Assistant WhatsApp
                </button>
                <button
                  type="button"
                  className="pop__item"
                  onClick={() => {
                    setProfileOpen(false)
                    setHelpOpen(true)
                  }}
                >
                  <Icon name="help" size={15} />
                  Aide et contact
                </button>
                <div className="pop__divider" />
                <button
                  type="button"
                  className="pop__item"
                  onClick={() => {
                    setProfileOpen(false)
                    if (isLive) {
                      logout()
                    } else if (isAuthenticated) {
                      enterLive()
                    } else {
                      enterLive()
                    }
                  }}
                >
                  <Icon name={isLive ? 'shield' : 'arrowRight'} size={15} />
                  {isLive ? 'Se déconnecter' : 'Retour à mon commerce'}
                </button>
                {isLive && (
                  <button
                    type="button"
                    className="pop__item"
                    onClick={() => {
                      setProfileOpen(false)
                      enterDemo()
                    }}
                  >
                    <Icon name="sparkle" size={15} />
                    Découvrir l’aperçu
                  </button>
                )}
                <div style={{ padding: '6px 12px 8px', fontSize: 10.5, color: 'var(--muted-2)' }}>
                  Dernière mise à jour : {lastSaved || 'synchronisation en cours'}
                </div>
              </Popover>
            </div>
          </div>
        </header>

        {/* En-tête mobile */}
        <header className="mobile-top">
          <Logo />
          <div className="mobile-top__right">
            <div className="period-wrap">
              <button
                type="button"
                className="period period--mobile"
                onClick={() => setPeriodOpen((v) => !v)}
                aria-label={`Période affichée : ${formatRange(week.start, week.end)}`}
                aria-expanded={periodOpen}
                aria-haspopup="menu"
              >
                <Icon name="calendar" size={15} />
                <span>{formatRangeCompact(week.start, week.end)}</span>
              </button>
              {periodMenu()}
            </div>
            <button
              type="button"
              className="mobile-top__btn"
              onClick={() => setDrawerOpen(true)}
              aria-label="Ouvrir le menu"
            >
              <Icon name="menu" size={18} />
            </button>
          </div>
        </header>

        <main className="page" id="contenu">
          {!isLive && (
            <div className="mode-banner" role="status">
              <span className="badge badge--lime">Aperçu</span>
              <p>
                Vous explorez un aperçu. Les actions ne modifient pas les données de votre
                commerce.
              </p>
              <button type="button" className="btn btn--soft" onClick={enterLive}>
                Retour à mon commerce
                <Icon name="arrowRight" size={13} />
              </button>
            </div>
          )}
          {children}
        </main>
      </div>

      {/* Navigation basse mobile */}
      <nav className="bottom-nav" aria-label="Navigation rapide">
        {MOBILE_NAV.map((item) => (
          <button
            key={item.to}
            type="button"
            className={`bottom-nav__item${path === item.to ? ' is-active' : ''}`}
            aria-current={path === item.to ? 'page' : undefined}
            onClick={() => go(item.to)}
          >
            <Icon name={item.icon} size={19} />
            {item.label}
          </button>
        ))}
        <button
          type="button"
          className={`bottom-nav__item${
            ['/rapports', '/whatsapp', '/parametres', '/rapprochement'].includes(path) ? ' is-active' : ''
          }`}
          onClick={() => setDrawerOpen(true)}
        >
          <Icon name="more" size={19} />
          Plus
        </button>
      </nav>

      <Modal
        open={helpOpen}
        onClose={() => setHelpOpen(false)}
        title="Parlons de votre boutique."
        subtitle={
          SUPPORT_PHONE || CONTACT_EMAIL
            ? 'Une question sur vos chiffres, un blocage, une idée ? L’équipe répond en français, du lundi au samedi.'
            : 'Une question sur vos chiffres, un blocage, une idée ? Le contact d’assistance sera publié prochainement.'
        }
        footer={
          <>
            {SUPPORT_PHONE ? (
              <a
                className="btn btn--primary btn--block btn--lg"
                href={supportPhoneLink()}
              >
                <Icon name="help" size={17} />
                Appeler l’assistance
              </a>
            ) : CONTACT_EMAIL ? (
              <a
                className="btn btn--primary btn--block btn--lg"
                href={mailtoLink(
                  'Assistance BizSense AI',
                  `Bonjour, je suis ${user.name} de ${business.name}.`,
                )}
              >
                Écrire à l’assistance
              </a>
            ) : (
              <p className="modal__hint" role="status">
                Le numéro d’assistance sera publié prochainement. Aucun numéro fictif n’est affiché.
              </p>
            )}
            {SUPPORT_PHONE && (
              <p className="modal__hint">
                Assistance humaine · {SUPPORT_PHONE_DISPLAY}
              </p>
            )}
          </>
        }
      >
        <div className="stack" style={{ gap: 12 }}>
          <div className="summary-box">
            <p className="summary-box__label">Assistance humaine</p>
            {SUPPORT_PHONE ? (
              <a
                href={supportPhoneLink()}
                style={{ display: 'inline-block', fontSize: 18, fontWeight: 800, marginTop: 4 }}
              >
                {SUPPORT_PHONE_DISPLAY}
              </a>
            ) : CONTACT_EMAIL ? (
              <a
                href={mailtoLink('Assistance BizSense AI')}
                style={{ display: 'inline-block', fontSize: 16, fontWeight: 800, marginTop: 4 }}
              >
                {CONTACT_EMAIL}
              </a>
            ) : (
              <p style={{ fontSize: 15, fontWeight: 700, marginTop: 4 }}>
                Contact bientôt disponible
              </p>
            )}
            <p className="field-hint" style={{ marginTop: 2 }}>
              Une personne de l’équipe BizSense AI, distincte de l’assistant automatique.
            </p>
          </div>
          <p style={{ fontSize: 12.5, color: 'var(--muted)', lineHeight: 1.6 }}>
            L’assistant automatique reste disponible sur WhatsApp au {WHATSAPP_NUMBER_DISPLAY}
            {' '}pour enregistrer vos opérations. L’assistance humaine traite les questions sur
            votre compte et les signalements.
          </p>
        </div>
      </Modal>
    </div>
  )
}
