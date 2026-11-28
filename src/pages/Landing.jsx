import { useEffect, useState } from 'react'
import { Icon, Logo } from '../components/Icon.jsx'
import { useStore } from '../lib/store.jsx'
import { PRIVACY_URL, TERMS_URL, whatsappLink } from '../lib/siteConfig.js'

const NAV_LINKS = [
  { href: '#fonctionnalites', label: 'Fonctionnalités' },
  { href: '#fonctionnement', label: 'Comment ça marche' },
  { href: '#a-propos', label: 'À propos' },
]

const HERO_PROOF = [
  'Sans installation',
  'Confirmation avant enregistrement',
  'Données séparées par commerce',
]

const STATS = [
  {
    value: '0',
    label: 'application à installer',
    icon: 'whatsapp',
    note: 'Vous restez sur WhatsApp.',
  },
  {
    value: '1',
    label: 'confirmation avant chaque écriture',
    icon: 'check',
    note: 'Rien ne passe sans votre accord.',
  },
  {
    value: '2',
    label: 'interfaces, un seul compte',
    icon: 'overview',
    note: 'WhatsApp au quotidien, le Web pour comprendre.',
  },
  {
    value: '7 j',
    label: 'pour comprendre où va votre argent',
    icon: 'sparkle',
    note: 'Notre promesse, dès la première semaine.',
  },
]

const PROOF = [
  { icon: 'whatsapp', text: 'Sur le WhatsApp que vous utilisez déjà' },
  { icon: 'check', text: 'Rien n’est enregistré sans votre accord' },
  { icon: 'shield', text: 'Chaque commerce ne voit que ses données' },
  { icon: 'store', text: 'Conçu pour le commerce de proximité' },
]

const PROBLEMS = [
  {
    title: 'L’argent est dispersé',
    text: 'Espèces, Mobile Money, crédits clients : chaque poche raconte une histoire différente.',
  },
  {
    title: 'Les dépenses sortent de la mémoire',
    text: 'Transport, électricité, réassort : sans trace, elles disparaissent du calcul.',
  },
  {
    title: 'Les crédits vivent dans un cahier',
    text: 'Qui doit quoi ? Depuis quand ? Les relances deviennent approximatives.',
  },
  {
    title: 'Le solde réel reste flou',
    text: 'L’argent attendu n’est pas toujours celui que l’on peut réellement utiliser.',
  },
]

const STEPS = [
  {
    number: '01',
    icon: 'whatsapp',
    kicker: 'Sur WhatsApp',
    title: 'Enregistrez',
    text: 'Écrivez ou envoyez un vocal : une vente, une dépense, un crédit. Comme vous parlez déjà à vos clients.',
    image: '/media/step-enregistrer.jpg',
    alt: 'Commerçante à son étal, un produit à la main, dans un marché animé.',
  },
  {
    number: '02',
    icon: 'check',
    kicker: 'Avant l’écriture',
    title: 'Confirmez',
    text: 'BizSense reformule l’opération et vous demande validation. Rien n’est enregistré tant que vous n’avez pas dit oui.',
    image: '/media/step-confirmer.jpg',
    alt: 'Commerçante souriante à son étal, dans un marché de quartier.',
  },
  {
    number: '03',
    icon: 'overview',
    kicker: 'Sur le Web',
    title: 'Consultez',
    text: 'Retrouvez vos soldes, vos crédits et vos rapports quand vous en avez besoin, depuis votre espace commerçant.',
    image: '/media/step-consulter.jpg',
    alt: 'Commerçant dans une boutique de quartier colorée, entouré de ses produits.',
  },
]

const FEATURES = [
  {
    icon: 'transactions',
    title: 'Ventes',
    text: 'Chaque vente, en espèces ou en Mobile Money, avec son détail.',
  },
  {
    icon: 'arrowUpRight',
    title: 'Dépenses',
    text: 'Transport, réassort, électricité : chaque sortie garde sa trace.',
  },
  {
    icon: 'users',
    title: 'Crédits clients',
    text: 'Ce que chaque client doit et les remboursements reçus.',
  },
  {
    icon: 'store',
    title: 'Caisse & Mobile Money',
    text: 'La caisse en espèces et le solde Mobile Money, suivis séparément.',
  },
  {
    icon: 'reconcile',
    title: 'Clôture',
    text: 'Le solde attendu, le solde compté et l’écart expliqué.',
  },
  {
    icon: 'overview',
    title: 'Catalogue',
    text: 'Vos produits et vos catégories, au même endroit que vos opérations.',
  },
  {
    icon: 'reports',
    title: 'Rapports',
    text: 'La semaine et le mois : ventes, dépenses, résultat, jours forts.',
  },
  {
    icon: 'sparkle',
    title: 'Analyse financière',
    text: 'Des explications claires sur ce qui fait bouger votre trésorerie.',
  },
]

const TRUST = [
  {
    title: 'Confirmation avant enregistrement',
    text: 'L’assistant reformule. Vous validez. Aucune opération ne passe sans votre accord.',
  },
  {
    title: 'Données privées',
    text: 'Vos informations ne sont ni vendues ni utilisées à des fins publicitaires.',
  },
  {
    title: 'Accès sécurisé',
    text: 'Connexion par e-mail et mot de passe. Chaque commerce ne voit que ses propres données.',
  },
  {
    title: 'Corrections traçables',
    text: 'Les modifications et annulations sont journalisées pour garder un historique fiable.',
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
        <span className="lp-chat__avatar" aria-hidden="true">b.</span>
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
            <a href={whatsappLink()} target="_blank" rel="noreferrer">
              WhatsApp
              <Icon name="arrowUpRight" size={12} />
            </a>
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
            <a
              className="lp-btn lp-btn--green lp-nav__cta"
              href={whatsappLink()}
              target="_blank"
              rel="noreferrer"
            >
              Commencer sur WhatsApp
              <Icon name="arrowUpRight" size={14} />
            </a>
          </nav>

          <div className="lp-nav__actions">
            <a
              className="lp-nav__quick"
              href={whatsappLink()}
              target="_blank"
              rel="noreferrer"
              aria-label="Commencer sur WhatsApp"
            >
              <Icon name="whatsapp" size={19} />
            </a>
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
            <img
              src="/media/hero-commercant.jpg"
              alt="Commerçant dans sa boutique, un téléphone à la main, entouré de ses produits."
              width="1400"
              height="2100"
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
                <span>Comprenez enfin</span>
                <span className="lp-hero__accent">où va l’argent</span>
                <span>de votre commerce.</span>
              </h1>

              <p className="lp-hero__lead">
                Suivez vos ventes, dépenses et crédits directement depuis WhatsApp. BizSense AI
                transforme vos opérations confirmées en chiffres clairs, sans tableur.
              </p>

              <div className="lp-hero__actions">
                <a
                  className="lp-btn lp-btn--lime lp-btn--lg"
                  href={whatsappLink()}
                  target="_blank"
                  rel="noreferrer"
                >
                  <Icon name="whatsapp" size={18} />
                  Commencer sur WhatsApp
                </a>
                <button
                  type="button"
                  className="lp-btn lp-btn--outline-light lp-btn--lg"
                  onClick={startDemo}
                >
                  Voir la démonstration
                  <Icon name="arrowRight" size={16} />
                </button>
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
                <strong>Vente enregistrée</strong>
                <span>12 500 FCFA · Épicerie</span>
              </div>
            </div>

            <figure className="lp-hero__phone">
              <span className="lp-hero__phone-notch" aria-hidden="true" />
              <img
                src="/media/landing-mobile.png"
                alt="Aperçu de la Vue d’ensemble de BizSense AI sur mobile."
                width="860"
                height="1864"
              />
            </figure>
          </div>

          <p className="lp-hero__caption">
            Photo d’illustration · Aperçu du produit avec des données de démonstration
          </p>
        </section>

        {/* Chiffres clés */}
        <section className="lp-stats" aria-label="Le service en chiffres">
          <div className="lp-wrap">
            <div className="lp-stats__grid">
              {STATS.map((stat) => (
                <article key={stat.label} className="lp-stat">
                  <span className="lp-stat__icon" aria-hidden="true">
                    <Icon name={stat.icon} size={17} />
                  </span>
                  <p className="lp-stat__value">{stat.value}</p>
                  <p className="lp-stat__label">{stat.label}</p>
                  <p className="lp-stat__note">{stat.note}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* Preuves factuelles */}
        <section className="lp-proof" aria-label="Points clés du service">
          <div className="lp-wrap lp-proof__grid">
            {PROOF.map((item) => (
              <p key={item.text} className="lp-proof__item">
                <span className="lp-proof__icon" aria-hidden="true">
                  <Icon name={item.icon} size={15} />
                </span>
                {item.text}
              </p>
            ))}
          </div>
        </section>

        {/* Problème */}
        <section className="lp-section lp-problem" aria-labelledby="lp-problem-title">
          <div className="lp-wrap">
            <div className="lp-head lp-head--split">
              <div>
                <Kicker>Le quotidien</Kicker>
                <h2 className="lp-h2" id="lp-problem-title">
                  Le problème n’est pas de vendre. C’est de savoir ce qui reste.
                </h2>
              </div>
              <p className="lp-lead">
                Entre la caisse, le Mobile Money, les dépenses et les crédits, les chiffres se
                dispersent. À la fin de la journée, personne ne sait vraiment ce qui a été gagné.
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
                  De la parole au chiffre, en trois temps.
                </h2>
              </div>
              <p className="lp-lead">
                Vous gardez WhatsApp. Le Web ne remplace rien : il complète.
              </p>
            </div>

            <ol className="lp-steps">
              {STEPS.map((step) => (
                <li key={step.number} className="lp-step">
                  <div className="lp-step__media">
                    <img
                      src={step.image}
                      alt={step.alt}
                      width="1000"
                      height="1500"
                      loading="lazy"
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

            <p className="lp-how__note">
              <Icon name="whatsapp" size={15} />
              Aucune nouvelle application à installer : vous utilisez le WhatsApp que vous
              connaissez déjà.
            </p>
          </div>
        </section>

        {/* Solution */}
        <section className="lp-section lp-solution" aria-labelledby="lp-solution-title">
          <div className="lp-wrap">
            <div className="lp-head lp-head--split lp-head--light">
              <div>
                <Kicker tone="light">La réponse</Kicker>
                <h2 className="lp-h2" id="lp-solution-title">
                  Trois messages. Trois opérations comprises.
                </h2>
              </div>
              <p className="lp-lead">
                Pas de formulaire à remplir. Vous écrivez comme vous parlez. BizSense reformule,
                vous confirmez.
              </p>
            </div>

            <div className="lp-chat-grid">
              <div className="lp-chat-column">
                <ChatCard label="Vente" className="lp-chat--lead">
                  <Bubble>Vente de 12 500 FCFA de riz, payée en espèces.</Bubble>
                  <Bubble from="assistant">
                    J’ai compris : vente de 12 500 FCFA en espèces. Je l’enregistre ?
                  </Bubble>
                  <Bubble>Oui.</Bubble>
                  <Bubble from="assistant">
                    C’est noté. La vente est enregistrée dans votre caisse.
                  </Bubble>
                  <Bubble>Et le total de la journée ?</Bubble>
                  <Bubble from="assistant">
                    Aujourd’hui : 51 ventes, 12 dépenses. Solde en espèces : 260 000 FCFA.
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
                      <dt>Paiement</dt>
                      <dd>Espèces</dd>
                    </div>
                    <div>
                      <dt>Solde caisse</dt>
                      <dd>260 000 FCFA</dd>
                    </div>
                  </dl>
                </div>
              </div>

              <div className="lp-chat-stack">
                <ChatCard label="Dépense">
                  <Bubble>Dépense de 4 000 FCFA pour le transport.</Bubble>
                  <Bubble from="assistant">
                    Dépense de 4 000 FCFA, transport. Je l’enregistre ?
                  </Bubble>
                  <Bubble>Oui.</Bubble>
                  <Bubble from="assistant">Enregistrée. Vos dépenses du jour sont à jour.</Bubble>
                </ChatCard>

                <ChatCard label="Crédit client">
                  <Bubble>Awa prend 8 000 FCFA de marchandises à crédit.</Bubble>
                  <Bubble from="assistant">
                    Crédit de 8 000 FCFA pour Awa. Je l’enregistre ?
                  </Bubble>
                  <Bubble>Oui.</Bubble>
                  <Bubble from="assistant">
                    Noté. Awa doit 8 000 FCFA. Son remboursement pourra être suivi ici.
                  </Bubble>
                </ChatCard>
              </div>
            </div>

            <p className="lp-caption lp-caption--light">
              Exemples de conversation · montants illustratifs. Chaque opération est confirmée
              avant d’être enregistrée.
            </p>
          </div>
        </section>

        {/* WhatsApp et Web */}
        <section className="lp-section lp-channels" aria-labelledby="lp-channels-title">
          <div className="lp-wrap">
            <div className="lp-head lp-head--center">
              <Kicker>Deux interfaces, un seul compte</Kicker>
              <h2 className="lp-h2" id="lp-channels-title">
                Le quotidien sur WhatsApp. La vue d’ensemble sur le Web.
              </h2>
              <p className="lp-lead">
                Un même compte, les mêmes données. Ce que vous confirmez sur WhatsApp apparaît
                dans votre espace Web.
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
                <h3>Pour enregistrer, sans quitter la conversation.</h3>
                <ul>
                  <li>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    Ventes, dépenses, crédits et remboursements
                  </li>
                  <li>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    Messages écrits ou vocaux
                  </li>
                  <li>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    Confirmation avant chaque enregistrement
                  </li>
                </ul>
                <div className="lp-channel__media lp-channel__media--phone">
                  <img
                    src="/media/landing-whatsapp.png"
                    alt="Aperçu de l’assistant WhatsApp BizSense AI et d’une vente en attente de confirmation."
                    width="796"
                    height="886"
                    loading="lazy"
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
                <h3>Pour comprendre, comparer et préparer.</h3>
                <ul>
                  <li>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    Soldes, opérations et clients
                  </li>
                  <li>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    Clôture de caisse et écarts
                  </li>
                  <li>
                    <Icon name="check" size={13} strokeWidth={2.4} />
                    Rapports et analyse financière
                  </li>
                </ul>
                <div className="lp-channel__media lp-channel__media--browser">
                  <div className="lp-channel__browser-top" aria-hidden="true">
                    <span />
                    <span />
                    <span />
                  </div>
                  <img
                    src="/media/landing-web.png"
                    alt="Aperçu du tableau de bord Web BizSense AI avec les soldes et les opérations de la semaine."
                    width="2160"
                    height="1440"
                    loading="lazy"
                  />
                </div>
              </article>
            </div>

            <p className="lp-caption">
              Aperçus du produit avec des données de démonstration.
            </p>
          </div>
        </section>

        {/* À propos */}
        <section className="lp-section lp-about" id="a-propos" aria-labelledby="lp-about-title">
          <div className="lp-wrap lp-about__grid">
            <div className="lp-about__media">
              <figure className="lp-about__main">
                <img
                  src="/media/about-commercante.jpg"
                  alt="Jeune commerçante souriante derrière un étal de fruits et légumes."
                  width="1200"
                  height="1800"
                  loading="lazy"
                />
              </figure>
              <figure className="lp-about__inset">
                <img
                  src="/media/mobile-money.jpg"
                  alt="Point de vente Mobile Money dans la rue, sous un parasol."
                  width="1000"
                  height="1500"
                  loading="lazy"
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
                Un outil qui part de votre réalité, pas d’un tableur.
              </h2>
              <p>
                BizSense AI est conçu pour les petits commerces de Lomé et du Togo. Nous partons
                d’un principe simple : la gestion financière doit s’adapter à votre façon de
                travailler, pas l’inverse.
              </p>
              <p>
                C’est pourquoi l’assistant vit dans WhatsApp, l’outil que vous utilisez déjà pour
                parler à vos clients. Le site Web prend le relais pour la vue d’ensemble, les
                détails et les rapports.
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
                  <p>Retrouvez vos soldes, vos rapports et vos analyses sur le Web.</p>
                </div>
              </div>

              <div className="lp-promise">
                <span className="lp-promise__label">Notre promesse</span>
                <p>Comprendre mon argent en une semaine.</p>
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
                  Tout ce qui est nécessaire. Rien qui ne soit pas prêt.
                </h2>
              </div>
              <p className="lp-lead">
                Les fonctions ci-dessous sont disponibles aujourd’hui dans BizSense AI, dans
                l’espace commerçant.
              </p>
            </div>

            <div className="lp-feature-grid">
              {FEATURES.map((feature) => (
                <article key={feature.title} className="lp-feature">
                  <span className="lp-feature__icon" aria-hidden="true">
                    <Icon name={feature.icon} size={20} />
                  </span>
                  <h3>{feature.title}</h3>
                  <p>{feature.text}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* Confiance */}
        <section className="lp-section lp-trust" aria-labelledby="lp-trust-title">
          <div className="lp-wrap lp-trust__grid">
            <div className="lp-trust__intro">
              <span className="lp-trust__seal" aria-hidden="true">
                <Icon name="shield" size={25} />
              </span>
              <Kicker>Confiance et sécurité</Kicker>
              <h2 className="lp-h2" id="lp-trust-title">
                Vous gardez le contrôle, à chaque étape.
              </h2>
              <p className="lp-lead">
                BizSense AI ne décide pas à votre place. Il prépare, vous confirmez, et chaque
                correction reste traçable.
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
            <img src="/media/cta-marche.jpg" alt="" width="1800" height="2700" loading="lazy" />
          </div>
          <div className="lp-cta__scrim" aria-hidden="true" />

          <div className="lp-wrap lp-cta__inner">
            <Kicker tone="light">Passer à la clarté</Kicker>
            <h2 className="lp-cta__title" id="lp-cta-title">
              Votre commerce mérite une meilleure visibilité financière.
            </h2>
            <p className="lp-cta__lead">
              Commencez par un message. BizSense AI reformule, vous gardez la main.
            </p>

            <div className="lp-cta__actions">
              <a
                className="lp-btn lp-btn--lime lp-btn--lg"
                href={whatsappLink()}
                target="_blank"
                rel="noreferrer"
              >
                <Icon name="whatsapp" size={18} />
                Commencer sur WhatsApp
              </a>
              <button
                type="button"
                className="lp-btn lp-btn--outline-light lp-btn--lg"
                onClick={startDemo}
              >
                Voir la démonstration
                <Icon name="arrowRight" size={16} />
              </button>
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
              <p className="lp-contact__label">WhatsApp</p>
              <a href={whatsappLink()} target="_blank" rel="noreferrer">
                Écrivez-nous
                <Icon name="arrowUpRight" size={13} />
              </a>
              <p>Le compte officiel BizSense AI.</p>
            </div>

            <div className="lp-contact__item">
              <span className="lp-contact__icon" aria-hidden="true">
                <Icon name="store" size={20} />
              </span>
              <p className="lp-contact__label">Notre terrain</p>
              <strong>Lomé, Togo</strong>
              <p>Conçu pour le commerce de proximité.</p>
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
              <p>Comprendre son argent, simplement.</p>
              <span className="lp-footer__place">
                <Icon name="store" size={14} />
                Pensé pour les commerces de Lomé
              </span>
            </div>

            <div className="lp-footer__col">
              <h3>Produit</h3>
              <a href="#fonctionnalites">Fonctionnalités</a>
              <a href="#fonctionnement">Comment ça marche</a>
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
              <a href={whatsappLink()} target="_blank" rel="noreferrer">
                WhatsApp
                <Icon name="arrowUpRight" size={12} />
              </a>
              <p>Une question ? Écrivez-nous directement sur WhatsApp.</p>
            </div>
          </div>

          <div className="lp-footer__bottom">
            <p>© 2026 BizSense AI. Tous droits réservés.</p>
            <p>Photos d’illustration : Pexels · WhatsApp est une marque de Meta Platforms, Inc.</p>
          </div>
        </div>
      </footer>
    </div>
  )
}
