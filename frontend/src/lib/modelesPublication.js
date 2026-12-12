// modelesPublication.js — lot 562 : modèles de publication Facebook prêts à l'emploi (onglet Pages de l'intégration Meta).
// Un modèle donne le message ET le lien ; `src` (d'où vient l'inscription) est ajouté au lien du formulaire pour savoir si la personne
// vient de la Page ou du profil personnel. Fonctions pures, sans accès réseau ni écran.
export const URL_FORMULAIRE = "https://shuyahstore.store/interesse";
export const URL_PLATEFORME = "https://shuyahstore.store";

/** Lien du formulaire avec l'origine (`facebook` = la Page, `profil` = un profil personnel). */
export function lienFormulaire(src) {
  return `${URL_FORMULAIRE}?src=${encodeURIComponent(src)}`;
}

/** Texte du modèle « ShuyahStore — inscription » pour une origine donnée. */
export function texteShuyahStore(src) {
  return [
    "📲 ShuyahStore arrive : inscrivez-vous en 1 minute.",
    "Applications Android vérifiées, téléchargement sans compte, publication pour les développeurs.",
    "Laissez votre numéro WhatsApp et recevez le lien de téléchargement :",
    `👉 ${lienFormulaire(src)}`,
    `Découvrir la plateforme : ${URL_PLATEFORME}`,
  ].join("\n");
}

/** Modèles proposés : `appliquer()` rend { message, link } à mettre dans le composer de la Page. */
export const MODELES = [
  { id: "shuyahstore-inscription", nom: "ShuyahStore — inscription (formulaire + plateforme)", appliquer: () => ({ message: texteShuyahStore("facebook"), link: lienFormulaire("facebook") }) },
];
