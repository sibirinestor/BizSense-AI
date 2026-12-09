import test from 'node:test'
import assert from 'node:assert/strict'

import { applyDemoCatalogueAction } from '../demoCatalogue.js'
import { seedCategories, seedProducts } from '../../data/demo.js'

test('démo : les produits d’exemple pointent vers des catégories existantes', () => {
  const categoryIds = new Set(seedCategories.map((category) => category.id))
  assert.ok(seedProducts.length >= 6)
  for (const product of seedProducts) {
    assert.ok(product.name)
    assert.ok(product.unit)
    assert.ok(product.categoryId === null || categoryIds.has(product.categoryId))
    assert.equal(typeof product.isActive, 'boolean')
  }
})

test('démo : ajout, modification, désactivation de produit et catégories', () => {
  const base = { products: seedProducts, categories: seedCategories }

  const added = applyDemoCatalogueAction(base, {
    type: 'demo-add-product',
    payload: {
      id: 'prod-test',
      name: 'Produit démo',
      categoryId: 'cat-epicerie',
      unit: 'pièce',
      purchasePrice: 100,
      salePrice: 150,
      imageUrl: null,
      trackStock: false,
      quantity: 0,
      isActive: true,
    },
  })
  assert.equal(added.products[0].id, 'prod-test')
  assert.equal(added.products.length, seedProducts.length + 1)

  const updated = applyDemoCatalogueAction(added, {
    type: 'demo-update-product',
    payload: { id: 'prod-test', patch: { salePrice: 200, isActive: false } },
  })
  const product = updated.products.find((item) => item.id === 'prod-test')
  assert.equal(product.salePrice, 200)
  assert.equal(product.isActive, false)

  const renamed = applyDemoCatalogueAction(updated, {
    type: 'demo-rename-category',
    payload: { id: 'cat-epicerie', name: 'Épicerie fine' },
  })
  assert.equal(renamed.categories.find((c) => c.id === 'cat-epicerie').name, 'Épicerie fine')

  const deleted = applyDemoCatalogueAction(renamed, {
    type: 'demo-delete-category',
    payload: { id: 'cat-epicerie' },
  })
  assert.ok(!deleted.categories.some((c) => c.id === 'cat-epicerie'))
  assert.equal(deleted.products.find((p) => p.id === 'prod-test').categoryId, null)
  assert.equal(deleted.products.find((p) => p.id === 'prod-riz').categoryId, null)
})
