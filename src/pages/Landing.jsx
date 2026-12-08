import { useEffect, useRef, useState } from "react"
import { Icon, Logo } from "../components/Icon.jsx"
import { useStore } from "../lib/store.jsx"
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
} from "../lib/siteConfig.js"
import {
  CHAT_EXAMPLE,
  CREDITS,
  DEMO_POINTS,
  FAQ_ITEMS,
  FEATURE_ROWS,
  HERO_PROOF,
  HERO_SLIDES,
  LANGUAGES,
  NAV_LINKS,
  OPERATIONS,
  PLANS,
  PROBLEMS,
  REALITIES,
  TRUST,
  WEB_POINTS,
  WHATSAPP_POINTS,
} from "./landing/content.js"

function LandingImage({ src, alt, width, height, priority = false, className }) {
  const webp = src.replace(/\.(jpe?g|png)$/i, ".webp")
  return (
    <picture>
      <source type="image/webp" srcSet={webp} />
      <img
        src={src}
        alt={alt}
        width={width}
        height={height}
        loading={priority ? "eager" : "lazy"}
        {...(priority ? { fetchpriority: "high" } : {})}
        className={className}
        decoding="async"
      />
    </picture>
  )
}

const MERCHANT_PHOTOS = [
  {
    src: "/media/step-consulter.jpg",
    width: "1000",
    height: "1500",
    alt: "Commerçant souriant dans sa boutique, devant des étagères de produits.",
    title: "La boutique de quartier",
    text: "Les produits en rayon, les prix et les stocks suivis au même endroit.",
  },
  {
    src: "/media/hero-commercant.jpg",
    width: "1200",
    height: "1800",
    alt: "Commerçant consultant son téléphone au milieu de sa boutique.",
    title: "Entre deux clients",
    text: "Une vente se dicte en quelques mots, puis se confirme avant l’enregistrement.",
  },
  {
    src: "/media/step-confirmer.jpg",
    width: "1000",
    height: "1500",
    alt: "Commerçante assise à son étal au marché, souriant à la caméra.",
    title: "L’étal du marché",
    text: "Les ventes de la journée se retrouvent le soir, sans recopier un carnet.",
  },
  {
    src: "/media/commercante-hero.jpg",
    width: "1800",
    height: "1200",
    alt: "Commerçante derrière son étal, balance à côté d’elle.",
    title: "Le comptage du soir",
    text: "La clôture compare ce que vous avez compté à ce que le registre attend.",
  },
]

function Kicker({ children, light = false }) {
  return (
    <p className={`lp-kicker${light ? " lp-kicker--light" : ""}`}>
      <span aria-hidden="true" />
      {children}
    </p>
  )
}

function Head({ kicker, title, lead, id, center = false, light = false }) {
  return (
    <div className={`lp-head${center ? " lp-head--center" : ""}${light ? " lp-head--light" : ""}`}>
      <Kicker light={light}>{kicker}</Kicker>
      <h2 id={id}>{title}</h2>
      {lead ? <p>{lead}</p> : null}
    </div>
  )
}

function WhatsAppButton({ className = "", children, message }) {
  const href = whatsappLink(message)
  if (!href) {
    return (
      <span className={`${className} lp-unavailable`.trim()} aria-disabled="true">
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

function BrowserBar({ label }) {
  return (
    <div className="lp-browserbar">
      <span className="lp-browserbar__dot" />
      <span className="lp-browserbar__dot" />
      <span className="lp-browserbar__dot" />
      <span className="lp-browserbar__url">{label}</span>
    </div>
  )
}

function StructuredCard() {
  return (
    <div className="lp-struct" aria-hidden="true">
      <div className="lp-struct__top">
        <span>Opération comprise</span>
        <span className="lp-chip lp-chip--lime">À confirmer</span>
      </div>
      <dl>
        <div><dt>Type</dt><dd>Vente</dd></div>
        <div><dt>Montant</dt><dd>12 500 FCFA</dd></div>
        <div><dt>Catégorie</dt><dd>Épicerie</dd></div>
        <div><dt>Paiement</dt><dd>Espèces</dd></div>
        <div><dt>Compte</dt><dd>Caisse</dd></div>
      </dl>
      <div className="lp-struct__foot">
        <span><Icon name="check" size={12} strokeWidth={2.6} /> Confirmé à 09:15</span>
        <span className="lp-struct__sync">Journal mis à jour</span>
      </div>
    </div>
  )
}

function MiniDashboard() {
  const bars = [46, 62, 54, 79, 68, 96, 73]
  return (
    <div className="lp-mini" aria-hidden="true">
      <div className="lp-mini__top">
        <span>Espace marchand</span>
        <span>Cette semaine</span>
      </div>
      <div className="lp-mini__balance">
        <span>Solde disponible</span>
        <strong>432 500 <small>FCFA</small></strong>
        <em>+18,3 %</em>
      </div>
      <div className="lp-mini__chart">
        {bars.map((height, index) => (
          <span key={height + index} style={{ "--h": `${height}%` }} className={index === 5 ? "is-strong" : undefined} />
        ))}
      </div>
      <div className="lp-mini__labels"><span>L</span><span>M</span><span>M</span><span>J</span><span>V</span><span>S</span><span>D</span></div>
      <div className="lp-mini__foot">
        <Icon name="sparkle" size={13} />
        Meilleure journée : samedi
      </div>
    </div>
  )
}

function MoneyPanel() {
  return (
    <div className="lp-app" aria-hidden="true">
      <div className="lp-app__bar">
        <span className="lp-app__mark">b.</span>
        <strong>Vue d’ensemble</strong>
        <span className="lp-app__biz">Boutique Ama</span>
        <span className="lp-chip">Exemple</span>
      </div>
      <div className="lp-app__body">
        <div className="lp-balance">
          <span className="lp-balance__label">Solde disponible</span>
          <strong>432 500<small>FCFA</small></strong>
          <div className="lp-balance__foot">
            <span className="lp-chip lp-chip--lime">↑ 18,3 %</span>
            <span>Espèces et Mobile Money, hors crédits</span>
          </div>
        </div>
        <div className="lp-kpis">
          <div><span>Espèces</span><strong>247 500<small>FCFA</small></strong></div>
          <div><span>Mobile Money</span><strong>185 000<small>FCFA</small></strong></div>
        </div>
        <div className="lp-ops">
          <div className="lp-ops__head"><span>Journal récent</span><span>64 opérations</span></div>
          <ul>
            {OPERATIONS.map((operation) => (
              <li key={operation.label}>
                <span className={`lp-ops__sign is-${operation.tone}`}>{operation.tone === "out" ? "−" : "+"}</span>
                <span className="lp-ops__label"><strong>{operation.label}</strong><small>{operation.meta}</small></span>
                <span className={`lp-ops__amount is-${operation.tone}`}>{operation.amount}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  )
}

function CreditsPanel() {
  return (
    <div className="lp-app" aria-hidden="true">
      <div className="lp-app__bar">
        <span className="lp-app__mark">b.</span>
        <strong>Crédits clients</strong>
        <span className="lp-app__biz">Boutique Ama</span>
        <span className="lp-chip">Exemple</span>
      </div>
      <div className="lp-app__body">
        <div className="lp-credit-summary">
          <div>
            <span>Total dû par les clients</span>
            <strong>87 500<small>FCFA</small></strong>
          </div>
          <span className="lp-chip lp-chip--warn">3 en retard</span>
        </div>
        <ul className="lp-credit-list">
          {CREDITS.map((credit) => (
            <li key={credit.name}>
              <span className="lp-credit-list__avatar">{credit.initials}</span>
              <span className="lp-credit-list__who">
                <strong>{credit.name}</strong>
                <small className={credit.late ? "is-late" : undefined}>{credit.detail}</small>
              </span>
              <span className="lp-credit-list__amount">{credit.amount}<small>FCFA</small></span>
            </li>
          ))}
        </ul>
        <div className="lp-credit-foot">
          <Icon name="shield" size={14} />
          Le montant dû diminue à chaque remboursement enregistré.
        </div>
      </div>
    </div>
  )
}

function AnalysisPanel() {
  const bars = [46, 62, 54, 79, 68, 96, 73]
  return (
    <div className="lp-app" aria-hidden="true">
      <div className="lp-app__bar">
        <span className="lp-app__mark">b.</span>
        <strong>Analyses</strong>
        <span className="lp-app__biz">09 au 15 nov.</span>
        <span className="lp-chip">Exemple</span>
      </div>
      <div className="lp-app__body">
        <div className="lp-analysis__head">
          <div>
            <span>Ventes de la semaine</span>
            <strong>485 000<small>FCFA</small></strong>
          </div>
          <span className="lp-chip lp-chip--lime">↑ 18,3 %</span>
        </div>
        <div className="lp-analysis__chart">
          {bars.map((height, index) => (
            <span key={height + index} style={{ "--h": `${height}%` }} className={index === 5 ? "is-strong" : undefined}>
              <i />
            </span>
          ))}
        </div>
        <div className="lp-analysis__labels"><span>L</span><span>M</span><span>M</span><span>J</span><span>V</span><span>S</span><span>D</span></div>
        <div className="lp-analysis__stats">
          <div><span>Dépenses</span><strong>172 500 <small>FCFA</small></strong></div>
          <div><span>Solde après dépenses</span><strong>312 500 <small>FCFA</small></strong></div>
          <div><span>Crédits clients</span><strong>87 500 <small>FCFA</small></strong></div>
        </div>
        <div className="lp-insight">
          <Icon name="sparkle" size={16} />
          <div>
            <strong>Une lecture utile, pas un verdict.</strong>
            <p>Meilleure journée : samedi. Les analyses s’appuient sur les opérations enregistrées.</p>
          </div>
        </div>
      </div>
    </div>
  )
}

function FeatureVisual({ type }) {
  if (type === "credits") return <CreditsPanel />
  if (type === "analysis") return <AnalysisPanel />
  return <MoneyPanel />
}

const FLOW_STORY = [
  {
    tag: 'Le matin · Vente',
    title: 'Vous décrivez, l’assistant reformule',
    text: 'Une phrase suffit, comme vous l’expliqueriez à un employé. L’assistant reprend le produit, la quantité, le montant et le moyen de paiement, puis attend votre accord.',
  },
  {
    tag: 'Juste après · Confirmation',
    title: 'Vous confirmez, c’est enregistré',
    text: 'Rien n’est écrit sans votre accord. Une correction reste possible ensuite : chaque changement conserve sa trace.',
  },
  {
    tag: 'Quand vous voulez · Vous consultez',
    title: 'Vos chiffres, en une question',
    text: '« Comment se porte mon commerce ? » : ventes, argent reçu, dépenses et crédits encore dus, lus dans vos opérations enregistrées, sans estimation.',
  },
  {
    tag: 'Le soir · Le Web s’actualise',
    title: 'Votre commerce, à jour',
    text: 'Le solde est recalculé et l’opération rejoint le journal de votre commerce. Vous retrouvez ventes, dépenses et crédits au même endroit.',
  },
]

export default function Landing() {
  const { enterDemo } = useStore()
  const [menuOpen, setMenuOpen] = useState(false)
  const [scrolled, setScrolled] = useState(false)
  const [slide, setSlide] = useState(0)
  const [carouselPaused, setCarouselPaused] = useState(false)
  const [carouselHovered, setCarouselHovered] = useState(false)
  const [reducedMotion, setReducedMotion] = useState(false)
  const [flowStep, setFlowStep] = useState(0)
  const progressRef = useRef(null)

  useEffect(() => {
    if (!menuOpen) return undefined
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = "hidden"
    const onKeyDown = (event) => {
      if (event.key === "Escape") setMenuOpen(false)
    }
    const desktop = window.matchMedia("(min-width: 1025px)")
    const onDesktop = () => {
      if (desktop.matches) setMenuOpen(false)
    }
    window.addEventListener("keydown", onKeyDown)
    desktop.addEventListener("change", onDesktop)
    return () => {
      document.body.style.overflow = previousOverflow
      window.removeEventListener("keydown", onKeyDown)
      desktop.removeEventListener("change", onDesktop)
    }
  }, [menuOpen])

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12)
    onScroll()
    window.addEventListener("scroll", onScroll, { passive: true })
    return () => window.removeEventListener("scroll", onScroll)
  }, [])

  useEffect(() => {
    const bar = progressRef.current
    if (!bar) return undefined
    let frame = 0
    const update = () => {
      frame = 0
      const max = document.documentElement.scrollHeight - window.innerHeight
      const progress = max > 0 ? Math.min(1, Math.max(0, window.scrollY / max)) : 0
      bar.style.transform = `scaleX(${progress})`
    }
    const onScroll = () => {
      if (!frame) frame = window.requestAnimationFrame(update)
    }
    update()
    window.addEventListener("scroll", onScroll, { passive: true })
    window.addEventListener("resize", onScroll)
    return () => {
      window.cancelAnimationFrame(frame)
      window.removeEventListener("scroll", onScroll)
      window.removeEventListener("resize", onScroll)
    }
  }, [])


  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)")
    const update = () => setReducedMotion(media.matches)
    update()
    media.addEventListener("change", update)
    return () => media.removeEventListener("change", update)
  }, [])

  useEffect(() => {
    if (carouselPaused || carouselHovered || reducedMotion) return undefined
    const timer = window.setInterval(() => {
      setSlide((value) => (value + 1) % HERO_SLIDES.length)
    }, 4200)
    return () => window.clearInterval(timer)
  }, [carouselPaused, carouselHovered, reducedMotion, slide])

  useEffect(() => {
    if (typeof window === "undefined") return undefined
    const previousRestoration = window.history.scrollRestoration
    window.history.scrollRestoration = "manual"
    const anchors = new Set(["#accueil", "#contenu", "#fonctionnalites", "#fonctionnement", "#pourquoi", "#demonstration"])
    const target = anchors.has(window.location.hash) ? document.querySelector(window.location.hash) : null
    const frame = window.requestAnimationFrame(() => {
      if (target) target.scrollIntoView({ block: "start" })
      else window.scrollTo(0, 0)
    })
    return () => {
      window.cancelAnimationFrame(frame)
      window.history.scrollRestoration = previousRestoration
    }
  }, [])

  useEffect(() => {
    const items = Array.from(document.querySelectorAll(".lp [data-reveal]"))
    if (!items.length) return undefined
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    if (reduced || !("IntersectionObserver" in window)) {
      items.forEach((item) => item.classList.add("is-in"))
      return undefined
    }
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return
          entry.target.classList.add("is-in")
          observer.unobserve(entry.target)
        })
      },
      { threshold: 0.1, rootMargin: "0px 0px -6% 0px" },
    )
    items.forEach((item) => observer.observe(item))
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const steps = Array.from(document.querySelectorAll(".lp-flowdeck__step"))
    if (!steps.length || !("IntersectionObserver" in window)) return undefined
    const compact = window.matchMedia("(max-width: 900px)")
    let observer

    const connect = () => {
      if (observer) observer.disconnect()
      // Sur mobile, la maquette épinglée occupe le haut de l’écran : on déclenche
      // le changement d’étape quand le texte arrive sous la carte, pas derrière.
      const rootMargin = compact.matches ? "-72% 0px -15% 0px" : "-42% 0px -42% 0px"
      observer = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) setFlowStep(Number(entry.target.dataset.flowStep))
          })
        },
        { rootMargin, threshold: 0 },
      )
      steps.forEach((step) => observer.observe(step))
    }

    connect()
    compact.addEventListener("change", connect)
    return () => {
      observer?.disconnect()
      compact.removeEventListener("change", connect)
    }
  }, [])

  const closeMenu = () => setMenuOpen(false)
  const startDemo = () => {
    closeMenu()
    enterDemo()
  }

  return (
    <div className="lp" id="accueil">
      <div className="lp-scroll-progress" ref={progressRef} aria-hidden="true" />
      <a className="lp-skip" href="#contenu">Aller au contenu</a>

      <div className="lp-announce" role="note">
        <span>BizSense AI : aperçu gratuit, sans création de compte.</span>
        <a href="#demonstration">Voir la démonstration →</a>
      </div>

      <header className={`lp-nav${scrolled ? " is-scrolled" : ""}${menuOpen ? " is-open" : ""}`}>
        <div className="lp-wrap">
          <div className="lp-nav__inner">
          <a className="lp-brand" href="#accueil" onClick={closeMenu} aria-label="BizSense AI, accueil">
            <Logo tone="light" />
          </a>

          <nav id="lp-menu" className="lp-nav__menu" aria-label="Navigation principale">
            <div className="lp-nav__links">
              {NAV_LINKS.map((link) => (
                <a key={link.href} href={link.href} onClick={closeMenu}>{link.label}</a>
              ))}
            </div>
            <div className="lp-nav__mobile-actions">
              <a className="lp-nav__login" href="#connexion" onClick={closeMenu}>Connexion</a>
              <WhatsAppButton className="lp-btn lp-btn--lime">
                <Icon name="whatsapp" size={15} /> Commencer
              </WhatsAppButton>
              <p className="lp-nav__hint">Aperçu avec des données d’exemple, sans création de compte.</p>
            </div>
          </nav>

          <div className="lp-nav__actions">
            <a className="lp-nav__login" href="#connexion">Connexion</a>
            <WhatsAppButton className="lp-btn lp-btn--lime lp-nav__cta">
              <Icon name="whatsapp" size={15} /> Commencer
            </WhatsAppButton>
            <button
              type="button"
              className="lp-nav__toggle"
              aria-expanded={menuOpen}
              aria-controls="lp-menu"
              aria-label={menuOpen ? "Fermer le menu" : "Ouvrir le menu"}
              onClick={() => setMenuOpen((value) => !value)}
            >
              <Icon name={menuOpen ? "close" : "menu"} size={22} />
            </button>
          </div>
          </div>
        </div>
      </header>
      <button
        type="button"
        className={`lp-scrim${menuOpen ? " is-visible" : ""}`}
        tabIndex={menuOpen ? 0 : -1}
        aria-label="Fermer le menu"
        onClick={closeMenu}
      />

      <main id="contenu">
        <section className="lp-hero" aria-labelledby="lp-hero-title">
          <div className="lp-wrap">
            <div
              className={`lp-hero__card${carouselHovered ? " is-hovered" : ""}${carouselPaused ? " is-paused" : ""}`}
              role="group"
              aria-roledescription="carrousel"
              aria-label="Photos de commerçants et aperçu de BizSense AI"
              onMouseEnter={() => setCarouselHovered(true)}
              onMouseLeave={() => setCarouselHovered(false)}
            >
              <div className="lp-hero__media">
                {HERO_SLIDES.map((item, index) => (
                  <div
                    key={item.label}
                    className={`lp-hero__photo is-${item.kind}${index === slide ? " is-active" : ""}`}
                    aria-hidden={index !== slide}
                  >
                    <LandingImage
                      src={item.src}
                      alt={item.alt}
                      width={item.width}
                      height={item.height}
                      priority={index === 0}
                    />
                  </div>
                ))}
              </div>
              <span className="lp-hero__scrim" aria-hidden="true" />

              <div className="lp-hero__content">
                <p className="lp-eyebrow lp-eyebrow--light"><span aria-hidden="true" />L’assistant intelligent des commerces</p>
                <h1 id="lp-hero-title">Votre commerce,<br />{" "}<span className="lp-hl">enfin plus clair.</span></h1>
                <p className="lp-hero__lead">
                  Suivez vos ventes, vos dépenses et votre argent disponible. BizSense AI vous accompagne
                  sur WhatsApp et vous aide à mieux comprendre votre activité.
                </p>
                <div className="lp-hero__actions">
                  <WhatsAppButton className="lp-btn lp-btn--lime lp-btn--lg">
                    <Icon name="whatsapp" size={17} /> Commencer sur WhatsApp
                  </WhatsAppButton>
                  <a className="lp-btn lp-btn--ghost lp-btn--lg" href="#fonctionnement">
                    Découvrir
                  </a>
                </div>

                <div className="lp-hero__meta">
                  {HERO_PROOF.map((item) => (
                    <div key={item.title}>
                      <strong>{item.title}</strong>
                      <span>{item.text}</span>
                    </div>
                  ))}
                </div>
                <p className="lp-hero__reassure">Fonctionne sur tout téléphone. Aperçu avec des données d’exemple.</p>
              </div>

              <div className="lp-hero__footer">
                <div className="lp-hero__dots" role="tablist" aria-label="Choisir une image">
                  {HERO_SLIDES.map((item, index) => (
                    <button
                      key={item.label}
                      type="button"
                      role="tab"
                      aria-selected={index === slide}
                      aria-label={item.label}
                      className={index === slide ? "is-active" : undefined}
                      onClick={() => setSlide(index)}
                    />
                  ))}
                </div>
                <p className="lp-hero__current">
                  <span>{String(slide + 1).padStart(2, "0")}</span>
                  {HERO_SLIDES[slide].label}
                </p>
                <button
                  type="button"
                  className="lp-hero__pause"
                  aria-pressed={carouselPaused}
                  onClick={() => setCarouselPaused((value) => !value)}
                >
                  {carouselPaused ? "Reprendre" : "Pause"}
                </button>
              </div>
            </div>
          </div>
        </section>

        <section className="lp-section lp-problems" aria-labelledby="lp-problems-title">
          <div className="lp-wrap">
            <div className="lp-split" data-reveal>
              <Head
                kicker="Le quotidien"
                id="lp-problems-title"
                title={<>Vendre ne suffit pas.<br />{" "}Il faut aussi savoir<br />{" "}ce qu’il reste.</>}
              />
              <p className="lp-split__lead">
                Dans un commerce de proximité, l’argent ne circule pas dans un seul endroit. Entre la
                caisse, le Mobile Money, les dépenses du jour et les crédits accordés, les chiffres se
                dispersent. À la fin de la journée, il reste une question simple : combien est
                réellement disponible ?
              </p>
            </div>
            <ol className="lp-pains">
              {PROBLEMS.map((item, index) => (
                <li key={item.title} data-reveal style={{ "--d": `${index * 60}ms` }}>
                  <span className="lp-pains__num" aria-hidden="true">{String(index + 1).padStart(2, "0")}</span>
                  <h3>{item.title}</h3>
                  <p>{item.text}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section className="lp-section lp-flow-section" id="fonctionnement" aria-labelledby="lp-flow-title">
          <div className="lp-wrap">
            <div className="lp-split" data-reveal>
              <Head
                kicker="Comment ça marche"
                id="lp-flow-title"
                title={<>Une phrase.<br />{" "}Une opération vérifiée.<br />{" "}Un commerce plus clair.</>}
              />
              <p className="lp-split__lead">
                Le parcours reste le même à chaque fois. Vous décrivez l’opération, l’assistant la
                reformule, vous confirmez, puis elle rejoint le suivi de votre commerce.
              </p>
            </div>

            <div className="lp-flowdeck" data-reveal>
              <div className="lp-flowdeck__stage">
                <div className="lp-flowdeck__devices">
                  <div className={`lp-flowdeck__device${flowStep === 0 ? " is-active" : ""}`}>
                    <div className="lp-device-phone" aria-label="Exemple de conversation WhatsApp : décrire une vente" aria-hidden={flowStep !== 0}>
                      <span className="lp-device-phone__camera" aria-hidden="true" />
                      <span className="lp-device-phone__screen">
                        <span className="lp-pchat__head">
                          <span className="lp-pchat__avatar" aria-hidden="true">B</span>
                          <span className="lp-pchat__who"><strong>BizSense AI</strong><small>en ligne</small></span>
                        </span>
                        <span className="lp-pchat__body">
                          <span className="lp-pchat__day">Aujourd’hui</span>
                          <span className="lp-pchat__msg lp-pchat__msg--out">Bonjour 👋 Bienvenue sur BizSense AI. Écris simplement, par exemple : « J’ai vendu 25 000 aujourd’hui ».<time>09:12</time></span>
                          <span className="lp-pchat__msg lp-pchat__msg--in">Vendu 5 sacs de riz l’unité à 4 800 FCFA, en cash.<time>09:14</time></span>
                          <span className="lp-pchat__typing" aria-hidden="true"><i /><i /><i /></span>
                        </span>
                        <span className="lp-pchat__input" aria-hidden="true"><span>Message</span><span className="lp-pchat__mic" /></span>
                      </span>
                    </div>
                  </div>

                  <div className={`lp-flowdeck__device${flowStep === 1 ? " is-active" : ""}`}>
                    <div className="lp-device-phone" aria-label="Exemple de conversation WhatsApp : confirmer l’opération" aria-hidden={flowStep !== 1}>
                      <span className="lp-device-phone__camera" aria-hidden="true" />
                      <span className="lp-device-phone__screen">
                        <span className="lp-pchat__head">
                          <span className="lp-pchat__avatar" aria-hidden="true">B</span>
                          <span className="lp-pchat__who"><strong>BizSense AI</strong><small>en ligne</small></span>
                        </span>
                        <span className="lp-pchat__body">
                          <span className="lp-pchat__day">Aujourd’hui</span>
                          <span className="lp-pchat__msg lp-pchat__msg--out">RÉCAPITULATIF DE LA VENTE<br />• Riz : 5 × 4 800 = 24 000 FCFA<br />Total : 24 000 FCFA · Payé en cash<br />1. Confirmer · 2. Modifier · 3. Annuler<time>09:15</time></span>
                          <span className="lp-pchat__msg lp-pchat__msg--in">1<time>09:15</time></span>
                          <span className="lp-pchat__msg lp-pchat__msg--out">C’est enregistré ✅<time>09:15</time></span>
                        </span>
                        <span className="lp-pchat__input" aria-hidden="true"><span>Message</span><span className="lp-pchat__mic" /></span>
                      </span>
                    </div>
                  </div>

                  <div className={`lp-flowdeck__device${flowStep === 2 ? " is-active" : ""}`}>
                    <div className="lp-device-phone" aria-label="Exemple de conversation WhatsApp : consulter la santé du commerce" aria-hidden={flowStep !== 2}>
                      <span className="lp-device-phone__camera" aria-hidden="true" />
                      <span className="lp-device-phone__screen">
                        <span className="lp-pchat__head">
                          <span className="lp-pchat__avatar" aria-hidden="true">B</span>
                          <span className="lp-pchat__who"><strong>BizSense AI</strong><small>en ligne</small></span>
                        </span>
                        <span className="lp-pchat__body">
                          <span className="lp-pchat__day">Aujourd’hui</span>
                          <span className="lp-pchat__msg lp-pchat__msg--in">Comment se porte mon commerce ?<time>15:49</time></span>
                          <span className="lp-pchat__typing" aria-hidden="true"><i /><i /><i /></span>
                          <span className="lp-pchat__msg lp-pchat__msg--out">📊 Ton commerce (cette semaine)<br />Ce que je vois :<br />• Ventes : 85 000 FCFA<br />• Argent reçu : 62 000 FCFA ; à crédit : 23 000 FCFA<br />• Dépenses et achats : 20 000 FCFA<br />• Clients qui te doivent encore : 15 000 FCFA<time>15:49</time></span>
                        </span>
                        <span className="lp-pchat__input" aria-hidden="true"><span>Message</span><span className="lp-pchat__mic" /></span>
                      </span>
                    </div>
                  </div>

                  <div className={`lp-flowdeck__device lp-flowdeck__device--web${flowStep === 3 ? " is-active" : ""}`}>
                    <figure className="lp-device-laptop" aria-hidden={flowStep !== 3}>
                      <span className="lp-device-laptop__screen">
                        <LandingImage src="/media/landing-web.png" alt="Aperçu de l’espace marchand BizSense AI : soldes, ventes de la semaine et opérations. Données d’exemple." width="2160" height="1440" />
                      </span>
                      <span className="lp-device-laptop__base" aria-hidden="true" />
                    </figure>
                  </div>
                </div>

                <div className="lp-flowdeck__rail" aria-hidden="true">
                  {FLOW_STORY.map((item, index) => (
                    <span
                      key={item.tag}
                      className={index === flowStep ? "is-active" : index < flowStep ? "is-done" : undefined}
                    >
                      <b>{String(index + 1).padStart(2, "0")}</b>
                      <i />
                    </span>
                  ))}
                </div>
              </div>

              <div className="lp-flowdeck__steps">
                {FLOW_STORY.map((item, index) => (
                  <article
                    key={item.title}
                    className={`lp-flowdeck__step${index === flowStep ? " is-active" : ""}`}
                    data-flow-step={index}
                  >
                    <p className="lp-flowdeck__tag">{item.tag}</p>
                    <h3>{item.title}</h3>
                    <p>{item.text}</p>
                  </article>
                ))}
              </div>
            </div>

            <p className="lp-note" data-reveal>
              <Icon name="shield" size={17} />
              Les calculs financiers et les soldes reposent sur le système métier. L’intelligence
              artificielle accompagne et explique, sans inventer les données ni décider à la place
              du commerçant.
            </p>
          </div>
        </section>

        <section className="lp-section lp-features" id="fonctionnalites" aria-labelledby="lp-features-title">
          <div className="lp-wrap">
            <Head
              kicker="Fonctionnalités"
              id="lp-features-title"
              title={<>Les informations essentielles de votre commerce, réunies au même endroit.</>}
              lead="Des fonctions accessibles dans l’espace marchand, pensées pour le geste quotidien et pour la lecture de l’activité."
            />

            <div className="lp-feature-grid">
              {FEATURE_ROWS.map((row, index) => (
                <article key={row.kicker} className="lp-feature-card" data-reveal style={{ "--d": `${index * 90}ms` }}>
                  <span className="lp-feature-card__tag">
                    <Icon name={index === 0 ? "transactions" : index === 1 ? "users" : "reports"} size={16} />
                    {row.kicker}
                  </span>
                  <h3>{row.title}</h3>
                  <p>{row.text}</p>
                  <ul>
                    {row.points.map((point) => (
                      <li key={point.title}>
                        <Icon name="check" size={13} strokeWidth={2.4} />
                        <div><strong>{point.title}</strong><span>{point.text}</span></div>
                      </li>
                    ))}
                  </ul>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="lp-duo" aria-labelledby="lp-duo-title">
          <div className="lp-wrap">
            <div className="lp-duo__head" data-reveal>
              <Head
                kicker="Un seul commerce, deux canaux"
                id="lp-duo-title"
                title={<>WhatsApp au quotidien.<br />{" "}L’espace Web pour prendre du recul.</>}
                lead="Un même compte, un même commerce. Vous enregistrez là où vous écrivez déjà à vos clients, puis vous consultez les chiffres quand vous en avez besoin."
                light
              />
            </div>

            <div className="lp-duo__grid">
              <article className="lp-duo__card lp-duo__card--chat" data-reveal>
                <span className="lp-duo__tag"><Icon name="whatsapp" size={15} />Sur WhatsApp</span>
                <h3>Enregistrer sans quitter la conversation.</h3>
                <p>Transmettez vos opérations par message. L’assistant reformule et attend votre confirmation avant chaque enregistrement.</p>
                <ul className="lp-checks lp-checks--dark">
                  {WHATSAPP_POINTS.map((item) => <li key={item}><Icon name="check" size={14} />{item}</li>)}
                </ul>
                <div className="lp-phone lp-phone--wa">
                  <LandingImage
                    src="/media/landing-whatsapp.png"
                    alt="Exemple de conversation WhatsApp avec BizSense AI. Données d’exemple."
                    width="796"
                    height="886"
                  />
                </div>
              </article>

              <article className="lp-duo__card lp-duo__card--web" data-reveal style={{ "--d": "140ms" }}>
                <span className="lp-duo__tag lp-duo__tag--soft"><Icon name="overview" size={15} />Sur le Web</span>
                <h3>Consulter, corriger et clôturer.</h3>
                <p>Retrouvez les soldes, le journal et les rapports dans votre espace marchand, avec une vision plus large de l’activité.</p>
                <ul className="lp-checks lp-checks--dark">
                  {WEB_POINTS.map((item) => <li key={item}><Icon name="check" size={14} />{item}</li>)}
                </ul>
                <div className="lp-duo__browser">
                  <BrowserBar label="Espace marchand" />
                  <LandingImage
                    src="/media/landing-web.png"
                    alt="Aperçu de l’espace marchand BizSense AI avec les soldes et le journal. Données d’exemple."
                    width="2160"
                    height="1440"
                  />
                </div>
              </article>
            </div>

            <p className="lp-duo__note" data-reveal>
              <Icon name="shield" size={16} />
              Les deux canaux partagent les mêmes opérations. Une correction faite sur le Web reste
              visible dans l’historique du commerce.
            </p>
          </div>
        </section>

        <section className="lp-section lp-why" id="pourquoi" aria-labelledby="lp-why-title">
          <div className="lp-wrap">
            <div className="lp-why__grid">
              <figure className="lp-why__photo" data-reveal>
                <LandingImage
                  src="/media/about-commercante.jpg"
                  alt="Commerçante derrière son étal de fruits dans un marché de quartier."
                  width="1200"
                  height="1800"
                />
                <figcaption>
                  <Logo tone="light" compact />
                  <span>Pensé pour les commerces de Lomé et du Togo</span>
                </figcaption>
              </figure>

              <div className="lp-why__copy" data-reveal style={{ "--d": "120ms" }}>
                <Head
                  kicker="Pourquoi BizSense AI ?"
                  id="lp-why-title"
                  title={<>Conçu pour le commerce tel qu’il se pratique ici.</>}
                  lead="Les paiements en espèces, les transferts Flooz et T-Money, les crédits accordés à la clientèle : BizSense AI s’adapte à la façon dont votre commerce fonctionne déjà."
                />
                <ul className="lp-realities">
                  {REALITIES.map((reality, index) => (
                    <li key={reality.title}>
                      <span aria-hidden="true">{String(index + 1).padStart(2, "0")}</span>
                      <div><strong>{reality.title}</strong><p>{reality.text}</p></div>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            <div className="lp-guarantees" data-reveal>
              <div className="lp-guarantees__head">
                <Kicker>Vos garde-fous</Kicker>
                <h3>Vous gardez la main sur chaque écriture.</h3>
                <p>BizSense AI prépare l’opération. Vous la validez. Chaque correction reste consultable.</p>
              </div>
              <ul>
                {TRUST.map((item) => (
                  <li key={item.title}>
                    <Icon name="check" size={15} strokeWidth={2.4} />
                    <div><strong>{item.title}</strong><p>{item.text}</p></div>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </section>

        <section className="lp-section lp-merchants" id="commercants" aria-labelledby="lp-merchants-title">
          <div className="lp-wrap">
            <Head
              kicker="Sur le terrain"
              id="lp-merchants-title"
              title={<>Des commerçants,<br />{" "}au cœur de leur boutique.</>}
              lead="De la boutique de quartier à l’étal du marché, BizSense AI suit les ventes, les dépenses et les crédits là où ils se font."
            />

            <div className="lp-merchants__grid">
              {MERCHANT_PHOTOS.map((photo, index) => (
                <figure
                  key={photo.title}
                  className="lp-merchant-card"
                  data-reveal
                  style={{ "--d": `${index * 90}ms` }}
                >
                  <LandingImage
                    src={photo.src}
                    alt={photo.alt}
                    width={photo.width}
                    height={photo.height}
                    className="lp-merchant-card__img"
                  />
                  <figcaption>
                    <h3>{photo.title}</h3>
                    <p>{photo.text}</p>
                  </figcaption>
                </figure>
              ))}
            </div>

            <p className="lp-merchants__note" data-reveal>
              Photographies d’illustration de commerces du Togo.
            </p>
          </div>
        </section>

        <section className="lp-section lp-pricing" id="tarifs" aria-labelledby="lp-pricing-title">
          <div className="lp-wrap">
            <div className="lp-split" data-reveal>
              <Head
                kicker="Abonnements"
                id="lp-pricing-title"
                title={<>Commencez gratuitement.<br />{" "}Payez seulement si ça vous aide.</>}
              />
              <p className="lp-split__lead">
                Chaque offre démarre par 14 jours gratuits, sans carte bancaire et sans engagement.
                Vous ne payez que lorsque BizSense AI vaut son prix pour votre commerce.
              </p>
            </div>

            <div className="lp-pricing__grid">
              {PLANS.map((plan, index) => (
                <article
                  key={plan.name}
                  className={`lp-plan${plan.featured ? " lp-plan--featured" : ""}`}
                  data-reveal
                  style={{ "--d": `${index * 90}ms` }}
                >
                  {plan.featured ? <p className="lp-plan__flag">Le plus choisi</p> : null}
                  <h3>{plan.name}</h3>
                  <p className="lp-plan__tagline">{plan.tagline}</p>
                  <p className="lp-plan__price">
                    <strong>{plan.price}</strong>
                    <span>{plan.period}</span>
                  </p>
                  <p className="lp-plan__note">{plan.note}</p>
                  <ul className={`lp-checks${plan.featured ? " lp-checks--dark" : ""}`}>
                    {plan.points.map((point) => (
                      <li key={point}><Icon name="check" size={14} />{point}</li>
                    ))}
                  </ul>
                  <WhatsAppButton
                    className={`lp-btn lp-plan__cta ${plan.featured ? "lp-btn--lime" : "lp-btn--outline"}`}
                    message={plan.message}
                  >
                    <Icon name="whatsapp" size={15} /> {plan.cta}
                  </WhatsAppButton>
                </article>
              ))}
            </div>

            <ul className="lp-pricing__trust" data-reveal>
              <li><Icon name="check" size={15} />14 jours gratuits, sans carte bancaire</li>
              <li><Icon name="check" size={15} />Sans engagement, arrêtez quand vous voulez</li>
              <li><Icon name="shield" size={15} />Vos données restent séparées, commerce par commerce</li>
            </ul>
          </div>
        </section>

        <section className="lp-section lp-languages" aria-labelledby="lp-languages-title">
          <div className="lp-wrap">
            <div className="lp-languages__grid">
              <div data-reveal>
                <Head
                  kicker="Langues locales"
                  id="lp-languages-title"
                  title={<>Bientôt, dans la langue<br />{" "}de votre commerce.</>}
                  lead="Nous travaillons à l’ajout des langues locales pour que vous puissiez écrire (et bientôt parler) à BizSense AI dans la langue de vos clients et de votre marché. Le français est disponible dès aujourd’hui, messages écrits et vocaux compris."
                />
                <ul className="lp-languages__list">
                  {LANGUAGES.map((language) => (
                    <li key={language.name} className="lp-language">
                      <span className="lp-language__name">{language.name}</span>
                      <span className={`lp-language__status${language.available ? " is-available" : ""}`}>
                        {language.available ? <Icon name="check" size={12} strokeWidth={2.6} /> : null}
                        {language.status}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
              <figure className="lp-languages__photo" data-reveal style={{ "--d": "120ms" }}>
                <LandingImage
                  src="/media/commercante-about.jpg"
                  alt="Commerçante à son étal au marché, entourée de fruits frais."
                  width="1200"
                  height="1800"
                />
              </figure>
            </div>
          </div>
        </section>

        <section className="lp-section lp-faq" id="faq" aria-labelledby="lp-faq-title">
          <div className="lp-wrap">
            <Head
              kicker="FAQ"
              id="lp-faq-title"
              title={<>Questions fréquentes.</>}
              lead="L’essentiel, dit simplement. Une autre question ? Écrivez-nous sur WhatsApp, nous répondons simplement."
            />
            <div className="lp-faq__list" data-reveal>
              {FAQ_ITEMS.map((item) => (
                <details key={item.question} className="lp-faq__item">
                  <summary>{item.question}</summary>
                  <p>{item.answer}</p>
                </details>
              ))}
            </div>
          </div>
        </section>

        <section className="lp-section lp-demo" id="demonstration" aria-labelledby="lp-demo-title">
          <div className="lp-wrap">
            <div className="lp-demo__panel" data-reveal>
              <div className="lp-demo__copy">
                <Kicker>Démonstration</Kicker>
                <h2 id="lp-demo-title">Regardez le produit fonctionner, avant de créer un compte.</h2>
                <p>
                  La démonstration ouvre l’espace marchand avec des données d’exemple. Vous pouvez
                  parcourir les écrans du produit réel, sans inscription.
                </p>
                <ul className="lp-checks lp-checks--dark">
                  {DEMO_POINTS.map((item) => <li key={item}><Icon name="check" size={14} />{item}</li>)}
                </ul>
                <div className="lp-demo__actions">
                  <button type="button" className="lp-btn lp-btn--lime lp-btn--lg" onClick={startDemo}>
                    Ouvrir la démonstration <Icon name="arrowRight" size={17} />
                  </button>
                  <WhatsAppButton className="lp-btn lp-btn--ghost lp-btn--lg">
                    <Icon name="whatsapp" size={16} /> Écrire sur WhatsApp
                  </WhatsAppButton>
                </div>
                <p className="lp-fine">Données d’exemple, séparées de votre commerce.</p>
              </div>
              <div className="lp-demo__visual" aria-hidden="true">
                <div className="lp-phone">
                  <LandingImage
                    src="/media/landing-mobile.png"
                    alt=""
                    width="860"
                    height="1880"
                  />
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="lp-final" aria-labelledby="lp-final-title">
          <LandingImage
            src="/media/cta-marche.jpg"
            alt=""
            width="1200"
            height="1800"
            className="lp-final__bg"
          />
          <div className="lp-final__scrim" aria-hidden="true" />
          <div className="lp-wrap lp-final__inner">
            <Kicker light>Passer à la clarté</Kicker>
            <h2 id="lp-final-title">Prenez de meilleures décisions pour votre commerce.</h2>
            <p>Commencez par l’aperçu, puis retrouvez BizSense AI sur WhatsApp et sur le Web.</p>
            <div className="lp-final__actions">
              <WhatsAppButton className="lp-btn lp-btn--lime lp-btn--lg">
                <Icon name="whatsapp" size={16} /> Commencer avec BizSense AI
              </WhatsAppButton>
              <a className="lp-btn lp-btn--ghost lp-btn--lg" href="#demonstration">
                Voir la démonstration
              </a>
            </div>
          </div>
        </section>
      </main>

      <footer className="lp-footer">
        <div className="lp-wrap">
          <div className="lp-footer__top">
            <div className="lp-footer__brand">
              <Logo tone="light" />
              <p className="lp-footer__statement">Votre commerce,<br />enfin plus clair.</p>
              <p className="lp-footer__about">
                Suivez vos ventes, vos dépenses, vos crédits et votre argent disponible, sur WhatsApp
                et dans l’espace Web.
              </p>
            </div>

            <nav className="lp-footer__cols" aria-label="Navigation de pied de page">
              <div>
                <p className="lp-footer__title">Produit</p>
                {NAV_LINKS.map((link) => <a key={link.href} href={link.href}>{link.label}</a>)}
              </div>
              <div>
                <p className="lp-footer__title">Compte</p>
                <a href="#connexion">Connexion</a>
                <a href={PRIVACY_URL} target="_blank" rel="noreferrer">Politique de confidentialité</a>
                <a href={TERMS_URL}>Conditions d’utilisation</a>
              </div>
              <div>
                <p className="lp-footer__title">Contact</p>
                {WHATSAPP_CONFIGURED ? (
                  <a href={whatsappLink()} target="_blank" rel="noreferrer">
                    Assistant WhatsApp
                    <span className="lp-footer__phone">{WHATSAPP_NUMBER_DISPLAY}</span>
                  </a>
                ) : <span>WhatsApp bientôt disponible</span>}
                {SUPPORT_PHONE ? (
                  <a href={supportPhoneLink()}>Assistance · {SUPPORT_PHONE_DISPLAY}</a>
                ) : CONTACT_EMAIL ? (
                  <a href={mailtoLink("Question sur BizSense AI")}>{CONTACT_EMAIL}</a>
                ) : null}
              </div>
            </nav>
          </div>

          <div className="lp-footer__bottom">
            <p>© 2026 BizSense AI. Tous droits réservés.</p>
            <p>Photos d’illustration. WhatsApp est une marque de Meta Platforms, Inc.</p>
          </div>
        </div>
      </footer>
    </div>
  )
}
