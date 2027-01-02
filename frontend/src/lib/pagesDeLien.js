// Lot 690 — pages ouvertes par un LIEN envoyé à une personne SANS compte SAWALI (identifiée par son code WhatsApp).
// Elles sont indépendantes du reste du site : ni session, ni fenêtre de connexion, ni redirection, même si le navigateur
// garde une ancienne session SAWALI expirée.
// Lot 700 : « /piloter » (l'abonné pilote ses appareils) est aussi indépendante : identifiée par code WhatsApp
export const MOTIF_PAGE_DE_LIEN = /^\/((historique|remise|ressaisie|pointage-recus|pointage|inventaire)\/|piloter(\/|$))/;

export const estPageDeLien = (chemin) => MOTIF_PAGE_DE_LIEN.test(chemin ?? (typeof window !== "undefined" ? window.location.pathname : ""));
