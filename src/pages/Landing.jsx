import { useEffect, useState } from 'react'
import { Icon, Logo } from '../components/Icon.jsx'
import { useStore } from '../lib/store.jsx'
import {
  CONTACT_EMAIL,
  PRIVACY_URL,
  SUPPORT_PHONE,
  SUPPORT_PHONE_DISPLAY,
  TERMS_URL,
  WHATSAPP_CONFIGURED,
  WHATSAPP_NUMBER_DISPLAY,
  mailtoLink,
  supportPhoneLink,
  whatsappLink,
} from '../lib/siteConfig.js'

const NAV_LINKS = [
  { href: '#fonctionnalites', label: 'Fonctionnalités' },
  { href: '#fonctionnement', label: 'Fonctionnement' },
  { href: '#securite', label: 'Sécurité' },
  { href: '#a-propos', label: 'À propos' },
]

const HERO_PROOF = [
  'Sur WhatsApp ou dans l’espace Web',
  'Confirmation avant chaque enregistrement',
  'Données séparées par commerce',
]

const BENEFITS = [
  {
    icon: 'whatsapp',
    title: 'Sur WhatsApp ou sur le Web',
    text: 'Vous enregistrez là où vous êtes, vous consultez les chiffres quand vous en avez besoin.',
  },
  {
    icon: 'check',
    title: 'Confirmation avant enregistrement',
    text: 'L’assistant reformule l’opération et attend votre accord.',
  },
  {
    icon: 'shield',
    title: 'Données séparées par commerce',
    text: 'Chaque commerce n’accède qu’à ses propres opérations et à ses propres soldes.',
  },
  {
    icon: 'reconcile',
    title: 'Corrections traçables',
    text: 'Une correction ou une annulation conserve la trace du changement.',
  },
]

const PROBLEMS = [
  {
    title: 'L’argent est réparti entre plusieurs poches',
    text: 'Espèces en caisse, solde Flooz, solde T-Money : chaque compte a son montant, et le total de ce qui est réellement disponible n’apparaît nulle part.',
  },
  {
    title: 'Les dépenses sortent de la mémoire',
    text: 'Transport, électricité, réassort, petites avances : sans trace écrite, ces sorties ne sont plus comptées au moment de faire les comptes.',
  },
  {
    title: 'Les crédits accordés sont suivis de loin',
    text: 'Un carnet, quelques notes, un souvenir. Le reste dû devient approximatif et les relances arrivent souvent trop tard.',
  },
  {
    title: 'L’écart apparaît seulement à la clôture',
    text: 'Le solde attendu et l’argent compté ne coïncident pas toujours, sans explication claire sur ce qui a manqué ou été oublié.',
  },
]

const STEPS = [
  {
    number: '01',
    icon: 'whatsapp',
    kicker: 'Sur WhatsApp',
    title: 'Vous décrivez l’opération',
    text: 'Une phrase suffit, comme vous l’expliqueriez à un employé : le montant, la nature de l’opération et le moyen de paiement.',
    image: '/media/step-enregistrer.jpg',
    alt: 'Commerçante à son étal, un produit à la main, dans un marché animé.',
  },
  {
    number: '02',
    icon: 'check',
    kicker: 'Avant l’écriture',
    title: 'L’assistant reformule et vous confirmez',
    text: 'BizSense AI reprend le montant, la catégorie et le compte concerné. Rien n’est enregistré sans votre accord, et une correction reste possible après coup.',
    image: '/media/step-confirmer.jpg',
    alt: 'Commerçante souriante à son étal, dans un marché de quartier.',
  },
  {
    number: '03',
    icon: 'overview',
    kicker: 'Sur le Web',
    title: 'L’opération rejoint votre suivi',
    text: 'Le solde du compte concerné est recalculé. L’opération apparaît dans le journal et dans les rapports de la période.',
    image: '/media/step-consulter.jpg',
    alt: 'Commerçant dans une boutique de quartier colorée, entouré de ses produits.',
  },
]

const FEATURE_GROUPS = [
  {
    title: 'Enregistrer les opérations',
    items: [
      { title: 'Vente comptoir', text: 'Espèces, Mobile Money ou crédit client.' },
      { title: 'Dépense et achat de stock', text: 'Paiement fournisseur et sorties du quotidien.' },
      { title: 'Retrait et transfert interne', text: 'Déplacement d’argent entre vos comptes.' },
    ],
  },
  {
    title: 'Suivre les mouvements',
    items: [
      { title: 'Journal des opérations', text: 'Historique lisible, filtres par compte et par période.' },
      { title: 'Corrections et annulations', text: 'Chaque changement est conservé dans l’historique.' },
      { title: 'Créances clients', text: 'Reste dû, remboursements partiels et retards.' },
    ],
  },
  {
    title: 'Comprendre les soldes',
    items: [
      { title: 'Soldes recalculés', text: 'Caisse, Flooz et T-Money suivis séparément.' },
      { title: 'Déclaration du solde compté', text: 'Ce que vous avez réellement en main, saisi par vous.' },
      { title: 'Clôture quotidienne', text: 'Écart chiffré entre le solde attendu et le solde compté.' },
    ],
  },
  {
    title: 'Consulter les rapports',
    items: [
      { title: 'Résumé hebdomadaire', text: 'Entrées, sorties, argent attendu et solde déclaré.' },
      { title: 'Analyse de la clôture', text: 'Faits vérifiés et questions de contrôle, lorsque l’analyse est configurée.' },
      { title: 'Catalogue du commerce', text: 'Produits et catégories, au même endroit que les opérations.' },
    ],
  },
]

const TRUST = [
  {
    title: 'Confirmation avant enregistrement',
    text: 'L’assistant reformule l’opération et attend votre accord. Aucune écriture ne passe sans validation.',
  },
  {
    title: 'Données séparées par commerce',
    text: 'Chaque commerce n’accède qu’à ses propres opérations et à ses propres soldes, avec un contrôle côté serveur.',
  },
  {
    title: 'Corrections traçables',
    text: 'Une correction ou une annulation conserve la trace du montant, de la catégorie et de la date du changement.',
  },
  {
    title: 'Accès vérifiés',
    text: 'Numéro WhatsApp ou adresse e-mail : un compte n’est activé qu’après vérification du code reçu.',
  },
]

function Kicker({ children, tone = 'green' }) {
  return (
    <p className={`lp-kicker lp-kicker--${tone}`}>
      <span className="lp-kicker__mark" aria-hidden="true" />
      {children}
    </p>
  )
}

function ChatCard({ label, className = '', children }) {
  return (
    <article className={`lp-chat ${className}`.trim()} aria-label={`Exemple de conversation : ${label}`}>
      <header className="lp-chat__head">
        <img className="lp-chat__avatar" src="/brand/bizsense-symbole.svg" alt="" aria-hidden="true" />
        <div>
          <p className="lp-chat__name">BizSense AI</p>
          <p className="lp-chat__role">Assistant WhatsApp</p>
        </div>
        <span className="lp-chat__badge">Exemple</span>
      </header>
      <div className="lp-chat__body">{children}</div>
      <footer className="lp-chat__foot">
        <span>{label}</span>
        <span className="lp-chat__check">
          <Icon name="checkDouble" size={12} strokeWidth={2.1} />
          Conversation illustrée
        </span>
      </footer>
    </article>
  )
}

function Bubble({ from = 'merchant', children }) {
  return (
    <p className={`lp-bubble lp-bubble--${from}`}>
      {children}
      <span className="lp-bubble__time" aria-hidden="true">
        09:14
        {from === 'merchant' && <Icon name="checkDouble" size={10} strokeWidth={2.4} />}
      </span>
    </p>
  )
}

function WhatsAppButton({ className, children, message }) {
  const href = whatsappLink(message)
  if (!href) {
    return (
      <span className={`${className} lp-is-unavailable`.trim()} aria-disabled="true">
        {children}
      </span>
    )
  }
  return (
    <a className={className} href={href} target="_blank" rel="noreferrer">
      {children}
    </a>
  )
}

function LandingImage({ src, alt, width, height, loading = 'lazy', priority = false, className }) {
  const webp = src.replace(/\.(jpe?g|png)$/i, '.webp')
  return (
    <picture>
      <source type="image/webp" srcSet={webp} />
      <img
        src={src}
        alt={alt}
        width={width}
        height={height}
        loading={priority ? 'eager' : loading}
        {...(priority ? { fetchpriority: 'high' } : {})}
        className={className}
      />
    </picture>
  )
}

export default function Landing() {
  const { enterDemo } = useStore()
  const [menuOpen, setMenuOpen] = useState(false)

  useEffect(() => {
    if (!menuOpen) return undefined

    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    const onKeyDown = (event) => {
      if (event.key === 'Escape') setMenuOpen(false)
    }
    const desktop = window.matchMedia('(min-width: 961px)')
    const onDesktop = () => {
      if (desktop.matches) setMenuOpen(false)
    }

    window.addEventListener('keydown', onKeyDown)
    desktop.addEventListener('change', onDesktop)

    return () => {
      document.body.style.overflow = previousOverflow
      window.removeEventListener('keydown', onKeyDown)
      desktop.removeEventListener('change', onDesktop)
    }
  }, [menuOpen])

  useEffect(() => {
    if (typeof window === 'undefined') return undefined
    const previousRestoration = window.history.scrollRestoration
    window.history.scrollRestoration = 'manual'

    const landingAnchors = new Set([
      '#accueil',
      '#contenu',
      '#fonctionnement',
      '#a-propos',
      '#fonctionnalites',
      '#securite',
    ])
    const hash = window.location.hash

    let secondFrame = 0
    const firstFrame = window.requestAnimationFrame(() => {
      secondFrame = window.requestAnimationFrame(() => {
        const target = landingAnchors.has(hash) ? document.querySelector(hash) : null
        if (target) {
          target.scrollIntoView({ block: 'start' })
        } else {
          window.scrollTo(0, 0)
        }
      })
    })

    return () => {
      window.cancelAnimationFrame(firstFrame)
      window.cancelAnimationFrame(secondFrame)
      window.history.scrollRestoration = previousRestoration
    }
  }, [])

  const closeMenu = () => setMenuOpen(false)

  function startDemo() {
    closeMenu()
    enterDemo()
  }

  return (
    <div className="lp" id="accueil">
      <a className="lp-skip" href="#contenu">
        Aller au contenu
      </a>

      <div className="lp-topbar">
        <div className="lp-wrap lp-topbar__inner">
          <p className="lp-topbar__place">
            <Icon name="store" size={13} />
            Lomé, Togo
            <span aria-hidden="true">·</span>
            Gestion financière pour les commerces
          </p>
          <div className="lp-topbar__links">
            <a href="#connexion">Espace commerçant</a>
            {WHATSAPP_CONFIGURED ? (
              <a href={whatsappLink()} target="_blank" rel="noreferrer">
                Assistant WhatsApp
                <Icon name="arrowUpRight" size={12} />
              </a>
            ) : (
              <span className="lp-topbar__pending">Numéro WhatsApp officiel bientôt disponible</span>
            )}
          </div>
        </div>
      </div>

      <header className={`lp-nav${menuOpen ? ' lp-nav--open' : ''}`}>
        <div className="lp-wrap lp-nav__inner">
          <a className="lp-nav__logo" href="#accueil" aria-label="BizSense AI, retour à l’accueil">
            <Logo />
          </a>

          <nav
            id="lp-menu"
            className={`lp-nav__menu${menuOpen ? ' is-open' : ''}`}
            aria-label="Navigation principale"
          >
            {NAV_LINKS.map((link) => (
              <a key={link.href} href={link.href} onClick={closeMenu}>
                {link.label}
              </a>
            ))}
            <a href="#connexion" onClick={closeMenu}>
              Connexion
            </a>
            {WHATSAPP_CONFIGURED ? (
              <WhatsAppButton className="lp-btn lp-btn--green lp-nav__cta">
                Discuter avec BizSense AI sur WhatsApp
                <Icon name="arrowUpRight" size={14} />
              </WhatsAppButton>
            ) : (
              <button
                type="button"
                className="lp-btn lp-btn--green lp-nav__cta"
                onClick={startDemo}
              >
                Voir la démonstration
                <Icon name="arrowRight" size={14} />
              </button>
            )}
          </nav>

          <div className="lp-nav__actions">
            {WHATSAPP_CONFIGURED ? (
              <a
                className="lp-nav__quick"
                href={whatsappLink()}
                target="_blank"
                rel="noreferrer"
                aria-label="Discuter avec BizSense AI sur WhatsApp"
              >
                <Icon name="whatsapp" size={19} />
              </a>
            ) : (
              <a className="lp-nav__quick" href="#fonctionnalites" aria-label="Voir les fonctionnalités">
                <Icon name="sparkle" size={19} />
              </a>
            )}
            <button
              type="button"
              className="lp-nav__toggle"
              aria-expanded={menuOpen}
              aria-controls="lp-menu"
              aria-label={menuOpen ? 'Fermer le menu' : 'Ouvrir le menu'}
              onClick={() => setMenuOpen((value) => !value)}
            >
              <Icon name={menuOpen ? 'close' : 'menu'} size={21} />
            </button>
          </div>
        </div>
      </header>

      <main id="contenu">
        {/* Hero */}
        <section className="lp-hero" aria-labelledby="lp-hero-title">
          <div className="lp-hero__media">
            <LandingImage
              src="/media/hero-commercant.jpg"
              alt="Commerçant dans sa boutique, un téléphone à la main, entouré de ses produits."
              width="1400"
              height="2100"
              priority
            />
          </div>
          <div className="lp-hero__scrim" aria-hidden="true" />

          <div className="lp-wrap lp-hero__inner">
            <div className="lp-hero__copy">
              <p className="lp-hero__eyebrow">
                <span aria-hidden="true" />
                Gestion financière · Lomé, Togo
              </p>

              <h1 className="lp-hero__title" id="lp-hero-title">
                <span>Gardez</span>
                <span className="lp-hero__accent">le contrôle</span>
                <span>sur les finances de votre commerce.</span>
              </h1>

              <p className="lp-hero__lead">
                BizSense AI vous aide à suivre vos ventes, dépenses, crédits et soldes, puis à
                comprendre les écarts entre l’argent attendu et celui réellement disponible.
              </p>

              <p className="lp-hero__fact">
                Conçu pour les commerces de Lomé et du Togo, à partir de leurs moyens de paiement
                réels.
              </p>

              <div className="lp-hero__actions">
                <button
                  type="button"
                  className="lp-btn lp-btn--lime lp-btn--lg"
                  onClick={startDemo}
                >
                  Découvrir BizSense AI
                  <Icon name="arrowRight" size={16} />
                </button>
                <a className="lp-btn lp-btn--outline-light lp-btn--lg" href="#connexion">
                  Accéder à mon espace
                </a>
              </div>

              <ul className="lp-hero__proof" aria-label="Points clés">
                {HERO_PROOF.map((item) => (
                  <li key={item}>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    {item}
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <div className="lp-hero__floats">
            <div className="lp-hero__sale">
              <span className="lp-hero__sale-icon" aria-hidden="true">
                <Icon name="check" size={14} strokeWidth={2.6} />
              </span>
              <div>
                <strong>Vente enregistrée · exemple</strong>
                <span>12 500 FCFA · Épicerie</span>
              </div>
            </div>

            <figure className="lp-hero__phone">
              <span className="lp-hero__phone-notch" aria-hidden="true" />
              <LandingImage
                src="/media/landing-mobile.png"
                alt="Aperçu de la Vue d’ensemble de BizSense AI sur mobile, avec des données de démonstration."
                width="860"
                height="1864"
              />
            </figure>
          </div>

        </section>

        {/* Bénéfices concrets */}
        <section className="lp-stats lp-benefits" aria-label="Ce que vous gagnez">
          <div className="lp-wrap">
            <div className="lp-stats__grid lp-benefits__grid">
              {BENEFITS.map((item) => (
                <article key={item.title} className="lp-benefit">
                  <span className="lp-benefit__icon" aria-hidden="true">
                    <Icon name={item.icon} size={18} />
                  </span>
                  <h2 className="lp-benefit__title">{item.title}</h2>
                  <p className="lp-benefit__text">{item.text}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* Problème */}
        <section className="lp-section lp-problem" aria-labelledby="lp-problem-title">
          <div className="lp-wrap">
            <div className="lp-head lp-head--split">
              <div>
                <Kicker>Le quotidien</Kicker>
                <h2 className="lp-h2" id="lp-problem-title">
                  Vendre ne suffit pas. Il faut aussi savoir ce qu’il reste.
                </h2>
              </div>
              <p className="lp-lead">
                Dans un commerce de proximité, l’argent ne circule pas dans un seul endroit. Entre
                la caisse, les comptes Mobile Money, les dépenses du jour et les crédits accordés
                aux clients, les chiffres se dispersent. À la fin de la journée, il reste une
                question simple : combien est réellement disponible ?
              </p>
            </div>

            <ol className="lp-problem__grid">
              {PROBLEMS.map((item, index) => (
                <li key={item.title} className="lp-problem__item">
                  <span className="lp-problem__num" aria-hidden="true">
                    {String(index + 1).padStart(2, '0')}
                  </span>
                  <h3>{item.title}</h3>
                  <p>{item.text}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* Comment ça marche */}
        <section className="lp-section lp-how" id="fonctionnement" aria-labelledby="lp-how-title">
          <div className="lp-wrap">
            <div className="lp-head lp-head--split">
              <div>
                <Kicker>Comment ça marche</Kicker>
                <h2 className="lp-h2" id="lp-how-title">
                  Une opération, du message au chiffre.
                </h2>
              </div>
              <p className="lp-lead">
                Le parcours est le même à chaque fois. Vous décrivez, l’assistant reformule, vous
                confirmez, puis l’opération rejoint votre suivi financier.
              </p>
            </div>

            <ol className="lp-steps">
              {STEPS.map((step) => (
                <li key={step.number} className="lp-step">
                  <div className="lp-step__media">
                    <LandingImage
                      src={step.image}
                      alt={step.alt}
                      width="1000"
                      height="1500"
                    />
                    <span className="lp-step__num" aria-hidden="true">{step.number}</span>
                    <span className="lp-step__icon" aria-hidden="true">
                      <Icon name={step.icon} size={16} />
                    </span>
                  </div>
                  <div className="lp-step__body">
                    <p className="lp-step__kicker">{step.kicker}</p>
                    <h3>{step.title}</h3>
                    <p>{step.text}</p>
                  </div>
                </li>
              ))}
            </ol>

          </div>
        </section>

        {/* Solution */}
        <section className="lp-section lp-solution" aria-labelledby="lp-solution-title">
          <div className="lp-wrap">
            <div className="lp-head lp-head--split lp-head--light">
              <div>
                <Kicker tone="light">La réponse</Kicker>
                <h2 className="lp-h2" id="lp-solution-title">
                  Un seul endroit pour les opérations du commerce.
                </h2>
              </div>
              <p className="lp-lead">
                BizSense AI rassemble les mouvements de votre commerce et recalcule les soldes à
                partir de ce qui a été enregistré. Vous n’avez pas à tenir un second cahier à côté.
              </p>
              <p className="lp-demo-notice">
                <Icon name="help" size={14} />
                Exemple de conversation — données de démonstration.
              </p>
            </div>

            <div className="lp-chat-grid">
              <div className="lp-chat-column">
                <ChatCard label="Exemple de conversation" className="lp-chat--lead">
                  <Bubble>Vente de 12 500 FCFA de riz, payée en espèces.</Bubble>
                  <Bubble from="assistant">
                    J’ai compris cette vente. Je l’enregistre ?
                  </Bubble>
                  <Bubble>Oui.</Bubble>
                  <Bubble from="assistant">
                    Vente enregistrée. Le solde espèces de cet exemple passe à 260 000 FCFA.
                  </Bubble>
                </ChatCard>

                <div className="lp-chat-summary">
                  <p className="lp-chat-summary__label">Ce que BizSense retient</p>
                  <dl>
                    <div>
                      <dt>Type</dt>
                      <dd>Vente</dd>
                    </div>
                    <div>
                      <dt>Montant</dt>
                      <dd>12 500 FCFA</dd>
                    </div>
                    <div>
                      <dt>Catégorie</dt>
                      <dd>Épicerie</dd>
                    </div>
                    <div>
                      <dt>Paiement</dt>
                      <dd>Espèces</dd>
                    </div>
                  </dl>
                </div>

                <p className="lp-demo-footnote">
                  Montants et conversation fictifs, utilisés pour illustrer le fonctionnement.
                </p>
              </div>

              <div className="lp-solution-list">
                <h3>Ce que BizSense AI enregistre et suit</h3>
                <dl>
                  <div>
                    <dt>Ventes</dt>
                    <dd>En espèces, en Flooz ou en T-Money, ou accordées à crédit.</dd>
                  </div>
                  <div>
                    <dt>Dépenses</dt>
                    <dd>Stock, fournisseur, transport et frais du quotidien.</dd>
                  </div>
                  <div>
                    <dt>Crédits clients</dt>
                    <dd>Montant dû, remboursements partiels et retards.</dd>
                  </div>
                  <div>
                    <dt>Remboursements</dt>
                    <dd>La créance diminue sans gonfler les ventes du jour.</dd>
                  </div>
                  <div>
                    <dt>Espèces et Mobile Money</dt>
                    <dd>Soldes distincts, transferts internes neutres pour le total.</dd>
                  </div>
                  <div>
                    <dt>Clôture de caisse</dt>
                    <dd>Le solde compté est comparé au solde attendu.</dd>
                  </div>
                  <div>
                    <dt>Rapports</dt>
                    <dd>Ventes, dépenses, remboursements et écarts de la période.</dd>
                  </div>
                </dl>
              </div>
            </div>

          </div>
        </section>

        {/* WhatsApp et Web */}
        <section className="lp-section lp-channels" aria-labelledby="lp-channels-title">
          <div className="lp-wrap">
            <div className="lp-head lp-head--center">
              <Kicker>Un seul commerce, deux accès</Kicker>
              <h2 className="lp-h2" id="lp-channels-title">
                WhatsApp au quotidien, l’espace Web pour prendre du recul.
              </h2>
              <p className="lp-lead">
                Les deux canaux travaillent sur le même commerce. Vous enregistrez là où vous êtes,
                vous consultez les chiffres quand vous en avez besoin.
              </p>
            </div>

            <div className="lp-channels__grid">
              <article className="lp-channel lp-channel--dark">
                <header className="lp-channel__head">
                  <span className="lp-channel__index" aria-hidden="true">01</span>
                  <span className="lp-pill lp-pill--wa">
                    <Icon name="whatsapp" size={14} />
                    Sur WhatsApp
                  </span>
                </header>
                <h3>Enregistrer sans quitter la conversation.</h3>
                <ul>
                  <li>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    Ventes, dépenses, crédits et remboursements
                  </li>
                  <li>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    Messages écrits, reformulés puis confirmés
                  </li>
                  <li>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    Messages vocaux transcrits lorsqu’une transcription est configurée
                  </li>
                </ul>
                <div className="lp-channel__media lp-channel__media--phone">
                  <LandingImage
                    src="/media/landing-whatsapp.png"
                    alt="Aperçu de l’assistant WhatsApp BizSense AI et d’une vente en attente de confirmation."
                    width="796"
                    height="886"
                  />
                </div>
              </article>

              <article className="lp-channel">
                <header className="lp-channel__head">
                  <span className="lp-channel__index" aria-hidden="true">02</span>
                  <span className="lp-pill">
                    <Icon name="overview" size={14} />
                    Sur le Web
                  </span>
                </header>
                <h3>Consulter, corriger et clôturer.</h3>
                <ul>
                  <li>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    Soldes, journal des opérations et créances
                  </li>
                  <li>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    Clôture de caisse et écarts
                  </li>
                  <li>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    Rapports et analyse de la clôture
                  </li>
                </ul>
                <div className="lp-channel__media lp-channel__media--browser">
                  <div className="lp-channel__browser-top" aria-hidden="true">
                    <span />
                    <span />
                    <span />
                  </div>
                  <LandingImage
                    src="/media/landing-web.png"
                    alt="Aperçu du tableau de bord Web BizSense AI avec les soldes et les opérations de la semaine."
                    width="2160"
                    height="1440"
                  />
                </div>
              </article>
            </div>

            <p className="lp-pwa-note">
              <strong>Application installable (PWA) — en préparation.</strong> Une saisie textuelle
              et vocale est prévue. Aucune fiabilité n’est annoncée pour la reconnaissance de l’éwé
              ou du mina : elle dépendra des tests menés sur le terrain.
            </p>
          </div>
        </section>

        {/* À propos */}
        <section className="lp-section lp-about" id="a-propos" aria-labelledby="lp-about-title">
          <div className="lp-wrap lp-about__grid">
            <div className="lp-about__media">
              <figure className="lp-about__main">
                <LandingImage
                  src="/media/about-commercante.jpg"
                  alt="Jeune commerçante souriante derrière un étal de fruits et légumes."
                  width="1200"
                  height="1800"
                />
              </figure>
              <figure className="lp-about__inset">
                <LandingImage
                  src="/media/mobile-money.jpg"
                  alt="Point de vente Mobile Money (Flooz, T-Money) dans la rue, sous un parasol."
                  width="1000"
                  height="1500"
                />
              </figure>
              <div className="lp-about__badge">
                <span className="lp-about__badge-icon" aria-hidden="true">
                  <Icon name="store" size={17} />
                </span>
                <div>
                  <strong>Commerce de proximité</strong>
                  <span>Lomé, Togo</span>
                </div>
              </div>
            </div>

            <div className="lp-about__copy">
              <Kicker>À propos</Kicker>
              <h2 className="lp-h2" id="lp-about-title">
                Un outil construit à partir du commerce tel qu’il se pratique ici.
              </h2>
              <p>
                BizSense AI est conçu pour les petits commerces de Lomé et du Togo. La gestion
                financière doit s’adapter à votre façon de travailler : les paiements en espèces,
                les transferts Flooz et T-Money, les crédits accordés à des clients que vous
                connaissez.
              </p>
              <p>
                L’assistant prend place là où vous écrivez déjà à vos clients. L’espace Web complète
                ce geste quotidien pour la consultation, la clôture et les rapports.
              </p>

              <div className="lp-about__pillars">
                <div className="lp-about__pillar">
                  <span className="lp-about__pillar-icon" aria-hidden="true">
                    <Icon name="whatsapp" size={18} />
                  </span>
                  <h3>Le geste quotidien</h3>
                  <p>Enregistrez une opération en écrivant comme vous parlez.</p>
                </div>
                <div className="lp-about__pillar">
                  <span className="lp-about__pillar-icon" aria-hidden="true">
                    <Icon name="overview" size={18} />
                  </span>
                  <h3>La vue d’ensemble</h3>
                  <p>Consultez vos soldes, vos rapports et vos analyses sur le Web.</p>
                </div>
              </div>

              <div className="lp-promise">
                <span className="lp-promise__label">Notre promesse</span>
                <p>BizSense AI prépare l’opération, vous la validez, et chaque correction reste consultable.</p>
              </div>
            </div>
          </div>
        </section>

        {/* Fonctionnalités */}
        <section
          className="lp-section lp-features"
          id="fonctionnalites"
          aria-labelledby="lp-features-title"
        >
          <div className="lp-wrap">
            <div className="lp-head lp-head--split">
              <div>
                <Kicker>Fonctionnalités</Kicker>
                <h2 className="lp-h2" id="lp-features-title">
                  Les fonctions disponibles aujourd’hui.
                </h2>
              </div>
              <p className="lp-lead">
                Quatre usages, un même historique. Toutes les fonctions ci-dessous sont accessibles
                dans l’espace commerçant ; celles qui dépendent d’un service externe sont signalées.
              </p>
            </div>

            <div className="lp-feature-groups">
              {FEATURE_GROUPS.map((group) => (
                <article key={group.title} className="lp-feature-group">
                  <h3>{group.title}</h3>
                  <ul>
                    {group.items.map((item) => (
                      <li key={item.title}>
                        <strong>{item.title}</strong>
                        <span>{item.text}</span>
                      </li>
                    ))}
                  </ul>
                </article>
              ))}
            </div>

          </div>
        </section>

        {/* Confiance */}
        <section className="lp-section lp-trust" id="securite" aria-labelledby="lp-trust-title">
          <div className="lp-wrap lp-trust__grid">
            <div className="lp-trust__intro">
              <span className="lp-trust__seal" aria-hidden="true">
                <Icon name="shield" size={25} />
              </span>
              <Kicker>Confiance et sécurité</Kicker>
              <h2 className="lp-h2" id="lp-trust-title">
                Vous gardez la main sur chaque écriture.
              </h2>
              <p className="lp-lead">
                BizSense AI ne décide pas à votre place. Il prépare l’opération, vous la validez,
                et les changements ultérieurs restent consultables.
              </p>
              <a className="lp-text-link" href={PRIVACY_URL} target="_blank" rel="noreferrer">
                Lire la politique de confidentialité
                <Icon name="arrowUpRight" size={14} />
              </a>
            </div>

            <div className="lp-trust__list">
              {TRUST.map((item) => (
                <article key={item.title} className="lp-trust__item">
                  <span className="lp-trust__icon" aria-hidden="true">
                    <Icon name="check" size={15} strokeWidth={2.4} />
                  </span>
                  <div>
                    <h3>{item.title}</h3>
                    <p>{item.text}</p>
                  </div>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* CTA final */}
        <section className="lp-cta" aria-labelledby="lp-cta-title">
          <div className="lp-cta__media" aria-hidden="true">
            <LandingImage src="/media/cta-marche.jpg" alt="" width="1800" height="2700" />
          </div>
          <div className="lp-cta__scrim" aria-hidden="true" />

          <div className="lp-wrap lp-cta__inner">
            <Kicker tone="light">Passer à la clarté</Kicker>
            <h2 className="lp-cta__title" id="lp-cta-title">
              Commencez par regarder le produit fonctionner.
            </h2>
            <p className="lp-cta__lead">
              La démonstration ouvre l’espace commerçant avec des données fictives, sans création de
              compte. Vous pouvez aussi écrire au numéro WhatsApp officiel.
            </p>

            <div className="lp-cta__actions">
              <button
                type="button"
                className="lp-btn lp-btn--lime lp-btn--lg"
                onClick={startDemo}
              >
                Découvrir BizSense AI
                <Icon name="arrowRight" size={16} />
              </button>
              {WHATSAPP_CONFIGURED && (
                <WhatsAppButton className="lp-btn lp-btn--outline-light lp-btn--lg">
                  <Icon name="whatsapp" size={18} />
                  Discuter avec BizSense AI sur WhatsApp
                </WhatsAppButton>
              )}
            </div>

            <p className="lp-cta__note">
              Vous pouvez d’abord explorer le produit avec des données d’exemple, sans créer de
              compte.
            </p>
          </div>
        </section>

        {/* Bandeau contact */}
        <section className="lp-contact" aria-label="Contact et accès">
          <div className="lp-wrap lp-contact__grid">
            <div className="lp-contact__item">
              <span className="lp-contact__icon" aria-hidden="true">
                <Icon name="whatsapp" size={20} />
              </span>
              <p className="lp-contact__label">Canal automatisé</p>
              {WHATSAPP_CONFIGURED ? (
                <a href={whatsappLink()} target="_blank" rel="noreferrer">
                  Assistant WhatsApp
                  <Icon name="arrowUpRight" size={13} />
                </a>
              ) : (
                <p className="lp-contact__pending">Numéro WhatsApp officiel bientôt disponible.</p>
              )}
              <p>
                {WHATSAPP_CONFIGURED
                  ? `BizSense AI · ${WHATSAPP_NUMBER_DISPLAY}. Les réponses sont automatiques.`
                  : 'Aucun numéro de test n’est publié.'}
              </p>
            </div>

            <div className="lp-contact__item">
              <span className="lp-contact__icon" aria-hidden="true">
                <Icon name="help" size={20} />
              </span>
              <p className="lp-contact__label">Assistance humaine</p>
              {SUPPORT_PHONE ? (
                <a href={supportPhoneLink()}>
                  {SUPPORT_PHONE_DISPLAY}
                  <Icon name="arrowUpRight" size={13} />
                </a>
              ) : (
                <p className="lp-contact__pending">Numéro bientôt disponible.</p>
              )}
              <p>
                {SUPPORT_PHONE
                  ? 'Une personne de l’équipe BizSense AI, pour une question, un blocage ou un signalement.'
                  : 'Le numéro d’assistance sera publié ici dès qu’il sera disponible. Aucun numéro fictif n’est affiché.'}
              </p>
              {!SUPPORT_PHONE && CONTACT_EMAIL && (
                <a href={mailtoLink('Demande d’assistance BizSense AI')}>
                  {CONTACT_EMAIL}
                  <Icon name="arrowUpRight" size={13} />
                </a>
              )}
            </div>

            <div className="lp-contact__item">
              <span className="lp-contact__icon" aria-hidden="true">
                <Icon name="overview" size={20} />
              </span>
              <p className="lp-contact__label">Votre espace</p>
              <a href="#connexion">
                Connexion
                <Icon name="arrowUpRight" size={13} />
              </a>
              <p>Retrouvez vos chiffres sur le Web.</p>
            </div>
          </div>
        </section>
      </main>


      <footer className="lp-footer">
        <div className="lp-wrap">
          <div className="lp-footer__grid">
            <div className="lp-footer__brand">
              <a href="#accueil" aria-label="BizSense AI, retour à l’accueil">
                <Logo />
              </a>
              <p>Suivi des ventes, dépenses, crédits et soldes des commerces de Lomé.</p>
              <span className="lp-footer__place">
                <Icon name="store" size={14} />
                Lomé, Togo
              </span>
            </div>

            <div className="lp-footer__col">
              <h3>Produit</h3>
              <a href="#fonctionnalites">Fonctionnalités</a>
              <a href="#fonctionnement">Fonctionnement</a>
              <a href="#securite">Sécurité</a>
              <a href="#a-propos">À propos</a>
            </div>

            <div className="lp-footer__col">
              <h3>Compte</h3>
              <a href="#connexion">Connexion</a>
              <a href={PRIVACY_URL} target="_blank" rel="noreferrer">
                Politique de confidentialité
              </a>
              <a href={TERMS_URL}>Conditions d’utilisation</a>
            </div>

            <div className="lp-footer__col">
              <h3>Contact</h3>
              {WHATSAPP_CONFIGURED ? (
                <a href={whatsappLink()} target="_blank" rel="noreferrer">
                  Assistant WhatsApp
                  <Icon name="arrowUpRight" size={12} />
                </a>
              ) : (
                <p>Numéro WhatsApp officiel bientôt disponible.</p>
              )}
              <p>Canal automatisé · {WHATSAPP_NUMBER_DISPLAY}</p>
              {SUPPORT_PHONE ? (
                <a href={supportPhoneLink()}>
                  Assistance · {SUPPORT_PHONE_DISPLAY}
                  <Icon name="arrowUpRight" size={12} />
                </a>
              ) : (
                <p>Assistance humaine : numéro bientôt disponible.</p>
              )}
              {CONTACT_EMAIL && (
                <a href={mailtoLink('Question sur BizSense AI')}>{CONTACT_EMAIL}</a>
              )}
            </div>
          </div>

          <div className="lp-footer__bottom">
            <p>© 2026 BizSense AI. Tous droits réservés.</p>
            <p>
              Photos d’illustration : Pexels ·
              WhatsApp est une marque de Meta Platforms, Inc.
            </p>
          </div>
        </div>
      </footer>
    </div>
  )
}
