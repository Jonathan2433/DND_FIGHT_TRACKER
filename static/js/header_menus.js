/* ExalQuest — Header v2 (2026-12-20) : déroulants du header.
   Gère les conteneurs [data-dropdown] (sélecteur de campagne en pilule,
   menu avatar) : ouverture/fermeture au clic sur [data-dropdown-toggle],
   aria-expanded synchronisé, fermeture des autres déroulants à
   l'ouverture, fermeture au clic extérieur et à la touche Échap
   (avec retour du focus au bouton d'ouverture). Le panneau de
   notifications garde son propre script (notification_center.js). */
(function () {
    'use strict';

    var dropdowns = Array.prototype.slice.call(document.querySelectorAll('[data-dropdown]'));
    if (!dropdowns.length) {
        return;
    }

    function getToggle(dropdown) {
        return dropdown.querySelector('[data-dropdown-toggle]');
    }

    function closeDropdown(dropdown) {
        if (!dropdown.classList.contains('is-open')) {
            return false;
        }
        dropdown.classList.remove('is-open');
        var toggle = getToggle(dropdown);
        if (toggle) {
            toggle.setAttribute('aria-expanded', 'false');
        }
        return true;
    }

    function closeAll(except) {
        dropdowns.forEach(function (dropdown) {
            if (dropdown !== except) {
                closeDropdown(dropdown);
            }
        });
    }

    dropdowns.forEach(function (dropdown) {
        var toggle = getToggle(dropdown);
        if (!toggle) {
            return;
        }
        toggle.addEventListener('click', function (event) {
            event.stopPropagation();
            var willOpen = !dropdown.classList.contains('is-open');
            closeAll(dropdown);
            if (willOpen) {
                dropdown.classList.add('is-open');
                toggle.setAttribute('aria-expanded', 'true');
            } else {
                closeDropdown(dropdown);
            }
        });
    });

    document.addEventListener('click', function (event) {
        dropdowns.forEach(function (dropdown) {
            if (!dropdown.contains(event.target)) {
                closeDropdown(dropdown);
            }
        });
    });

    document.addEventListener('keydown', function (event) {
        if (event.key !== 'Escape') {
            return;
        }
        dropdowns.forEach(function (dropdown) {
            var toggle = getToggle(dropdown);
            if (closeDropdown(dropdown) && toggle) {
                toggle.focus();
            }
        });
    });
})();
