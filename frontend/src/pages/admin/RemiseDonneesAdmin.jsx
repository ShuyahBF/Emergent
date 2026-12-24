/*
  Lot 596 — « Remise Des Données » : remettre à un client SES données (Aizenta, Biolog ou e-Kol). Portage du module d'e-Kol, sans contrat de rupture.
  Cinq onglets :
    1. Exporter  : 1) plateforme, 2) client, 3) table, 4) colonnes et formats → fichiers Excel / JSON conservés. Tables et colonnes = celles de
                   l'« Explorateur de schéma » de Loois ; une table pas encore remontée se demande d'un clic (synchro) ;
    2. Fichiers  : télécharger (un par un ou en ZIP pour une clé USB), partager, supprimer ;
    3. Partages  : lien signé (10 jours au plus), numéros autorisés obligatoires, message, révocation ;
    4. Messages  : suivi des messages WhatsApp (envoyé, remis, lu, non remis) ;
    5. Journal   : chaque accès et téléchargement, blocage d'adresses IP et de numéros.
  Données : les tables que Loois synchronise vers SAWALI. API : /admin/remise-donnees (backend/routes/remise_donnees.py).
  Parallèle WinDev : une fenêtre à onglets ; chaque tableau est une table avec ses boutons de ligne.
*/
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Ban, Check, CheckSquare, Copy, Database, Download, FileArchive, FileJson, FileSpreadsheet, FilePlus, FolderOpen, Link2, MessageCircle, Package, Pencil, RefreshCw, Save, ScrollText, Send, Share2, Square, Table2, Trash2, Unlock, X } from "lucide-react";
import { toast } from "sonner";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { apiClient } from "@/lib/api";
import ThTri from "@/components/ThTri";
import { useTri } from "@/lib/tri";

const API = "/admin/remise-donnees";
const champ = "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF] focus:border-[#1E90FF] disabled:bg-slate-100";
const carte = "rounded-xl border border-slate-200 bg-white p-4 shadow-sm";
const erreurDe = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const nb = (n) => Number(n || 0).toLocaleString("fr-FR");
const jour = (iso) => (iso ? new Date(iso).toLocaleDateString("fr-FR") : "");
const dateHeure = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "");
const mo = (octets) => `${(octets / 1024 / 1024).toFixed(1).replace(".", ",")} Mo`;
const lignesDe = (texte) => String(texte || "").split(/[\n;,]+/).map((x) => x.trim()).filter(Boolean);
const lienComplet = (lien) => `${window.location.origin}${lien}`;
const somme = (liste, cle) => liste.reduce((s, x) => s + (Number(x[cle]) || 0), 0);

const ONGLETS = [["exporter", "Exporter", Database], ["fichiers", "Fichiers", FolderOpen], ["partages", "Partages", Share2], ["messages", "Messages", MessageCircle], ["journal", "Journal Et Blocages", ScrollText]];
const EVENEMENTS = {
  synchro_demandee: "Synchronisation demandée", export_cree: "Export créé", export_supprime: "Export supprimé", partage_cree: "Partage créé", partage_revoque: "Partage révoqué", fichier_ajoute: "Fichier ajouté au partage", numeros_modifies: "Numéros modifiés",
  message_envoye: "Message envoyé", code_envoye: "Code envoyé", code_echec_envoi: "Échec d'envoi du code", code_refuse: "Code refusé",
  code_refuse_numero_non_autorise: "Numéro non autorisé", connexion: "Connexion", telechargement: "Téléchargement", telechargement_admin: "Téléchargement (administrateur)",
  telechargement_echec: "Téléchargement en échec", refus_bloque: "Refus (blocage)", blocage_ajoute: "Blocage ajouté", blocage_retire: "Blocage retiré",
};
const COULEUR_ETAT = { en_cours: "bg-slate-100 text-slate-700", accepte: "bg-sky-100 text-sky-800", envoye: "bg-sky-100 text-sky-800", remis: "bg-emerald-100 text-emerald-800",
  lu: "bg-emerald-200 text-emerald-900", echec: "bg-red-100 text-red-800", refuse: "bg-red-100 text-red-800", bloque: "bg-amber-100 text-amber-800" };

/** Bouton d'action = pictogramme seul, avec info-bulle et description d'accessibilité. */
function Picto({ icone: Icone, titre, onClick, couleur = "text-[#1E90FF] hover:bg-sky-100", disabled, testid }) {
  return (
    <button type="button" onClick={onClick} title={titre} aria-label={titre} disabled={disabled} data-testid={testid} className={`rounded-full p-2 disabled:opacity-30 ${couleur}`}>
      <Icone className="h-4 w-4" aria-hidden="true" />
    </button>
  );
}

/** Bouton avec pictogramme et légende. */
function Bouton({ icone: Icone, children, onClick, plein, rouge, disabled, testid }) {
  const style = plein ? "bg-[#1E90FF] text-white hover:bg-[#1677d9]" : rouge ? "border border-red-300 text-red-700 hover:bg-red-50" : "border border-slate-300 text-[#0A1E3D] hover:bg-slate-50";
  return (
    <button type="button" onClick={onClick} disabled={disabled} data-testid={testid} className={`inline-flex items-center gap-2 rounded-md px-3 py-2 text-sm font-semibold disabled:opacity-40 ${style}`}>
      <Icone className="h-4 w-4" aria-hidden="true" />{children}
    </button>
  );
}

/** Enregistre sur le poste un fichier reçu du serveur. */
function enregistrerSurLePoste(blob, nom) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = nom; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

/** Lit une liste du serveur, avec toasts quand on appuie sur « Actualiser ». */
function useListe(chemin, cle, libelle) {
  const [liste, setListe] = useState(null);
  const charger = useCallback(async (avecToast = false) => {
    if (avecToast) toast.info(`Actualisation : ${libelle} en cours…`);
    try {
      const { data } = await apiClient.get(`${API}/${chemin}`);
      setListe(data[cle]);
      if (avecToast) toast.success(`${data[cle].length} ${libelle} relu(s)`);
    } catch (e) { setListe([]); toast.error(erreurDe(e, "Lecture impossible")); }
  }, [chemin, cle, libelle]);
  useEffect(() => { charger(); }, [charger]);
  return [liste, charger];
}

export default function RemiseDonneesAdmin() {
  const [onglet, setOnglet] = useState("exporter");
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <span className="flex h-11 w-11 items-center justify-center rounded-full bg-[#0A1E3D] text-white"><Package className="h-5 w-5" aria-hidden="true" /></span>
        <div>
          <h1 className="text-xl font-bold text-[#0A1E3D]">Remise Des Données</h1>
          <p className="text-sm text-slate-600">Exporter les données d'un client Aizenta, Biolog ou e-Kol, les conserver, les partager par lien sécurisé. La structure d'une table ne sort que sur demande (« Exporter la structure »).</p>
        </div>
      </div>
      <div role="tablist" className="flex flex-wrap gap-1 border-b border-slate-200">
        {ONGLETS.map(([id, libelle, Icone]) => (
          <button key={id} type="button" role="tab" aria-selected={onglet === id} onClick={() => setOnglet(id)} data-testid={`remise-onglet-${id}`}
                  className={`inline-flex items-center gap-2 rounded-t-md px-4 py-2 text-sm ${onglet === id ? "bg-[#0A1E3D] font-bold text-white" : "text-slate-700 hover:bg-slate-100"}`}>
            <Icone className="h-4 w-4" aria-hidden="true" />
            <span className={onglet === id ? "border-b-2 border-[#1E90FF]" : ""}>{libelle}</span>
          </button>
        ))}
      </div>
      {onglet === "exporter" && <Exporter surCree={() => setOnglet("fichiers")} />}
      {onglet === "fichiers" && <Fichiers surPartage={() => setOnglet("partages")} />}
      {onglet === "partages" && <Partages surMessage={() => setOnglet("messages")} />}
      {onglet === "messages" && <Messages />}
      {onglet === "journal" && <Journal />}
    </div>
  );
}

// ------------------------------------------------------------------ 1. Exporter
function Exporter({ surCree }) {
  const [options, setOptions] = useState(null);
  const [plateforme, setPlateforme] = useState("");
  const [site, setSite] = useState("");
  const [table, setTable] = useState("");
  const [cols, setCols] = useState([]);
  const [coches, setCoches] = useState(new Set());
  const [filtre, setFiltre] = useState("");
  const [formats, setFormats] = useState({ xlsx: true, json: true });
  const [occupe, setOccupe] = useState(false);
  const [etat, setEtat] = useState(null);                  // état de la table choisie : { lignes, synchro_le, demandee }
  const [cherche, setCherche] = useState("");             // filtre de la liste des tables (plusieurs centaines)

  const charger = useCallback(async (avecToast = false) => {
    if (avecToast) toast.info("Actualisation des tables en cours…");
    try {
      const { data } = await apiClient.get(`${API}/options`);
      setOptions(data);
      if (avecToast) toast.success(`${data.plateformes.reduce((s, p) => s + p.clients.length, 0)} client(s) relu(s)`);
    } catch (e) { toast.error(erreurDe(e, "Lecture impossible")); }
  }, []);
  useEffect(() => { charger(); }, [charger]);

  const plate = options?.plateformes.find((p) => p.code === plateforme);
  const clients = plate?.clients || [];
  const client = clients.find((c) => c.site === site);
  const infos = client?.tables || {};
  // Tables du schéma : d'abord celles déjà remontées par le client, puis les demandées, puis les autres
  const rang = (t) => (infos[t.table]?.lignes ? 0 : infos[t.table]?.demandee ? 1 : 2);
  const tables = client ? plate.tables.filter((t) => t.table === table || t.table.toLowerCase().includes(cherche.trim().toLowerCase())).sort((a, b) => rang(a) - rang(b)) : [];
  const choisie = infos[table];
  const libelleTable = (t) => {
    const i = infos[t.table];
    if (i?.lignes) return `${i.exports ? "✔ " : ""}${t.table} — ${nb(i.lignes)} lignes remontées`;
    return `${t.table} — ${i?.demandee ? "synchronisation demandée" : "non remontée"} (${t.colonnes} colonnes)`;
  };
  const viderColonnes = () => { setCols([]); setCoches(new Set()); setFiltre(""); setEtat(null); };

  const chargerColonnes = async (t, garderCoches = false) => {
    setTable(t);
    if (!garderCoches) viderColonnes();
    if (!t) return;
    toast.info("Lecture de la table en cours…");
    try {
      const { data } = await apiClient.get(`${API}/colonnes`, { params: { plateforme, site, table: t } });
      setCols(data.colonnes); setEtat(data);
      // Colonnes du dernier export de cette table pour ce client ; sinon toutes sauf les sensibles
      if (!garderCoches) setCoches(new Set(data.memorisees?.length ? data.memorisees : data.colonnes.filter((c) => !c.sensible).map((c) => c.cle)));
      toast.success(`${data.colonnes.length} colonne(s), ${data.lignes ? `${nb(data.lignes)} ligne(s) remontée(s)` : "aucune ligne remontée"}`);
    } catch (e) { toast.error(erreurDe(e, "Lecture des colonnes impossible")); }
  };
  const demanderSynchro = async () => {
    setOccupe(true);
    try {
      await apiClient.post(`${API}/synchro`, { plateforme, site, table });
      toast.success(`Synchronisation de « ${table} » demandée : l'icône Loois d'un poste du client va la remonter.`);
      await charger();
      await chargerColonnes(table, true);
    } catch (e) { toast.error(erreurDe(e, "Demande impossible")); }
    setOccupe(false);
  };
  const actualiser = async () => { await charger(true); if (table) await chargerColonnes(table, true); };
  const basculer = (cle) => setCoches((s) => { const n = new Set(s); if (n.has(cle)) n.delete(cle); else n.add(cle); return n; });

  // Structure seule (colonnes, types, tailles) : possible même sans aucune ligne remontée
  const exporterStructure = async () => {
    const choix = Object.keys(formats).filter((k) => formats[k]);
    if (!coches.size || !choix.length) { toast.error("Cochez au moins une colonne et un format."); return; }
    setOccupe(true);
    const attente = toast.loading("Export de la structure en cours…");
    try {
      const { data } = await apiClient.post(`${API}/structure`, { plateforme, site, table, colonnes: cols.filter((c) => coches.has(c.cle)).map((c) => c.cle), formats: choix });
      toast.success(`${data.fichiers.length} fichier(s) de structure créé(s) et conservé(s)`, { id: attente });
      surCree();
    } catch (e) { toast.error(erreurDe(e, "Export de la structure impossible"), { id: attente }); }
    setOccupe(false);
  };

  const lancer = async (forcer = false) => {
    const choix = Object.keys(formats).filter((k) => formats[k]);
    if (!coches.size || !choix.length) { toast.error("Cochez au moins une colonne et un format."); return; }
    setOccupe(true);
    const attente = toast.loading("Création des fichiers en cours…");
    try {
      const { data } = await apiClient.post(`${API}/exports`, { plateforme, site, table, colonnes: cols.filter((c) => coches.has(c.cle)).map((c) => c.cle), formats: choix, forcer }, { timeout: 300000 });
      toast.success(`${data.fichiers.length} fichier(s) créé(s) et conservé(s)`, { id: attente });
      surCree();
    } catch (e) {
      toast.dismiss(attente);
      if (e?.response?.status === 409 && !forcer) { if (window.confirm(`${erreurDe(e, "Fichiers existants")}\n\nLes recréer quand même ?`)) { await lancer(true); return; } }
      else toast.error(erreurDe(e, "Création impossible"));
    }
    setOccupe(false);
  };

  if (!options) return <p className="text-sm text-slate-600">Patientez…</p>;
  const visibles = cols.filter((c) => c.cle.toLowerCase().includes(filtre.trim().toLowerCase()));
  const etape = (n, libelle, enfant) => (
    <label className="block">
      <span className="mb-1 flex items-center gap-2 text-xs font-semibold text-slate-700"><span className="flex h-5 w-5 items-center justify-center rounded-full bg-[#1E90FF] text-[11px] text-white">{n}</span>{libelle} <span className="text-red-600">*</span></span>
      {enfant}
    </label>
  );

  return (
    <div className={`${carte} space-y-4`}>
      <div className="grid gap-3 md:grid-cols-3">
        {etape(1, "Plateforme", (
          <select className={champ} value={plateforme} data-testid="remise-plateforme" onChange={(e) => { setPlateforme(e.target.value); setSite(""); setTable(""); viderColonnes(); }}>
            <option value="">— Choisir —</option>
            {options.plateformes.map((p) => <option key={p.code} value={p.code}>{p.libelle} ({p.clients.length} client{p.clients.length > 1 ? "s" : ""})</option>)}
          </select>
        ))}
        {etape(2, "Client", (
          <select className={champ} value={site} disabled={!plateforme} data-testid="remise-client" onChange={(e) => { setSite(e.target.value); setTable(""); viderColonnes(); }}>
            <option value="">— Choisir —</option>
            {clients.map((c) => <option key={c.site} value={c.site}>{c.nom} ({c.site})</option>)}
          </select>
        ))}
        {etape(3, "Table", (
          <span className="space-y-1">
            <input className={champ} value={cherche} disabled={!site} onChange={(e) => setCherche(e.target.value)} placeholder="Chercher une table" aria-label="Chercher une table" data-testid="remise-chercher-table" />
            <select className={`${champ} mt-1`} value={table} disabled={!site} data-testid="remise-table" onChange={(e) => chargerColonnes(e.target.value)}>
              <option value="">— Choisir ({nb(tables.length)} table(s)) —</option>
              {tables.map((t) => <option key={t.table} value={t.table}>{libelleTable(t)}</option>)}
            </select>
          </span>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Bouton icone={RefreshCw} onClick={actualiser}>Actualiser</Bouton>
        {choisie?.lignes > 0 && <span className="text-xs text-slate-600">Dernière synchronisation : {dateHeure(choisie.synchro_le) || "inconnue"}{choisie.exports ? ` · déjà exportée le ${jour(choisie.exporte_le)} (${choisie.formats.join(" + ").toUpperCase()})` : " · jamais exportée"}{choisie.nb_partages ? ` · partagée le ${jour(choisie.partage_le)}` : ""}</span>}
      </div>
      {plateforme && !clients.length && (
        <p className="rounded-md bg-amber-50 p-3 text-sm text-amber-900"><AlertTriangle className="mr-1 inline h-4 w-4" aria-hidden="true" />Aucun client connu pour cette plateforme : créez sa clé client dans Plateformes → Loois → Synchro.</p>
      )}
      {etat && !etat.lignes && (
        <div className="space-y-2 rounded-md bg-amber-50 p-3 text-sm text-amber-900" data-testid="remise-non-remontee">
          <p><AlertTriangle className="mr-1 inline h-4 w-4" aria-hidden="true" />{etat.demandee
            ? "Synchronisation demandée : la table arrivera quand l'icône Loois d'un poste du client sera ouverte. Appuyez sur « Actualiser »."
            : "Cette table n'est pas encore remontée par ce client : ses données ne sont pas sur SAWALI."}</p>
          {!client?.avec_cle && <p className="font-semibold">Ce client n'a pas de clé Loois active : sans elle, rien ne remontera (Plateformes → Loois → Synchro).</p>}
          {!etat.demandee && <Bouton plein icone={RefreshCw} disabled={occupe} onClick={demanderSynchro} testid="remise-demander-synchro">Demander la synchronisation</Bouton>}
        </div>
      )}
      {cols.length > 0 && (
        <div className="space-y-3 border-t border-slate-200 pt-3">
          <p className="flex items-center gap-2 text-xs font-semibold text-slate-700"><span className="flex h-5 w-5 items-center justify-center rounded-full bg-[#1E90FF] text-[11px] text-white">4</span>Colonnes et formats — {coches.size} colonne(s) sur {cols.length}</p>
          {etat?.memorisees?.length > 0 && (
            <p className="text-xs text-sky-800" data-testid="remise-rappel"><Check className="mr-1 inline h-3.5 w-3.5" aria-hidden="true" />Colonnes du dernier export ({dateHeure(etat.memorisees_le)}) recochées : vous pouvez les modifier, le nouveau choix sera retenu au prochain export.</p>
          )}
          <div className="boutons-distincts flex flex-wrap items-center gap-2">
            <input className={`${champ} max-w-xs`} value={filtre} onChange={(e) => setFiltre(e.target.value)} placeholder="Chercher une colonne" aria-label="Chercher une colonne" />
            <Bouton icone={CheckSquare} onClick={() => setCoches(new Set(cols.map((c) => c.cle)))}>Tout cocher</Bouton>
            <Bouton icone={AlertTriangle} onClick={() => setCoches(new Set(cols.filter((c) => !c.sensible).map((c) => c.cle)))}>Sans les sensibles</Bouton>
            <Bouton icone={Square} onClick={() => setCoches(new Set())}>Tout décocher</Bouton>
          </div>
          <div className="grid max-h-80 gap-1 overflow-y-auto rounded-lg bg-slate-50 p-3 sm:grid-cols-2 lg:grid-cols-3">
            {visibles.map((c) => (
              <label key={c.cle} className="flex min-h-[36px] cursor-pointer items-center gap-2 rounded-md px-2 text-sm hover:bg-white">
                <input type="checkbox" checked={coches.has(c.cle)} onChange={() => basculer(c.cle)} />
                <span className="break-all">{c.cle}</span>
                {c.sensible && <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] text-amber-800"><AlertTriangle className="h-3 w-3" aria-hidden="true" />sensible</span>}
              </label>
            ))}
          </div>
          <p className="text-xs text-slate-500">Les mots de passe, jetons et clés techniques ne sont jamais proposés ; les photos et pièces binaires ne sont pas synchronisées. Les colonnes sensibles (santé) sont décochées au départ.</p>
          <div className="flex flex-wrap items-center gap-4">
            {options.formats.map((f) => (
              <label key={f.code} className="flex items-center gap-2 text-sm font-semibold">
                <input type="checkbox" checked={!!formats[f.code]} onChange={(e) => setFormats((x) => ({ ...x, [f.code]: e.target.checked }))} />{f.libelle}
              </label>
            ))}
            <div className="boutons-distincts flex flex-wrap items-center gap-2">
              <Bouton plein icone={Save} disabled={occupe || !coches.size || !etat?.lignes} onClick={() => lancer()} testid="remise-creer">Créer les fichiers</Bouton>
              <Bouton icone={Table2} disabled={occupe || !coches.size} onClick={exporterStructure} testid="remise-structure">Exporter la structure</Bouton>
            </div>
          </div>
          {!etat?.lignes && <p className="text-xs text-amber-800">« Créer les fichiers » est grisé : aucune ligne de cette table n'est encore remontée. « Exporter la structure » reste disponible.</p>}
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ 2. Fichiers
function Fichiers({ surPartage }) {
  const [fichiers, charger] = useListe("exports", "fichiers", "fichier(s)");
  const [filtre, setFiltre] = useState("");
  const [sel, setSel] = useState(new Set());
  const [partage, setPartage] = useState(null);          // fenêtre de création d'un lien
  const clients = useMemo(() => [...new Map((fichiers || []).map((f) => [`${f.plateforme}|${f.site}`, `${f.plateforme} — ${f.client_nom || f.site}`])).entries()], [fichiers]);
  const lignes = (fichiers || []).filter((f) => !filtre || `${f.plateforme}|${f.site}` === filtre);
  const tri = useTri(lignes, { plateforme: (f) => f.plateforme, client: (f) => f.client_nom, table: (f) => f.table, format: (f) => f.format, nom: (f) => f.nom,
    lignes: (f) => f.nb_lignes, colonnes: (f) => (f.colonnes || []).length, taille: (f) => f.taille, cree: (f) => f.cree_le, partage: (f) => f.partage_le });
  const choisis = (fichiers || []).filter((f) => sel.has(f.id));
  const basculer = (id) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  const telecharger = async (chemin, corps, nom, libelle) => {
    const attente = toast.loading(`Téléchargement de ${libelle} en cours…`);
    try {
      const config = { responseType: "blob", timeout: 600000 };
      const { data } = corps ? await apiClient.post(`${API}/${chemin}`, corps, config) : await apiClient.get(`${API}/${chemin}`, config);
      enregistrerSurLePoste(data, nom);
      toast.success(`${libelle} téléchargé`, { id: attente });
    } catch (e) {
      let message = "Téléchargement impossible";
      try { message = JSON.parse(await e.response.data.text()).detail || message; } catch { /* message général */ }
      toast.error(message, { id: attente });
    }
  };
  const supprimer = async (f) => {
    if (!window.confirm(`Supprimer définitivement « ${f.nom} » ?\nLes partages qui le contiennent ne le montreront plus.`)) return;
    try { await apiClient.delete(`${API}/exports/${f.id}`); toast.success("Fichier supprimé"); setSel((s) => { const n = new Set(s); n.delete(f.id); return n; }); await charger(); }
    catch (e) { toast.error(erreurDe(e, "Suppression impossible")); }
  };
  const ouvrirPartage = () => {
    if (new Set(choisis.map((f) => `${f.plateforme}|${f.site}`)).size !== 1) { toast.error("Un lien ne concerne qu'un seul client d'une seule plateforme : revoyez la sélection."); return; }
    setPartage({ numeros: "", jours: "10", libelle: "", lien: "" });
  };
  const creerLien = async () => {
    try {
      const { data } = await apiClient.post(`${API}/partages`, { fichiers: choisis.map((f) => f.id), numeros: lignesDe(partage.numeros), jours: Number(partage.jours), libelle: partage.libelle });
      setPartage({ ...partage, lien: lienComplet(data.lien) });
      toast.success("Lien créé");
    } catch (e) { toast.error(erreurDe(e, "Création du lien impossible")); }
  };

  if (!fichiers) return <p className="text-sm text-slate-600">Patientez…</p>;
  return (
    <div className={`${carte} space-y-3`}>
      <div className="boutons-distincts flex flex-wrap items-center gap-2">
        <select className={`${champ} max-w-xs`} value={filtre} onChange={(e) => setFiltre(e.target.value)} aria-label="Filtrer par client">
          <option value="">Tous les clients</option>
          {clients.map(([cle, libelle]) => <option key={cle} value={cle}>{libelle}</option>)}
        </select>
        <Bouton icone={RefreshCw} onClick={() => charger(true)}>Actualiser</Bouton>
        <Bouton icone={CheckSquare} onClick={() => setSel(new Set(lignes.map((f) => f.id)))}>Tout sélectionner</Bouton>
        <Bouton icone={X} onClick={() => setSel(new Set())}>Aucun</Bouton>
        <Bouton icone={FileArchive} disabled={!sel.size} onClick={() => telecharger("exports/archive", { ids: choisis.map((f) => f.id) }, `Remise-des-donnees_${new Date().toISOString().slice(0, 10)}.zip`, `l'archive ZIP (${choisis.length} fichiers)`)}>Télécharger en ZIP</Bouton>
        <Bouton plein icone={Share2} disabled={!sel.size} onClick={ouvrirPartage} testid="remise-partager">Partager</Bouton>
      </div>
      <p className="text-sm text-slate-600">{sel.size ? `${sel.size} fichier(s) sélectionné(s) — ${mo(somme(choisis, "taille"))}` : "Cochez des fichiers pour les télécharger ensemble (clé USB) ou les partager."}</p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left">
            <tr>
              <th className="w-8 p-2" />
              {[["plateforme", "Plateforme"], ["client", "Client"], ["table", "Table"], ["format", "Format"], ["nom", "Fichier"]].map(([c, l]) => <ThTri key={c} cle={c} tri={tri.tri} onTri={tri.basculer}>{l}</ThTri>)}
              {[["lignes", "Lignes"], ["colonnes", "Colonnes"], ["taille", "Taille"]].map(([c, l]) => <ThTri key={c} cle={c} tri={tri.tri} onTri={tri.basculer} droite>{l}</ThTri>)}
              <ThTri cle="cree" tri={tri.tri} onTri={tri.basculer}>Créé le</ThTri>
              <ThTri cle="partage" tri={tri.tri} onTri={tri.basculer}>Partagé</ThTri>
              <th className="p-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            {tri.lignes.map((f) => (
              <tr key={f.id} aria-selected={sel.has(f.id)} className="border-t border-slate-100">
                <td className="p-2"><input type="checkbox" checked={sel.has(f.id)} onChange={() => basculer(f.id)} aria-label={`Sélectionner ${f.nom}`} /></td>
                <td className="p-2 font-semibold text-[#0A1E3D]">{f.plateforme}</td><td className="p-2">{f.client_nom || f.site}</td><td className="p-2">{f.table}</td>
                <td className="p-2"><span className="inline-flex items-center gap-1">{f.format === "xlsx" ? <FileSpreadsheet className="h-4 w-4 text-emerald-600" aria-hidden="true" /> : <FileJson className="h-4 w-4 text-sky-600" aria-hidden="true" />}{f.format.toUpperCase()}</span></td>
                <td className="break-all p-2" title={f.sha256 ? `Empreinte SHA-256 : ${f.sha256}` : ""}>{f.nom}</td>
                <td className="p-2 text-right tabular-nums">{f.nature === "structure" ? <span className="rounded-full bg-violet-100 px-2 py-0.5 text-[11px] text-violet-800">structure</span> : nb(f.nb_lignes)}</td><td className="p-2 text-right tabular-nums">{(f.colonnes || []).length}</td>
                <td className="p-2 text-right tabular-nums">{f.taille_lisible}</td><td className="whitespace-nowrap p-2">{dateHeure(f.cree_le)}</td>
                <td className="whitespace-nowrap p-2">{f.nb_partages ? <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs text-emerald-800">le {jour(f.partage_le)}{f.nb_partages > 1 ? ` (×${f.nb_partages})` : ""}</span> : <span className="text-xs text-slate-500">jamais</span>}</td>
                <td className="whitespace-nowrap p-2">
                  <Picto icone={Download} titre="Télécharger" onClick={() => telecharger(`exports/${f.id}/telecharger`, null, f.nom, `« ${f.nom} »`)} />
                  <Picto icone={Copy} titre="Copier l'empreinte SHA-256" onClick={() => navigator.clipboard?.writeText(f.sha256).then(() => toast.success("Empreinte copiée")).catch(() => toast.error("Copie impossible"))} />
                  <Picto icone={Trash2} titre="Supprimer" couleur="text-red-600 hover:bg-red-100" onClick={() => supprimer(f)} />
                </td>
              </tr>
            ))}
            {!lignes.length && <tr><td colSpan={12} className="p-6 text-center text-slate-500">Aucun fichier exporté pour le moment.</td></tr>}
          </tbody>
          {lignes.length > 0 && (
            <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-semibold">
              <tr><td /><td className="p-2" colSpan={5}>{lignes.length} fichier(s)</td><td className="p-2 text-right tabular-nums">{nb(somme(lignes, "nb_lignes"))}</td>
                <td /><td className="p-2 text-right tabular-nums">{mo(somme(lignes, "taille"))}</td><td colSpan={3} /></tr>
            </tfoot>
          )}
        </table>
      </div>

      <Dialog open={!!partage} onOpenChange={(o) => { if (!o) setPartage(null); }}>
        <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto">
          <DialogHeader><DialogTitle className="flex items-center gap-2"><Share2 className="h-5 w-5 text-[#1E90FF]" aria-hidden="true" />Partager {choisis.length} fichier(s)</DialogTitle></DialogHeader>
          {partage?.lien ? (
            <div className="space-y-3">
              <p className="text-sm">Lien valable <b>{partage.jours} jour(s)</b>. Chaque personne autorisée reçoit un code par WhatsApp pour l'ouvrir.</p>
              <input className={champ} readOnly value={partage.lien} onFocus={(e) => e.target.select()} aria-label="Lien de partage" />
              <div className="boutons-distincts flex gap-2">
                <Bouton plein icone={Copy} onClick={() => navigator.clipboard.writeText(partage.lien).then(() => toast.success("Lien copié")).catch(() => toast.error("Copie impossible : sélectionnez le lien à la main"))}>Copier le lien</Bouton>
                <Bouton icone={Send} onClick={surPartage}>Envoyer un message</Bouton>
              </div>
            </div>
          ) : partage && (
            <div className="space-y-3">
              <p className="text-sm text-slate-600">{choisis[0]?.plateforme} — <b>{choisis[0]?.client_nom}</b></p>
              <label className="block text-xs font-semibold text-slate-700">Description
                <input className={`${champ} mt-1 font-normal`} value={partage.libelle} maxLength={120} onChange={(e) => setPartage({ ...partage, libelle: e.target.value })} placeholder="ex. Copie des patients demandée par la direction" />
              </label>
              <label className="block text-xs font-semibold text-slate-700">Numéros WhatsApp autorisés (un par ligne) <span className="text-red-600">*</span>
                <textarea className={`${champ} mt-1 min-h-[96px] font-normal`} value={partage.numeros} onChange={(e) => setPartage({ ...partage, numeros: e.target.value })} placeholder="70 12 34 56" data-testid="remise-numeros" />
                <span className="mt-1 block font-normal text-slate-500">Seuls ces numéros reçoivent un code. Autre pays : avec l'indicatif (+33…).</span>
              </label>
              <label className="block text-xs font-semibold text-slate-700">Durée de validité
                <select className={`${champ} mt-1 font-normal`} value={partage.jours} onChange={(e) => setPartage({ ...partage, jours: e.target.value })}>
                  {Array.from({ length: 10 }, (_, i) => i + 1).map((j) => <option key={j} value={j}>{j} jour{j > 1 ? "s" : ""}</option>)}
                </select>
              </label>
              <div className="boutons-distincts flex gap-2">
                <Bouton plein icone={Link2} disabled={!lignesDe(partage.numeros).length} onClick={creerLien} testid="remise-creer-lien">Créer le lien</Bouton>
                <Bouton icone={X} onClick={() => setPartage(null)}>Fermer</Bouton>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

// ------------------------------------------------------------------ 3. Partages
function Partages({ surMessage }) {
  const [liste, setListe] = useState(null);
  const [modeleDefaut, setModeleDefaut] = useState("");
  const [fiche, setFiche] = useState(null);              // fenêtre « numéros et message »
  const [envoi, setEnvoi] = useState(null);              // fenêtre « envoyer un message »
  const [ajout, setAjout] = useState(null);              // lot 619 : fenêtre « ajouter des fichiers » { p, fichiers, choix }

  const charger = useCallback(async (avecToast = false) => {
    if (avecToast) toast.info("Actualisation des partages en cours…");
    try {
      const { data } = await apiClient.get(`${API}/partages`);
      setListe(data.partages); setModeleDefaut(data.modele_defaut);
      if (avecToast) toast.success(`${data.partages.length} partage(s) relu(s)`);
    } catch (e) { setListe([]); toast.error(erreurDe(e, "Lecture des partages impossible")); }
  }, []);
  useEffect(() => { charger(); }, [charger]);

  const etatDe = (p) => (p.revoque ? "Révoqué" : p.expire ? "Expiré" : "Actif");
  const tri = useTri(liste || [], { plateforme: (p) => p.plateforme, client: (p) => p.client_nom, libelle: (p) => p.libelle, fichiers: (p) => p.fichiers.length,
    numeros: (p) => p.numeros.length, cree: (p) => p.cree_le, expire: (p) => p.expire_le, etat: etatDe });

  const ouvrirFiche = (p) => {
    const depart = { numeros: p.numeros.map((n) => `+${n}`).join("\n"), modele: p.modele_message || modeleDefaut };
    setFiche({ p, depart, ...depart });
  };
  const modifiee = fiche && (fiche.numeros !== fiche.depart.numeros || fiche.modele !== fiche.depart.modele);
  const enregistrer = async () => {
    try {
      await apiClient.put(`${API}/partages/${fiche.p.id}/numeros`, { numeros: lignesDe(fiche.numeros), modele_message: fiche.modele });
      toast.success("Numéros et message enregistrés");
      setFiche(null); await charger();
    } catch (e) { toast.error(erreurDe(e, "Enregistrement impossible")); }
  };
  // Lot 619 — fichiers du même client pas encore dans le lien : on coche, puis « Ajouter ».
  const ouvrirAjout = async (p) => {
    setAjout({ p, fichiers: null, choix: new Set() });
    try {
      const { data } = await apiClient.get(`${API}/exports`);
      setAjout({ p, fichiers: data.fichiers.filter((f) => f.plateforme === p.plateforme && f.site === p.site && !p.fichiers.includes(f.id)), choix: new Set() });
    } catch (e) { setAjout(null); toast.error(erreurDe(e, "Lecture des fichiers impossible")); }
  };
  const ajouter = async () => {
    const attente = toast.loading("Ajout des fichiers en cours…");
    try {
      const { data } = await apiClient.post(`${API}/partages/${ajout.p.id}/fichiers`, { fichiers: [...ajout.choix] });
      toast.success(`${data.ajoutes} fichier(s) ajouté(s) au lien. « Envoyer un message » prévient les destinataires.`, { id: attente });
      setAjout(null); await charger();
    } catch (e) { toast.error(erreurDe(e, "Ajout impossible"), { id: attente }); }
  };
  const triAjout = useTri(ajout?.fichiers || [], { nom: (f) => f.nom, lignes: (f) => f.nb_lignes, cree: (f) => f.cree_le });
  const revoquer = async (p) => {
    if (!window.confirm(`Révoquer le lien de « ${p.client_nom} » ? Les sessions ouvertes sont fermées aussitôt.`)) return;
    try { await apiClient.post(`${API}/partages/${p.id}/revoquer`); toast.success("Lien révoqué"); await charger(); }
    catch (e) { toast.error(erreurDe(e, "Révocation impossible")); }
  };
  const envoyer = async () => {
    try {
      const { data } = await apiClient.post(`${API}/messages`, { partage: envoi.p.id, numeros: [...envoi.choix], texte: envoi.texte });
      toast.success(`${data.nb} message(s) en cours d'envoi : suivez la remise dans l'onglet Messages`);
      setEnvoi(null); surMessage();
    } catch (e) { toast.error(erreurDe(e, "Envoi impossible")); }
  };

  if (!liste) return <p className="text-sm text-slate-600">Patientez…</p>;
  return (
    <div className={`${carte} space-y-3`}>
      <Bouton icone={RefreshCw} onClick={() => charger(true)}>Actualiser</Bouton>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left">
            <tr>
              {[["plateforme", "Plateforme"], ["client", "Client"], ["libelle", "Description"]].map(([c, l]) => <ThTri key={c} cle={c} tri={tri.tri} onTri={tri.basculer}>{l}</ThTri>)}
              <ThTri cle="fichiers" tri={tri.tri} onTri={tri.basculer} droite>Fichiers</ThTri>
              <ThTri cle="numeros" tri={tri.tri} onTri={tri.basculer} droite>Numéros</ThTri>
              {[["cree", "Créé le"], ["expire", "Expire le"], ["etat", "État"]].map(([c, l]) => <ThTri key={c} cle={c} tri={tri.tri} onTri={tri.basculer}>{l}</ThTri>)}
              <th className="p-2">Actions</th>
            </tr>
          </thead>
          <tbody>
            {tri.lignes.map((p) => {
              const ferme = p.revoque || p.expire;
              return (
                <tr key={p.id} className="border-t border-slate-100">
                  <td className="p-2 font-semibold text-[#0A1E3D]">{p.plateforme}</td><td className="p-2">{p.client_nom}</td><td className="p-2">{p.libelle || "—"}</td>
                  <td className="p-2 text-right tabular-nums">{p.fichiers.length}</td><td className="p-2 text-right tabular-nums">{p.numeros.length}</td>
                  <td className="whitespace-nowrap p-2">{dateHeure(p.cree_le)}</td><td className="whitespace-nowrap p-2">{dateHeure(p.expire_le)}</td>
                  <td className="p-2"><span className={`rounded-full px-2 py-0.5 text-xs ${p.revoque ? "bg-red-100 text-red-800" : p.expire ? "bg-slate-100 text-slate-700" : "bg-emerald-100 text-emerald-800"}`}>{etatDe(p)}</span></td>
                  <td className="whitespace-nowrap p-2">
                    <Picto icone={Copy} titre="Copier le lien" disabled={ferme} onClick={() => navigator.clipboard.writeText(lienComplet(p.lien)).then(() => toast.success("Lien copié")).catch(() => window.prompt("Copiez ce lien :", lienComplet(p.lien)))} />
                    <Picto icone={Send} titre="Envoyer un message WhatsApp" disabled={ferme} couleur="text-emerald-700 hover:bg-emerald-100" onClick={() => setEnvoi({ p, choix: new Set(p.numeros), texte: p.modele_message || modeleDefaut })} />
                    <Picto icone={FilePlus} titre="Ajouter des fichiers à ce lien" disabled={ferme} couleur="text-violet-700 hover:bg-violet-100" testid="remise-ajouter" onClick={() => ouvrirAjout(p)} />
                    <Picto icone={Pencil} titre="Numéros autorisés et message" disabled={p.revoque} onClick={() => ouvrirFiche(p)} />
                    <Picto icone={Ban} titre="Révoquer le lien" disabled={p.revoque} couleur="text-red-600 hover:bg-red-100" onClick={() => revoquer(p)} />
                  </td>
                </tr>
              );
            })}
            {!liste.length && <tr><td colSpan={9} className="p-6 text-center text-slate-500">Aucun partage : cochez des fichiers dans l'onglet Fichiers puis « Partager ».</td></tr>}
          </tbody>
          {liste.length > 0 && (
            <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-semibold">
              <tr><td className="p-2" colSpan={3}>{liste.length} partage(s)</td><td className="p-2 text-right tabular-nums">{liste.reduce((s, p) => s + p.fichiers.length, 0)}</td>
                <td className="p-2 text-right tabular-nums">{liste.reduce((s, p) => s + p.numeros.length, 0)}</td><td colSpan={4} /></tr>
            </tfoot>
          )}
        </table>
      </div>

      <Dialog open={!!fiche} onOpenChange={(o) => { if (!o) setFiche(null); }}>
        <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto">
          <DialogHeader><DialogTitle className="flex items-center gap-2"><Pencil className="h-5 w-5 text-[#1E90FF]" aria-hidden="true" />Numéros autorisés et message</DialogTitle></DialogHeader>
          {fiche && (
            <div className="space-y-3">
              <label className="block text-xs font-semibold text-slate-700">Numéros WhatsApp autorisés (un par ligne) <span className="text-red-600">*</span>
                <textarea className={`${champ} mt-1 min-h-[100px] font-normal`} value={fiche.numeros} onChange={(e) => setFiche({ ...fiche, numeros: e.target.value })} />
              </label>
              <label className="block text-xs font-semibold text-slate-700">Message d'envoi
                <textarea className={`${champ} mt-1 min-h-[90px] font-normal`} value={fiche.modele} maxLength={900} onChange={(e) => setFiche({ ...fiche, modele: e.target.value })} />
                <span className="mt-1 block font-normal text-slate-500">%l = lien sécurisé, %e = client. {fiche.modele.length} / 900</span>
              </label>
              {modifiee && <p className="text-xs font-semibold text-orange-600">Modifié, non enregistré</p>}
              <div className="boutons-distincts flex gap-2">
                <Bouton plein icone={Check} disabled={!modifiee || !lignesDe(fiche.numeros).length} onClick={enregistrer}>Enregistrer</Bouton>
                <Bouton icone={X} onClick={() => setFiche(null)}>Fermer</Bouton>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={!!ajout} onOpenChange={(o) => { if (!o) setAjout(null); }}>
        <DialogContent className="max-h-[85dvh] max-w-xl overflow-y-auto">
          <DialogHeader><DialogTitle className="flex items-center gap-2"><FilePlus className="h-5 w-5 text-violet-700" aria-hidden="true" />Ajouter Des Fichiers</DialogTitle></DialogHeader>
          {ajout && (
            <div className="space-y-3">
              <p className="text-sm text-slate-600">Client <b>{ajout.p.client_nom}</b> ({ajout.p.plateforme}). Le lien, les {ajout.p.numeros.length} numéro(s) autorisé(s) et l'échéance ({dateHeure(ajout.p.expire_le)}) ne changent pas.</p>
              {ajout.fichiers === null && <p className="text-sm">Patientez…</p>}
              {ajout.fichiers?.length === 0 && <p className="text-sm text-amber-800">Aucun autre fichier pour ce client : créez-le d'abord dans l'onglet « Exporter ».</p>}
              {ajout.fichiers?.length > 0 && (
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead className="bg-slate-50 text-left"><tr>
                      <th className="w-8 p-2"><span className="sr-only">Choisir</span></th>
                      <ThTri cle="nom" tri={triAjout.tri} onTri={triAjout.basculer}>Fichier</ThTri>
                      <ThTri cle="lignes" tri={triAjout.tri} onTri={triAjout.basculer} droite>Lignes</ThTri>
                      <ThTri cle="cree" tri={triAjout.tri} onTri={triAjout.basculer}>Créé le</ThTri>
                    </tr></thead>
                    <tbody>
                      {triAjout.lignes.map((f) => (
                        <tr key={f.id} className="border-t border-slate-100">
                          <td className="p-2"><input type="checkbox" aria-label={`Choisir ${f.nom}`} checked={ajout.choix.has(f.id)} onChange={() => { const c = new Set(ajout.choix); if (c.has(f.id)) c.delete(f.id); else c.add(f.id); setAjout({ ...ajout, choix: c }); }} /></td>
                          <td className="break-all p-2">{f.nom}</td>
                          <td className="p-2 text-right tabular-nums">{f.nb_lignes}</td>
                          <td className="whitespace-nowrap p-2">{dateHeure(f.cree_le)}</td>
                        </tr>
                      ))}
                    </tbody>
                    <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-semibold">
                      <tr><td className="p-2" colSpan={2}>{ajout.fichiers.length} fichier(s)</td><td className="p-2 text-right tabular-nums">{somme(ajout.fichiers, "nb_lignes")}</td><td /></tr>
                    </tfoot>
                  </table>
                </div>
              )}
              <div className="boutons-distincts flex gap-2">
                <Bouton plein icone={FilePlus} disabled={!ajout.choix.size} onClick={ajouter} testid="remise-ajouter-valider">Ajouter ({ajout.choix.size})</Bouton>
                <Bouton icone={X} onClick={() => setAjout(null)}>Fermer</Bouton>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={!!envoi} onOpenChange={(o) => { if (!o) setEnvoi(null); }}>
        <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto">
          <DialogHeader><DialogTitle className="flex items-center gap-2"><Send className="h-5 w-5 text-emerald-700" aria-hidden="true" />Message WhatsApp</DialogTitle></DialogHeader>
          {envoi && (
            <div className="space-y-3">
              <fieldset className="rounded-md bg-slate-50 p-3">
                <legend className="text-xs font-semibold text-slate-700">Destinataires ({envoi.choix.size} sur {envoi.p.numeros.length})</legend>
                {envoi.p.numeros.map((n) => (
                  <label key={n} className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={envoi.choix.has(n)} onChange={() => { const c = new Set(envoi.choix); if (c.has(n)) c.delete(n); else c.add(n); setEnvoi({ ...envoi, choix: c }); }} />+{n}
                  </label>
                ))}
              </fieldset>
              <label className="block text-xs font-semibold text-slate-700">Message
                <textarea className={`${champ} mt-1 min-h-[110px] font-normal`} value={envoi.texte} maxLength={900} onChange={(e) => setEnvoi({ ...envoi, texte: e.target.value })} />
                <span className="mt-1 block font-normal text-slate-500">%l = lien sécurisé, %e = client.</span>
              </label>
              {!/%l/i.test(envoi.texte) && <p className="text-xs font-semibold text-red-700"><AlertTriangle className="mr-1 inline h-4 w-4" aria-hidden="true" />Sans %l, le lien n'est pas dans le message.</p>}
              <div className="boutons-distincts flex gap-2">
                <Bouton plein icone={Send} disabled={!envoi.choix.size || !envoi.texte.trim()} onClick={envoyer}>Envoyer</Bouton>
                <Bouton icone={X} onClick={() => setEnvoi(null)}>Fermer</Bouton>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

// ------------------------------------------------------------------ 4. Messages
function Messages() {
  const [liste, charger] = useListe("messages", "messages", "message(s)");
  const tri = useTri(liste || [], { le: (m) => m.cree_le, numero: (m) => m.numero, plateforme: (m) => m.plateforme, client: (m) => m.client, texte: (m) => m.texte, etat: (m) => m.libelle_etat, detail: (m) => m.erreur || m.maj_le });
  if (!liste) return <p className="text-sm text-slate-600">Patientez…</p>;
  return (
    <div className={`${carte} space-y-3`}>
      <Bouton icone={RefreshCw} onClick={() => charger(true)}>Actualiser</Bouton>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left">
            <tr>{[["le", "Envoyé le"], ["numero", "Numéro"], ["plateforme", "Plateforme"], ["client", "Client"], ["texte", "Message"], ["etat", "État De Remise"], ["detail", "Détail"]].map(([c, l]) => <ThTri key={c} cle={c} tri={tri.tri} onTri={tri.basculer}>{l}</ThTri>)}</tr>
          </thead>
          <tbody>
            {tri.lignes.map((m) => (
              <tr key={m.id} className="border-t border-slate-100">
                <td className="whitespace-nowrap p-2">{dateHeure(m.cree_le)}</td><td className="p-2 font-semibold text-[#0A1E3D]">{m.numero}</td><td className="p-2">{m.plateforme}</td><td className="p-2">{m.client}</td>
                <td className="max-w-xs truncate p-2" title={m.texte}>{m.texte}{m.lien_joint ? " (+ lien)" : ""}</td>
                <td className="p-2"><span className={`rounded-full px-2 py-0.5 text-xs ${COULEUR_ETAT[m.etat] || ""}`}>{m.libelle_etat}</span></td>
                <td className="p-2 text-xs text-slate-600">{m.erreur || (m.maj_le ? `mis à jour le ${dateHeure(m.maj_le)}` : "")}</td>
              </tr>
            ))}
            {!liste.length && <tr><td colSpan={7} className="p-6 text-center text-slate-500">Aucun message envoyé.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ 5. Journal et blocages
function Journal() {
  const [lignes, charger] = useListe("journal", "lignes", "ligne(s) du journal");
  const [blocages, chargerBlocages] = useListe("blocages", "blocages", "blocage(s)");
  const [evenement, setEvenement] = useState("");
  const [nouveau, setNouveau] = useState({ nature: "numero", valeur: "", motif: "" });
  const filtrees = (lignes || []).filter((l) => !evenement || l.evenement === evenement);
  const tri = useTri(filtrees, { le: (l) => l.le, evenement: (l) => EVENEMENTS[l.evenement] || l.evenement, client: (l) => l.site, ip: (l) => l.ip,
    numero: (l) => l.telephone, nom: (l) => l.nom_declare, fichier: (l) => l.nom_fichier, taille: (l) => l.taille });

  const bloquer = async (nature, valeur, motif = "") => {
    try {
      await apiClient.post(`${API}/blocages`, { nature, valeur, motif });
      toast.success(`${nature === "ip" ? "Adresse IP" : "Numéro"} ${valeur} bloqué(e)`);
      setNouveau({ nature: "numero", valeur: "", motif: "" });
      await Promise.all([charger(), chargerBlocages()]);
    } catch (e) { toast.error(erreurDe(e, "Blocage impossible")); }
  };
  const debloquer = async (b) => {
    try { await apiClient.delete(`${API}/blocages/${b.id}`); toast.success("Blocage retiré"); await Promise.all([charger(), chargerBlocages()]); }
    catch (e) { toast.error(erreurDe(e, "Retrait impossible")); }
  };

  if (!lignes || !blocages) return <p className="text-sm text-slate-600">Patientez…</p>;
  return (
    <div className="space-y-4">
      <div className={`${carte} space-y-3`}>
        <h2 className="flex items-center gap-2 font-bold text-[#0A1E3D]"><Ban className="h-4 w-4 text-red-600" aria-hidden="true" />Adresses IP Et Numéros Bloqués</h2>
        <div className="flex flex-wrap items-center gap-2">
          <select className={`${champ} max-w-[10rem]`} value={nouveau.nature} onChange={(e) => setNouveau({ ...nouveau, nature: e.target.value })} aria-label="Nature du blocage">
            <option value="numero">Numéro</option><option value="ip">Adresse IP</option>
          </select>
          <input className={`${champ} max-w-[14rem]`} value={nouveau.valeur} onChange={(e) => setNouveau({ ...nouveau, valeur: e.target.value })} placeholder={nouveau.nature === "ip" ? "41.203.0.1" : "70 12 34 56"} aria-label="Valeur à bloquer" />
          <input className={`${champ} max-w-xs`} value={nouveau.motif} onChange={(e) => setNouveau({ ...nouveau, motif: e.target.value })} placeholder="Motif" aria-label="Motif" />
          <Bouton rouge icone={Ban} disabled={nouveau.valeur.trim().length < 3} onClick={() => bloquer(nouveau.nature, nouveau.valeur.trim(), nouveau.motif)}>Bloquer</Bouton>
        </div>
        {blocages.length ? (
          <ul className="flex flex-wrap gap-2">
            {blocages.map((b) => (
              <li key={b.id} className="flex items-center gap-2 rounded-full bg-red-50 py-1 pl-3 pr-1 text-sm text-red-800" title={b.motif}>
                {b.nature === "ip" ? "IP" : "Numéro"} {b.valeur}{b.motif ? ` — ${b.motif}` : ""}
                <Picto icone={Unlock} titre="Débloquer" onClick={() => debloquer(b)} />
              </li>
            ))}
          </ul>
        ) : <p className="text-sm text-slate-500">Aucun blocage.</p>}
      </div>
      <div className={`${carte} space-y-3`}>
        <div className="flex flex-wrap items-center gap-2">
          <select className={`${champ} max-w-xs`} value={evenement} onChange={(e) => setEvenement(e.target.value)} aria-label="Filtrer par événement">
            <option value="">Tous les événements</option>
            {Object.entries(EVENEMENTS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <Bouton icone={RefreshCw} onClick={() => { charger(true); chargerBlocages(); }}>Actualiser</Bouton>
          <span className="text-xs text-slate-500">1 000 lignes les plus récentes</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left">
              <tr>
                {[["le", "Date"], ["evenement", "Événement"], ["client", "Client"], ["ip", "Adresse IP"], ["numero", "Numéro"], ["nom", "Nom"], ["fichier", "Fichier / Motif"]].map(([c, l]) => <ThTri key={c} cle={c} tri={tri.tri} onTri={tri.basculer}>{l}</ThTri>)}
                <ThTri cle="taille" tri={tri.tri} onTri={tri.basculer} droite>Taille</ThTri>
                <th className="p-2">Bloquer</th>
              </tr>
            </thead>
            <tbody>
              {tri.lignes.map((l) => (
                <tr key={l.id} className="border-t border-slate-100">
                  <td className="whitespace-nowrap p-2">{dateHeure(l.le)}</td>
                  <td className="p-2"><span className={l.ok ? "text-[#0A1E3D]" : "font-semibold text-red-700"}>{l.ok ? "" : "✖ "}{EVENEMENTS[l.evenement] || l.evenement}</span></td>
                  <td className="p-2">{l.site || ""}</td><td className="p-2">{l.ip || ""}</td><td className="p-2">{l.telephone ? `+${l.telephone}` : ""}</td><td className="p-2">{l.nom_declare || ""}</td>
                  <td className="break-all p-2">{l.nom_fichier || l.motif || ""}</td>
                  <td className="p-2 text-right tabular-nums">{l.taille ? mo(l.taille) : ""}</td>
                  <td className="whitespace-nowrap p-2">
                    {l.ip && l.ip !== "?" && <Picto icone={Ban} titre={`Bloquer l'adresse ${l.ip}`} couleur="text-red-600 hover:bg-red-100" onClick={() => window.confirm(`Bloquer l'adresse IP ${l.ip} ?`) && bloquer("ip", l.ip)} />}
                    {l.telephone && <Picto icone={Ban} titre={`Bloquer le numéro ${l.telephone}`} couleur="text-orange-600 hover:bg-orange-100" onClick={() => window.confirm(`Bloquer le numéro +${l.telephone} ?`) && bloquer("numero", l.telephone)} />}
                  </td>
                </tr>
              ))}
              {!filtrees.length && <tr><td colSpan={9} className="p-6 text-center text-slate-500">Rien dans le journal.</td></tr>}
            </tbody>
            {filtrees.length > 0 && (
              <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-semibold">
                <tr><td className="p-2" colSpan={7}><Table2 className="mr-1 inline h-4 w-4" aria-hidden="true" />{filtrees.length} ligne(s)</td><td className="p-2 text-right tabular-nums">{mo(somme(filtrees, "taille"))}</td><td /></tr>
              </tfoot>
            )}
          </table>
        </div>
      </div>
    </div>
  );
}
