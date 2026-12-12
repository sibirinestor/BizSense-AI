/* ------------------------------------------------------------------
   Données de démonstration — Boutique Ama, Lomé.
   Structurées pour être remplacées par une API sans toucher aux vues :
   chaque collection est un tableau d'objets plats.
   ------------------------------------------------------------------ */

export const WEEK = {
  start: '2026-11-09',
  end: '2026-11-15',
  label: 'Semaine 46',
}

export const business = {
  name: 'Boutique Ama',
  type: 'Commerce indépendant',
  city: 'Lomé',
  neighborhood: 'Adidogomé',
  phone: '+228 90 00 12 34',
  currency: 'FCFA (XOF)',
  language: 'Français',
  timezone: 'Africa/Lomé',
  workspace: 'Espace boutique',
}

export const user = {
  name: 'Ama Mensah',
  greetingName: 'Ama',
  role: 'Propriétaire',
  initials: 'AM',
}

export const balances = {
  cash: 247500,
  tmoney: 120000,
  flooz: 65000,
}

export const notifications = [
  {
    id: 'n1',
    title: 'Trois crédits clients en retard',
    text: '35 000 FCFA à récupérer cette semaine.',
    time: 'Il y a 2 h',
    to: '/credits',
  },
  {
    id: 'n2',
    title: 'Votre résumé hebdomadaire est prêt',
    text: 'Semaine 46 · du 9 au 15 novembre.',
    time: 'Ce matin à 08:00',
    to: '/rapports',
  },
  {
    id: 'n3',
    title: 'Clôture du 14 nov. validée',
    text: 'Aucun écart constaté sur la caisse.',
    time: 'Hier à 19:45',
    to: '/rapprochement',
  },
]

/* Transactions : 51 ventes (485 000), 12 dépenses (172 500), 1 remboursement (5 000) */
const rawTransactions = [
  ['2026-11-15', '18:20', 'Ventes du jour · Épicerie', 'sale', 'cash', 25000],
  ['2026-11-15', '16:45', 'Ventes du jour · Boissons', 'sale', 'tmoney', 14000],
  ['2026-11-15', '14:10', 'Ventes du jour · Maison', 'sale', 'flooz', 12000],
  ['2026-11-15', '12:05', 'Ventes du jour · Épicerie', 'sale', 'cash', 9000],
  ['2026-11-15', '11:35', 'Remboursement · Akossiwa D.', 'repayment', 'cash', 5000],
  ['2026-11-15', '10:40', 'Ventes du jour · Produits frais', 'sale', 'cash', 6500],
  ['2026-11-15', '09:55', 'Ventes du jour · Épicerie', 'sale', 'tmoney', 5000],
  ['2026-11-15', '09:20', 'Ventes du jour · Boissons', 'sale', 'cash', 2500],
  ['2026-11-15', '08:40', 'Électricité boutique', 'expense', 'tmoney', 7500],
  ['2026-11-15', '07:50', 'Transport marchandises', 'expense', 'cash', 11000],

  ['2026-11-14', '19:10', 'Ventes du jour · Épicerie', 'sale', 'cash', 22000],
  ['2026-11-14', '18:25', 'Ventes du jour · Boissons', 'sale', 'tmoney', 18500],
  ['2026-11-14', '17:40', 'Ventes du jour · Maison', 'sale', 'cash', 14000],
  ['2026-11-14', '16:15', 'Ventes du jour · Épicerie', 'sale', 'flooz', 12000],
  ['2026-11-14', '15:30', 'Ventes du jour · Produits frais', 'sale', 'cash', 9500],
  ['2026-11-14', '13:50', 'Ventes du jour · Épicerie', 'sale', 'cash', 8000],
  ['2026-11-14', '11:20', 'Ventes du jour · Boissons', 'sale', 'tmoney', 6000],
  ['2026-11-14', '10:30', 'Stock · Marché Adawlato', 'expense', 'tmoney', 14000],
  ['2026-11-14', '09:40', 'Ventes du jour · Maison', 'sale', 'cash', 5000],
  ['2026-11-14', '08:15', 'Transport marchandises', 'expense', 'cash', 7000],

  ['2026-11-13', '19:05', 'Ventes du jour · Épicerie', 'sale', 'cash', 20000],
  ['2026-11-13', '18:10', 'Ventes du jour · Boissons', 'sale', 'tmoney', 15000],
  ['2026-11-13', '16:55', 'Ventes du jour · Maison', 'sale', 'cash', 12000],
  ['2026-11-13', '15:20', 'Ventes du jour · Épicerie', 'sale', 'flooz', 9000],
  ['2026-11-13', '13:45', 'Ventes du jour · Produits frais', 'sale', 'cash', 7000],
  ['2026-11-13', '11:30', 'Ventes du jour · Épicerie', 'sale', 'cash', 5500],
  ['2026-11-13', '10:40', 'Stock · Grossiste boissons', 'expense', 'tmoney', 18000],
  ['2026-11-13', '09:15', 'Ventes du jour · Boissons', 'sale', 'tmoney', 3500],
  ['2026-11-13', '08:20', 'Entretien boutique', 'expense', 'cash', 10000],

  ['2026-11-12', '19:30', 'Ventes du jour · Épicerie', 'sale', 'cash', 24000],
  ['2026-11-12', '18:05', 'Ventes du jour · Boissons', 'sale', 'tmoney', 16000],
  ['2026-11-12', '16:40', 'Ventes du jour · Maison', 'sale', 'cash', 12500],
  ['2026-11-12', '15:10', 'Ventes du jour · Épicerie', 'sale', 'flooz', 9000],
  ['2026-11-12', '13:25', 'Ventes du jour · Produits frais', 'sale', 'cash', 7500],
  ['2026-11-12', '11:50', 'Ventes du jour · Épicerie', 'sale', 'cash', 5000],
  ['2026-11-12', '10:15', 'Ventes du jour · Boissons', 'sale', 'tmoney', 4000],
  ['2026-11-12', '09:30', 'Loyer de l’étal', 'expense', 'cash', 25000],
  ['2026-11-12', '08:55', 'Ventes du jour · Maison', 'sale', 'cash', 2000],
  ['2026-11-12', '07:45', 'Stock · Grossiste', 'expense', 'tmoney', 15000],

  ['2026-11-11', '19:15', 'Ventes du jour · Épicerie', 'sale', 'cash', 16000],
  ['2026-11-11', '17:50', 'Ventes du jour · Boissons', 'sale', 'tmoney', 12000],
  ['2026-11-11', '16:20', 'Ventes du jour · Maison', 'sale', 'cash', 10000],
  ['2026-11-11', '14:35', 'Ventes du jour · Épicerie', 'sale', 'flooz', 8000],
  ['2026-11-11', '12:10', 'Ventes du jour · Produits frais', 'sale', 'cash', 5000],
  ['2026-11-11', '10:25', 'Ventes du jour · Épicerie', 'sale', 'cash', 3000],
  ['2026-11-11', '09:50', 'Stock · Grossiste', 'expense', 'tmoney', 22000],
  ['2026-11-11', '08:40', 'Ventes du jour · Boissons', 'sale', 'tmoney', 2000],

  ['2026-11-10', '19:00', 'Ventes du jour · Épicerie', 'sale', 'cash', 18000],
  ['2026-11-10', '17:30', 'Ventes du jour · Boissons', 'sale', 'tmoney', 13000],
  ['2026-11-10', '15:45', 'Ventes du jour · Maison', 'sale', 'cash', 10000],
  ['2026-11-10', '14:00', 'Ventes du jour · Épicerie', 'sale', 'flooz', 7500],
  ['2026-11-10', '12:20', 'Ventes du jour · Produits frais', 'sale', 'cash', 5000],
  ['2026-11-10', '10:35', 'Ventes du jour · Épicerie', 'sale', 'cash', 4000],
  ['2026-11-10', '09:20', 'Stock · Grossiste', 'expense', 'tmoney', 18000],
  ['2026-11-10', '08:50', 'Ventes du jour · Boissons', 'sale', 'tmoney', 2500],

  ['2026-11-09', '18:45', 'Ventes du jour · Épicerie', 'sale', 'cash', 14000],
  ['2026-11-09', '17:10', 'Ventes du jour · Boissons', 'sale', 'tmoney', 10000],
  ['2026-11-09', '15:35', 'Ventes du jour · Maison', 'sale', 'cash', 8000],
  ['2026-11-09', '13:50', 'Ventes du jour · Épicerie', 'sale', 'flooz', 6000],
  ['2026-11-09', '11:15', 'Ventes du jour · Produits frais', 'sale', 'cash', 4500],
  ['2026-11-09', '09:40', 'Ventes du jour · Épicerie', 'sale', 'cash', 3500],
  ['2026-11-09', '09:00', 'Stock · Grossiste', 'expense', 'tmoney', 20000],
  ['2026-11-09', '08:10', 'Ventes du jour · Boissons', 'sale', 'cash', 2000],
  ['2026-11-09', '07:30', 'Transport marchandises', 'expense', 'cash', 5000],
]

export const seedTransactions = rawTransactions.map(
  ([date, time, description, type, method, amount], index) => ({
    id: `tx-${String(rawTransactions.length - index).padStart(3, '0')}`,
    date,
    time,
    description,
    type,
    method,
    amount,
    status: 'recorded',
  }),
)

export const seedCredits = [
  {
    id: 'cr-1',
    name: 'Akossiwa Dossou',
    phone: '+228 90 12 34 56',
    neighborhood: 'Adidogomé',
    balance: 15000,
    dueDate: '2026-11-12',
    status: 'overdue',
    reminded: false,
    activity: [
      { date: '2026-11-15', label: 'Remboursement · Espèces', amount: -5000 },
      { date: '2026-11-08', label: 'Épicerie à crédit', amount: 20000 },
    ],
  },
  {
    id: 'cr-2',
    name: 'Kofi Amégan',
    phone: '+228 91 23 45 67',
    neighborhood: 'Adidogomé',
    balance: 12500,
    dueDate: '2026-11-13',
    status: 'overdue',
    reminded: false,
    activity: [
      { date: '2026-11-06', label: 'Boissons à crédit', amount: 12500 },
    ],
  },
  {
    id: 'cr-3',
    name: 'Abla Lawson',
    phone: '+228 92 34 56 78',
    neighborhood: 'Bè-Kpota',
    balance: 7500,
    dueDate: '2026-11-14',
    status: 'overdue',
    reminded: false,
    activity: [
      { date: '2026-11-11', label: 'Remboursement · T-Money / Mixx by Yas', amount: -3000 },
      { date: '2026-10-29', label: 'Produits frais à crédit', amount: 10500 },
    ],
  },
  {
    id: 'cr-4',
    name: 'Edem Agbeko',
    phone: '+228 93 45 67 89',
    neighborhood: 'Adidogomé',
    balance: 20000,
    dueDate: '2026-11-20',
    status: 'upcoming',
    reminded: false,
    activity: [{ date: '2026-11-07', label: 'Stock à crédit', amount: 20000 }],
  },
  {
    id: 'cr-5',
    name: 'Mawuli Kossi',
    phone: '+228 94 56 78 90',
    neighborhood: 'Agoè',
    balance: 10000,
    dueDate: '2026-11-21',
    status: 'upcoming',
    reminded: false,
    activity: [{ date: '2026-11-09', label: 'Épicerie à crédit', amount: 10000 }],
  },
  {
    id: 'cr-6',
    name: 'Afi Mensah',
    phone: '+228 95 67 89 01',
    neighborhood: 'Adidogomé',
    balance: 9500,
    dueDate: '2026-11-22',
    status: 'upcoming',
    reminded: false,
    activity: [{ date: '2026-11-10', label: 'Maison à crédit', amount: 9500 }],
  },
  {
    id: 'cr-7',
    name: 'Yao Tetteh',
    phone: '+228 96 78 90 12',
    neighborhood: 'Bè',
    balance: 8000,
    dueDate: '2026-11-23',
    status: 'upcoming',
    reminded: false,
    activity: [{ date: '2026-11-12', label: 'Boissons à crédit', amount: 8000 }],
  },
  {
    id: 'cr-8',
    name: 'Sena Aklaku',
    phone: '+228 97 89 01 23',
    neighborhood: 'Agoè',
    balance: 5000,
    dueDate: '2026-11-24',
    status: 'upcoming',
    reminded: false,
    activity: [{ date: '2026-11-13', label: 'Produits frais à crédit', amount: 5000 }],
  },
]

/* Agrégats mensuels (octobre – novembre), utilisés par le rapport mensuel. */
export const seedCategories = [
  { id: 'cat-epicerie', name: 'Épicerie', isActive: true },
  { id: 'cat-boissons', name: 'Boissons', isActive: true },
  { id: 'cat-maison', name: 'Maison', isActive: true },
  { id: 'cat-frais', name: 'Produits frais', isActive: true },
]

export const seedProducts = [
  { id: 'prod-riz', name: 'Riz local 25 kg', categoryId: 'cat-epicerie', unit: 'sac', purchasePrice: 32000, salePrice: 36000, imageUrl: null, trackStock: true, quantity: 14, isActive: true },
  { id: 'prod-huile', name: 'Huile végétale 1 L', categoryId: 'cat-epicerie', unit: 'litre', purchasePrice: 1750, salePrice: 2200, imageUrl: null, trackStock: true, quantity: 48, isActive: true },
  { id: 'prod-lait', name: 'Lait en poudre 400 g', categoryId: 'cat-epicerie', unit: 'paquet', purchasePrice: 2400, salePrice: 2900, imageUrl: null, trackStock: true, quantity: 26, isActive: true },
  { id: 'prod-eau', name: 'Eau minérale 1,5 L x6', categoryId: 'cat-boissons', unit: 'carton', purchasePrice: 1800, salePrice: 2400, imageUrl: null, trackStock: true, quantity: 30, isActive: true },
  { id: 'prod-soda', name: 'Boisson gazeuse 1,5 L', categoryId: 'cat-boissons', unit: 'bidon', purchasePrice: 700, salePrice: 1000, imageUrl: null, trackStock: false, quantity: null, isActive: true },
  { id: 'prod-detergent', name: 'Détergent en poudre 1 kg', categoryId: 'cat-maison', unit: 'paquet', purchasePrice: 1600, salePrice: 2000, imageUrl: null, trackStock: true, quantity: 22, isActive: true },
  { id: 'prod-savon', name: 'Savon de ménage 250 g', categoryId: 'cat-maison', unit: 'pièce', purchasePrice: 450, salePrice: 600, imageUrl: null, trackStock: false, quantity: null, isActive: true },
  { id: 'prod-oeufs', name: 'Œufs frais x30', categoryId: 'cat-frais', unit: 'carton', purchasePrice: 2800, salePrice: 3400, imageUrl: null, trackStock: true, quantity: 9, isActive: true },
]

export const monthlySnapshot = {
  label: 'Octobre · novembre 2026',
  sales: 1940000,
  expenses: 690000,
  transactions: 268,
  salesDelta: 9.4,
  expensesDelta: -3.1,
  bestDay: 'Samedi 7 novembre',
  bestDaySales: 118000,
}

export const previousWeeks = [
  { start: '2026-11-02', end: '2026-11-08', sales: 410000, expenses: 184500 },
  { start: '2026-10-26', end: '2026-11-01', sales: 398500, expenses: 179000 },
  { start: '2026-10-19', end: '2026-10-25', sales: 425000, expenses: 181500 },
]

export const previousClose = {
  date: '2026-11-14',
  cash: 247500,
  mobile: 185000,
  by: 'Ama',
  at: '19:45',
  balanced: true,
}
