/* ExalQuest — enregistrement du service worker (lot 5, PWA).
 * Enregistrement différé au chargement complet de la page, sans autre
 * comportement. */
if ('serviceWorker' in navigator) {
  window.addEventListener('load', function () {
    navigator.serviceWorker.register('/sw.js').catch(function (error) {
      console.warn('ExalQuest : service worker non enregistré.', error);
    });
  });
}
