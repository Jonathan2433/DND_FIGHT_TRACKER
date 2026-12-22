/* ExalQuest — service worker (lot 5, PWA).
 *
 * IMPORTANT (incident header du 2026-12-20) : incrémenter
 * CACHE_VERSION à CHAQUE changement de fichier statique, en même
 * temps que la variable asset_v de templates/base.html (URLs des
 * CSS/JS globaux versionnées par ?v=). Sans cela, la stratégie
 * cache-first ci-dessous resservait indéfiniment l'ancien base.css
 * avec le nouveau HTML : menus du header affichés ouverts, dédoublés
 * et désalignés chez les clients déjà venus. L'incrément purge les
 * anciens caches à l'activation (handler 'activate' ci-dessous).
 *
 * Stratégies :
 * - ressources statiques (/static/…) : cache-first, avec mise à jour en
 *   arrière-plan (stale-while-revalidate) ;
 * - navigations (pages HTML) : network-first, repli sur le cache puis sur
 *   la page hors-ligne /offline ;
 * - les requêtes non-GET (POST…) ne sont jamais interceptées ni mises en
 *   cache, et les pages /combat/ sont exclues du cache de pages (état de
 *   combat partagé, toujours servi par le réseau).
 */
const CACHE_VERSION = 'exalquest-v3';
const OFFLINE_URL = '/offline';

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE_VERSION)
      .then((cache) => cache.add(OFFLINE_URL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key !== CACHE_VERSION)
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;

  // Le SW ne gère que les GET : aucun POST n'est intercepté ni caché.
  if (request.method !== 'GET') {
    return;
  }

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) {
    return;
  }

  // Statiques : cache-first + revalidation en arrière-plan.
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      caches.match(request).then((cached) => {
        const network = fetch(request)
          .then((response) => {
            if (response && response.ok) {
              const copy = response.clone();
              caches
                .open(CACHE_VERSION)
                .then((cache) => cache.put(request, copy));
            }
            return response;
          })
          .catch(() => cached);
        return cached || network;
      })
    );
    return;
  }

  // Pages de combat : jamais de cache de pages (réseau uniquement).
  if (url.pathname.startsWith('/combat/')) {
    return;
  }

  // Navigations : network-first, repli cache, puis page hors-ligne.
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response && response.ok) {
            const copy = response.clone();
            caches
              .open(CACHE_VERSION)
              .then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() =>
          caches
            .match(request)
            .then((cached) => cached || caches.match(OFFLINE_URL))
        )
    );
  }
});
