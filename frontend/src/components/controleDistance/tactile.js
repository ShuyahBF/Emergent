// Lot 700 — Gestes du doigt sur l'image du poste contrôlé (téléphone ou tablette du technicien ou de l'abonné).
//   toucher bref = clic ; maintien = clic droit (appui long sur Android) ; glisser = cliquer-déplacer (balayage) ;
//   deux doigts = molette. Logique sans React : testée dans tactile.test.js.
export const SEUIL_PX = 8;          // au-delà, le doigt « glisse »
export const APPUI_LONG_MS = 550;
const PAS_MOLETTE = 3;              // points de molette par pixel parcouru à deux doigts

/**
 * `clic(action, bouton, point)` et `molette(delta, point)` envoient au poste ; `point` = {clientX, clientY} de l'écran.
 * L'appelant transmet les doigts avec leur identifiant (événements « pointer »).
 */
export function creerGestes({ clic, molette, minuterie = setTimeout, annuler = clearTimeout }) {
  const doigts = new Map();
  let depart = null, glisse = false, fini = false, long = null;

  const oublierLong = () => { if (long !== null) annuler(long); long = null; };

  return {
    poser(id, clientX, clientY) {
      doigts.set(id, { clientX, clientY });
      if (doigts.size === 1) {
        depart = { clientX, clientY };
        glisse = false; fini = false;
        long = minuterie(() => {
          long = null; fini = true;
          clic("bas", "droit", depart); clic("haut", "droit", depart);
        }, APPUI_LONG_MS);
      } else {
        // Deuxième doigt : c'est un défilement ; un glissement commencé est relâché
        oublierLong();
        if (glisse) clic("haut", "gauche", depart);
        glisse = false; fini = true;
      }
    },
    bouger(id, clientX, clientY) {
      const avant = doigts.get(id);
      if (!avant) return;
      doigts.set(id, { clientX, clientY });
      if (doigts.size >= 2) {
        const dy = clientY - avant.clientY;
        if (dy) molette(Math.round((dy * PAS_MOLETTE) / doigts.size), { clientX, clientY });
        return;
      }
      if (fini || !depart) return;
      if (!glisse && Math.hypot(clientX - depart.clientX, clientY - depart.clientY) > SEUIL_PX) {
        oublierLong();
        glisse = true;
        clic("bas", "gauche", depart);
      }
      if (glisse) clic("deplacer", "gauche", { clientX, clientY });
    },
    lever(id, clientX, clientY, abandon = false) {
      if (!doigts.delete(id) || doigts.size > 0) return;
      oublierLong();
      if (glisse) clic("haut", "gauche", { clientX, clientY });
      else if (!fini && !abandon && depart) { clic("bas", "gauche", depart); clic("haut", "gauche", depart); }
      depart = null; glisse = false;
    },
  };
}
