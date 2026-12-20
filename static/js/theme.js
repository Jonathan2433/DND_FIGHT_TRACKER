/* ExalQuest — LOT 1 : bascule de thème (clair/sombre) et de densité.
   Préférences persistées en localStorage ; le script inline de <head>
   (base.html) les applique avant le CSS pour éviter tout clignotement. */
(function () {
    'use strict';

    var THEME_KEY = 'exalquest-theme';
    var DENSITY_KEY = 'exalquest-density';
    var root = document.documentElement;

    function getTheme() {
        return root.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
    }

    function getDensity() {
        return root.getAttribute('data-density') === 'compact' ? 'compact' : 'lecture';
    }

    function apply(theme, density) {
        root.setAttribute('data-theme', theme);
        root.setAttribute('data-density', density);
        try {
            localStorage.setItem(THEME_KEY, theme);
            localStorage.setItem(DENSITY_KEY, density);
        } catch (e) {
            /* localStorage indisponible : la bascule reste valable pour la page. */
        }
        syncButtons(theme, density);
    }

    function syncButtons(theme, density) {
        var themeBtn = document.querySelector('[data-theme-toggle]');
        if (themeBtn) {
            var isLight = theme === 'light';
            themeBtn.setAttribute('aria-pressed', isLight ? 'true' : 'false');
            themeBtn.setAttribute('aria-label', isLight
                ? 'Basculer vers le thème sombre'
                : 'Basculer vers le thème clair');
            var icon = themeBtn.querySelector('[data-theme-icon]');
            if (icon) {
                icon.textContent = isLight ? '☾' : '☀';
            }
        }
        var densityBtn = document.querySelector('[data-density-toggle]');
        if (densityBtn) {
            var isCompact = density === 'compact';
            densityBtn.setAttribute('aria-pressed', isCompact ? 'true' : 'false');
            densityBtn.setAttribute('aria-label', isCompact
                ? 'Basculer vers la densité lecture (aérée)'
                : 'Basculer vers la densité compacte (session)');
        }
    }

    document.addEventListener('DOMContentLoaded', function () {
        syncButtons(getTheme(), getDensity());

        var themeBtn = document.querySelector('[data-theme-toggle]');
        if (themeBtn) {
            themeBtn.addEventListener('click', function () {
                apply(getTheme() === 'light' ? 'dark' : 'light', getDensity());
            });
        }

        var densityBtn = document.querySelector('[data-density-toggle]');
        if (densityBtn) {
            densityBtn.addEventListener('click', function () {
                apply(getTheme(), getDensity() === 'compact' ? 'lecture' : 'compact');
            });
        }
    });
})();
