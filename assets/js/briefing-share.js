/* The link itself remains usable when JavaScript or sharing APIs are unavailable. */
(function () {
  'use strict';
  var status = document.createElement('span');
  status.className = 'sr-only';
  status.setAttribute('role', 'status');
  status.setAttribute('aria-live', 'polite');
  document.body.appendChild(status);

  document.querySelectorAll('.briefing-share').forEach(function (link) {
    link.addEventListener('click', async function (event) {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      if (!navigator.share && !(navigator.clipboard && navigator.clipboard.writeText)) return;
      event.preventDefault();
      var url = link.href;
      try {
        if (navigator.share) {
          await navigator.share({ title: link.getAttribute('aria-label').replace(/^Condividi: /, ''), url: url });
        } else {
          await navigator.clipboard.writeText(url);
          status.textContent = 'Link copiato negli appunti.';
        }
      } catch (error) {
        if (error.name === 'AbortError') return;
        try {
          if (!navigator.clipboard || !navigator.clipboard.writeText) throw error;
          await navigator.clipboard.writeText(url);
          status.textContent = 'Link copiato negli appunti.';
        } catch (_) {
          status.textContent = 'Impossibile condividere: apri o copia il link della notizia.';
          window.location.assign(url);
        }
      }
    });
  });
}());
