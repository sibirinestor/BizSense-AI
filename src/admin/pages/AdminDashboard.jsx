import { useCallback, useMemo, useState } from 'react'
import { Icon } from '../../components/Icon.jsx'
import { useAdminAuth } from '../auth/useAdminAuth.js'
import { useAdminResource } from '../hooks/useAdminResource.js'
import {
  AdminStatCard,
  AdminBarChart,
  AdminBreakdown,
  AdminPanelState,
  AdminServiceList,
  AdminAuditEvents,
  AdminWhatsAppStatus,
} from '../components/index.js'
import { hasPermission } from '../lib/adminPermissions.js'
import {
  dashboardErrorMessage,
  normalizeDashboardPayload,
  TRANSACTION_TYPE_LABELS,
} from '../lib/adminDashboard.js'
import { formatNumber } from '../../lib/format.js'
import { AdminPeriodFilter } from '../components/AdminPeriodFilter.jsx'

function DashboardSkeleton() {
  return (
    <section className="admin-dashboard-skeleton" aria-busy="true">
      <span className="sr-only">Chargement du tableau de bord…</span>
      {[1, 2, 3, 4, 5, 6, 7, 8].map((index) => (
        <div key={index} className="admin-skeleton admin-skeleton--kpi" />
      ))}
      {[1, 2, 3, 4, 5, 6].map((index) => (
        <div key={index} className="admin-skeleton admin-skeleton--panel" />
      ))}
    </section>
  )
}

export default function AdminDashboard() {
  const { api, permissions } = useAdminAuth()
  const [overviewDays, setOverviewDays] = useState(30)
  const overview = useAdminResource((signal) => api.superadminOverview({ days: overviewDays }, { signal }), { deps: [overviewDays], enabled: hasPermission(permissions, 'admin:dashboard:read') })

  const dashboard = useAdminResource((signal) =>
    api.dashboard({ signal }).then(normalizeDashboardPayload),
  )
  const integrations = useAdminResource(
    (signal) => api.integrations({ signal }),
    { enabled: hasPermission(permissions, 'admin:integration:read') },
  )
  const whatsapp = useAdminResource(
    (signal) => api.whatsappStatus({ signal }),
    { enabled: hasPermission(permissions, 'admin:whatsapp:read') },
  )
  const audit = useAdminResource(
    (signal) => api.auditLogs({ page: 1, pageSize: 8 }, { signal }),
    { enabled: hasPermission(permissions, 'admin:audit:read') },
  )

  const reloadAll = useCallback(() => {
    overview.reload()
    dashboard.reload()
    integrations.reload()
    whatsapp.reload()
    audit.reload()
  }, [dashboard.reload, integrations.reload, whatsapp.reload, audit.reload, overview.reload])

  const refreshing = [dashboard, integrations, whatsapp, audit].some((r) => r.status === 'refreshing')

  const data = dashboard.data
  const totals = data?.totals
  const series = data?.series

  const typeRows = useMemo(() => {
    if (!series?.transactions_by_type?.length) return []
    // Le backend normalise déjà les lignes en { name, value, label }.
    return [...series.transactions_by_type]
      .sort((a, b) => (b.value || 0) - (a.value || 0))
      .slice(0, 5)
      .map((row) => ({
        name: row.name,
        value: row.value,
        label: row.label || TRANSACTION_TYPE_LABELS[row.name] || row.name,
      }))
  }, [series?.transactions_by_type])

  const channelRows = useMemo(() => {
    if (!series?.channels?.length) return []
    return series.channels.map((row) => ({ name: row.name, value: row.value }))
  }, [series?.channels])

  const statusRows = useMemo(() => {
    const labels = { active: 'Actif', suspended: 'Suspendu', pending: 'En attente' }
    return (series?.users_by_status || []).map((row) => ({
      ...row,
      label: labels[row.name] || row.name,
    }))
  }, [series?.users_by_status])

  return (
    <div className="admin-page admin-dashboard">
      <header className="admin-page__head">
        <div>
          <p className="admin-eyebrow">Vue générale · Plateforme</p>
          <h1 className="admin-page__title">Tableau de bord métier</h1>
          <p className="admin-page__sub">
            Supervision de BizSense AI : identifiants, tendances et signaux opérationnels.
          </p>
        </div>
        <div className="admin-dashboard__actions">
          {dashboard.updatedAt ? (
            <span className="admin-dashboard__updated">
              Actualisé{' '}
              {dashboard.updatedAt.toLocaleTimeString('fr-FR', {
                hour: '2-digit',
                minute: '2-digit',
              })}
            </span>
          ) : null}
          <button
            type="button"
            className="admin-btn admin-btn--ghost"
            onClick={reloadAll}
            disabled={refreshing || dashboard.status === 'loading'}
            aria-busy={refreshing || undefined}
          >
            <Icon name="reconcile" size={16} />
            Actualiser
          </button>
        </div>
      </header>

      {dashboard.status === 'loading' ? (
        <DashboardSkeleton />
      ) : dashboard.status === 'error' ? (
        <AdminPanelState
          title="Données du tableau de bord"
          message={dashboardErrorMessage(dashboard.error)}
          tone="danger"
          actionLabel="Réessayer"
          onAction={reloadAll}
        />
      ) : data ? (
        <>
          <section className="admin-grid admin-grid--kpi" aria-label="Indicateurs clés">
            <AdminStatCard
              label="Commerçants"
              value={totals.merchants}
              foot={`${formatNumber(totals.active_accounts)} actifs · ${formatNumber(totals.suspended_accounts)} suspendus`}
              icon="users"
            />
            <AdminStatCard
              label="Transactions suivies"
              value={totals.transactions}
              foot={`${formatNumber(totals.new_today)} aujourd’hui · ${formatNumber(totals.new_this_week)} cette semaine`}
              icon="transactions"
            />
            <AdminStatCard
              label="Commerces"
              value={totals.businesses}
              icon="store"
            />
            <AdminStatCard
              label="Conversations WhatsApp"
              value={totals.conversations}
              icon="whatsapp"
            />
          </section>

          <section className="admin-grid admin-grid--kpi admin-grid--kpi-secondary" aria-label="Signaux opérationnels">
            <AdminStatCard
              label="Nouveaux aujourd’hui"
              value={totals.new_today}
              icon="overview"
            />
            <AdminStatCard
              label="Clôtures incomplètes"
              value={totals.incomplete_closes}
              icon="reconcile"
            />
            <AdminStatCard
              label="Erreurs récentes (24 h)"
              value={totals.recent_errors}
              tone={totals.recent_errors > 0 ? 'danger' : 'ok'}
              icon="shield"
            />
            <AdminStatCard
              label="Clôtures suivies"
              value={totals.closes}
              icon="calendar"
            />
          </section>

          <section className="admin-grid">
            <AdminBarChart title="Inscriptions (7 derniers jours)" series={series?.registrations_7d || []} />
            <AdminBarChart title="Transactions (7 derniers jours)" series={series?.activity_7d || []} />
          </section>

          <section className="admin-grid">
            <AdminBreakdown
              title="Transactions par type"
              items={typeRows}
              empty="Aucune transaction répertoriée pendant la période."
            />
            <AdminBreakdown
              title="Origine des transactions"
              items={channelRows}
              empty="Aucune transaction répertoriée pendant la période."
            />
            <AdminBreakdown
              title="Commerçants par statut"
              items={statusRows}
              empty="Aucun commerçant répertorié."
            />
          </section>

          {hasPermission(permissions, 'admin:dashboard:read') ? (
            <section className="admin-card" aria-label="Vue d’ensemble Super Admin">
              <header className="admin-card__head">
                <h2>Vue d’ensemble (période)</h2>
                <span className="admin-meta">Source backend · aucun chiffre simulé</span>
              </header>
              <div className="admin-filters">
                <AdminPeriodFilter days={overviewDays} onChange={setOverviewDays} />
                {hasPermission(permissions, 'admin:report:read') ? (
                  <button type="button" className="admin-btn admin-btn--ghost" onClick={() => api.downloadSuperadminReport(overviewDays)}>
                    <Icon name="download" size={15} /> Export CSV agrégats
                  </button>
                ) : null}
              </div>
              {overview.status === 'loading' ? <div className="admin-skeleton admin-skeleton--panel" aria-busy="true" /> : overview.status === 'error' ? (
                <AdminPanelState title="Vue d’ensemble" message={overview.error?.message || 'Vue d’ensemble indisponible.'} tone="danger" actionLabel="Réessayer" onAction={overview.reload} />
              ) : overview.data ? (
                <>
                  <dl className="admin-kv admin-kv--compact">
                    <div><dt>Transactions (période)</dt><dd>{formatNumber(overview.data.totals?.transactions_period || 0)}</dd></div>
                    <div><dt>Volume confirmé (période)</dt><dd>{formatNumber(overview.data.totals?.transaction_volume_period || 0)} XOF</dd></div>
                    <div><dt>Nouveaux commerçants</dt><dd>{formatNumber(overview.data.totals?.new_merchants_period || 0)}</dd></div>
                    <div><dt>Commerçants actifs (période)</dt><dd>{formatNumber(overview.data.totals?.active_merchants_period || 0)}</dd></div>
                    <div><dt>Plans actifs</dt><dd>{formatNumber(overview.data.totals?.subscription_plans_active || 0)}</dd></div>
                  </dl>
                  {(overview.data.alerts || []).length ? (
                    <ul className="admin-permission-list">
                      {overview.data.alerts.slice(0, 6).map((a, i) => (
                        <li key={i}><span>{a.title}</span><span className="admin-meta">{a.level} · {a.count ?? ''}</span></li>
                      ))}
                    </ul>
                  ) : <p className="admin-hint">Aucune alerte dérivée des signaux récents.</p>}
                  <p className="admin-hint">Facturation : {overview.data.billing?.status || 'not_configured'} — {overview.data.billing?.message}</p>
                </>
              ) : null}
            </section>
          ) : null}

          {whatsapp.status === 'loading' ? (
            <AdminSkeletonSection label="Supervision WhatsApp" />
          ) : whatsapp.status === 'error' ? (
            <AdminPanelState
              title="Supervision WhatsApp"
              message={dashboardErrorMessage(whatsapp.error)}
              tone="danger"
            />
          ) : (
            <AdminWhatsAppStatus data={whatsapp.data} refreshAction={whatsapp.reload} />
          )}

          {integrations.status === 'loading' ? (
            <AdminSkeletonSection label="État des services" />
          ) : integrations.status === 'error' ? (
            <AdminPanelState
              title="État des services"
              message={dashboardErrorMessage(integrations.error)}
              tone="danger"
            />
          ) : (
            <AdminServiceList
              title="État des services"
              services={integrations.data?.services || []}
              refreshAction={integrations.reload}
            />
          )}

          {audit.status === 'loading' ? (
            <AdminSkeletonSection label="Événements de sécurité" />
          ) : audit.status === 'error' ? (
            <AdminPanelState
              title="Événements de sécurité"
              message={dashboardErrorMessage(audit.error)}
              tone="danger"
            />
          ) : (
            <AdminAuditEvents
              title="Événements de sécurité"
              events={(audit.data?.items || []).map((event) => ({
                id: event.id,
                action: event.action,
                status: event.status || 'success',
                actor_role: event.actor_role,
                created_at: event.created_at,
              }))}
              total={audit.data?.pagination?.total ?? audit.data?.items?.length ?? 0}
              refreshAction={audit.reload}
            />
          )}
        </>
      ) : null}
    </div>
  )
}

function AdminSkeletonSection({ label }) {
  return (
    <section className="admin-skeleton" aria-busy="true" aria-label={label}>
      <span className="sr-only">Chargement de {label.toLowerCase()}…</span>
    </section>
  )
}
