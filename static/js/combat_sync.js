/*
 * Lot A (2026-12-22) — Fiabilité de la synchro temps réel des combats.
 * =====================================================================
 * Cause racine corrigée (audit du 2026-12-21) : les clients rejoignaient
 * la room Socket.IO du combat UNE seule fois, au chargement de la page.
 * Après une reconnexion (redémarrage serveur, micro-coupure Wi-Fi), le
 * client Socket.IO repart avec une NOUVELLE session : les rooms sont
 * attachées à la session, donc le client restait connecté mais hors
 * room — plus aucun événement reçu, sans erreur visible.
 *
 * Ce module centralise pour combat.html et combat_player.html :
 *  - A1 : réinscription dans la room à CHAQUE événement 'connect'
 *         (connexion initiale ET chaque reconnexion automatique) ;
 *  - A4 : indicateur de fraîcheur visible (MJ et joueur) :
 *         « ● En direct » / « ◌ Reconnexion… » / « ⚠ Synchro : il y a Xs »
 *         alimenté par les événements combat_update / battlemap_token_moved
 *         et par l'accusé serveur 'sync_ack' émis après chaque join.
 *
 * API : CombatSync.init(socket, combatId) -> { markFresh, getState }
 * Le module n'écrase aucun handler existant des templates : il ajoute
 * les siens (Socket.IO autorise plusieurs listeners par événement).
 */
(function (global) {
    'use strict';

    var STALE_AFTER_MS = 45000; // au-delà sans événement : synchro suspecte

    function injectStyles() {
        if (document.getElementById('combat-sync-style')) { return; }
        var style = document.createElement('style');
        style.id = 'combat-sync-style';
        style.textContent = [
            '.combat-sync-indicator{position:fixed;top:10px;right:10px;z-index:1200;',
            'padding:6px 12px;border-radius:999px;font-size:13px;font-weight:600;',
            'background:rgba(20,20,28,.88);color:#f2f2f5;border:1px solid rgba(255,255,255,.25);',
            'box-shadow:0 2px 10px rgba(0,0,0,.35);pointer-events:none}',
            '.combat-sync-indicator.is-live{border-color:#2ecc71}',
            '.combat-sync-indicator.is-live .cs-dot{color:#2ecc71}',
            '.combat-sync-indicator.is-reconnecting{border-color:#f5c542}',
            '.combat-sync-indicator.is-reconnecting .cs-dot{color:#f5c542}',
            '.combat-sync-indicator.is-stale{border-color:#e74c3c}',
            '.combat-sync-indicator.is-stale .cs-dot{color:#e74c3c}'
        ].join('');
        document.head.appendChild(style);
    }

    function ensureIndicator() {
        var el = document.querySelector('[data-sync-indicator]');
        if (!el) {
            el = document.createElement('div');
            el.setAttribute('data-sync-indicator', '');
            document.body.appendChild(el);
        }
        el.className = 'combat-sync-indicator is-reconnecting';
        el.setAttribute('role', 'status');
        el.setAttribute('aria-live', 'polite');
        return el;
    }

    function init(socket, combatId) {
        if (!socket || !combatId) { return null; }
        injectStyles();
        var indicator = ensureIndicator();
        var state = {
            connected: false,
            lastFreshAt: null,
            lastJoinAt: null
        };

        function render() {
            var dot = '●';
            var label;
            var cls;
            if (!state.connected) {
                cls = 'is-reconnecting';
                label = 'Reconnexion…';
                dot = '◌';
            } else if (!state.lastFreshAt) {
                cls = 'is-reconnecting';
                label = 'Connexion…';
                dot = '◌';
            } else {
                var ageMs = Date.now() - state.lastFreshAt;
                if (ageMs <= STALE_AFTER_MS) {
                    cls = 'is-live';
                    label = 'En direct';
                } else {
                    cls = 'is-stale';
                    label = 'Synchro : il y a ' + Math.round(ageMs / 1000) + ' s';
                    dot = '⚠';
                }
            }
            indicator.className = 'combat-sync-indicator ' + cls;
            indicator.innerHTML = '';
            var dotSpan = document.createElement('span');
            dotSpan.className = 'cs-dot';
            dotSpan.textContent = dot + ' ';
            indicator.appendChild(dotSpan);
            indicator.appendChild(document.createTextNode(label));
        }

        function markFresh() {
            state.lastFreshAt = Date.now();
            render();
        }

        function joinRoom() {
            state.lastJoinAt = Date.now();
            socket.emit('join_combat', { combat_id: combatId });
        }

        // A1 — LE correctif : rejoindre la room à chaque (re)connexion.
        socket.on('connect', function () {
            state.connected = true;
            joinRoom();
            render();
        });
        socket.on('disconnect', function () {
            state.connected = false;
            render();
        });
        socket.on('connect_error', function () {
            state.connected = false;
            render();
        });
        // Si le socket est déjà connecté au moment de l'init (script
        // chargé après connexion), rejoindre tout de suite.
        if (socket.connected) {
            state.connected = true;
            joinRoom();
        }
        // Fraîcheur : tout événement métier du combat prouve la synchro.
        socket.on('combat_update', function (data) {
            if (!data || data.combat_id === combatId) { markFresh(); }
        });
        socket.on('battlemap_token_moved', function (data) {
            if (!data || data.combat_id === combatId) { markFresh(); }
        });
        socket.on('sync_ack', function (data) {
            if (!data || data.combat_id === combatId) { markFresh(); }
        });

        var timer = setInterval(render, 1000);
        render();

        return {
            markFresh: markFresh,
            joinRoom: joinRoom,
            getState: function () {
                return {
                    connected: state.connected,
                    lastFreshAt: state.lastFreshAt,
                    lastJoinAt: state.lastJoinAt,
                    timer: timer
                };
            }
        };
    }

    global.CombatSync = { init: init, STALE_AFTER_MS: STALE_AFTER_MS };
})(window);
