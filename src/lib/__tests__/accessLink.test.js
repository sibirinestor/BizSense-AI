import test from 'node:test'
import assert from 'node:assert/strict'
import {
  clearAccessFragment,
  hasAccessFragment,
  isDefinitiveAccessFailure,
  readAccessToken,
} from '../accessLink.js'

function makeWindow({ hash = '', pathname = '/', search = '' } = {}) {
  const state = { calls: [] }
  const win = {
    location: { hash, pathname, search },
    history: {
      replaceState(...args) {
        state.calls.push(args)
        const url = args[2]
        if (url.includes('#')) win.location.hash = url.slice(url.indexOf('#'))
        else win.location.hash = ''
      },
    },
    state,
  }
  return win
}

test('lit le jeton du fragment #acces=', () => {
  const win = makeWindow({ hash: '#acces=jeton-abc_123', pathname: '/', search: '' })
  assert.equal(readAccessToken(win), 'jeton-abc_123')
  assert.equal(hasAccessFragment(win), true)
})

test('décode un jeton encodé et ignore un fragment vide ou étranger', () => {
  assert.equal(readAccessToken(makeWindow({ hash: '#acces=a%20b' })), 'a b')
  assert.equal(readAccessToken(makeWindow({ hash: '#acces=' })), '')
  assert.equal(readAccessToken(makeWindow({ hash: '#connexion' })), '')
  assert.equal(readAccessToken(makeWindow({ hash: '' })), '')
  assert.equal(hasAccessFragment(makeWindow({ hash: '#connexion' })), false)
})

test('un jeton mal encodé ne fait jamais planter la lecture', () => {
  assert.equal(readAccessToken(makeWindow({ hash: '#acces=%E0%A4%A' })), '')
})

test('le nettoyage retire le fragment et préserve le chemin et la requête', () => {
  const win = makeWindow({
    hash: '#acces=secret',
    pathname: '/connexion',
    search: '?utm=x',
  })
  assert.equal(clearAccessFragment(win), true)
  assert.equal(win.state.calls.length, 1)
  assert.equal(win.state.calls[0][2], '/connexion?utm=x')
  // Le jeton n'apparaît plus dans l'URL.
  assert.equal(hasAccessFragment(win), false)
  assert.equal(readAccessToken(win), '')
})

test('le nettoyage peut conserver la vue de connexion', () => {
  const win = makeWindow({ hash: '#acces=secret', pathname: '/', search: '' })
  assert.equal(clearAccessFragment(win, 'connexion'), true)
  assert.equal(win.location.hash, '#connexion')
  assert.equal(hasAccessFragment(win), false)
})

test('le nettoyage est sans effet quand aucun lien n’est présent', () => {
  const win = makeWindow({ hash: '#connexion' })
  assert.equal(clearAccessFragment(win), false)
  assert.equal(win.state.calls.length, 0)
})

test('un historique indisponible laisse le fragment en place sans lever', () => {
  const win = makeWindow({ hash: '#acces=secret' })
  win.history.replaceState = () => {
    throw new Error('SecurityError')
  }
  assert.equal(clearAccessFragment(win), false)
  assert.equal(readAccessToken(win), 'secret')
})

test('seules les réponses 4xx (hors 429) font oublier le jeton', () => {
  assert.equal(isDefinitiveAccessFailure(400), true)
  assert.equal(isDefinitiveAccessFailure(404), true)
  assert.equal(isDefinitiveAccessFailure(410), true)
  // Limiteur : nouvelle tentative légitime.
  assert.equal(isDefinitiveAccessFailure(429), false)
  // Erreurs passagères : le lien est conservé pour réessayer.
  assert.equal(isDefinitiveAccessFailure(500), false)
  assert.equal(isDefinitiveAccessFailure(503), false)
  assert.equal(isDefinitiveAccessFailure(0), false)
  assert.equal(isDefinitiveAccessFailure(undefined), false)
})

test('hors navigateur (SSR), rien n’est lu ni nettoyé', () => {
  assert.equal(readAccessToken(null), '')
  assert.equal(hasAccessFragment(null), false)
  assert.equal(clearAccessFragment(null), false)
  assert.equal(hasAccessFragment({}), false)
})
