// centreApi.js — Lot 504 : appels au serveur du centre de formations (portail /centre).
// Le centre utilise la MÊME session que SAWALI (jeton « sawali_token ») : un apprenant est un compte SAWALI au rôle « apprenant ».
// Client distinct de `apiClient` : pas de trace « /me/api-trace » ni de toast automatique à chaque enregistrement de progression.
import axios from "axios";
import { API, jetonCourant } from "@/lib/api";

export const centreApi = axios.create({ baseURL: API });

// Chaque appel porte le jeton de la session en cours
centreApi.interceptors.request.use((config) => {
  const jeton = jetonCourant();
  if (jeton) config.headers.Authorization = `Bearer ${jeton}`;
  return config;
});

// Session fermée ou expirée : retour à la page de connexion DU CENTRE (jamais à celle de SAWALI)
centreApi.interceptors.response.use((r) => r, (err) => {
  const url = err?.config?.url || "";
  if (err?.response?.status === 401 && !url.includes("/centre/public/") && typeof window !== "undefined") {
    localStorage.removeItem("sawali_token");
    localStorage.removeItem("sawali_user");
    if (!window.location.pathname.startsWith("/centre/connexion")) window.location.href = "/centre/connexion";
  }
  return Promise.reject(err);
});

/** Message d'erreur lisible d'un appel (détail du serveur, sinon message par défaut). */
export const messageErreur = (err, defaut = "Action impossible pour le moment.") => {
  const d = err?.response?.data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d[0]?.msg) return "Saisie incomplète ou invalide : vérifiez les champs.";
  return defaut;
};

/** Adresse de lecture d'un contenu (jeton court dans l'adresse : la balise <video> ne sait pas envoyer l'en-tête de session). */
export const adresseMedia = (contenuId, jeton, page = 0, piece = "") =>
  `${API}/centre/media/${contenuId}?j=${encodeURIComponent(jeton)}${page ? `&page=${page}` : ""}${piece ? `&piece=${piece}` : ""}`;

/** Lot 506 — export CSV (séparateur « ; » pour Excel en français, BOM pour les accents). */
export function exporterCsv(nomFichier, entetes, lignes) {
  const cellule = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const texte = [entetes, ...lignes].map((l) => l.map(cellule).join(";")).join("\r\n");
  const lien = document.createElement("a");
  lien.href = URL.createObjectURL(new Blob(["\ufeff" + texte], { type: "text/csv;charset=utf-8" }));
  lien.download = nomFichier;
  lien.click();
  setTimeout(() => URL.revokeObjectURL(lien.href), 2000);
}

/** Enregistre la progression MÊME quand la page se ferme (requête « keepalive » : elle part quand même). */
export function progressionEnPartant(contenuId, corps) {
  try {
    fetch(`${API}/centre/contenus/${contenuId}/progression`, {
      method: "POST", keepalive: true, body: JSON.stringify(corps),
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${jetonCourant()}` },
    }).catch(() => {});
  } catch { /* navigateur ancien : la dernière progression enregistrée reste valable */ }
}

/** Indicatifs proposés à l'inscription (liste finie : liste déroulante — règle 10). */
export const INDICATIFS = [
  ["226", "Burkina Faso"], ["225", "Côte d'Ivoire"], ["223", "Mali"], ["227", "Niger"], ["228", "Togo"], ["229", "Bénin"], ["221", "Sénégal"],
  ["224", "Guinée"], ["233", "Ghana"], ["234", "Nigeria"], ["237", "Cameroun"], ["241", "Gabon"], ["242", "Congo"], ["243", "RD Congo"],
  ["235", "Tchad"], ["222", "Mauritanie"], ["212", "Maroc"], ["216", "Tunisie"], ["33", "France"], ["32", "Belgique"], ["1", "États-Unis / Canada"],
];

/** Date et heure au format français court (« 29/11/2026 22:50 »). */
export const dateHeure = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "—");

/** « 1 h 02 min 05 s » à partir d'un nombre de secondes. */
export const duree = (s) => {
  const t = Math.max(0, Math.round(s || 0));
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), r = t % 60;
  return h ? `${h} h ${String(m).padStart(2, "0")} min` : `${m} min ${String(r).padStart(2, "0")} s`;
};
