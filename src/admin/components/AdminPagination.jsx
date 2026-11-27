import { Icon } from '../../components/Icon.jsx'
import { formatNumber } from '../../lib/format.js'

const PAGE_SIZES = [25, 50, 100]

export function AdminPagination({ pagination, onPageChange, onPageSizeChange, disabled = false, label = 'résultats' }) {
  if (!pagination) return null
  const { page, page_size, total, pages } = pagination

  return (
    <nav className="admin-pagination" aria-label={`Pagination des ${label}`}>
      <span className="admin-pagination__info">
        {formatNumber(total)} résultat(s) · page {formatNumber(page)} / {formatNumber(pages)}
      </span>
      <label className="admin-pagination__size">
        <span>Par page</span>
        <select
          value={page_size}
          onChange={(event) => onPageSizeChange(Number(event.target.value))}
          disabled={disabled}
          aria-label={`Nombre de ${label} par page`}
        >
          {PAGE_SIZES.map((size) => (
            <option key={size} value={size}>{size}</option>
          ))}
        </select>
      </label>
      <div className="admin-pagination__actions">
        <button
          type="button"
          className="admin-btn admin-btn--ghost"
          onClick={() => onPageChange(page - 1)}
          disabled={disabled || page <= 1}
          aria-label="Page précédente"
        >
          <Icon name="chevronLeft" size={15} />
          <span>Précédent</span>
        </button>
        <button
          type="button"
          className="admin-btn admin-btn--ghost"
          onClick={() => onPageChange(page + 1)}
          disabled={disabled || page >= pages}
          aria-label="Page suivante"
        >
          <span>Suivant</span>
          <Icon name="chevronRight" size={15} />
        </button>
      </div>
    </nav>
  )
}
