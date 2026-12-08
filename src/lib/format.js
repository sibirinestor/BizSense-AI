/* Formatage français — montants FCFA, dates, libellés. */

const NBSP = '\u00A0'
const MINUS = '\u2212'

export function formatNumber(value) {
  const n = Math.round(Number(value) || 0)
  const sign = n < 0 ? MINUS : ''
  const digits = Math.abs(n).toString()
  return sign + digits.replace(/\B(?=(\d{3})+(?!\d))/g, NBSP)
}

export function formatFCFA(value) {
  return `${formatNumber(value)}${NBSP}FCFA`
}

/** + 25 000 / − 30 000 */
export function formatSigned(value) {
  const n = Number(value) || 0
  if (n === 0) return `0${NBSP}FCFA`
  return `${n > 0 ? '+' : MINUS}${NBSP}${formatNumber(Math.abs(n))}${NBSP}FCFA`
}

export function formatPercent(value) {
  const n = Number(value) || 0
  const txt = Math.abs(n).toFixed(1).replace('.', ',')
  return `${n > 0 ? '+' : n < 0 ? MINUS : ''}${txt}${NBSP}%`
}

const MONTHS_SHORT = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.']
const MONTHS_LONG = [
  'janvier', 'février', 'mars', 'avril', 'mai', 'juin',
  'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre',
]

export function toDate(iso) {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d)
}

/** 15 nov. */
export function formatDateShort(iso) {
  if (!iso) return '·'
  const d = toDate(iso)
  return `${d.getDate()}${NBSP}${MONTHS_SHORT[d.getMonth()]}`
}

/** 12 novembre 2026 */
export function formatDateLong(iso) {
  const d = toDate(iso)
  return `${d.getDate()}${NBSP}${MONTHS_LONG[d.getMonth()]}${NBSP}${d.getFullYear()}`
}

/** dimanche 15 novembre */
export function formatWeekdayLong(iso) {
  const d = toDate(iso)
  const names = ['dimanche', 'lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi']
  return `${names[d.getDay()]} ${d.getDate()} ${MONTHS_LONG[d.getMonth()]}`
}

/** 15 nov. · 18:20 */
export function formatDateTime(iso, time) {
  return `${formatDateShort(iso)} · ${time}`
}

/** 09 au 15 nov. 2026 */
export function formatRange(startIso, endIso) {
  const a = toDate(startIso)
  const b = toDate(endIso)
  const pad = (n) => String(n).padStart(2, '0')
  if (a.getMonth() === b.getMonth()) {
    return `${pad(a.getDate())}${NBSP}au${NBSP}${pad(b.getDate())}${NBSP}${MONTHS_SHORT[b.getMonth()]}${NBSP}${b.getFullYear()}`
  }
  return `${pad(a.getDate())}${NBSP}${MONTHS_SHORT[a.getMonth()]}${NBSP}au${NBSP}${pad(b.getDate())}${NBSP}${MONTHS_SHORT[b.getMonth()]}${NBSP}${b.getFullYear()}`
}

/** 23 au 29 nov. (format compact pour l’en-tête mobile) */
export function formatRangeCompact(startIso, endIso) {
  const a = toDate(startIso)
  const b = toDate(endIso)
  if (a.getMonth() === b.getMonth()) {
    return `${a.getDate()}${NBSP}au${NBSP}${b.getDate()}${NBSP}${MONTHS_SHORT[b.getMonth()]}`
  }
  return `${a.getDate()}${NBSP}${MONTHS_SHORT[a.getMonth()]}${NBSP}au${NBSP}${b.getDate()}${NBSP}${MONTHS_SHORT[b.getMonth()]}`
}

import { MOBILE_MONEY_SHORT } from './mobileMoney.js'

export const METHOD_LABELS = {
  cash: 'Espèces',
  momo: MOBILE_MONEY_SHORT,
  tmoney: 'T-Money / Mixx by Yas',
  flooz: 'Flooz (Moov Money)',
}

export const QUALITY_LABELS = {
  COMPLET: 'Complet',
  PARTIEL: 'Partiel',
  INSUFFISANT: 'À compléter',
}

const QUALITY_EXPLANATIONS = {
  COMPLET:
    'Votre suivi est complet : les opérations et les soldes permettent une lecture fiable de la semaine.',
  PARTIEL:
    'Votre suivi est partiel : certaines opérations ou certains soldes manquent. L’écart peut ne pas refléter la réalité.',
  INSUFFISANT:
    'Votre suivi est incomplet : il manque des opérations ou des soldes. La lecture reste indicative.',
}

export function qualityLabel(status) {
  return QUALITY_LABELS[status] || 'À vérifier'
}

export function qualityExplanation(status) {
  return QUALITY_EXPLANATIONS[status] || 'Le suivi de cette semaine mérite une vérification.'
}

export const TYPE_LABELS = {
  sale: 'Vente',
  expense: 'Dépense',
  repayment: 'Remboursement',
  credit: 'Crédit',
  withdrawal: 'Retrait personnel',
  transfer: 'Transfert',
  adjustment: 'Mise à jour de solde',
}

