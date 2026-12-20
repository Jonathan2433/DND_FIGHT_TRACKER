/* ExalQuest — file d'actions de combat hors-ligne (refonte lot 5).
 *
 * Objectif : aucune action de combat n'est perdue lors d'une coupure réseau
 * (Wi-Fi de salle de jeu, tunnel…). Les envois POST des pages de combat
 * (formulaires classiques et fetch) qui échouent faute de réseau sont
 * sérialisés dans le localStorage, puis REJOUÉS dans l'ordre dès que la
 * connexion revient (événement 'online', reconnexion Socket.IO si présente,
 * ou contrôle périodique). Un badge indique le nombre d'actions en attente.
 *
 * Limites assumées : si la coupure survient APRÈS le traitement serveur mais
 * avant la réponse, l'action rejouée peut être appliquée deux fois ; c'est
 * le compromis classique d'une file « au moins une fois ». Les réponses
 * d'erreur HTTP (4xx/5xx) ne sont jamais mises en file : seul un échec
 * réseau (fetch rejeté / navigateur hors-ligne) déclenche la mise en file.
 */
(function () {
    'use strict';

    var STORAGE_KEY = 'exalquest.combatQueue.v1';
    var ACTION_URL = /\/(combat|combatant|group)\//;

    function loadQueue() {
        try {
            var raw = window.localStorage.getItem(STORAGE_KEY);
            var parsed = raw ? JSON.parse(raw) : [];
            return Array.isArray(parsed) ? parsed : [];
        } catch (e) {
            return [];
        }
    }

    function saveQueue(queue) {
        try {
            window.localStorage.setItem(STORAGE_KEY, JSON.stringify(queue));
        } catch (e) {
            /* stockage plein/indisponible : on garde la file en mémoire seule */
        }
        renderBadge(queue.length);
    }

    function enqueue(item) {
        var queue = loadQueue();
        queue.push(item);
        saveQueue(queue);
        notify('Hors-ligne : action mise en file (' + queue.length + ' en attente). Elle sera envoyée à la reconnexion.');
    }

    /* ---------- badge + notification ---------- */
    var badge = null;
    function renderBadge(count) {
        if (!badge) {
            badge = document.createElement('div');
            badge.id = 'combat-offline-badge';
            badge.setAttribute('role', 'status');
            badge.style.cssText = 'position:fixed;left:12px;bottom:76px;z-index:1200;' +
                'background:var(--avertissement,#e8a33d);color:#191932;padding:8px 12px;' +
                'border-radius:10px;font-size:14px;box-shadow:0 4px 14px rgba(0,0,0,.35);display:none;';
            document.body.appendChild(badge);
        }
        if (count > 0) {
            badge.textContent = '⏳ ' + count + ' action(s) de combat en attente d\u2019envoi';
            badge.style.display = 'block';
        } else {
            badge.style.display = 'none';
        }
    }

    function notify(message) {
        renderBadge(loadQueue().length);
        var toast = document.createElement('div');
        toast.setAttribute('role', 'alert');
        toast.style.cssText = 'position:fixed;left:12px;bottom:124px;z-index:1201;' +
            'background:var(--surface,#232344);color:var(--texte,#f5f5fa);padding:10px 14px;' +
            'border-radius:10px;font-size:14px;max-width:320px;box-shadow:0 4px 14px rgba(0,0,0,.35);';
        toast.textContent = message;
        document.body.appendChild(toast);
        window.setTimeout(function () { toast.remove(); }, 5000);
    }

    /* ---------- rejeu ---------- */
    var replaying = false;
    function replay() {
        if (replaying || !navigator.onLine) return;
        var queue = loadQueue();
        if (!queue.length) { renderBadge(0); return; }
        replaying = true;
        var item = queue[0];
        window.fetch(item.url, {
            method: item.method,
            headers: item.headers || {},
            body: item.body || undefined,
            credentials: 'same-origin',
            redirect: 'follow'
        }).then(function (response) {
            if (!response.ok && response.status >= 500) {
                throw new Error('server');
            }
            queue = loadQueue();
            queue.shift();
            saveQueue(queue);
            replaying = false;
            if (queue.length === 0) {
                notify('Actions hors-ligne synchronisées.');
            }
            replay();
        }).catch(function () {
            replaying = false; /* on réessaiera au prochain déclencheur */
        });
    }

    /* ---------- interception des formulaires ---------- */
    document.addEventListener('submit', function (event) {
        var form = event.target;
        if (!form || !form.action) return;
        var url;
        try { url = new URL(form.action, window.location.href); } catch (e) { return; }
        if (url.origin !== window.location.origin) return;
        if (!ACTION_URL.test(url.pathname)) return;
        var method = (form.method || 'GET').toUpperCase();
        if (method === 'GET') return;
        if (navigator.onLine) return; /* en ligne : comportement normal */
        event.preventDefault();
        var params = new URLSearchParams();
        new FormData(form).forEach(function (value, key) {
            if (typeof value === 'string') params.append(key, value);
        });
        enqueue({
            url: url.pathname + url.search,
            method: method,
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: params.toString(),
            ts: Date.now()
        });
    }, true);

    /* ---------- interception des fetch POST d'action ---------- */
    var originalFetch = window.fetch.bind(window);
    window.fetch = function (input, init) {
        var request = input;
        var url = typeof input === 'string' ? input : (input && input.url) || '';
        var method = ((init && init.method) || (typeof input !== 'string' && input && input.method) || 'GET').toUpperCase();
        var parsed;
        try { parsed = new URL(url, window.location.href); } catch (e) { parsed = null; }
        var isAction = parsed && parsed.origin === window.location.origin &&
            ACTION_URL.test(parsed.pathname) && method !== 'GET';

        var promise = originalFetch(request, init);
        if (!isAction) return promise;

        return promise.catch(function (error) {
            /* Échec réseau : on sérialise la requête pour la rejouer. */
            var bodyPromise;
            if (init && typeof init.body === 'string') {
                bodyPromise = Promise.resolve(init.body);
            } else if (init && init.body instanceof URLSearchParams) {
                bodyPromise = Promise.resolve(init.body.toString());
            } else if (typeof input !== 'string' && input && input.clone) {
                bodyPromise = input.clone().text().catch(function () { return null; });
            } else {
                bodyPromise = Promise.resolve(null);
            }
            return bodyPromise.then(function (body) {
                if (body !== null && body !== undefined) {
                    var headers = {};
                    if (init && init.headers) {
                        try {
                            new Headers(init.headers).forEach(function (v, k) { headers[k] = v; });
                        } catch (e) { /* en-têtes non sérialisables : on rejoue sans */ }
                    }
                    enqueue({
                        url: parsed.pathname + parsed.search,
                        method: method,
                        headers: headers,
                        body: body,
                        ts: Date.now()
                    });
                }
                throw error; /* l'appelant garde son comportement d'erreur habituel */
            });
        });
    };

    /* ---------- déclencheurs de rejeu ---------- */
    window.addEventListener('online', replay);
    window.setInterval(replay, 15000);
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { renderBadge(loadQueue().length); replay(); });
    } else {
        renderBadge(loadQueue().length);
        replay();
    }
    /* Reconnexion Socket.IO : si la page expose un socket global, on s'y branche. */
    var socketHookTimer = window.setInterval(function () {
        if (window.socket && window.socket.on) {
            window.socket.on('connect', replay);
            window.clearInterval(socketHookTimer);
        }
    }, 1000);
    window.setTimeout(function () { window.clearInterval(socketHookTimer); }, 30000);
})();
