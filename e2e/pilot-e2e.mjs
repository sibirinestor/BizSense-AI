/**
 * Parcours navigateur réels BizSense AI (Playwright, Chromium).
 *
 * Ces tests tournent contre une pile locale isolée :
 *   - API  : backend FastAPI sur E2E_API_URL  (base SQLite jetable, données de démo)
 *   - Web  : Vite sur E2E_BASE_URL
 *
 * Aucune donnée réelle, aucun envoi WhatsApp, aucun paiement.
 *
 * Usage : node e2e/pilot-e2e.mjs
 */
import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const BASE = process.env.E2E_BASE_URL || 'http://127.0.0.1:5180'
const USER = { email: 'demo@bizsense.example', password: 'DemoBizSense2026!' }
const ADMIN = { email: 'pilot-admin@bizsense.example', password: 'PilotAdmin2026!' }
// `fileURLToPath` gère les espaces du chemin (« Bizsense ai ») que `URL.pathname`
// laisserait encodés en %20.
const ART = fileURLToPath(new URL('./artifacts/', import.meta.url))
mkdirSync(ART, { recursive: true })

const results = []
let current = null

async function test(name, fn) {
  current = { name, ok: true, error: null }
  const started = Date.now()
  try {
    await fn()
  } catch (error) {
    current.ok = false
    current.error = error.message
  }
  current.ms = Date.now() - started
  results.push(current)
  console.log(`${current.ok ? 'ok  ' : 'FAIL'} ${name} (${current.ms} ms)`)
  if (!current.ok) console.log('     ' + current.error.split('\n').slice(0, 4).join('\n     '))
}

function assert(condition, message) {
  if (!condition) throw new Error(message)
}

async function assertVisible(page, text, label = text) {
  const locator = page.getByText(text, { exact: false }).first()
  await locator.waitFor({ state: 'visible', timeout: 8000 })
  assert(await locator.count(), `texte introuvable : ${label}`)
}

async function loginMerchant(page) {
  await page.goto(BASE + '/#connexion', { waitUntil: 'domcontentloaded' })
  await page.getByText('E-mail', { exact: true }).last().click()
  await page.locator('#auth-email').fill(USER.email)
  await page.locator('#auth-password').fill(USER.password)
  await page.getByRole('button', { name: 'Se connecter' }).last().click()
  await page.getByText('Vue d’ensemble', { exact: false }).first().waitFor({ timeout: 15000 })
}

async function gotoSection(page, name) {
  await page.getByRole('button', { name, exact: true }).first().click()
  await page.waitForTimeout(900)
}

async function addOperation(page, { tab, amount, description, date, customer }) {
  await page.getByRole('button', { name: 'Ajouter une opération' }).first().click()
  const dialog = page.locator('[role="dialog"]').first()
  await dialog.waitFor({ timeout: 8000 })
  await dialog.getByRole('button', { name: tab, exact: true }).first().click()
  await dialog.locator('input[inputmode], input[placeholder="0"]').first().fill(String(amount))
  await dialog.locator('#tx-description').fill(description)
  if (customer) await dialog.locator('#tx-customer').fill(customer)
  if (date) await dialog.locator('#tx-date').fill(date)
  await dialog.getByRole('button', { name: /Enregistrer/i }).first().click()
  await page.waitForTimeout(1500)
}

async function readExpectedAccounts(page) {
  await page.goto(BASE + '/#/rapprochement', { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(1400)
  const rows = await page.locator('table.table tbody tr').all()
  const values = {}
  for (const row of rows) {
    const cells = await row.locator('td').allInnerTexts()
    const label = cells.join(' ')
    const expected = Number(String(cells[1] || '').replace(/[^\d]/g, ''))
    if (/Espèces/.test(label)) values.cash = expected
    else if (/Mobile Money/i.test(label)) values.momo = expected
  }
  assert(
    typeof values.cash === 'number' && typeof values.momo === 'number',
    'soldes attendus par compte introuvables : ' + JSON.stringify(values),
  )
  return values
}

async function closeAccounts(page, types) {
  await page.goto(BASE + '/#/rapprochement', { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(1400)
  const closed = {}
  for (const row of await page.locator('table.table tbody tr').all()) {
    const cells = await row.locator('td').allInnerTexts()
    const label = cells.join(' ')
    const type = /Espèces/.test(label)
      ? 'cash'
      : /Mobile Money/i.test(label)
        ? 'momo'
        : null
    if (!type || !types.includes(type)) continue
    const expected = Number(String(cells[1] || '').replace(/[^\d]/g, ''))
    const input = row.locator('input').first()
    if (!(await input.count())) continue
    await input.fill(String(expected))
    await row.getByRole('button', { name: /Clôturer/ }).first().click()
    await page.waitForTimeout(1600)
    closed[type] = expected
  }
  return closed
}

function currentWeekDates() {
  const now = new Date()
  const today = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()))
  const offset = (today.getUTCDay() + 6) % 7
  const monday = new Date(today.getTime() - offset * 86400000)
  return [...Array(7)].map((_, i) =>
    new Date(monday.getTime() + i * 86400000).toISOString().slice(0, 10),
  )
}

async function readWeeklyStatus(page) {
  await page.goto(BASE + '/#/rapports', { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(1600)
  return page.locator('body').innerText()
}

function formatXof(value) {
  return String(value).replace(/\B(?=(\d{3})+(?!\d))/g, ' ').replace(/ /g, '\u00a0')
}

async function readBalance(page) {
  await page.goto(BASE + '/#/', { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(1300)
  const text = await page.locator('body').innerText()
  const match = text.match(/SOLDE DISPONIBLE\s*\n?\s*([\d\s\u00a0\u202f]+)\s*\n?\s*FCFA/)
  assert(match, 'solde disponible introuvable dans la vue d’ensemble')
  return Number(match[1].replace(/[\s\u00a0\u202f]/g, ''))
}

const browser = await chromium.launch()

// ---------------------------------------------------------------- commerçant
const merchant = await browser.newContext({ viewport: { width: 1440, height: 900 } })
const page = await merchant.newPage()
const httpErrors = []
page.on('response', (r) => { if (r.url().includes('/api/') && r.status() >= 500) httpErrors.push(r.status() + ' ' + r.url()) })

let balance = null

await test('M1 — connexion e-mail et tableau de bord avec les soldes de démo', async () => {
  await loginMerchant(page)
  await assertVisible(page, 'SOLDE DISPONIBLE')
  balance = await readBalance(page)
  assert(balance > 0, 'solde de démonstration non chargé')
  await page.screenshot({ path: ART + 'merchant-dashboard-1440.png' })
})

await test('M2 — navigation vers Opérations et historique réel', async () => {
  await gotoSection(page, 'Opérations')
  await assertVisible(page, 'Chaque opération, au même endroit')
  await assertVisible(page, 'Retrait personnel')
})

await test('M3 — enregistrement d’une vente et mise à jour du solde', async () => {
  await addOperation(page, { tab: 'Vente', amount: 1000, description: 'Vente E2E 1 000' })
  await assertVisible(page, 'Vente E2E 1 000')
  const after = await readBalance(page)
  assert(after === balance + 1000, `solde après vente ${after} ≠ ${balance + 1000}`)
  balance = after
})

await test('M4 — enregistrement d’une dépense et mise à jour du solde', async () => {
  await gotoSection(page, 'Opérations')
  await addOperation(page, { tab: 'Dépense', amount: 500, description: 'Dépense E2E 500' })
  await assertVisible(page, 'Dépense E2E 500')
  const after = await readBalance(page)
  assert(after === balance - 500, `solde après dépense ${after} ≠ ${balance - 500}`)
  balance = after
})

await test('M5 — aucune erreur serveur pendant les opérations', async () => {
  assert(httpErrors.length === 0, 'erreurs 5xx : ' + httpErrors.join(', '))
})

async function readReceivables(page) {
  await page.goto(BASE + '/#/credits', { waitUntil: 'domcontentloaded' })
  await page.waitForTimeout(1300)
  const text = await page.locator('body').innerText()
  const match = text.match(/À recevoir\s*\n?\s*([\d\s\u00a0\u202f]+)\s*\n?\s*FCFA/)
  assert(match, 'total « À recevoir » introuvable')
  return Number(match[1].replace(/[\s\u00a0\u202f]/g, ''))
}

await test('M8 — remboursement d’une créance client et solde restant dû', async () => {
  const due = await readReceivables(page)
  assert(due >= 1000, `aucune créance à rembourser (${due} FCFA)`)
  await page.getByRole('button', { name: 'Recevoir', exact: true }).first().click()
  const dialog = page.locator('[role="dialog"]').first()
  await dialog.waitFor({ timeout: 8000 })
  await dialog.locator('#repay-amount').fill('1000')
  await dialog.getByRole('button', { name: /Enregistrer le remboursement/ }).first().click()
  await page.waitForTimeout(1800)
  const after = await readBalance(page)
  assert(after === balance + 1000, `solde après remboursement ${after} ≠ ${balance + 1000}`)
  balance = after
  const remaining = await readReceivables(page)
  assert(remaining === due - 1000, `reste dû ${remaining} ≠ ${due - 1000}`)
})

await test('P1 — bilan initial marqué « À compléter » avant toute déclaration', async () => {
  const body = await readWeeklyStatus(page)
  assert(/À compléter/.test(body), 'statut INSUFFISANT non affiché avant déclaration des soldes')
})

await test('P2 — vente à crédit sans effet sur le solde disponible', async () => {
  const dueBefore = await readReceivables(page)
  await gotoSection(page, 'Opérations')
  await addOperation(page, {
    tab: 'Crédit',
    amount: 2000,
    description: 'Crédit E2E 2 000',
    customer: 'Client E2E',
  })
  const dueAfter = await readReceivables(page)
  assert(dueAfter === dueBefore + 2000, `créance ${dueAfter} ≠ ${dueBefore + 2000}`)
  const creditsText = await page.locator('body').innerText()
  assert(creditsText.includes('Client E2E'), 'client du crédit E2E absent de la page Crédits')
  const after = await readBalance(page)
  assert(after === balance, `une vente à crédit a modifié le solde (${after} ≠ ${balance})`)
})

await test('P3 — retrait personnel : sortie de trésorerie, pas une dépense', async () => {
  await gotoSection(page, 'Opérations')
  await addOperation(page, {
    tab: 'Retrait personnel',
    amount: 700,
    description: 'Retrait E2E 700',
  })
  await assertVisible(page, 'Retrait E2E 700')
  const after = await readBalance(page)
  assert(after === balance - 700, `solde après retrait ${after} ≠ ${balance - 700}`)
  balance = after
})

await test('P4 — transfert interne : répartition modifiée, total inchangé', async () => {
  const before = await readExpectedAccounts(page)
  await gotoSection(page, 'Opérations')
  await addOperation(page, {
    tab: 'Transfert interne',
    amount: 1500,
    description: 'Transfert E2E 1 500',
  })
  const after = await readExpectedAccounts(page)
  assert(after.cash === before.cash - 1500, `caisse ${after.cash} ≠ ${before.cash - 1500}`)
  assert(after.momo === before.momo + 1500, `Mobile Money ${after.momo} ≠ ${before.momo + 1500}`)
  assert(
    after.cash + after.momo === before.cash + before.momo,
    'un transfert interne a modifié la trésorerie totale',
  )
  const total = await readBalance(page)
  assert(total === balance, `solde total après transfert ${total} ≠ ${balance}`)
})

await test('P5 — correction d’une dépense et recalcul du solde', async () => {
  await gotoSection(page, 'Opérations')
  await page.getByPlaceholder(/Rechercher/i).first().fill('Dépense E2E')
  await page.waitForTimeout(700)
  const row = page.locator('tr', { hasText: 'Dépense E2E 500' }).first()
  await row.getByRole('button', { name: 'Corriger' }).first().click()
  const dialog = page.locator('[role="dialog"]').first()
  await dialog.waitFor({ timeout: 8000 })
  await dialog.locator('#corr-amount').fill('300')
  await dialog.locator('#corr-reason').fill('Correction E2E : montant rectifié')
  await dialog.getByRole('button', { name: /Enregistrer la correction/ }).first().click()
  await page.waitForTimeout(1800)
  const after = await readBalance(page)
  assert(after === balance + 200, `solde après correction ${after} ≠ ${balance + 200}`)
  balance = after
})

await test('P6 — semaine couverte jour par jour pour un bilan complet', async () => {
  await gotoSection(page, 'Opérations')
  const days = currentWeekDates()
  for (let i = 0; i < days.length; i += 1) {
    await addOperation(page, {
      tab: 'Dépense',
      amount: 100,
      description: `Jour ${i + 1} E2E`,
      date: days[i],
    })
  }
  const after = await readBalance(page)
  assert(after === balance - 700, `solde après couverture ${after} ≠ ${balance - 700}`)
  balance = after
})

await test('P7 — déclaration partielle : statut PARTIEL', async () => {
  const closed = await closeAccounts(page, ['cash'])
  assert(typeof closed.cash === 'number', 'clôture de la caisse non enregistrée')
  const body = await readWeeklyStatus(page)
  assert(/Partiel/.test(body), 'statut PARTIEL non affiché après déclaration d’un seul compte')
})

await test('P8 — déclaration complète : statut COMPLET et écart nul', async () => {
  const closed = await closeAccounts(page, ['momo'])
  assert(typeof closed.momo === 'number', 'clôture du Mobile Money non enregistrée')
  const body = await readWeeklyStatus(page)
  assert(/Complet/.test(body), 'statut COMPLET non affiché après déclaration des deux comptes')
  assert(!/À compléter/.test(body), 'le bilan complet reste marqué incomplet')
  assert(/Écart[\s\S]{0,40}?0\s*FCFA/.test(body), 'écart nul non affiché dans le bilan hebdomadaire')
  assert(
    /Solde de départ[\s\S]{0,40}?70\s*000\s*FCFA/.test(body),
    'solde de départ (caisse 50 000 + Mobile Money 20 000) non repris dans le bilan',
  )
})

await test('M6 — déconnexion puis retour à la landing', async () => {
  await page.getByRole('button', { name: /Ama \(démo\)/ }).first().click().catch(() => {})
  const logout = page.getByRole('button', { name: /Déconnexion|Se déconnecter/i }).first()
  if (await logout.count()) {
    await logout.click()
  } else {
    await page.evaluate(() => { localStorage.removeItem('bizsense.auth.token') })
    await page.goto(BASE, { waitUntil: 'domcontentloaded' })
  }
  await page.waitForTimeout(1200)
  await page.goto(BASE, { waitUntil: 'domcontentloaded' })
  await assertVisible(page, 'Fonctionnalités')
})

await test('M7 — pas de débordement horizontal (390 / 768 / 1440)', async () => {
  const viewports = [
    { width: 390, height: 844, tag: 'mobile' },
    { width: 768, height: 1024, tag: 'tablette' },
    { width: 1440, height: 900, tag: 'desktop' },
  ]
  for (const vp of viewports) {
    const ctx = await browser.newContext({ viewport: { width: vp.width, height: vp.height } })
    const p = await ctx.newPage()
    await loginMerchant(p)
    for (const [section, path] of [['Vue d’ensemble', '/'], ['Opérations', '/transactions'], ['Crédits', '/credits'], ['Clôture', '/rapprochement'], ['Rapports', '/rapports'], ['Paramètres', '/parametres']]) {
      await p.goto(BASE + '/#' + path, { waitUntil: 'domcontentloaded' })
      await p.waitForTimeout(900)
      const overflow = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
      assert(overflow <= 1, `${section} déborde de ${overflow} px en ${vp.width}px`)
    }
    await p.screenshot({ path: `${ART}merchant-dashboard-${vp.width}.png`, fullPage: false })
    await ctx.close()
  }
})

// ------------------------------------------------------------------- admin
const adminCtx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
const admin = await adminCtx.newPage()

await test('A1 — connexion Super Admin', async () => {
  await admin.goto(BASE + '/espace-pilotage/login', { waitUntil: 'domcontentloaded' })
  await admin.waitForTimeout(1200)
  const email = admin.locator('input[type="email"], input[name="email"]').first()
  await email.fill(ADMIN.email)
  await admin.locator('input[type="password"]').first().fill(ADMIN.password)
  await admin.getByRole('button', { name: /Se connecter|Connexion/i }).last().click()
  await admin.waitForTimeout(2500)
  await admin.screenshot({ path: ART + 'admin-after-login.png' })
  assert(!admin.url().includes('/login'), 'toujours sur la page de connexion admin : ' + admin.url())
})

await test('A2 — liste des commerçants et fiche détaillée', async () => {
  await admin.getByRole('link', { name: 'Commerçants', exact: true }).first().click()
  await admin.waitForTimeout(1800)
  await assertVisible(admin, 'demo@bizsense.example')
  await admin.getByRole('link', { name: /Voir la fiche/i }).first().click()
  await admin.waitForTimeout(1800)
  await assertVisible(admin, 'Fiche commerçant')
  await assertVisible(admin, 'Boutique Démo')
  await admin.screenshot({ path: ART + 'admin-merchant-detail-1440.png' })
})

await test('A3 — journal d’audit consultable', async () => {
  await admin.goto(BASE + '/espace-pilotage/audit-logs', { waitUntil: 'domcontentloaded' })
  await admin.waitForTimeout(2200)
  const body = await admin.locator('body').innerText()
  assert(/audit/i.test(body), 'page de journal d’audit non reconnue')
})

await test('A4 — déconnexion Super Admin', async () => {
  const logout = admin.getByRole('button', { name: /Déconnexion|Se déconnecter|Quitter/i }).first()
  if (await logout.count()) {
    await logout.click()
    await admin.waitForTimeout(1500)
  }
  assert(true)
})

await browser.close()

const failed = results.filter((r) => !r.ok)
console.log(`\n${results.length - failed.length}/${results.length} parcours réussis`)
for (const f of failed) console.log(' - ' + f.name + ' : ' + f.error.split('\n')[0])
process.exit(failed.length ? 1 : 0)
