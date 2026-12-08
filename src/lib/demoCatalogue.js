/**
 * Mutations locales du catalogue en mode démonstration.
 *
 * En démo, aucun appel API n'est fait : créer, modifier, désactiver un
 * produit ou gérer une catégorie modifie uniquement l'état local, exactement
 * comme le reducer principal modifie les transactions de démonstration.
 * Retourne le nouvel état, ou null si l'action ne concerne pas le catalogue.
 */
export function applyDemoCatalogueAction(state, action) {
  switch (action.type) {
    case 'demo-add-product':
      return { ...state, products: [action.payload, ...(state.products || [])] }
    case 'demo-update-product':
      return {
        ...state,
        products: (state.products || []).map((product) =>
          product.id === action.payload.id ? { ...product, ...action.payload.patch } : product,
        ),
      }
    case 'demo-add-category':
      return { ...state, categories: [...(state.categories || []), action.payload] }
    case 'demo-rename-category':
      return {
        ...state,
        categories: (state.categories || []).map((category) =>
          category.id === action.payload.id ? { ...category, name: action.payload.name } : category,
        ),
      }
    case 'demo-delete-category':
      return {
        ...state,
        categories: (state.categories || []).filter((category) => category.id !== action.payload.id),
        products: (state.products || []).map((product) =>
          product.categoryId === action.payload.id ? { ...product, categoryId: null } : product,
        ),
      }
    default:
      return null
  }
}
