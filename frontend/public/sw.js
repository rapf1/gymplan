/**
 * GymPlan — service worker (T-002 scaffold).
 *
 * Scope intentionally narrow (rule: never cache API or cross-origin traffic):
 *  - precache ONLY the static shell: "/", "/index.html", "/manifest.webmanifest", icons
 *  - never touch /v1/* (API) or any cross-origin request
 *  - navigation falls back to the cached shell when offline
 *
 * Cache version must be bumped when the shell list changes. Vite asset hashes are
 * NEVER hardcoded here: hashed JS/CSS arrive via runtime fetch and are cached
 * same-origin only, under a separate runtime cache.
 */
const SHELL_CACHE = 'gymplan-shell-v1'
const RUNTIME_CACHE = 'gymplan-runtime-v1'

const SHELL_ASSETS = [
  '/',
  '/index.html',
  '/manifest.webmanifest',
  '/icon-192.png',
  '/icon-512.png',
]

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) => cache.addAll(SHELL_ASSETS)),
  )
  self.skipWaiting()
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key !== SHELL_CACHE && key !== RUNTIME_CACHE)
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const { request } = event

  // Only plain GETs are cacheable, and only same-origin ones.
  if (request.method !== 'GET') return

  const url = new URL(request.url)
  if (url.origin !== self.location.origin) return // cross-origin: always network
  if (url.pathname === '/v1' || url.pathname.startsWith('/v1/')) return // API: never cached

  // Navigations: network first, fall back to the cached shell when offline.
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request).catch(() =>
        caches.match('/index.html').then((hit) => hit ?? Response.error()),
      ),
    )
    return
  }

  // Other same-origin static assets (including Vite's hashed bundles):
  // cache-first, then network, and store what we fetched.
  event.respondWith(
    caches.match(request).then((hit) => {
      if (hit) return hit
      return fetch(request).then((response) => {
        if (response.ok && response.type === 'basic') {
          const copy = response.clone()
          caches.open(RUNTIME_CACHE).then((cache) => cache.put(request, copy))
        }
        return response
      })
    }),
  )
})
