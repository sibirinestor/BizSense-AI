import test from 'node:test'
import assert from 'node:assert/strict'
import { ADMIN_TOKEN_KEY, createAdminApi } from '../api/adminApi.js'

function jsonResponse(data, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => (data === null ? '' : JSON.stringify(data)),
  }
}

test('client administrateur : base vide = même origine, jamais localhost', async () => {
  const values = new Map([[ADMIN_TOKEN_KEY, 'admin-token']])
  const storage = {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, String(value)),
    removeItem: (key) => values.delete(key),
  }
  let captured

  const admin = createAdminApi({
    baseUrl: '',
    storage,
    fetchImpl: async (url, options) => {
      captured = { url, options }
      return jsonResponse({})
    },
  })

  await admin.me()

  assert.equal(captured.url, '/api/admin/auth/me')
  assert.equal(captured.url.startsWith('http://127.0.0.1:8000'), false)
  assert.equal(captured.options.headers.get('Authorization'), 'Bearer admin-token')
})
