/* ExalQuest — LOT 1 : bascule de thème (clair/sombre).
   Préférence persistée en localStorage ; le script inline de <head>
   (base.html) l'applique avant le CSS pour éviter tout clignotement.
   Densité : le mode compact a été retiré le 2026-12-20 (demande de
   Jonathan) ; l'interface est toujours en densité « lecture » et
   l'ancienne clé localStorage 'exalquest-density' est purgée. */
(function () {
    'use strict';

    var THEME_KEY = 'exalquest-theme';
    var LEGACY_DENSITY_KEY = 'exalquest-density';
    var root = document.documentElement;

    function getTheme() {
        return root.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
    }

    function apply(theme) {
        root.setAttribute('data-theme', theme);
        root.setAttribute('data-density', 'lecture');
        try {
            localStorage.setItem(THEME_KEY, theme);
            localStorage.removeItem(LEGACY_DENSITY_KEY);
        } catch (e) {
            /* localStorage indisponible : la bascule reste valable pour la page. */
        }
        syncButtons(theme);
    }

    function syncButtons(theme) {
        /* Header v2 : plusieurs boutons de bascule peuvent coexister
           (menu avatar bureau + panneau mobile) — tous sont synchronisés. */
        var isLight = theme === 'light';
        document.querySelectorAll('[data-theme-toggle]').forEach(function (themeBtn) {
            themeBtn.setAttribute('aria-pressed', isLight ? 'true' : 'false');
            themeBtn.setAttribute('aria-label', isLight
                ? 'Basculer vers le thème sombre'
                : 'Basculer vers le thème clair');
            var icon = themeBtn.querySelector('[data-theme-icon]');
            if (icon) {
                icon.textContent = isLight ? '☾' : '☀';
            }
        });
    }

    document.addEventListener('DOMContentLoaded', function () {
        root.setAttribute('data-density', 'lecture');
        try {
            localStorage.removeItem(LEGACY_DENSITY_KEY);
        } catch (e) {
            /* localStorage indisponible : rien à purger. */
        }
        syncButtons(getTheme());

        document.querySelectorAll('[data-theme-toggle]').forEach(function (themeBtn) {
            themeBtn.addEventListener('click', function () {
                apply(getTheme() === 'light' ? 'dark' : 'light');
            });
        });
    });
})();
