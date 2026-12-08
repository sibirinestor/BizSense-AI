export const NAV_LINKS = [
  { href: '#fonctionnalites', label: 'Fonctionnalités' },
  { href: '#fonctionnement', label: 'Comment ça marche' },
  { href: '#pourquoi', label: 'Pourquoi BizSense AI ?' },
  { href: '#tarifs', label: 'Tarifs' },
  { href: '#demonstration', label: 'Démonstration' },
]

export const HERO_PROOF = [
  { title: 'Vous parle sur WhatsApp', text: 'Comme un message, à votre rythme.' },
  { title: 'Vous confirmez toujours', text: 'Rien n’est enregistré sans vous.' },
  { title: 'Tout devient plus clair', text: 'Le suivi apparaît sur le Web.' },
]


export const HERO_SLIDES = [
  {
    kind: 'market',
    label: 'Au marché',
    src: '/media/commercante-hero.jpg',
    alt: 'Commerçante souriante derrière son étal au marché.',
    width: '1800',
    height: '1200',
  },
  {
    kind: 'shop',
    label: 'Dans sa boutique',
    src: '/media/about-commercante.jpg',
    alt: 'Commerçante souriante derrière son étal de fruits et légumes.',
    width: '1200',
    height: '1800',
  },
  {
    kind: 'daily',
    label: 'Au quotidien',
    src: '/media/step-confirmer.jpg',
    alt: 'Commerçante souriante dans son environnement de travail.',
    width: '1000',
    height: '1500',
  },
]

export const HERO_BENEFITS = [
  {
    icon: 'whatsapp',
    title: 'Un geste quotidien',
    text: 'Enregistrez vos opérations là où vous écrivez déjà à vos clients.',
  },
  {
    icon: 'overview',
    title: 'Une vue d’ensemble',
    text: 'Retrouvez vos soldes, crédits et rapports dans un espace clair.',
  },
  {
    icon: 'shield',
    title: 'Rien sans votre accord',
    text: 'L’assistant reformule, vous confirmez, la trace reste consultable.',
  },
]

export const PROBLEMS = [
  {
    title: 'L’argent est réparti entre plusieurs poches.',
    text: 'Espèces, Mobile Money, crédits accordés : chaque compte a son montant, mais le total réellement disponible n’apparaît nulle part.',
  },
  {
    title: 'Les dépenses sortent de la mémoire.',
    text: 'Transport, électricité, réassort, petites avances : sans trace écrite, ces sorties ne sont pas comptées au moment de faire les comptes.',
  },
  {
    title: 'Les crédits clients sont suivis de loin.',
    text: 'Un carnet, quelques notes, un souvenir. Le reste dû devient approximatif et les relances arrivent souvent trop tard.',
  },
  {
    title: 'L’écart apparaît seulement à la clôture.',
    text: 'Le solde attendu et l’argent compté ne coïncident pas toujours, sans explication claire sur ce qui a manqué ou été oublié.',
  },
]

export const FLOW_STEPS = [
  {
    title: 'Vous décrivez',
    text: 'Une phrase suffit, comme vous l’expliqueriez à un employé.',
  },
  {
    title: 'L’assistant reformule',
    text: 'Le montant, la catégorie et le compte concerné sont repris clairement.',
  },
  {
    title: 'Vous confirmez',
    text: 'Rien n’est enregistré sans votre accord. Une correction reste possible.',
  },
  {
    title: 'Le Web s’actualise',
    text: 'Le solde est recalculé et l’opération rejoint le journal du commerce.',
  },
]

export const FEATURE_ROWS = [
  {
    visual: 'money',
    kicker: 'Suivre l’argent',
    title: 'Voyez ce qui entre, ce qui sort, et ce qu’il reste.',
    text: 'Chaque vente, dépense ou remboursement rejoint un journal unique. Les soldes se recalculent à partir de ce qui a été enregistré, sans second cahier à tenir.',
    points: [
      { title: 'Ventes et dépenses', text: 'Une opération, son montant, sa catégorie et son moyen de paiement.' },
      { title: 'Caisse et Mobile Money', text: 'Les soldes restent distincts : espèces, Flooz, T-Money.' },
      { title: 'Journal des opérations', text: 'Retrouvez l’historique par compte et par période.' },
    ],
  },
  {
    visual: 'credits',
    kicker: 'Crédits clients',
    title: 'Les sommes dues restent visibles, sans carnet oublié.',
    text: 'Enregistrez un crédit, un remboursement partiel ou une relance. Le montant dû diminue au fil des paiements, sans gonfler les ventes du jour.',
    points: [
      { title: 'Crédits et remboursements', text: 'Le reste dû est suivi pour chaque client.' },
      { title: 'Retards visibles', text: 'Repérez les clients en retard sans fouiller vos notes.' },
      { title: 'Corrections traçables', text: 'Une annulation conserve la trace du changement.' },
    ],
  },
  {
    visual: 'analysis',
    kicker: 'Comprendre l’activité',
    title: 'Une synthèse qui répond aux questions du quotidien.',
    text: 'Les analyses s’appuient sur les opérations enregistrées : ventes, dépenses, crédits, soldes et clôture. Vous gardez une lecture simple de votre semaine.',
    points: [
      { title: 'Analyses et rapports', text: 'Une vue hebdomadaire des entrées, sorties et écarts.' },
      { title: 'Clôture de caisse', text: 'Le solde compté est comparé au solde attendu.' },
      { title: 'Catalogue', text: 'Produits et catégories au même endroit que les opérations.' },
    ],
  },
]

export const WHATSAPP_POINTS = [
  'Ventes, dépenses, crédits et remboursements',
  'L’assistant reformule avant d’enregistrer',
  'Les messages vocaux lorsque la transcription est configurée',
]

export const WEB_POINTS = [
  'Soldes recalculés et journal des opérations',
  'Clôture de caisse et écarts',
  'Rapports et analyses de la période',
]

export const REALITIES = [
  {
    title: 'Espèces',
    text: 'Le comptoir, la caisse et les petites avances du jour.',
  },
  {
    title: 'Mobile Money',
    text: 'Flooz et T-Money suivis séparément, transferts internes neutres pour le total.',
  },
  {
    title: 'Crédits clients',
    text: 'Le reste dû, les remboursements partiels et les retards.',
  },
  {
    title: 'Clôture de caisse',
    text: 'L’argent compté comparé à l’argent attendu, avec l’écart visible.',
  },
]

export const TRUST = [
  {
    title: 'Confirmation avant enregistrement',
    text: 'L’assistant reformule l’opération et attend votre accord.',
  },
  {
    title: 'Données séparées par commerce',
    text: 'Chaque commerce n’accède qu’à ses propres opérations et soldes.',
  },
  {
    title: 'Corrections traçables',
    text: 'Une correction ou une annulation conserve la trace du changement.',
  },
  {
    title: 'Accès vérifiés',
    text: 'Un compte n’est activé qu’après vérification du numéro ou de l’adresse.',
  },
]

export const DEMO_POINTS = [
  'L’espace marchand avec des données d’exemple',
  'Les mêmes écrans que le produit réel',
  'Aucune création de compte nécessaire',
]

export const CHAT_EXAMPLE = [
  { from: 'merchant', text: 'J’ai vendu 12 500 FCFA de riz, payé en espèces.', time: '09:14' },
  { from: 'assistant', text: 'J’ai compris cette vente. Je l’enregistre ?', time: '09:14' },
  { from: 'merchant', text: 'Oui, c’est bon.', time: '09:15' },
  {
    from: 'assistant',
    text: 'Vente enregistrée. Le solde espèces de cet exemple passe à 260 000 FCFA.',
    time: '09:15',
  },
]

export const OPERATIONS = [
  { label: 'Vente de riz', meta: 'Espèces · Confirmée', amount: '+12 500', tone: 'in' },
  { label: 'Réassort boissons', meta: 'Caisse · Confirmée', amount: '−8 000', tone: 'out' },
  { label: 'Crédit · Awa', meta: 'Crédit client · En cours', amount: '15 000', tone: 'neutral' },
  { label: 'Remboursement · Kossi', meta: 'Mobile Money · Reçu', amount: '+5 000', tone: 'in' },
]

export const CREDITS = [
  { name: 'Awa K.', initials: 'AK', detail: 'Reste 9 000 · 1 remboursement', amount: '15 000' },
  { name: 'Kossi M.', initials: 'KM', detail: 'En retard de 4 jours', amount: '12 000', late: true },
  { name: 'Mensah & fils', initials: 'MF', detail: 'Reste 22 500 · aucun paiement', amount: '22 500' },
]

// Montants à valider avec l’offre commerciale réelle avant lancement public.
export const PLANS = [
  {
    name: 'Découverte',
    tagline: 'Pour essayer sans risque.',
    price: '0 FCFA',
    period: 'pendant 14 jours',
    note: 'Sans carte bancaire, sans engagement.',
    cta: 'Commencer l’essai gratuit',
    message: 'Bonjour BizSense AI, je veux commencer l’essai gratuit de 14 jours (offre Découverte).',
    featured: false,
    points: [
      'Assistant WhatsApp : ventes, dépenses, crédits',
      'Confirmation avant chaque enregistrement',
      'Soldes et journal sur le Web',
      '1 commerce',
    ],
  },
  {
    name: 'Essentiel',
    tagline: 'Le suivi complet, au quotidien.',
    price: '5 500 FCFA',
    period: 'par mois',
    note: '14 premiers jours gratuits.',
    cta: 'Commencer mes 14 jours gratuits',
    message: 'Bonjour BizSense AI, je veux commencer mes 14 jours gratuits (offre Essentiel à 5 500 FCFA).',
    featured: true,
    points: [
      'Tout ce qui est dans Découverte',
      'Crédits clients, remboursements et retards visibles',
      'Clôture de caisse et écarts',
      'Rapports hebdomadaires',
      'Catalogue produits',
    ],
  },
  {
    name: 'Business',
    tagline: 'Pour les commerces qui veulent aller plus loin.',
    price: '12 500 FCFA',
    period: 'par mois',
    note: '14 premiers jours gratuits.',
    cta: 'Commencer mes 14 jours gratuits',
    message: 'Bonjour BizSense AI, je veux commencer mes 14 jours gratuits (offre Business à 12 500 FCFA).',
    featured: false,
    points: [
      'Tout ce qui est dans Essentiel',
      'Analyses par période, compte et catégorie',
      'Accompagnement à la prise en main',
      'Support prioritaire',
    ],
  },
]

export const LANGUAGES = [
  { name: 'Français', status: 'Disponible', available: true },
  { name: 'Éwé', status: 'Bientôt', available: false },
  { name: 'Kabiyè', status: 'Bientôt', available: false },
  { name: 'Tem', status: 'Bientôt', available: false },
  { name: 'Moba', status: 'Bientôt', available: false },
]

export const FAQ_ITEMS = [
  {
    question: 'Comment BizSense AI fonctionne-t-il ?',
    answer:
      'Vous décrivez l’opération sur WhatsApp, par message écrit ou vocal. L’assistant la reformule clairement, vous confirmez, puis elle rejoint les soldes et le journal de votre commerce sur le Web.',
  },
  {
    question: 'Faut-il changer de téléphone ou d’habitudes ?',
    answer:
      'Non. Vous continuez à utiliser le téléphone que vous avez déjà et WhatsApp comme d’habitude. L’espace Web se consulte ensuite sur le même téléphone ou sur ordinateur, quand vous en avez besoin.',
  },
  {
    question: 'Puis-je corriger une erreur ?',
    answer:
      'Oui. Rien n’est enregistré sans votre confirmation, et toute correction ou annulation conserve sa trace dans l’historique du commerce.',
  },
  {
    question: 'Cash, Flooz et T-Money sont-ils suivis séparément ?',
    answer:
      'Oui. Chaque moyen de paiement a son propre solde. Un transfert entre vos propres comptes est neutre pour le total : il ne gonfle ni les ventes ni les dépenses.',
  },
  {
    question: 'L’essai gratuit est-il vraiment sans engagement ?',
    answer:
      'Oui. Vous disposez de 14 jours gratuits, sans carte bancaire. À la fin, vous choisissez une offre ou vous arrêtez. Vos données restent accessibles pendant l’essai.',
  },
  {
    question: 'Puis-je utiliser BizSense AI dans ma langue ?',
    answer:
      'Le français est disponible dès aujourd’hui, messages écrits et vocaux compris. Nous travaillons à l’ajout des langues locales (éwé, kabiyè, tem, moba) pour que vous puissiez échanger dans la langue de votre marché.',
  },
]
