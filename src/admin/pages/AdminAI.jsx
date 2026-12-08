import { useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { AdminBreakdown, AdminPanelState, AdminStatCard } from '../components/index.js'
import { AdminPeriodFilter } from '../components/AdminPeriodFilter.jsx'
import { useAdminResource } from '../hooks/useAdminResource.js'
import { operationsErrorMessage } from '../lib/adminOperations.js'

const GLOBAL_FEATURE = '__all__'

const FEATURE_LABELS = Object.freeze({
  analyze_financial_snapshot: 'Analyse financière',
  understand_message: 'Compréhension des messages',
  extract_sale: 'Extraction de vente',
  transcribe_audio: 'Transcription audio',
  [GLOBAL_FEATURE]: 'Plafond global de l’application',
})

function featureLabel(feature) {
  return FEATURE_LABELS[feature] || feature
}

function formatLimit(value) {
  if (value === null || value === undefined) return 'Illimité'
  return formatNumber(value)
}

function formatDay(value) {
  if (!value) return '·'
  return String(value).slice(0, 10)
}

function measurementLine(label, values) {
  if (!values) return null
  return `${label} : déclarés ${formatNumber(values.reported || 0)}, estimés ${formatNumber(values.estimated || 0)}, indisponibles ${formatNumber(values.unavailable || 0)}`
}

export default function AdminAI() {
  const { api, hasPermission } = useAdminAuth()
  const canWriteQuota = hasPermission('admin:settings:write')
  const [days, setDays] = useState(30)
  const resource = useAdminResource(
    (signal) => api.aiAnalytics({ days }, { signal }),
    { deps: [days] },
  )
  const usageResource = useAdminResource(
    (signal) => api.aiUsage({ days }, { signal }),
    { deps: [days] },
  )
  const quotaResource = useAdminResource(
    (signal) => api.aiQuotas({ days }, { signal }),
    { deps: [days] },
  )
  const budgetResource = useAdminResource(
    (signal) => api.aiBudgets({ signal }),
    { deps: [] },
  )
  const [quotaForm, setQuotaForm] = useState({ merchantId: '', feature: GLOBAL_FEATURE, limit: '' })
  const [quotaBusy, setQuotaBusy] = useState(false)
  const [quotaError, setQuotaError] = useState(null)
  const [budgetBusy, setBudgetBusy] = useState(false)
  const [budgetError, setBudgetError] = useState(null)
  const [budgetForm, setBudgetForm] = useState({ scopeType: 'global', merchantId: '', feature: '', limit: '', currency: 'USD', warning: '70', critical: '90', block: true })

  const data = resource.data
  const usage = usageResource.data
  const quotaData = quotaResource.data
  const quotas = quotaData?.quotas || []
  const budgets = budgetResource.data?.budgets || []
  const quotaAlerts = quotaData?.alerts || []
  const timeouts = quotaData?.timeouts || {}
  const period = quotas[0] || null
  const globalCap = quotas.find((item) => item.feature === GLOBAL_FEATURE && !item.merchant_id)
  const total = Object.values(data?.by_status || {}).reduce((sum, value) => sum + value, 0)
  const errors = (data?.by_status?.failed || 0) + (data?.by_status?.error || 0)
  const estimatedCost = usage?.cost?.estimated
  const costLabel = estimatedCost === null || estimatedCost === undefined
    ? 'Non calculable'
    : `${estimatedCost} ${usage.cost.currency || ''}`.trim()
  const actualCost = usage?.cost?.actual
  const actualCostLabel = actualCost === null || actualCost === undefined
    ? 'Non facturé'
    : `${actualCost} ${usage.cost.currency || ''}`.trim()
  const averageLatency = usage?.latency_ms?.average
  const uncertainCalls = usage?.counts?.uncertain ?? usage?.by_status?.unknown_after_call ?? 0
  const timeoutFeatures = Object.keys(timeouts)
  const featureOptions = [GLOBAL_FEATURE, ...timeoutFeatures.filter((feature) => feature !== GLOBAL_FEATURE)]

  async function saveQuota(event) {
    event.preventDefault()
    setQuotaBusy(true)
    setQuotaError(null)
    try {
      const rawLimit = String(quotaForm.limit || '').trim()
      const limit = rawLimit === '' ? null : Number(rawLimit)
      await api.updateAiQuota({
        merchantId: quotaForm.merchantId.trim() || null,
        feature: quotaForm.feature,
        limit,
      })
      quotaResource.reload()
    } catch (error) {
      setQuotaError(operationsErrorMessage(error, 'Le plafond n’a pas pu être enregistré.'))
    } finally {
      setQuotaBusy(false)
    }
  }

  async function saveBudget(event) {
    event.preventDefault()
    setBudgetBusy(true)
    setBudgetError(null)
    try {
      const rawLimit = String(budgetForm.limit || '').trim()
      await api.updateAiBudget({
        scope_type: budgetForm.scopeType,
        merchant_id: budgetForm.merchantId.trim() || null,
        feature: budgetForm.feature.trim() || null,
        limit_amount: rawLimit === '' ? null : Number(rawLimit),
        currency: budgetForm.currency.trim() || 'USD',
        warning_threshold_percent: Number(budgetForm.warning || 70),
        critical_threshold_percent: Number(budgetForm.critical || 90),
        block_on_exceed: Boolean(budgetForm.block),
      })
      budgetResource.reload()
    } catch (error) {
      setBudgetError(operationsErrorMessage(error, 'Le budget n’a pas pu être enregistré.'))
    } finally {
      setBudgetBusy(false)
    }
  }

  return (
    <div className="admin-page admin-ai">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Pilotage · Intelligence artificielle</p>
          <h1 className="admin-page__title">Supervision IA</h1>
          <p className="admin-page__sub">
            Statistiques calculées à partir des analyses et des appels enregistrés. Aucun fournisseur n’est modifiable ici.
          </p>
        </div>
        <button type="button" className="admin-btn admin-btn--ghost" onClick={resource.reload} disabled={resource.status === 'loading' || resource.status === 'refreshing'}>
          <Icon name="reconcile" size={16} />
          Actualiser
        </button>
      </header>

      <AdminPeriodFilter days={days} onChange={setDays} />

      {resource.status === 'loading' ? (
        <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" />
      ) : resource.status === 'error' ? (
        <AdminPanelState title="Supervision IA" message={operationsErrorMessage(resource.error, 'Les statistiques IA n’ont pas pu être chargées.')} tone="danger" actionLabel="Réessayer" onAction={resource.reload} />
      ) : (
        <>
          <section className="admin-grid admin-grid--kpi" aria-label="Indicateurs IA">
            <AdminStatCard label="Analyses" value={formatNumber(total)} icon="sparkle" />
            <AdminStatCard label="Réussites" value={formatNumber(data.by_status.completed || 0)} icon="check" />
            <AdminStatCard label="Erreurs" value={formatNumber(errors)} icon="close" />
            <AdminStatCard label="Durée moyenne" value={data.average_duration_seconds === null ? 'Non disponible' : `${data.average_duration_seconds} s`} icon="reports" />
          </section>

          <div className="admin-grid">
            <section className="admin-card" aria-label="Statuts">
              <header className="admin-card__head"><h2>Statuts</h2></header>
              <ul className="admin-breakdown">
                {Object.entries(data.by_status || {}).map(([status, count]) => (
                  <li key={status} className="admin-breakdown__row">
                    <div className="admin-breakdown__head">
                      <span className="admin-breakdown__label">{status}</span>
                      <span className="admin-breakdown__value">{formatNumber(count)}</span>
                    </div>
                  </li>
                ))}
                {total === 0 ? <li className="admin-empty">Aucune analyse sur la période.</li> : null}
              </ul>
            </section>
            <section className="admin-card" aria-label="Fournisseurs">
              <header className="admin-card__head"><h2>Fournisseurs</h2></header>
              <ul className="admin-breakdown">
                {Object.entries(data.by_provider || {}).map(([provider, count]) => (
                  <li key={provider} className="admin-breakdown__row">
                    <div className="admin-breakdown__head">
                      <span className="admin-breakdown__label">{provider}</span>
                      <span className="admin-breakdown__value">{formatNumber(count)}</span>
                    </div>
                  </li>
                ))}
                {Object.keys(data.by_provider || {}).length === 0 ? <li className="admin-empty">Aucun fournisseur enregistré.</li> : null}
              </ul>
            </section>
          </div>

          {usage ? (
            <>
              <section className="admin-card" aria-label="Consommation IA">
                <header className="admin-card__head"><h2>Consommation IA</h2></header>
                <div className="admin-grid admin-grid--kpi" aria-label="Indicateurs de consommation IA">
                  <AdminStatCard label="Appels tracés" value={formatNumber(usage.counts?.total || 0)} icon="sparkle" />
                  <AdminStatCard label="Jetons" value={formatNumber(usage.tokens?.total || 0)} icon="reports" />
                  <AdminStatCard label="Coût estimé" value={costLabel} icon="check" />
                  <AdminStatCard label="Coût réel" value={actualCostLabel} icon="check" />
                  <AdminStatCard label="Appels incertains" value={formatNumber(uncertainCalls)} icon="close" />
                  <AdminStatCard
                    label="Latence moyenne"
                    value={averageLatency === null || averageLatency === undefined ? 'Non disponible' : `${averageLatency} ms`}
                    icon="reports"
                  />
                </div>
                <p className="admin-hint">
                  {measurementLine('Mesure des jetons', usage.measurements?.tokens) || 'Mesure des jetons indisponible.'}
                  {' · '}
                  {measurementLine('Nature du coût', usage.measurements?.cost) || 'Nature du coût indisponible.'}
                </p>
                {uncertainCalls > 0 ? (
                  <p className="admin-hint">
                    Appels incertains (délai dépassé, issue inconnue) : {formatNumber(uncertainCalls)}.
                    {' '}Détail par statut : {formatNumber(usage.by_status?.unknown_after_call || 0)} en attente de résultat.
                  </p>
                ) : null}
              </section>
              <div className="admin-grid">
                <AdminBreakdown
                  title="Appels par fonctionnalité"
                  items={(usage.by_feature || []).map((item) => ({
                    name: item.feature,
                    label: featureLabel(item.feature),
                    value: item.calls,
                  }))}
                />
                <AdminBreakdown
                  title="Appels par modèle"
                  items={(usage.by_provider_model || []).map((item) => ({
                    name: `${item.provider}:${item.model}`,
                    label: `${item.provider} · ${item.model}`,
                    value: item.calls,
                  }))}
                />
              </div>
              <p className="admin-hint">{usage.note}</p>
            </>
          ) : usageResource.status === 'error' ? (
            <p className="admin-hint">Consommation IA indisponible : {operationsErrorMessage(usageResource.error, 'Les usages IA n’ont pas pu être chargés.')}</p>
          ) : null}

          <section className="admin-card" aria-label="Quotas IA">
            <header className="admin-card__head"><h2>Quotas et délais</h2></header>
            <p className="admin-hint">
              Période : {formatDay(period?.period_start)} → {formatDay(period?.period_end)} ({period?.period_timezone || 'UTC'}).
            </p>
            <p className="admin-hint">
              Plafond global de l’application : {globalCap ? `${formatLimit(globalCap.limit)} appels, ${formatNumber(globalCap.used || 0)} utilisés, ${formatLimit(globalCap.remaining)} restants (${globalCap.status})` : 'non configuré (illimité)'}.
            </p>
            {quotas.length > 0 ? (
              <ul className="admin-breakdown">
                {quotas.map((quota) => (
                  <li key={`${quota.merchant_id || 'global'}:${quota.feature}`} className="admin-breakdown__row">
                    <div className="admin-breakdown__head">
                      <span className="admin-breakdown__label">
                        {featureLabel(quota.feature)}{quota.merchant_id ? ` · ${quota.merchant_id}` : ''}
                      </span>
                      <span className="admin-breakdown__value">
                        {formatLimit(quota.limit)} · {formatNumber(quota.used || 0)} utilisés · {formatLimit(quota.remaining)} restants · {quota.status}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="admin-empty">Aucun quota actif sur la période.</p>
            )}
            {quotaAlerts.length > 0 ? (
              <p className="admin-hint">
                Quotas dépassés : {quotaAlerts.map((alert) => `${alert.feature} (${alert.used}/${alert.limit})`).join(', ')}
              </p>
            ) : null}
            {timeoutFeatures.length > 0 ? (
              <p className="admin-hint">
                Délais appliqués : {timeoutFeatures.map((feature) => `${featureLabel(feature)} ${timeouts[feature]} s`).join(' · ')}.
              </p>
            ) : null}
            {quotaData?.note ? <p className="admin-hint">{quotaData.note}</p> : null}
            {quotaResource.status === 'error' ? (
              <p className="admin-hint">Quotas indisponibles : {operationsErrorMessage(quotaResource.error, 'Les quotas IA n’ont pas pu être chargés.')}</p>
            ) : null}

            {canWriteQuota ? (
              <form className="admin-filters" onSubmit={saveQuota}>
                <label className="admin-field">
                  <span className="admin-field__label">Fonctionnalité</span>
                  <select
                    className="admin-input admin-select"
                    value={quotaForm.feature}
                    onChange={(event) => setQuotaForm((current) => ({ ...current, feature: event.target.value }))}
                  >
                    {featureOptions.map((feature) => (
                      <option key={feature} value={feature}>{featureLabel(feature)}</option>
                    ))}
                  </select>
                </label>
                <label className="admin-field">
                  <span className="admin-field__label">Commerce (vide = plafond global)</span>
                  <input
                    className="admin-input"
                    value={quotaForm.merchantId}
                    onChange={(event) => setQuotaForm((current) => ({ ...current, merchantId: event.target.value }))}
                    placeholder="Identifiant du commerce"
                  />
                </label>
                <label className="admin-field">
                  <span className="admin-field__label">Limite (vide = illimité)</span>
                  <input
                    className="admin-input"
                    type="number"
                    min="0"
                    step="1"
                    value={quotaForm.limit}
                    onChange={(event) => setQuotaForm((current) => ({ ...current, limit: event.target.value }))}
                  />
                </label>
                <button type="submit" className="admin-btn admin-btn--primary" disabled={quotaBusy}>
                  Enregistrer le plafond
                </button>
                {quotaError ? <p className="admin-field__error" role="alert">{quotaError}</p> : null}
              </form>
            ) : null}
          </section>

          <section className="admin-card" aria-label="Budgets IA">
            <header className="admin-card__head"><h2>Budgets financiers IA</h2></header>
            {budgets.length > 0 ? (
              <ul className="admin-breakdown">
                {budgets.map((budget) => (
                  <li key={budget.id} className="admin-breakdown__row">
                    <div className="admin-breakdown__head">
                      <span className="admin-breakdown__label">
                        {budget.scope_type}{budget.merchant_id ? ` · ${budget.merchant_id}` : ''}{budget.feature ? ` · ${budget.feature}` : ''}
                      </span>
                      <span className="admin-breakdown__value">
                        {budget.limit_amount === null ? 'Illimité' : `${budget.consumed_amount} / ${budget.limit_amount} ${budget.currency}`} · {budget.status} · {budget.percent === null ? '·' : `${Math.round(budget.percent)} %`}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="admin-empty">Aucun budget configuré sur la période.</p>
            )}
            {budgetResource.status === 'error' ? (
              <p className="admin-hint">Budgets indisponibles : {operationsErrorMessage(budgetResource.error, 'Les budgets IA n’ont pas pu être chargés.')}</p>
            ) : null}

            {canWriteQuota ? (
              <form className="admin-filters" onSubmit={saveBudget}>
                <label className="admin-field">
                  <span className="admin-field__label">Périmètre</span>
                  <select
                    className="admin-input admin-select"
                    value={budgetForm.scopeType}
                    onChange={(event) => setBudgetForm((current) => ({ ...current, scopeType: event.target.value }))}
                  >
                    <option value="global">Global</option>
                    <option value="merchant">Commerce</option>
                    <option value="feature">Fonctionnalité</option>
                  </select>
                </label>
                {budgetForm.scopeType === 'merchant' ? (
                  <label className="admin-field">
                    <span className="admin-field__label">Commerce</span>
                    <input className="admin-input" value={budgetForm.merchantId} onChange={(event) => setBudgetForm((current) => ({ ...current, merchantId: event.target.value }))} />
                  </label>
                ) : null}
                {budgetForm.scopeType === 'feature' ? (
                  <label className="admin-field">
                    <span className="admin-field__label">Fonctionnalité</span>
                    <input className="admin-input" value={budgetForm.feature} onChange={(event) => setBudgetForm((current) => ({ ...current, feature: event.target.value }))} />
                  </label>
                ) : null}
                <label className="admin-field">
                  <span className="admin-field__label">Plafond (vide = aucun)</span>
                  <input className="admin-input" type="number" min="0" step="0.01" value={budgetForm.limit} onChange={(event) => setBudgetForm((current) => ({ ...current, limit: event.target.value }))} />
                </label>
                <label className="admin-field">
                  <span className="admin-field__label">Devise</span>
                  <input className="admin-input" value={budgetForm.currency} onChange={(event) => setBudgetForm((current) => ({ ...current, currency: event.target.value }))} />
                </label>
                <label className="admin-field">
                  <span className="admin-field__label">Seuil alerte %</span>
                  <input className="admin-input" type="number" min="1" max="100" value={budgetForm.warning} onChange={(event) => setBudgetForm((current) => ({ ...current, warning: event.target.value }))} />
                </label>
                <label className="admin-field">
                  <span className="admin-field__label">Seuil critique %</span>
                  <input className="admin-input" type="number" min="1" max="100" value={budgetForm.critical} onChange={(event) => setBudgetForm((current) => ({ ...current, critical: event.target.value }))} />
                </label>
                <label className="admin-field">
                  <span className="admin-field__label">Bloquer au dépassement</span>
                  <input type="checkbox" checked={budgetForm.block} onChange={(event) => setBudgetForm((current) => ({ ...current, block: event.target.checked }))} />
                </label>
                <button type="submit" className="admin-btn admin-btn--primary" disabled={budgetBusy}>
                  Enregistrer le budget
                </button>
                {budgetError ? <p className="admin-field__error" role="alert">{budgetError}</p> : null}
              </form>
            ) : null}
          </section>

          <p className="admin-hint">{data.note}</p>
        </>
      )}
    </div>
  )
}
