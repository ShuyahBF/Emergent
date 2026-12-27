/*
  Lot 580 — « Ressaisie Des Reçus » : campagnes de ressaisie des reçus et factures PERDUS (panne de disque dur du 18 mars 2026).
  Ce que fait la page (administrateur) :
    - « Nouvelle Campagne » : client, jours à ressaisir (collés depuis l'export « Jours sans facture » de Loois), numéros WhatsApp
      AUTORISÉS (obligatoires), listes d'aide (preneurs en charge, caissiers), durée du lien ;
    - par campagne : copier le lien sécurisé, modifier (numéros, jours ajoutés, listes), renouveler le lien, révoquer ;
    - détail : avancement jour par jour, pièces saisies (colonnes de l'historique de Loois), totaux, export Excel (CSV), journal.
  Celui qui reçoit le lien saisit sur /ressaisie/<jeton> après un code reçu par WhatsApp (pages/public/RessaisieRecus.jsx).
  API : /admin/ressaisie-recus (backend/routes/ressaisie_recus.py). Calculs : lib/ressaisieRecus.js.
*/
import React, { useCallback, useEffect, useState } from "react";
import { BadgeCheck, Ban, CalendarDays, CalendarPlus, Copy, Download, Eye, FileText, Hourglass, Link2, ListChecks, Pencil, Phone, Plus, ReceiptText, RefreshCw, Save, ScrollText, Unlock, UserCheck, Users, X, Building2 } from "lucide-react";
import { toast } from "sonner";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { apiClient } from "@/lib/api";
import ThTri from "@/components/ThTri";
import { useTri } from "@/lib/tri";
import { csv, dateHeure, fr } from "@/lib/ressaisieRecus";

const erreurDe = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const champ = "w-full rounded-md border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF] focus:border-[#1E90FF]";
const VIDE = { client: "", libelle: "", jours: "", numeros: "", duree_jours: "10", preneurs: "", caissiers: "", jours_ajoutes: "" };
const COULEUR_ETAT = { a_saisir: "bg-slate-100 text-slate-700", en_cours: "bg-amber-100 text-amber-800", termine: "bg-emerald-100 text-emerald-800" };
const LIBELLES_JOURNAL = {
  campagne_creee: "Campagne créée", campagne_modifiee: "Campagne modifiée", campagne_revoquee: "Lien révoqué", lien_renouvele: "Lien renouvelé",
  code_envoye: "Code WhatsApp envoyé", code_echec_envoi: "Échec d'envoi du code", code_refuse: "Code refusé", code_refuse_numero_non_autorise: "Numéro non autorisé",
  connexion: "Connexion", piece_ajoutee: "Pièce ajoutée", piece_modifiee: "Pièce modifiée", piece_supprimee: "Pièce supprimée", jour_termine: "Jour terminé", jour_rouvert: "Jour rouvert",
};
const lignesDe = (texte) => String(texte || "").split(/[\n;,]+/).map((x) => x.trim()).filter(Boolean);
const lienComplet = (lien) => `${window.location.origin}${lien}`;

/** Un champ de la fenêtre : libellé AU-DESSUS, pictogramme dans le champ, astérisque si obligatoire, aide dessous (règle 16). */
function Champ({ libelle, icone: Icone, obligatoire, aide, children }) {
  return (
    <label className="block">
      <span className="text-xs font-semibold text-slate-700">{libelle}{obligatoire && <span className="text-red-600"> *</span>}</span>
      <span className="relative mt-1 block">
        <Icone className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[#1E90FF]" aria-hidden="true" />
        {children}
      </span>
      {aide && <span className="mt-1 block text-xs text-muted-foreground">{aide}</span>}
    </label>
  );
}

/** Bouton d'action = pictogramme seul, avec info-bulle et description d'accessibilité. */
function Picto({ icone: Icone, titre, onClick, couleur = "text-[#1E90FF] hover:bg-sky-100", testid }) {
  return <button type="button" onClick={onClick} title={titre} aria-label={titre} data-testid={testid} className={`rounded-md p-1.5 ${couleur}`}><Icone className="h-4 w-4" aria-hidden="true" /></button>;
}

export default function RessaisieRecusAdmin() {
  const [campagnes, setCampagnes] = useState(null);
  const [fiche, setFiche] = useState(null);                  // fenêtre créer / modifier
  const [ficheInitiale, setFicheInitiale] = useState(null);
  const [detail, setDetail] = useState(null);                // fenêtre de détail : { campagne, jours, pieces, totaux }
  const [journal, setJournal] = useState(null);
  const [onglet, setOnglet] = useState("jours");
  const [occupe, setOccupe] = useState(false);

  const charger = useCallback(async (avecToast = false) => {
    if (avecToast) toast.info("Actualisation des campagnes en cours…");
    try {
      const { data } = await apiClient.get("/admin/ressaisie-recus/campagnes");
      setCampagnes(data.campagnes);
      if (avecToast) toast.success(`${data.campagnes.length} campagne(s) relue(s), ${data.campagnes.reduce((s, c) => s + c.nb_pieces, 0)} pièce(s) saisie(s)`);
    } catch (e) { setCampagnes([]); toast.error(erreurDe(e, "Lecture des campagnes impossible")); }
  }, []);
  useEffect(() => { charger(); }, [charger]);

  const ouvrirDetail = useCallback(async (id, avecToast = false) => {
    if (avecToast) toast.info("Actualisation du détail en cours…");
    try {
      // Détail et journal lus ENSEMBLE (lectures indépendantes)
      const [d, j] = await Promise.all([apiClient.get(`/admin/ressaisie-recus/campagnes/${id}`), apiClient.get(`/admin/ressaisie-recus/campagnes/${id}/journal`)]);
      setDetail(d.data); setJournal(j.data.journal);
      if (avecToast) toast.success(`${d.data.pieces.length} pièce(s) et ${d.data.jours.length} jour(s) relus`);
    } catch (e) { toast.error(erreurDe(e, "Lecture du détail impossible")); }
  }, []);

  const ouvrirFiche = (c) => {
    const f = c ? { ...VIDE, id: c.id, client: c.client, libelle: c.libelle, numeros: c.numeros.map((n) => `+${n}`).join("\n"), preneurs: c.preneurs.join("\n"), caissiers: c.caissiers.join("\n") } : { ...VIDE };
    setFiche(f); setFicheInitiale(f);
  };
  const modifiee = fiche && JSON.stringify(fiche) !== JSON.stringify(ficheInitiale);
  const enregistrer = async () => {
    setOccupe(true);
    try {
      if (fiche.id) {
        await apiClient.put(`/admin/ressaisie-recus/campagnes/${fiche.id}`, { numeros: lignesDe(fiche.numeros), jours_ajoutes: fiche.jours_ajoutes, preneurs: fiche.preneurs, caissiers: fiche.caissiers });
        toast.success("Campagne modifiée");
      } else {
        const { data } = await apiClient.post("/admin/ressaisie-recus/campagnes", { client: fiche.client, libelle: fiche.libelle, jours: fiche.jours, numeros: lignesDe(fiche.numeros),
          duree_jours: Number(fiche.duree_jours) || 10, preneurs: fiche.preneurs, caissiers: fiche.caissiers });
        toast.success(`Campagne créée : ${data.nb_jours} jour(s) à ressaisir. Copiez le lien pour l'envoyer.`);
      }
      setFiche(null); setFicheInitiale(null);
      await charger();
    } catch (e) { toast.error(erreurDe(e, "Enregistrement impossible")); }
    setOccupe(false);
  };
  const copier = async (c) => {
    try { await navigator.clipboard.writeText(lienComplet(c.lien)); toast.success("Lien sécurisé copié : envoyez-le aux personnes autorisées."); }
    catch { window.prompt("Copiez ce lien :", lienComplet(c.lien)); }
  };
  const renouveler = async (c) => {
    const jours = window.prompt(`Nouveau lien pour « ${c.client} » : durée en jours (1 à 30) ? L'ancien lien cessera de fonctionner.`, "10");
    if (!jours) return;
    try { await apiClient.post(`/admin/ressaisie-recus/campagnes/${c.id}/lien`, { duree_jours: Number(jours) || 10 }); toast.success("Nouveau lien créé : copiez-le et renvoyez-le."); await charger(); }
    catch (e) { toast.error(erreurDe(e, "Renouvellement impossible")); }
  };
  const revoquer = async (c) => {
    if (!window.confirm(`Révoquer le lien de « ${c.client} » ? Les sessions ouvertes seront fermées ; les pièces déjà saisies sont conservées.`)) return;
    try { await apiClient.post(`/admin/ressaisie-recus/campagnes/${c.id}/revoquer`); toast.success("Lien révoqué"); await charger(); }
    catch (e) { toast.error(erreurDe(e, "Révocation impossible")); }
  };
  const rouvrir = async (j) => {
    try { await apiClient.post(`/admin/ressaisie-recus/campagnes/${detail.campagne.id}/jours/${j.jour}/rouvrir`); toast.success(`Le ${j.libelle} est rouvert`); await ouvrirDetail(detail.campagne.id); }
    catch (e) { toast.error(erreurDe(e, "Réouverture impossible")); }
  };
  const exporter = () => {
    if (!detail.pieces.length) { toast.info("Rien à exporter : aucune pièce saisie."); return; }
    toast.info("Export en cours…");
    const url = URL.createObjectURL(new Blob([csv(detail.pieces)], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url; a.download = `Ressaisie_${detail.campagne.client.replace(/[^\w-]+/g, "_")}.csv`; a.click();
    URL.revokeObjectURL(url);
    toast.success(`Export terminé : ${detail.pieces.length} pièce(s), toutes les colonnes du tableau.`);
  };

  const tri = useTri(campagnes || [], { client: (c) => c.client, cree_le: (c) => c.cree_le, expire_le: (c) => c.expire_le, jours: (c) => c.nb_jours,
    termines: (c) => c.nb_termines, pieces: (c) => c.nb_pieces, montant: (c) => c.montant });
  const triJours = useTri(detail?.jours || [], { jour: (l) => l.jour, etat: (l) => l.etat_libelle, nombre: (l) => l.nombre, montant: (l) => l.montant, par: (l) => l.termine_par });
  const triPieces = useTri(detail?.pieces || [], { reference: (l) => l.reference, patient: (l) => l.patient, dossier: (l) => l.dossier, date_heure: (l) => l.date_heure, regle: (l) => (l.regle ? "Oui" : "Non"),
    montant: (l) => l.montant, part_assure: (l) => l.part_assure, part_assureur: (l) => l.part_assureur, ppc: (l) => l.ppc, preneur: (l) => l.preneur, caissier: (l) => l.caissier, saisi_par: (l) => l.saisi_par });
  const triJournal = useTri(journal || [], { le: (l) => l.le, evenement: (l) => LIBELLES_JOURNAL[l.evenement] || l.evenement, qui: (l) => l.nom || l.par || l.telephone, quoi: (l) => l.reference || l.jour });
  const etatCampagne = (c) => (c.revoque ? ["Révoqué", "bg-red-100 text-red-800"] : c.expire ? ["Expiré", "bg-slate-200 text-slate-700"] : ["Actif", "bg-emerald-100 text-emerald-800"]);

  return (
    <div className="space-y-4 p-4" data-testid="ressaisie-recus-admin">
      <div className="flex flex-wrap items-center gap-3">
        <span className="flex h-11 w-11 items-center justify-center rounded-full bg-[#1E90FF] text-white"><ReceiptText className="h-5 w-5" aria-hidden="true" /></span>
        <div className="min-w-0 flex-1">
          <h1 className="text-xl font-bold text-[#0A1E3D]">Ressaisie Des Reçus Et Factures Perdus</h1>
          <p className="text-sm text-muted-foreground">Un lien sécurisé par campagne ; seuls les numéros WhatsApp autorisés reçoivent un code. Rien n'est écrit dans la base du client.</p>
        </div>
        <button type="button" onClick={() => charger(true)} title="Actualiser" aria-label="Actualiser" className="rounded-md border border-slate-300 bg-white p-2 hover:bg-slate-100" data-testid="ressaisie-actualiser"><RefreshCw className="h-4 w-4" aria-hidden="true" /></button>
        <button type="button" onClick={() => ouvrirFiche(null)} className="inline-flex items-center gap-2 rounded-md bg-[#1E90FF] px-3 py-2 text-sm font-semibold text-white" data-testid="ressaisie-nouvelle-campagne"><Plus className="h-4 w-4" aria-hidden="true" />Nouvelle Campagne</button>
      </div>

      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-100 text-left text-slate-700">
            <tr>
              <ThTri cle="client" tri={tri.tri} onTri={tri.basculer}>Client</ThTri>
              <ThTri cle="cree_le" tri={tri.tri} onTri={tri.basculer}>Créée le</ThTri>
              <ThTri cle="expire_le" tri={tri.tri} onTri={tri.basculer}>Lien valable jusqu'au</ThTri>
              <ThTri cle="jours" tri={tri.tri} onTri={tri.basculer} droite>Jours</ThTri>
              <ThTri cle="termines" tri={tri.tri} onTri={tri.basculer} droite>Terminés</ThTri>
              <ThTri cle="pieces" tri={tri.tri} onTri={tri.basculer} droite>Pièces</ThTri>
              <ThTri cle="montant" tri={tri.tri} onTri={tri.basculer} droite>Montant</ThTri>
              <th className="p-2 text-right">Actions</th>
            </tr>
          </thead>
          <tbody>
            {campagnes === null && <tr><td colSpan={8} className="p-6 text-center text-muted-foreground">Lecture des campagnes…</td></tr>}
            {campagnes?.length === 0 && <tr><td colSpan={8} className="p-6 text-center text-muted-foreground">Aucune campagne. « Nouvelle Campagne » pour commencer.</td></tr>}
            {tri.lignes.map((c) => {
              const [etat, couleur] = etatCampagne(c);
              return (
                <tr key={c.id} className="border-t border-slate-100 hover:bg-sky-50">
                  <td className="p-2"><span className="font-semibold">{c.client}</span>{c.libelle && <span className="block text-xs text-muted-foreground">{c.libelle}</span>}</td>
                  <td className="p-2 whitespace-nowrap">{new Date(c.cree_le).toLocaleDateString("fr-FR")}</td>
                  <td className="p-2 whitespace-nowrap">{c.numeros.length === 0 && <span className="mr-1 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800" title="Ajoutez les numéros WhatsApp autorisés (crayon), puis envoyez le lien">⚠ Aucun numéro</span>}{new Date(c.expire_le).toLocaleDateString("fr-FR")} <span className={`ml-1 rounded-full px-2 py-0.5 text-xs font-semibold ${couleur}`}>{etat}</span></td>
                  <td className="p-2 text-right tabular-nums">{fr(c.nb_jours)}</td><td className="p-2 text-right tabular-nums">{fr(c.nb_termines)}</td>
                  <td className="p-2 text-right tabular-nums">{fr(c.nb_pieces)}</td><td className="p-2 text-right tabular-nums">{fr(c.montant)}</td>
                  <td className="p-2 text-right whitespace-nowrap">
                    <Picto icone={Eye} titre="Voir l'avancement et les pièces" onClick={() => { setOnglet("jours"); ouvrirDetail(c.id); }} testid={`ressaisie-detail-${c.id}`} />
                    <Picto icone={Copy} titre="Copier le lien sécurisé" onClick={() => copier(c)} testid={`ressaisie-copier-${c.id}`} />
                    <Picto icone={Pencil} titre="Modifier (numéros, jours, listes)" onClick={() => ouvrirFiche(c)} testid={`ressaisie-modifier-${c.id}`} />
                    <Picto icone={Link2} titre="Renouveler le lien" onClick={() => renouveler(c)} couleur="text-amber-700 hover:bg-amber-50" />
                    {!c.revoque && <Picto icone={Ban} titre="Révoquer le lien" onClick={() => revoquer(c)} couleur="text-red-600 hover:bg-red-50" />}
                  </td>
                </tr>
              );
            })}
          </tbody>
          {campagnes?.length > 0 && (
            <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-bold text-emerald-800">
              <tr><td className="p-2" colSpan={3}>Total · {campagnes.length} campagne(s)</td>
                <td className="p-2 text-right tabular-nums">{fr(campagnes.reduce((s, c) => s + c.nb_jours, 0))}</td><td className="p-2 text-right tabular-nums">{fr(campagnes.reduce((s, c) => s + c.nb_termines, 0))}</td>
                <td className="p-2 text-right tabular-nums">{fr(campagnes.reduce((s, c) => s + c.nb_pieces, 0))}</td><td className="p-2 text-right tabular-nums">{fr(campagnes.reduce((s, c) => s + c.montant, 0))}</td><td /></tr>
            </tfoot>
          )}
        </table>
      </div>

      {/* Fenêtre unique pour créer ET modifier une campagne */}
      <Dialog open={Boolean(fiche)} onOpenChange={(o) => { if (!o && (!modifiee || window.confirm("Fermer sans enregistrer ?"))) setFiche(null); }}>
        <DialogContent className="max-h-[92vh] w-[96vw] max-w-3xl overflow-y-auto p-0">
          <DialogHeader className="flex-row items-center gap-3 rounded-t-lg border-b border-slate-200 bg-slate-50 px-5 py-4">
            <span className="flex h-10 w-10 items-center justify-center rounded-full bg-[#1E90FF] text-white"><CalendarPlus className="h-5 w-5" aria-hidden="true" /></span>
            <DialogTitle className="text-[#0A1E3D]">{fiche?.id ? `Modifier la campagne — ${fiche.client}` : "Nouvelle campagne de ressaisie"}</DialogTitle>
          </DialogHeader>
          {fiche && (
            <div className="space-y-5 px-5 py-4">
              {!fiche.id && (
                <div className="grid gap-4 border-l-4 border-[#1E90FF] pl-4 sm:grid-cols-2">
                  <Champ libelle="Client" icone={Building2} obligatoire aide="Nom montré à la personne qui saisit.">
                    <input className={champ} value={fiche.client} onChange={(e) => setFiche({ ...fiche, client: e.target.value })} data-testid="campagne-client" />
                  </Champ>
                  <Champ libelle="Intitulé" icone={FileText} aide="Ex. « Panne de disque dur du 18 mars 2026 ».">
                    <input className={champ} value={fiche.libelle} onChange={(e) => setFiche({ ...fiche, libelle: e.target.value })} data-testid="campagne-libelle" />
                  </Champ>
                </div>
              )}
              <div className="grid gap-4 border-l-4 border-emerald-500 pl-4 sm:grid-cols-2">
                <Champ libelle={fiche.id ? "Jours à ajouter" : "Jours à ressaisir"} icone={CalendarDays} obligatoire={!fiche.id}
                       aide="Une date ou une période par ligne : 18/03/2026, ou « 18/03/2026 au 25/03/2026 ». La colonne « Date » de l'export « Jours sans facture » de Loois peut être collée telle quelle.">
                  <textarea rows={6} className={champ} value={fiche.id ? fiche.jours_ajoutes : fiche.jours} onChange={(e) => setFiche({ ...fiche, [fiche.id ? "jours_ajoutes" : "jours"]: e.target.value })}
                            placeholder={"18/03/2026 au 25/03/2026\n02/04/2026"} data-testid="campagne-jours" />
                </Champ>
                <div className="space-y-4">
                  <Champ libelle="Numéros WhatsApp autorisés" icone={Phone} obligatoire aide="Un numéro par ligne (20 au plus). Seuls ces numéros reçoivent un code ; un numéro retiré perd tout de suite son accès.">
                    <textarea rows={3} className={champ} value={fiche.numeros} onChange={(e) => setFiche({ ...fiche, numeros: e.target.value })} placeholder={"70 12 34 56\n+226 76 00 00 00"} data-testid="campagne-numeros" />
                  </Champ>
                  {!fiche.id && (
                    <Champ libelle="Durée du lien (jours)" icone={Hourglass} obligatoire aide="1 à 30 jours ; renouvelable ensuite.">
                      <input type="number" min={1} max={30} className={champ} value={fiche.duree_jours} onChange={(e) => setFiche({ ...fiche, duree_jours: e.target.value })} data-testid="campagne-duree" />
                    </Champ>
                  )}
                </div>
              </div>
              <div className="grid gap-4 border-l-4 border-amber-500 pl-4 sm:grid-cols-2">
                <Champ libelle="Preneurs en charge proposés" icone={Users} aide="Un nom par ligne : ils sont proposés à la saisie, qui reste libre.">
                  <textarea rows={4} className={champ} value={fiche.preneurs} onChange={(e) => setFiche({ ...fiche, preneurs: e.target.value })} placeholder={"CLIENT COMPTANT\nSONAR ASSURANCES"} data-testid="campagne-preneurs" />
                </Champ>
                <Champ libelle="Caissiers proposés" icone={UserCheck} aide="Un caissier par ligne (mis en majuscules).">
                  <textarea rows={4} className={champ} value={fiche.caissiers} onChange={(e) => setFiche({ ...fiche, caissiers: e.target.value })} placeholder={"SAADIA\nSALIMATA"} data-testid="campagne-caissiers" />
                </Champ>
              </div>
            </div>
          )}
          <div className="flex items-center gap-2 rounded-b-lg border-t border-slate-200 bg-slate-50 px-5 py-3">
            <span className="flex-1 text-xs font-semibold text-amber-700">{modifiee ? "Modifié, non enregistré" : ""}</span>
            <button type="button" onClick={() => { if (!modifiee || window.confirm("Fermer sans enregistrer ?")) setFiche(null); }} className="inline-flex items-center gap-2 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"><X className="h-4 w-4" aria-hidden="true" />Annuler</button>
            <button type="button" disabled={occupe || !modifiee} onClick={enregistrer} className="inline-flex items-center gap-2 rounded-md bg-[#1E90FF] px-3 py-2 text-sm font-semibold text-white disabled:opacity-50" data-testid="campagne-enregistrer"><Save className="h-4 w-4" aria-hidden="true" />Enregistrer</button>
          </div>
        </DialogContent>
      </Dialog>

      {/* Fenêtre de détail : avancement, pièces saisies, journal (onglets) */}
      <Dialog open={Boolean(detail)} onOpenChange={(o) => { if (!o) { setDetail(null); setJournal(null); charger(); } }}>
        <DialogContent className="max-h-[94vh] w-[98vw] max-w-7xl overflow-y-auto p-0">
          <DialogHeader className="flex-row items-center gap-3 rounded-t-lg border-b border-slate-200 bg-slate-50 px-5 py-4">
            <span className="flex h-10 w-10 items-center justify-center rounded-full bg-emerald-600 text-white"><ListChecks className="h-5 w-5" aria-hidden="true" /></span>
            <DialogTitle className="flex-1 text-[#0A1E3D]">{detail?.campagne.client}{detail?.campagne.libelle ? ` — ${detail.campagne.libelle}` : ""}</DialogTitle>
          </DialogHeader>
          {detail && (
            <div className="space-y-3 px-5 py-4">
              <div className="flex flex-wrap items-center gap-2">
                <div role="tablist" className="flex flex-1 flex-wrap gap-1">
                  {[["jours", `Jours (${detail.campagne.nb_termines} / ${detail.jours.length} terminés)`, CalendarDays], ["pieces", `Pièces Saisies (${detail.pieces.length})`, ReceiptText], ["journal", "Journal", ScrollText]].map(([cle, titre, Icone]) => (
                    <button key={cle} type="button" role="tab" aria-selected={onglet === cle} onClick={() => setOnglet(cle)} data-testid={`ressaisie-onglet-${cle}`}
                            className="inline-flex items-center gap-2 rounded-md px-3 py-2 text-sm"><Icone className="h-4 w-4" aria-hidden="true" />{titre}</button>
                  ))}
                </div>
                <Picto icone={RefreshCw} titre="Actualiser" onClick={() => ouvrirDetail(detail.campagne.id, true)} couleur="border border-slate-300 bg-white hover:bg-slate-100" testid="ressaisie-actualiser-detail" />
                <Picto icone={Download} titre="Exporter les pièces vers Excel (CSV)" onClick={exporter} couleur="border border-emerald-300 bg-white text-emerald-700 hover:bg-emerald-50" testid="ressaisie-exporter" />
              </div>

              {onglet === "jours" && (
                <div className="overflow-x-auto rounded-lg border border-slate-200">
                  <table className="w-full text-sm">
                    <thead className="bg-slate-100 text-left text-slate-700"><tr>
                      <ThTri cle="jour" tri={triJours.tri} onTri={triJours.basculer}>Jour</ThTri><ThTri cle="etat" tri={triJours.tri} onTri={triJours.basculer}>État</ThTri>
                      <ThTri cle="nombre" tri={triJours.tri} onTri={triJours.basculer} droite>Pièces</ThTri><ThTri cle="montant" tri={triJours.tri} onTri={triJours.basculer} droite>Montant</ThTri>
                      <ThTri cle="par" tri={triJours.tri} onTri={triJours.basculer}>Terminé par</ThTri><th className="p-2 text-right">Action</th>
                    </tr></thead>
                    <tbody>{triJours.lignes.map((j) => (
                      <tr key={j.jour} className="border-t border-slate-100 hover:bg-sky-50">
                        <td className="p-2 capitalize">{j.libelle}</td><td className="p-2"><span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${COULEUR_ETAT[j.etat]}`}>{j.etat_libelle}</span></td>
                        <td className="p-2 text-right tabular-nums">{fr(j.nombre)}</td><td className="p-2 text-right tabular-nums">{fr(j.montant)}</td><td className="p-2">{j.termine_par}</td>
                        <td className="p-2 text-right">{j.etat === "termine" && <Picto icone={Unlock} titre="Rouvrir ce jour à la saisie" onClick={() => rouvrir(j)} couleur="text-amber-700 hover:bg-amber-50" />}</td>
                      </tr>))}</tbody>
                    <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-bold text-emerald-800"><tr><td className="p-2" colSpan={2}>Total · {detail.jours.length} jour(s)</td>
                      <td className="p-2 text-right tabular-nums">{fr(detail.totaux.nombre)}</td><td className="p-2 text-right tabular-nums">{fr(detail.totaux.montant)}</td><td colSpan={2} /></tr></tfoot>
                  </table>
                </div>
              )}

              {onglet === "pieces" && (
                <div className="overflow-x-auto rounded-lg border border-slate-200">
                  <table className="w-full text-sm">
                    <thead className="bg-slate-100 text-left text-slate-700"><tr>
                      <ThTri cle="reference" tri={triPieces.tri} onTri={triPieces.basculer}>Référence</ThTri><ThTri cle="patient" tri={triPieces.tri} onTri={triPieces.basculer}>Patient</ThTri>
                      <ThTri cle="dossier" tri={triPieces.tri} onTri={triPieces.basculer}>N° Dossier</ThTri><ThTri cle="date_heure" tri={triPieces.tri} onTri={triPieces.basculer}>Date/Heure</ThTri>
                      <ThTri cle="regle" tri={triPieces.tri} onTri={triPieces.basculer}>Réglé</ThTri><ThTri cle="montant" tri={triPieces.tri} onTri={triPieces.basculer} droite>Montant</ThTri>
                      <ThTri cle="part_assure" tri={triPieces.tri} onTri={triPieces.basculer} droite>Part Assuré</ThTri><ThTri cle="part_assureur" tri={triPieces.tri} onTri={triPieces.basculer} droite>Part Assureur</ThTri>
                      <ThTri cle="ppc" tri={triPieces.tri} onTri={triPieces.basculer} droite>% PEC</ThTri><ThTri cle="preneur" tri={triPieces.tri} onTri={triPieces.basculer}>Pour (client preneur en charge)</ThTri>
                      <ThTri cle="caissier" tri={triPieces.tri} onTri={triPieces.basculer}>Caissier</ThTri><ThTri cle="saisi_par" tri={triPieces.tri} onTri={triPieces.basculer}>Saisi par</ThTri>
                    </tr></thead>
                    <tbody>
                      {triPieces.lignes.length === 0 && <tr><td colSpan={12} className="p-6 text-center text-muted-foreground">Aucune pièce saisie pour l'instant.</td></tr>}
                      {triPieces.lignes.map((p) => (
                        <tr key={p.id} className="border-t border-slate-100 hover:bg-sky-50">
                          <td className="p-2 font-medium">{p.reference}</td><td className="p-2">{p.patient}</td><td className="p-2">{p.dossier}</td><td className="p-2 whitespace-nowrap">{dateHeure(p.date_heure)}</td>
                          <td className="p-2">{p.regle ? "✔" : ""}</td><td className="p-2 text-right tabular-nums">{fr(p.montant)}</td><td className="p-2 text-right tabular-nums">{fr(p.part_assure)}</td>
                          <td className="p-2 text-right tabular-nums">{fr(p.part_assureur)}</td><td className="p-2 text-right tabular-nums">{fr(p.ppc)}</td><td className="p-2">{p.preneur}</td><td className="p-2">{p.caissier}</td>
                          <td className="p-2">{p.saisi_par}{p.modifie_par ? ` (modifié par ${p.modifie_par})` : ""}</td>
                        </tr>))}
                    </tbody>
                    <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-bold text-emerald-800"><tr><td className="p-2" colSpan={5}>Total · {detail.totaux.nombre} pièce(s)</td>
                      <td className="p-2 text-right tabular-nums">{fr(detail.totaux.montant)}</td><td className="p-2 text-right tabular-nums">{fr(detail.totaux.part_assure)}</td>
                      <td className="p-2 text-right tabular-nums">{fr(detail.totaux.part_assureur)}</td><td colSpan={4} /></tr></tfoot>
                  </table>
                </div>
              )}

              {onglet === "journal" && (
                <div className="overflow-x-auto rounded-lg border border-slate-200">
                  <table className="w-full text-sm">
                    <thead className="bg-slate-100 text-left text-slate-700"><tr>
                      <ThTri cle="le" tri={triJournal.tri} onTri={triJournal.basculer}>Date et heure</ThTri><ThTri cle="evenement" tri={triJournal.tri} onTri={triJournal.basculer}>Événement</ThTri>
                      <ThTri cle="qui" tri={triJournal.tri} onTri={triJournal.basculer}>Qui</ThTri><ThTri cle="quoi" tri={triJournal.tri} onTri={triJournal.basculer}>Pièce ou jour</ThTri>
                    </tr></thead>
                    <tbody>
                      {(journal || []).length === 0 && <tr><td colSpan={4} className="p-6 text-center text-muted-foreground">Journal vide.</td></tr>}
                      {triJournal.lignes.map((l) => (
                        <tr key={l.id} className="border-t border-slate-100 hover:bg-sky-50">
                          <td className="p-2 whitespace-nowrap">{new Date(l.le).toLocaleString("fr-FR")}</td>
                          <td className={`p-2 ${l.ok === false ? "font-semibold text-red-700" : ""}`}>{l.ok === false ? "⚠ " : ""}{LIBELLES_JOURNAL[l.evenement] || l.evenement}</td>
                          <td className="p-2">{[l.nom || l.par, l.telephone ? `+${l.telephone}` : ""].filter(Boolean).join(" · ")}</td>
                          <td className="p-2">{[l.reference, l.jour, l.patient, l.montant ? fr(l.montant) : ""].filter(Boolean).join(" · ")}</td>
                        </tr>))}
                    </tbody>
                  </table>
                </div>
              )}
              <p className="text-xs text-muted-foreground"><BadgeCheck className="mr-1 inline h-3.5 w-3.5" aria-hidden="true" />Numéros autorisés : {detail.campagne.numeros.map((n) => `+${n}`).join(", ")}</p>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
