// AdminTransactionsSms.jsx — Lot 389 : option de menu « Transactions SMS » (administrateur, PAS dans les Paramètres).
// Les paiements lus dans les SMS d'un téléphone (application Concentration) sont vus ici avec les mêmes filtres que l'historique d'auRor :
// période, opérateur, sens, téléphone, plateforme associée, texte ; chiffres clés, opérateurs, histogramme jour / mois, classements, camembert, liste, export CSV.
// Toucher un opérateur, une barre ou un bénéficiaire filtre tout l'écran. On peut aussi ASSOCIER un numéro (ou un nom) à une plateforme (ALBARKA…) pour que
// celle-ci retrouve ses paiements sans les ressaisir. Voir backend/routes/transactions_sms.py.
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { RefreshCw, RotateCcw, Download, Calendar, CalendarDays, Banknote, Hash, Link2, Plus, Trash2, Check, ChevronsDown, Pencil, Save, X, MessageSquare, Copy, Tag, Eye } from "lucide-react";   // règle 15 : un pictogramme sur chaque action
import { apiClient } from "@/lib/api";
import EvaluationTermeSms from "./EvaluationTermeSms";   // lot 435 : « Évaluer un terme »
import ThTri from "@/components/ThTri";            // règle 19 : toutes les colonnes triables
import { useTri, basculerTri } from "@/lib/tri";

const fcfa = (v) => `${Number(v || 0).toLocaleString("fr-FR")} FCFA`;
const dateHeure = (ms) => new Date(ms).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short", timeZone: "UTC" });
const PERIODES = [["tout", "Toute la période"], ["aujourdhui", "Aujourd'hui"], ["7j", "7 derniers jours"], ["30j", "30 derniers jours"], ["mois", "Ce mois-ci"], ["mois-1", "Mois dernier"], ["an", "12 derniers mois"], ["perso", "Dates personnalisées…"]];
const COULEURS = ["#0E6BA8", "#F6A35B", "#2E9E6B", "#D64545", "#7C5CC4", "#0FA3B1", "#94A3B8"];
const PAS_DE_FILTRE = { periode: "tout", du: "", au: "", operateur: "", genre: "", source: "", plateforme: "", q: "", categorie: "" };
const TAILLE = 50;
// Catégories de SMS (lot 398) : seules les TRANSACTIONS comptent ; les autres sont sorties du décompte et marquées d'une pastille grise
const CATEGORIES = [["transaction", "Transaction"], ["promo", "Promo"], ["alerte", "Alerte"], ["message", "Message"]];
const LIBELLE_CATEGORIE = Object.fromEntries(CATEGORIES);

/** « il y a 5 min », « il y a 3 h », « il y a 2 jours »… (date relative d'un envoi). */
function ilYa(iso) {
  const min = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (min < 1) return "à l'instant";
  if (min < 60) return `il y a ${min} min`;
  if (min < 1440) return `il y a ${Math.floor(min / 60)} h`;
  const j = Math.floor(min / 1440);
  return j < 60 ? `il y a ${j} jour${j > 1 ? "s" : ""}` : `il y a ${Math.floor(j / 30)} mois`;
}

/** Puce de fraîcheur d'un téléphone : verte = a envoyé ses SMS il y a moins de 24 h, orange = moins de 3 jours, rouge = plus ancien, grise = jamais. Le texte dit toujours l'état (pas la couleur seule). */
function PuceEnvoi({ iso }) {
  const [, setTic] = useState(0);
  useEffect(() => { const t = setInterval(() => setTic((n) => n + 1), 60000); return () => clearInterval(t); }, []);   // le « il y a… » se rafraîchit seul
  const h = iso ? (Date.now() - new Date(iso).getTime()) / 3600000 : null;
  const [couleur, etat] = h === null ? ["bg-slate-400", "jamais envoyé"] : h < 24 ? ["bg-emerald-500", "données à jour"] : h < 72 ? ["bg-amber-500", "à actualiser"] : ["bg-red-500", "pas actualisé"];
  return (
    <span className="inline-flex items-center gap-1.5" data-testid="puce-envoi" title={iso ? `Dernier envoi : ${new Date(iso).toLocaleString("fr-FR")}` : "Aucun envoi reçu"}>
      <span className={`inline-block h-3 w-3 rounded-full ${couleur}`} aria-hidden="true" />
      <span className="text-xs text-slate-600">{iso ? `${etat} · ${ilYa(iso)}` : etat}</span>
    </span>
  );
}

const iso = (d) => d.toISOString().slice(0, 10);
const decale = (n) => { const d = new Date(); d.setUTCDate(d.getUTCDate() + n); return d; };

/** Dates « du » / « au » (incluses) de la période choisie (heure UTC = heure du Burkina). */
function bornes(f) {
  const auj = new Date();
  switch (f.periode) {
    case "aujourdhui": return { du: iso(auj), au: iso(auj) };
    case "7j": return { du: iso(decale(-6)), au: iso(auj) };
    case "30j": return { du: iso(decale(-29)), au: iso(auj) };
    case "mois": return { du: `${iso(auj).slice(0, 8)}01`, au: iso(auj) };
    case "mois-1": { const fin = new Date(Date.UTC(auj.getUTCFullYear(), auj.getUTCMonth(), 0)); return { du: `${iso(fin).slice(0, 8)}01`, au: iso(fin) }; }
    case "an": { const d = new Date(); d.setUTCFullYear(d.getUTCFullYear() - 1); return { du: iso(d), au: iso(auj) }; }
    case "perso": return { du: f.du, au: f.au };
    default: return { du: "", au: "" };
  }
}

function Chiffre({ titre, valeur, couleur }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3">
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{titre}</div>
      <div className="mt-1 text-lg font-bold tabular-nums" style={couleur ? { color: couleur } : undefined}>{valeur}</div>
    </div>
  );
}

/** Histogramme cliquable : une barre rouge (dépenses) et une verte (recettes) par jour / mois, ou une barre bleue du nombre. */
function Histogramme({ barres, enNombre, choisie, surChoix }) {
  if (!barres.length) return null;
  const max = Math.max(1, ...barres.map((b) => (enNombre ? b.nombre : Math.max(b.depenses, b.recettes))));
  return (
    <div className="flex h-40 items-end gap-0.5 overflow-x-auto rounded-lg bg-slate-50 p-2" role="img" aria-label="Histogramme des paiements">
      {barres.map((b) => (
        <button key={b.cle} type="button" title={`${b.cle} · dépenses ${fcfa(b.depenses)} · recettes ${fcfa(b.recettes)} · ${b.nombre} paiement(s)`}
          onClick={() => surChoix(b.cle)} className={`flex h-full min-w-[10px] flex-1 items-end justify-center gap-px rounded ${choisie === b.cle ? "bg-orange-200" : "hover:bg-sky-100"}`}>
          {enNombre ? <span className="w-full rounded-t bg-sky-700" style={{ height: `${(100 * b.nombre) / max}%` }} />
            : (<><span className="w-1/2 rounded-t bg-red-500" style={{ height: `${(100 * b.depenses) / max}%` }} /><span className="w-1/2 rounded-t bg-emerald-500" style={{ height: `${(100 * b.recettes) / max}%` }} /></>)}
        </button>
      ))}
    </div>
  );
}

/** Camembert (SVG) des parts de chaque bénéficiaire. */
function Camembert({ parts, total }) {
  if (!total) return null;
  let angle = -Math.PI / 2;
  const R = 50;
  const arcs = parts.map(([nom, v], i) => {
    const a2 = angle + (2 * Math.PI * v) / total;
    const g = a2 - angle > Math.PI ? 1 : 0;
    const d = `M60 60 L${60 + R * Math.cos(angle)} ${60 + R * Math.sin(angle)} A${R} ${R} 0 ${g} 1 ${60 + R * Math.cos(a2 - 0.0001)} ${60 + R * Math.sin(a2 - 0.0001)} Z`;
    angle = a2;
    return <path key={nom} d={d} fill={COULEURS[i % COULEURS.length]} />;
  });
  return (
    <div className="flex flex-wrap items-center gap-4">
      <svg viewBox="0 0 120 120" className="h-32 w-32" role="img" aria-label="Camembert des bénéficiaires">{arcs}</svg>
      <ul className="space-y-1 text-sm">
        {parts.map(([nom, v], i) => (<li key={nom}><span className="mr-2 inline-block h-3 w-3 rounded-full align-middle" style={{ background: COULEURS[i % COULEURS.length] }} />{nom} · {Math.round((100 * v) / total)} %</li>))}
      </ul>
    </div>
  );
}

export default function AdminTransactionsSms() {
  const [etat, setEtat] = useState(null);
  const [filtres, setFiltres] = useState(PAS_DE_FILTRE);
  const [recherche, setRecherche] = useState("");
  const [parMois, setParMois] = useState(false);
  const [enNombre, setEnNombre] = useState(false);
  const [classement, setClassement] = useState("DEPENSE");
  const [donnees, setDonnees] = useState(null);
  const [nb, setNb] = useState(TAILLE);
  const [barre, setBarre] = useState(null);
  const [selection, setSelection] = useState(null);
  const [nomTel, setNomTel] = useState("");
  const [cleAffichee, setCleAffichee] = useState(null);       // { id, cle } montrée UNE SEULE FOIS
  const [lien, setLien] = useState({ cle: "", pays: "226", plateforme: "", client_id: "", libelle: "" });
  const [suggestions, setSuggestions] = useState([]);       // payeurs de numéro connu (client de SAWALI) pas encore associés
  // Règle 19 : toutes les colonnes sont triables. La liste principale (paginée) est triée par le SERVEUR sur toutes les lignes filtrées ; les petits tableaux, ici dans le navigateur.
  const [tri, setTri] = useState(null);                       // { cle, sens } de la liste des transactions, ou null = date décroissante
  const triSuggestions = useTri(suggestions, { numero: (x) => x.numero_affiche || x.numero, client: (x) => x.client_nom, nombre: (x) => Number(x.nombre), total: (x) => Number(x.total) });
  const triLiens = useTri(etat?.liens || [], { cle: (l) => l.cle_affichee || l.cle, client: (l) => l.client_nom, plateforme: (l) => l.plateforme, libelle: (l) => l.libelle });
  const triSources = useTri(etat?.sources || [], { nom: (x) => x.nom, id: (x) => x.id, envoi: (x) => x.dernier_envoi || "", recues: (x) => Number(x.recues || 0) });
  const triTiers = useTri((donnees?.stats?.top_tiers || []).map((x, i) => ({ ...x, rang: i + 1 })), { rang: (x) => x.rang, nom: (x) => x.nom, total: (x) => Number(x.total) });
  const triMontants = useTri((donnees?.stats?.top_montants || []).map((x, i) => ({ ...x, rang: i + 1 })), { rang: (x) => x.rang, nom: (x) => x.tiers || "", montant: (x) => Number(x.montant) });

  // Modification d'un téléphone (intitulé) ou d'une association (client, plateforme, libellé) : une seule ligne en cours de modification à la fois
  const [editTel, setEditTel] = useState(null);       // { id, nom }
  // Fenêtre modale centrée d'association (création depuis « Associer », modification depuis « Modifier ») : plus besoin de descendre jusqu'au tableau des associations
  const [modale, setModale] = useState(null);         // { mode: "creer"|"modifier", id?, cle, cle_affichee?, pays, client_id, plateforme, libelle, numero? }
  useEffect(() => { if (!modale) return undefined; const f = (e) => e.key === "Escape" && setModale(null); document.addEventListener("keydown", f); return () => document.removeEventListener("keydown", f); }, [modale]);   // Échap ferme la fenêtre
  const [smsOuvert, setSmsOuvert] = useState("");   // ligne dont le texte du SMS est affiché (super-administrateur : aide à reconnaître le payeur et à associer)
  const [ligneMaj, setLigneMaj] = useState("");        // numéro dont l'association vient d'être enregistrée : ses lignes clignotent un instant dans la liste
  useEffect(() => { if (!ligneMaj) return undefined; const t = setTimeout(() => setLigneMaj(""), 3500); return () => clearTimeout(t); }, [ligneMaj]);
  const erreur = (e) => toast.error(e?.response?.data?.detail || "Action impossible");
  const chargerEtat = useCallback(() => {
    apiClient.get("/admin/transactions-sms/suggestions").then((r) => setSuggestions(r.data.suggestions)).catch(() => {});
    return apiClient.get("/admin/transactions-sms/etat").then((r) => { setEtat(r.data); return r.data; }).catch(erreur);
  }, []);
  useEffect(() => { chargerEtat(); }, [chargerEtat]);

  // Recherche : relue 400 ms après la dernière frappe
  useEffect(() => { const t = setTimeout(() => setFiltres((f) => (f.q === recherche ? f : { ...f, q: recherche })), 400); return () => clearTimeout(t); }, [recherche]);

  const params = useMemo(() => {
    const { du, au } = bornes(filtres);
    return Object.fromEntries(Object.entries({ du, au, operateur: filtres.operateur, genre: filtres.genre, source: filtres.source, plateforme: filtres.plateforme, categorie: filtres.categorie, q: filtres.q.trim(), tri: tri?.cle, sens: tri?.sens }).filter(([, v]) => v));
  }, [filtres, tri]);
  const charger = useCallback(async (limite) => {
    try { const { data } = await apiClient.get("/admin/transactions-sms", { params: { ...params, par_mois: parMois, classement, limite } }); setDonnees(data); return data; } catch (e) { erreur(e); return null; }
  }, [params, parMois, classement]);
  useEffect(() => { setNb(TAILLE); charger(TAILLE); }, [charger]);

  const modifier = (k, v) => setFiltres((f) => ({ ...f, [k]: v }));

  // Lot 645 — « Actualiser » (règle 17) : relit le tableau et les téléphones source, avec un toast « en cours » puis le résultat.
  const [actualisation, setActualisation] = useState(false);
  const actualiser = async () => {
    setActualisation(true);
    const id = toast.loading("Actualisation des transactions en cours…");
    const [e, d] = await Promise.all([chargerEtat(), charger(nb)]);
    setActualisation(false);
    if (!d) { toast.error("Actualisation impossible : réessayez.", { id }); return; }
    // Dernier envoi reçu d'un téléphone : dit tout de suite si un paiement attendu a pu arriver.
    const dernier = (e?.sources || []).map((s) => s.dernier_envoi).filter(Boolean).sort().pop();
    toast.success(`Actualisé : ${d.total} ligne(s)${dernier ? ` · dernier envoi d'un téléphone le ${dateHeure(Date.parse(dernier))}` : ""}`, { id, duration: 8000 });
  };
  const stats = donnees?.stats;
  const t = stats?.totaux || {};
  const filtreActif = JSON.stringify(filtres) !== JSON.stringify(PAS_DE_FILTRE);
  const plusDe = () => { const n = nb + TAILLE; setNb(n); charger(n); };

  const creerTel = async () => { try { const { data } = await apiClient.post("/admin/transactions-sms/sources", { nom: nomTel }); setCleAffichee(data); setNomTel(""); chargerEtat(); } catch (e) { erreur(e); } };
  const retirerTel = async (s) => { if (window.confirm(`Retirer « ${s.nom} » ? Il ne pourra plus envoyer (les transactions reçues sont conservées).`)) { try { await apiClient.delete(`/admin/transactions-sms/sources/${s.id}`); chargerEtat(); } catch (e) { erreur(e); } } };
  const creerLien = async () => { try { await apiClient.post("/admin/transactions-sms/liens", lien); setLien({ cle: "", pays: lien.pays, plateforme: lien.plateforme, client_id: "", libelle: "" }); await chargerEtat(); charger(nb); toast.success("Association enregistrée"); } catch (e) { erreur(e); } };
  const associerSuggestion = async (x) => { try { await apiClient.post("/admin/transactions-sms/liens", { cle: x.numero, client_id: x.client_id }); await chargerEtat(); charger(nb); toast.success(`Numéro associé à ${x.client_nom}`); } catch (e) { erreur(e); } };
  const enregistrerTel = async () => { try { await apiClient.put(`/admin/transactions-sms/sources/${editTel.id}`, { nom: editTel.nom }); setEditTel(null); await chargerEtat(); toast.success("Intitulé enregistré"); } catch (e) { erreur(e); } };
  // Enregistrement de la fenêtre : (1) le TYPE du SMS s'il a changé (toujours possible, sans client ni plateforme) ; (2) l'association si elle est demandée.
  // Association sans client ni plateforme : on prévient l'utilisateur et on lui demande de FORCER (ex. alerte bancaire : simple libellé).
  const enregistrerModale = async (forcer = false) => {
    const m = modale;
    const sansRattachement = !m.client_id && !m.plateforme;
    const veutAssociation = m.mode !== "categorie" && (!sansRattachement || m.libelle.trim() || m.mode === "modifier");
    if (veutAssociation && sansRattachement && !forcer) { setModale({ ...m, avertir: true }); return; }
    try {
      if (m.tx_id && m.categorie !== m.categorie0) await apiClient.put("/admin/transactions-sms/categorie", { id: m.tx_id, categorie: m.categorie === m.categorie_auto ? "" : m.categorie });
      if (veutAssociation) {
        if (m.mode === "creer") await apiClient.post("/admin/transactions-sms/liens", { cle: m.cle, pays: m.pays, plateforme: m.plateforme, client_id: m.client_id, libelle: m.libelle, force: sansRattachement });
        else await apiClient.put(`/admin/transactions-sms/liens/${m.id}`, { client_id: m.client_id, plateforme: m.plateforme, libelle: m.libelle, force: sansRattachement });
      }
      setModale(null);
      await chargerEtat(); await charger(nb);          // même nombre de lignes, même conteneur : la position de défilement est conservée
      setLigneMaj(m.numero || m.cle);
      toast.success("Enregistré");
    } catch (e) { erreur(e); }
  };
  const retirerLien = async (l) => { try { await apiClient.delete(`/admin/transactions-sms/liens/${l.id}`); await chargerEtat(); charger(nb); } catch (e) { erreur(e); } };
  const exporter = async () => {
    try {
      const { data } = await apiClient.get("/admin/transactions-sms/export.csv", { params, responseType: "blob" });
      const a = document.createElement("a"); a.href = URL.createObjectURL(data); a.download = "transactions_sms.csv"; a.click(); URL.revokeObjectURL(a.href);
    } catch (e) { erreur(e); }
  };
  const choisirBarre = (cle) => {
    setBarre(cle);
    const [a, m, j] = cle.split("-");
    const fin = j ? cle : iso(new Date(Date.UTC(+a, +m, 0)));
    setFiltres((f) => ({ ...f, periode: "perso", du: j ? cle : `${cle}-01`, au: fin }));
  };

  if (!etat) return <div className="p-6 text-sm text-slate-500">Chargement…</div>;
  // Clients de SAWALI qui ont au moins un numéro associé (pour le filtre)
  const clientsAssocies = [...new Map(etat.liens.filter((l) => l.client_id).map((l) => [l.client_id, { id: l.client_id, nom: l.client_nom }])).values()];
  const select = "mt-1 w-full rounded border border-slate-300 px-2 py-1 text-sm";

  return (
    <div className="mx-auto max-w-5xl space-y-5 p-4 md:p-6" data-testid="transactions-sms">
      <div>
        <h1 className="font-display text-xl font-bold">Transactions SMS</h1>
        <p className="text-sm text-slate-600">Paiements lus dans les SMS d'un téléphone (application Concentration, onglet Paiements → « Envoyer à SAWALI »). Réservé à l'administrateur.</p>
      </div>

      <EvaluationTermeSms />

      {/* Filtres : mêmes critères que l'historique d'auRor + téléphone et plateforme associée */}
      <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4" data-testid="filtres">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <label className="text-sm">Période<select className={select} value={filtres.periode} onChange={(e) => modifier("periode", e.target.value)}>{PERIODES.map(([v, n]) => <option key={v} value={v}>{n}</option>)}</select></label>
          {filtres.periode === "perso" && (<>
            <label className="text-sm">Du<input type="date" className={select} value={filtres.du} max={filtres.au || undefined} onChange={(e) => modifier("du", e.target.value)} /></label>
            <label className="text-sm">Au<input type="date" className={select} value={filtres.au} min={filtres.du || undefined} onChange={(e) => modifier("au", e.target.value)} /></label>
          </>)}
          <label className="text-sm">Opérateur<select className={select} value={filtres.operateur} onChange={(e) => modifier("operateur", e.target.value)}><option value="">Tous les opérateurs</option>{etat.operateurs.map((o) => <option key={o}>{o}</option>)}</select></label>
          <label className="text-sm">Sens<select className={select} value={filtres.genre} onChange={(e) => modifier("genre", e.target.value)}><option value="">Dépenses et recettes</option><option value="DEPENSE">Dépenses</option><option value="RECETTE">Recettes</option></select></label>
          <label className="text-sm">Téléphone<select className={select} value={filtres.source} onChange={(e) => modifier("source", e.target.value)}><option value="">Tous les téléphones</option>{etat.sources.map((s) => <option key={s.id} value={s.id}>{s.nom}</option>)}</select></label>
          <label className="text-sm">Catégorie de SMS<select className={select} value={filtres.categorie} onChange={(e) => modifier("categorie", e.target.value)} data-testid="filtre-categorie">
            <option value="">Transactions seulement</option><option value="toutes">Toutes les catégories</option><option value="promo">Promos seulement</option><option value="alerte">Alertes seulement</option><option value="message">Messages seulement</option></select></label>
          <label className="text-sm">Association<select className={select} value={filtres.plateforme} onChange={(e) => modifier("plateforme", e.target.value)}>
            <option value="">Toutes</option><option value="*lie">Associées à une plateforme</option><option value="*non_lie">Non associées</option>{etat.plateformes.map((p) => <option key={p.code} value={p.code}>{p.nom}</option>)}
            {clientsAssocies.map((c) => <option key={c.id} value={`client:${c.id}`}>Client : {c.nom}</option>)}</select></label>
          <label className="text-sm sm:col-span-2 lg:col-span-3">Bénéficiaire, numéro, transaction ou texte du SMS
            <input className={select} value={recherche} placeholder="Ex. : pharmacie, +226 70 11 22 33, MP261113" onChange={(e) => setRecherche(e.target.value)} /></label>
        </div>
        <div className="boutons-distincts flex flex-wrap gap-2">
          <button type="button" className="rounded border border-slate-300 px-3 py-1 text-sm" onClick={actualiser} disabled={actualisation}><RefreshCw className="mr-1 inline h-4 w-4" />Actualiser</button>
          {filtreActif && <button type="button" className="rounded border border-slate-300 px-3 py-1 text-sm" onClick={() => { setFiltres(PAS_DE_FILTRE); setRecherche(""); setBarre(null); }}><RotateCcw className="mr-1 inline h-4 w-4" />Réinitialiser les filtres</button>}
          <button type="button" className="rounded border border-slate-300 px-3 py-1 text-sm" onClick={exporter}><Download className="mr-1 inline h-4 w-4" />Exporter en CSV</button>
        </div>
      </section>

      {!donnees ? <div className="text-sm text-slate-500">Chargement…</div> : donnees.total === 0 ? (
        <p className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-slate-600">Aucune transaction pour ces critères. {etat.sources.length === 0 ? "Commencez par ajouter un téléphone source ci-dessous." : ""}</p>
      ) : (<>
        <section className="grid grid-cols-2 gap-3 md:grid-cols-3" data-testid="chiffres">
          <Chiffre titre="Transactions" valeur={`${t.nombre} (${t.nb_depenses} dép. · ${t.nb_recettes} rec.)`} />
          <Chiffre titre="Dépenses" valeur={fcfa(t.depenses)} couleur="#D64545" />
          <Chiffre titre="Recettes" valeur={fcfa(t.recettes)} couleur="#2E9E6B" />
          <Chiffre titre="Solde net" valeur={`${t.net >= 0 ? "+" : "−"} ${fcfa(Math.abs(t.net))}`} couleur={t.net >= 0 ? "#2E9E6B" : "#D64545"} />
          <Chiffre titre="Dépense moyenne" valeur={fcfa(t.depense_moyenne)} />
          <Chiffre titre="Plus grosse dépense" valeur={fcfa(t.plus_grosse)} />
        </section>

        <section className="space-y-2">
          <h2 className="text-lg font-bold">Par opérateur</h2>
          <div className="grid gap-3 sm:grid-cols-3">
            {stats.par_operateur.map((o, i) => (
              <button key={o.operateur} type="button" onClick={() => modifier("operateur", filtres.operateur === o.operateur ? "" : o.operateur)}
                className={`rounded-xl border p-3 text-left ${filtres.operateur === o.operateur ? "border-orange-400 bg-orange-50" : "border-slate-200 bg-white hover:bg-sky-50"}`}>
                <div className="flex items-center gap-2 font-semibold"><span className="h-3 w-3 rounded-full" style={{ background: COULEURS[i % COULEURS.length] }} />{o.operateur}</div>
                <div className="text-2xl font-bold tabular-nums">{o.nombre} <span className="text-sm font-medium text-slate-500">transaction(s)</span></div>
                <div className="text-xs text-slate-600">Dépenses {fcfa(o.depenses)} · Recettes {fcfa(o.recettes)}</div>
              </button>
            ))}
          </div>
        </section>

        <section className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-bold">Activité</h2>
            <div className="boutons-distincts flex flex-wrap gap-2 text-sm">
              <button type="button" className={`rounded border px-2 py-1 ${!parMois ? "bg-slate-900 text-white" : ""}`} onClick={() => { setParMois(false); setBarre(null); }}><Calendar className="mr-1 inline h-4 w-4" />Par jour</button>
              <button type="button" className={`rounded border px-2 py-1 ${parMois ? "bg-slate-900 text-white" : ""}`} onClick={() => { setParMois(true); setBarre(null); }}><CalendarDays className="mr-1 inline h-4 w-4" />Par mois</button>
              <button type="button" className={`rounded border px-2 py-1 ${!enNombre ? "bg-slate-900 text-white" : ""}`} onClick={() => setEnNombre(false)}><Banknote className="mr-1 inline h-4 w-4" />Montant</button>
              <button type="button" className={`rounded border px-2 py-1 ${enNombre ? "bg-slate-900 text-white" : ""}`} onClick={() => setEnNombre(true)}><Hash className="mr-1 inline h-4 w-4" />Nombre</button>
            </div>
          </div>
          <Histogramme barres={stats.barres.slice(parMois ? -24 : -60)} enNombre={enNombre} choisie={barre} surChoix={choisirBarre} />
          <p className="text-xs text-slate-500"><span className="text-red-600">■</span> dépenses · <span className="text-emerald-600">■</span> recettes · touchez une barre pour filtrer sur ce {parMois ? "mois" : "jour"}.</p>
        </section>

        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-bold">Classements</h2>
            <select className="rounded border border-slate-300 px-2 py-1 text-sm" value={classement} onChange={(e) => setClassement(e.target.value)} aria-label="Sens du classement">
              <option value="DEPENSE">Dépenses (bénéficiaires)</option><option value="RECETTE">Recettes (expéditeurs)</option></select>
          </div>
          <Camembert parts={stats.parts} total={stats.total_classement} />
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
              <p className="px-4 pt-3 font-semibold">Top 10 des {classement === "DEPENSE" ? "bénéficiaires" : "expéditeurs"}</p>
              <table className="tableau w-full text-sm"><thead><tr className="text-left"><ThTri cle="rang" tri={triTiers.tri} onTri={triTiers.basculer}>#</ThTri><ThTri cle="nom" tri={triTiers.tri} onTri={triTiers.basculer}>Nom</ThTri><ThTri cle="total" tri={triTiers.tri} onTri={triTiers.basculer} droite>Total</ThTri></tr></thead>
                <tbody>{triTiers.lignes.map((x) => (
                  <tr key={x.nom} className="cursor-pointer border-t border-slate-100" onClick={() => setRecherche(x.nom)}>
                    <td className="p-2">{x.rang}</td><td className="p-2">{x.nom}<div className="text-xs text-slate-500">{x.nombre} paiement(s)</div></td><td className="p-2 text-right font-semibold tabular-nums">{fcfa(x.total)}</td></tr>))}</tbody></table>
            </div>
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
              <p className="px-4 pt-3 font-semibold">Top 10 des montants</p>
              <table className="tableau w-full text-sm"><thead><tr className="text-left"><ThTri cle="rang" tri={triMontants.tri} onTri={triMontants.basculer}>#</ThTri><ThTri cle="nom" tri={triMontants.tri} onTri={triMontants.basculer}>Nom</ThTri><ThTri cle="montant" tri={triMontants.tri} onTri={triMontants.basculer} droite>Montant</ThTri></tr></thead>
                <tbody>{triMontants.lignes.map((x, i) => (
                  <tr key={`${x.ms}-${i}`} className="border-t border-slate-100"><td className="p-2">{x.rang}</td><td className="p-2">{x.tiers || "—"}<div className="text-xs text-slate-500">{x.operateur} · {dateHeure(x.ms)}</div></td>
                    <td className="p-2 text-right font-semibold tabular-nums">{fcfa(x.montant)}</td></tr>))}</tbody></table>
            </div>
          </div>
        </section>

        <section className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-bold">{filtres.categorie === "toutes" ? "Tous les SMS" : filtres.categorie ? `${(LIBELLE_CATEGORIE[filtres.categorie] || filtres.categorie)}s` : "Transactions"} ({donnees.total})</h2>
            {/* Lot 645 : bouton placé au-dessus du tableau, sans avoir à remonter aux filtres */}
            <button type="button" className="rounded border border-sky-600 bg-white px-3 py-1 text-sm font-semibold text-sky-700 disabled:opacity-50" onClick={actualiser} disabled={actualisation} data-testid="actualiser-tableau">
              <RefreshCw className={`mr-1 inline h-4 w-4 ${actualisation ? "animate-spin" : ""}`} />Actualiser</button>
          </div>
          {/* Bandeau des SMS sortis du décompte : toujours visible ; chaque pastille est un FILTRE (clic = n'afficher que cette catégorie, second clic = retour aux transactions) */}
          {Object.keys(donnees.exclus || {}).length > 0 && (
            <p className="flex flex-wrap items-center gap-2 rounded-lg bg-slate-100 p-2 text-sm text-slate-700" data-testid="bandeau-exclus">
              <span>SMS sortis du décompte :</span>
              {Object.entries(donnees.exclus).map(([cat, n]) => (
                <button key={cat} type="button" aria-pressed={filtres.categorie === cat} data-testid={`pastille-filtre-${cat}`}
                  title={filtres.categorie === cat ? "Retour aux transactions" : `N'afficher que : ${(LIBELLE_CATEGORIE[cat] || cat).toLowerCase()}s`}
                  onClick={() => modifier("categorie", filtres.categorie === cat ? "" : cat)}
                  className={`rounded-full px-2 py-0.5 text-xs font-semibold ${filtres.categorie === cat ? "bg-slate-700 text-white" : "bg-slate-300 text-slate-700 hover:bg-slate-400"}`}>
                  {n} {(LIBELLE_CATEGORIE[cat] || cat).toLowerCase()}{n > 1 ? "s" : ""}</button>))}
              {filtres.categorie !== "toutes" && <button type="button" className="underline" onClick={() => modifier("categorie", "toutes")}><Eye className="mr-1 inline h-4 w-4" />Afficher tout</button>}
              {filtres.categorie !== "" && <button type="button" className="underline" onClick={() => modifier("categorie", "")}><RotateCcw className="mr-1 inline h-4 w-4" />Transactions seulement</button>}
            </p>
          )}
          {filtres.categorie !== "" && <p className="text-xs text-slate-500" data-testid="note-decompte">Les chiffres clés et les graphiques de cette page ne comptent que les transactions : les SMS hors décompte (gris) y sont toujours exclus.</p>}
          {/* Tableau DÉFILANT (hauteur limitée, en-tête figé) : la page n'est plus entraînée vers le bas par une longue liste */}
          <div className="max-h-[70vh] overflow-auto rounded-xl border border-slate-200 bg-white [&_thead_th]:sticky [&_thead_th]:top-0 [&_thead_th]:z-10 [&_thead_th]:bg-sky-50" data-testid="liste-defilante">
            <table className="tableau w-full text-sm" data-testid="liste">
              <thead><tr className="text-left">{[["date", "Date"], ["operateur", "Opérateur"], ["beneficiaire", "Bénéficiaire / expéditeur"], ["numero", "Numéro"], ["association", "Association"]].map(([k, n]) => <ThTri key={k} cle={k} tri={tri} onTri={(c) => setTri((t) => basculerTri(t, c))}>{n}</ThTri>)}<ThTri cle="montant" tri={tri} onTri={(c) => setTri((t) => basculerTri(t, c))} droite>Montant</ThTri></tr></thead>
              <tbody>{donnees.transactions.map((p, i) => (
                <React.Fragment key={`${p.ms}-${i}`}>
                <tr aria-selected={selection === `${p.ms}-${i}`} className={`cursor-pointer border-t border-slate-100 ${p.categorie && p.categorie !== "transaction" ? "text-slate-400" : ""} ${ligneMaj && p.numero === ligneMaj ? "animate-pulse bg-amber-100" : ""}`} onClick={() => setSelection(`${p.ms}-${i}`)}>
                  <td className="whitespace-nowrap p-2">{dateHeure(p.ms)}
                    {p.corps && <button type="button" className="mt-1 block text-xs underline" title="Voir le texte du SMS" aria-expanded={smsOuvert === `${p.ms}-${i}`} data-testid="voir-sms"
                      onClick={(e) => { e.stopPropagation(); setSmsOuvert((v) => (v === `${p.ms}-${i}` ? "" : `${p.ms}-${i}`)); }}><MessageSquare className="mr-1 inline h-3.5 w-3.5" />SMS</button>}
                    <button type="button" className="mt-1 block text-xs underline" title="Corriger le type de ce SMS (transaction, promo, alerte, message)" data-testid="corriger-type"
                      onClick={(e) => { e.stopPropagation(); setModale({ mode: "categorie", sms: p.corps, tx_id: p.id, categorie: p.categorie, categorie0: p.categorie, categorie_auto: p.categorie_auto, numero: p.numero, client_id: "", plateforme: "", libelle: "" }); }}><Tag className="mr-1 inline h-3.5 w-3.5" />Type</button></td><td className="p-2">{p.operateur}</td>
                  <td className="p-2">{p.categorie && p.categorie !== "transaction" && <span className="mr-2 rounded-full bg-slate-200 px-2 py-0.5 align-middle text-xs font-semibold uppercase text-slate-500" title={p.corrigee ? "Catégorie corrigée à la main" : "Reconnu automatiquement : hors décompte"} data-testid="pastille-categorie">{(LIBELLE_CATEGORIE[p.categorie] || p.categorie).toLowerCase()}</span>}{p.tiers || "—"}{p.reference && <div className="font-mono text-xs text-slate-500">{p.reference}</div>}</td>
                  <td className="p-2 font-mono text-xs">{p.numero ? (<>{p.numero_affiche || p.numero} {p.associe
                    /* Déjà lié (client ou plateforme) : plus de « Associer » ; « Modifier » ouvre l'association dans le tableau des associations */
                    ? <button type="button" className="underline" title="Modifier l'association de ce numéro" data-testid="modifier-association"
                        onClick={(e) => { e.stopPropagation(); const l = etat.liens.find((x) => x.id === p.lien_id); if (l) setModale({ mode: "modifier", id: l.id, sms: p.corps, tx_id: p.id, categorie: p.categorie, categorie0: p.categorie, categorie_auto: p.categorie_auto, cle_affichee: l.cle_affichee || l.cle, numero: p.numero, client_id: l.client_id || "", plateforme: l.plateforme || "", libelle: l.libelle || "" }); }}><Pencil className="mr-1 inline h-4 w-4" />Modifier</button>
                    : <button type="button" className="underline" title="Associer ce numéro à une plateforme" onClick={(e) => { e.stopPropagation(); setModale({ mode: "creer", sms: p.corps, tx_id: p.id, categorie: p.categorie, categorie0: p.categorie, categorie_auto: p.categorie_auto, cle: p.numero_affiche || p.numero, numero: p.numero, pays: "226", client_id: "", plateforme: "", libelle: "" }); }}><Link2 className="mr-1 inline h-4 w-4" />Associer</button>}</>) : "—"}</td>
                  <td className="p-2">{p.associe ? <span className="rounded-full bg-sky-100 px-2 py-0.5 text-xs">{[p.client_nom, p.plateforme].filter(Boolean).join(" · ") || p.lien_libelle}</span> : "—"}</td>
                  <td className={`p-2 text-right font-semibold tabular-nums ${p.categorie && p.categorie !== "transaction" ? "text-slate-400" : p.genre === "RECETTE" ? "text-emerald-700" : "text-red-700"}`}>{p.categorie && p.categorie !== "transaction" ? "" : (p.genre === "RECETTE" ? "+ " : "− ")}{fcfa(p.montant)}</td></tr>
                {smsOuvert === `${p.ms}-${i}` && (
                  <tr className="border-t border-slate-100 bg-slate-50" data-testid="sms-detail"><td colSpan={6} className="p-3">
                    <div className="flex items-start gap-3">
                      <p className="flex-1 whitespace-pre-wrap break-words text-sm text-slate-800"><span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-500">SMS reçu de {p.adresse || "—"}</span>{p.corps}</p>
                      <button type="button" className="shrink-0 rounded border border-slate-300 px-2 py-1 text-xs" title="Copier le texte du SMS" onClick={() => { navigator.clipboard?.writeText(p.corps).then(() => toast.success("Texte du SMS copié")).catch(() => toast.error("Copie impossible")); }}><Copy className="mr-1 inline h-3.5 w-3.5" />Copier</button>
                    </div>
                  </td></tr>
                )}
                </React.Fragment>))}</tbody>
            </table>
          </div>
          {donnees.total > nb && <button type="button" className="w-full rounded border border-slate-300 py-2 text-sm" onClick={plusDe}><ChevronsDown className="mr-1 inline h-4 w-4" />Afficher plus ({donnees.total - nb} restantes)</button>}
        </section>
      </>)}

      {/* Associer un numéro (ou un nom) à une plateforme : celle-ci retrouve ses paiements sans les ressaisir */}
      <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4" data-testid="liens">
        <h2 className="text-lg font-bold">Associer un numéro à un client ou à une plateforme</h2>
        <p className="text-sm text-slate-600">Le numéro (avec ou sans indicatif : choisissez le pays, ou écrivez « +indicatif » dans le champ) ou le nom du payeur est lié à un CLIENT de SAWALI (liste « Clients ») et / ou à une PLATEFORME (ALBARKA…). Une plateforme liée à un client (fiche de l'émetteur) retrouve les paiements des numéros de ce client sans les ressaisir (ex. Services Web d'ALBARKA) ; elle ne voit jamais le texte des SMS.</p>
        {suggestions.length > 0 && (
          <div className="space-y-2 rounded-lg border border-sky-300 bg-sky-50 p-3" data-testid="suggestions">
            <div className="text-sm font-semibold">Payeurs de numéro connu, pas encore associés</div>
            <table className="tableau w-full text-sm"><thead><tr className="text-left"><ThTri cle="numero" tri={triSuggestions.tri} onTri={triSuggestions.basculer}>Numéro</ThTri><ThTri cle="client" tri={triSuggestions.tri} onTri={triSuggestions.basculer}>Client de SAWALI</ThTri><ThTri cle="nombre" tri={triSuggestions.tri} onTri={triSuggestions.basculer} droite>Paiements</ThTri><ThTri cle="total" tri={triSuggestions.tri} onTri={triSuggestions.basculer} droite>Reçu (FCFA)</ThTri><th className="p-2" /></tr></thead>
              <tbody>{triSuggestions.lignes.map((x) => (<tr key={x.numero + x.client_id} className="border-t border-sky-100"><td className="p-2 font-mono text-xs">{x.numero_affiche || x.numero}</td><td className="p-2">{x.client_nom}</td>
                <td className="p-2 text-right tabular-nums">{x.nombre}</td><td className="p-2 text-right tabular-nums">{Number(x.total).toLocaleString("fr-FR")}</td>
                <td className="p-2 text-right"><button type="button" className="underline" onClick={() => associerSuggestion(x)}><Link2 className="mr-1 inline h-4 w-4" />Associer à ce client</button></td></tr>))}</tbody></table>
          </div>
        )}
        <div className="grid gap-3 md:grid-cols-6">
          <label className="text-sm">Pays (indicatif)<select className={select} value={lien.pays} onChange={(e) => setLien({ ...lien, pays: e.target.value })} data-testid="lien-pays">{etat.pays.map((x) => <option key={x.code} value={x.ind}>{x.nom} (+{x.ind})</option>)}</select></label>
          <label className="text-sm">Numéro ou nom<input className={select} value={lien.cle} placeholder="70 11 22 33 ou +33 6 12 34 56 78" onChange={(e) => setLien({ ...lien, cle: e.target.value })} data-testid="lien-cle" /></label>
          <label className="text-sm">Client de SAWALI<select className={select} value={lien.client_id} onChange={(e) => setLien({ ...lien, client_id: e.target.value })} data-testid="lien-client"><option value="">Aucun</option>{etat.clients.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}</select></label>
          <label className="text-sm">Plateforme<select className={select} value={lien.plateforme} onChange={(e) => setLien({ ...lien, plateforme: e.target.value })} data-testid="lien-plateforme"><option value="">Aucune</option>{etat.plateformes.map((p) => <option key={p.code} value={p.code}>{p.nom}</option>)}</select></label>
          <label className="text-sm">Libellé (facultatif)<input className={select} value={lien.libelle} placeholder="Ex. Cabinet Dr BADINI" onChange={(e) => setLien({ ...lien, libelle: e.target.value })} /></label>
          <div className="flex items-end"><button type="button" className="w-full rounded bg-slate-900 px-3 py-1.5 text-sm text-white disabled:opacity-50" disabled={!lien.cle.trim() || (!lien.plateforme && !lien.client_id)} onClick={creerLien}><Link2 className="mr-1 inline h-4 w-4" />Associer</button></div>
        </div>
        {etat.liens.length > 0 && (
          <table className="tableau w-full text-sm"><thead><tr className="text-left"><ThTri cle="cle" tri={triLiens.tri} onTri={triLiens.basculer}>Numéro / nom</ThTri><ThTri cle="client" tri={triLiens.tri} onTri={triLiens.basculer}>Client de SAWALI</ThTri><ThTri cle="plateforme" tri={triLiens.tri} onTri={triLiens.basculer}>Plateforme</ThTri><ThTri cle="libelle" tri={triLiens.tri} onTri={triLiens.basculer}>Libellé</ThTri><th className="p-2" /></tr></thead>
            <tbody>{triLiens.lignes.map((l) => (<tr key={l.id} className="border-t border-slate-100"><td className="p-2 font-mono text-xs">{l.cle_affichee || l.cle}</td>
              <td className="p-2">{l.client_nom || "—"}</td><td className="p-2">{l.plateforme || "—"}</td><td className="p-2">{l.libelle}</td>
              <td className="p-2 text-right whitespace-nowrap"><button type="button" className="mr-3 underline" onClick={() => setModale({ mode: "modifier", id: l.id, cle_affichee: l.cle_affichee || l.cle, numero: "", client_id: l.client_id || "", plateforme: l.plateforme || "", libelle: l.libelle || "" })} title="Modifier le client, la plateforme ou le libellé" data-testid={`modifier-lien-${l.id}`}><Pencil className="mr-1 inline h-4 w-4" />Modifier</button><button type="button" className="underline" onClick={() => retirerLien(l)}><Trash2 className="mr-1 inline h-4 w-4" />Retirer</button></td></tr>))}</tbody></table>
        )}
      </section>

      {/* Téléphones source : un identifiant et une clé, montrés UNE SEULE FOIS, à saisir dans Concentration */}
      <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4" data-testid="sources">
        <h2 className="text-lg font-bold">Téléphones source</h2>
        <p className="text-sm text-slate-600">Ajoutez un téléphone, puis saisissez son identifiant et sa clé dans Concentration (onglet Paiements → « Envoi à SAWALI »). La clé n'est montrée qu'une fois.</p>
        <div className="flex flex-wrap gap-2">
          <input className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1 text-sm" placeholder="Nom du téléphone (ex. Téléphone du bureau)" value={nomTel} onChange={(e) => setNomTel(e.target.value)} />
          <button type="button" className="rounded bg-slate-900 px-3 py-1.5 text-sm text-white disabled:opacity-50" disabled={nomTel.trim().length < 2} onClick={creerTel}><Plus className="mr-1 inline h-4 w-4" />Ajouter</button>
        </div>
        {cleAffichee && (
          <div className="space-y-1 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm" data-testid="cle-affichee">
            <div className="font-semibold">À noter maintenant : cette clé ne sera plus jamais affichée.</div>
            <div>Identifiant : <span className="font-mono font-bold">{cleAffichee.id}</span></div>
            <div>Clé : <span className="break-all font-mono font-bold">{cleAffichee.cle}</span></div>
            <button type="button" className="underline" onClick={() => setCleAffichee(null)}><Check className="mr-1 inline h-4 w-4" />J'ai noté, fermer</button>
          </div>
        )}
        {etat.sources.length > 0 && (
          <table className="tableau w-full text-sm"><thead><tr className="text-left"><ThTri cle="nom" tri={triSources.tri} onTri={triSources.basculer}>Téléphone</ThTri><ThTri cle="id" tri={triSources.tri} onTri={triSources.basculer}>Identifiant</ThTri><ThTri cle="envoi" tri={triSources.tri} onTri={triSources.basculer}>Dernier envoi</ThTri><ThTri cle="recues" tri={triSources.tri} onTri={triSources.basculer} droite>Reçues</ThTri><th className="p-2" /></tr></thead>
            <tbody>{triSources.lignes.map((s) => (<tr key={s.id} className="border-t border-slate-100"><td className="p-2">{editTel?.id === s.id
                ? <input className="w-full rounded border border-slate-300 px-2 py-1 text-sm" value={editTel.nom} autoFocus onChange={(e) => setEditTel({ ...editTel, nom: e.target.value })} onKeyDown={(e) => { if (e.key === "Enter" && editTel.nom.trim().length >= 2) enregistrerTel(); if (e.key === "Escape") setEditTel(null); }} data-testid="edit-tel-nom" />
                : s.nom}</td><td className="p-2 font-mono text-xs">{s.id}</td>
              <td className="p-2"><div>{s.dernier_envoi ? new Date(s.dernier_envoi).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "jamais"}</div><PuceEnvoi iso={s.dernier_envoi} /></td><td className="p-2 text-right tabular-nums">{s.recues || 0}</td>
              <td className="p-2 text-right whitespace-nowrap">{editTel?.id === s.id
                ? (<><button type="button" className="mr-3 underline" disabled={editTel.nom.trim().length < 2} onClick={enregistrerTel} data-testid="edit-tel-ok"><Save className="mr-1 inline h-4 w-4" />Enregistrer</button><button type="button" className="underline" onClick={() => setEditTel(null)}><X className="mr-1 inline h-4 w-4" />Annuler</button></>)
                : (<><button type="button" className="mr-3 underline" onClick={() => setEditTel({ id: s.id, nom: s.nom })} title="Modifier l'intitulé du téléphone" data-testid={`modifier-tel-${s.id}`}><Pencil className="mr-1 inline h-4 w-4" />Modifier</button><button type="button" className="underline" onClick={() => retirerTel(s)}><Trash2 className="mr-1 inline h-4 w-4" />Retirer</button></>)}</td></tr>))}</tbody></table>
        )}
      </section>

      {/* Fenêtre modale centrée : association d'un numéro à un client / une plateforme (règle 11 : max-w-xl, 85 % de la hauteur, défilement dans la fenêtre) */}
      {modale && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4" role="dialog" aria-modal="true" onClick={() => setModale(null)} onKeyDown={(e) => e.key === "Escape" && setModale(null)} data-testid="modale-association">
          <div className="max-h-[85dvh] w-full max-w-xl space-y-4 overflow-y-auto rounded-xl bg-white p-5 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <h2 className="text-lg font-bold"><Link2 className="mr-2 inline h-5 w-5 text-sky-700" />{modale.mode === "creer" ? "Associer ce numéro" : modale.mode === "categorie" ? "Type de ce SMS" : "Modifier l'association"}</h2>
            {modale.mode !== "categorie" && <p className="rounded-lg bg-slate-50 p-2 font-mono text-sm">{modale.mode === "creer" ? modale.cle : modale.cle_affichee}</p>}
            {modale.sms && <p className="max-h-32 overflow-y-auto whitespace-pre-wrap break-words rounded-lg border border-slate-200 bg-slate-50 p-2 text-xs text-slate-700" data-testid="modale-sms"><span className="block font-semibold uppercase tracking-wide text-slate-500">SMS reçu</span>{modale.sms}</p>}
            <div className="grid gap-3 sm:grid-cols-2">
              {modale.tx_id && (
                <label className="text-sm sm:col-span-2">Type de SMS<select className={select} value={modale.categorie} onChange={(e) => setModale({ ...modale, categorie: e.target.value, avertir: false })} data-testid="modale-categorie">
                  {CATEGORIES.map(([v, n]) => <option key={v} value={v}>{n}{v === modale.categorie_auto ? " (reconnu automatiquement)" : ""}</option>)}</select>
                  <span className="text-xs text-slate-500">Seules les transactions comptent dans les totaux ; promos, alertes et messages sont gardés mais sortis du décompte.</span></label>
              )}
              {modale.mode !== "categorie" && (<>
              <label className="text-sm sm:col-span-2">Client de SAWALI<select className={select} value={modale.client_id} onChange={(e) => setModale({ ...modale, client_id: e.target.value })} data-testid="modale-client"><option value="">Aucun</option>{etat.clients.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}</select></label>
              <label className="text-sm">Plateforme<select className={select} value={modale.plateforme} onChange={(e) => setModale({ ...modale, plateforme: e.target.value })} data-testid="modale-plateforme"><option value="">Aucune</option>{etat.plateformes.map((p) => <option key={p.code} value={p.code}>{p.nom}</option>)}</select></label>
              <label className="text-sm">Libellé (facultatif)<input className={select} value={modale.libelle} placeholder="Ex. Cabinet Dr BADINI" onChange={(e) => setModale({ ...modale, libelle: e.target.value })} /></label>
              </>)}
            </div>
            {modale.avertir && (
              <p className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900" data-testid="modale-avertissement">
                Aucun client de SAWALI ni aucune plateforme n'est choisi : ce numéro sera enregistré <b>sans rattachement</b> (libellé seul). Voulez-vous forcer l'enregistrement ?
              </p>
            )}
            <div className="flex justify-end gap-3">
              <button type="button" className="rounded border border-slate-300 px-3 py-1.5 text-sm" onClick={() => setModale(null)}><X className="mr-1 inline h-4 w-4" />Annuler</button>
              {modale.avertir
                ? <button type="button" className="rounded bg-amber-600 px-3 py-1.5 text-sm text-white" onClick={() => enregistrerModale(true)} data-testid="modale-forcer"><Save className="mr-1 inline h-4 w-4" />Forcer l'enregistrement</button>
                : <button type="button" className="rounded bg-slate-900 px-3 py-1.5 text-sm text-white disabled:opacity-50" disabled={!(modale.client_id || modale.plateforme || modale.libelle.trim() || (modale.tx_id && modale.categorie !== modale.categorie0))} onClick={() => enregistrerModale(false)} data-testid="modale-enregistrer"><Save className="mr-1 inline h-4 w-4" />Enregistrer</button>}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
