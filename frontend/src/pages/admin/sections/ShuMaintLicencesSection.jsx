// ============================================================================
// ShuMaintLicencesSection.jsx — Lot 589 : Paramètres → « 🛠️ ShuMaint — licences et codes d'activation ».
// ShuMaint est le logiciel Windows de maintenance des disques. Ses fonctions s'ouvrent selon une FORMULE (Basic, Pro, Entreprise)
// portée par une licence créée ici. Chaque licence a un CODE D'ACTIVATION, montré UNE SEULE FOIS à sa création et envoyé au client
// par WhatsApp (Liluvine) ; SAWALI n'en garde que l'empreinte. Une licence est liée AU POSTE ou À LA CLÉ USB (choisi à la création).
// Une licence ne se supprime pas : elle se désactive (le logiciel revient alors au socle au plus tard 7 jours après).
// Backend : /api/admin/shumaint-licences (routes/shumaint_licences.py), administrateur seul.
// ============================================================================
import React, { useCallback, useEffect, useState } from "react";
import { Ban, Check, Copy, KeyRound, Monitor, Network, Pencil, Plus, RefreshCw, RotateCcw, Trash2, Usb, X } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { useTri } from "@/lib/tri";
import ThTri from "@/components/ThTri";
import { EXEMPLE_NOM } from "@/lib/exemplesIdentite";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import ShuMaintParcDistant from "@/pages/admin/sections/ShuMaintParcDistant";   // lot 623 — parc distant et infogérance
import ShuMaintRapportsSection from "@/pages/admin/sections/ShuMaintRapportsSection";   // lot 625 — rapports remontés par les postes
import ShuMaintTarifsSection from "@/pages/admin/sections/ShuMaintTarifsSection";   // lot 591 — tarifs des formules et des mises à niveau
import ShuMaintPostesSection from "@/pages/admin/sections/ShuMaintPostesSection";   // lot 590 — suivi des postes (formule Entreprise)
import ShuMaintMachinesSection from "@/pages/admin/sections/ShuMaintMachinesSection";   // lot 610 — machines rattachées à un client et leurs mesures

// Libellés des listes finies (règle 10 : listes déroulantes)
const FORMULES = { basic: "Basic", pro: "Pro", entreprise: "Entreprise" };
const MODES = { poste: "Au poste", cle: "À la clé USB" };
const DUREES = { mois: "1 mois", trimestre: "3 mois", semestre: "6 mois", an: "1 an" };
const ETATS = { active: { l: "Active", c: "bg-emerald-50 text-emerald-800" }, echue: { l: "Échue", c: "bg-amber-50 text-amber-800" }, revoquee: { l: "Désactivée", c: "bg-red-50 text-red-800" } };
const ENVOIS = { envoye: "✓ envoyé par WhatsApp", echec: "⚠ non remis : à transmettre", en_cours: "… envoi en cours", sans_numero: "— pas de numéro" };
const dateFr = (iso) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString("fr-FR") : "—");
const dateHeure = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "—");
const detail = (e, defaut) => { const d = e?.response?.data?.detail; return typeof d === "string" ? d : d?.message || defaut; };
const VIDE = { client: "", telephone: "", formule: "pro", mode: "poste", postes_max: 1, duree: "an", note: "", parc: "", machines_max: 10 };
const PARCS = { "": "Aucun (poste seul)", reseau: "Réseau local", multisites: "Multisites" };

/** Bouton rond à pictogramme (règle : pictogramme + info-bulle + libellé d'accessibilité, zone de 36 px dans une ligne de tableau). */
function Picto({ icone: Icone, titre, onClick, couleur, testid }) {
  return (
    <button type="button" title={titre} aria-label={titre} onClick={onClick} data-testid={testid}
            className={`inline-flex h-9 w-9 items-center justify-center rounded-full ${couleur}`}>
      <Icone className="h-4 w-4" aria-hidden="true" />
    </button>
  );
}

/** Libellé AU-DESSUS du champ, astérisque si obligatoire. */
function Champ({ libelle, obligatoire, aide, children }) {
  return (
    <label className="block text-xs">
      <span className="font-semibold text-slate-700">{libelle}{obligatoire && <span className="text-orange-600"> *</span>}</span>
      <div className="mt-1">{children}</div>
      {aide && <span className="mt-0.5 block text-[11px] text-slate-500">{aide}</span>}
    </label>
  );
}

export default function ShuMaintLicencesSection() {
  const [licences, setLicences] = useState(null);
  const [fenetre, setFenetre] = useState(null);      // { type: "creer" | "modifier" | "postes" | "code", … }
  const [saisie, setSaisie] = useState(VIDE);
  const [origine, setOrigine] = useState(VIDE);      // valeurs à l'ouverture : sert à « modifié, non enregistré »
  const [enCours, setEnCours] = useState(false);

  // Lecture de la liste ; `annonce` = lancée par le bouton « Actualiser » (toast « en cours » puis résultat, règle 17)
  const charger = useCallback(async (annonce = false) => {
    const t = annonce ? toast.loading("Actualisation des licences ShuMaint en cours…") : null;
    try {
      const r = await apiClient.get("/admin/shumaint-licences");
      setLicences(r.data.licences || []);
      if (annonce) toast.success(`Licences relues : ${(r.data.licences || []).length}`, { id: t });
    } catch (e) {
      setLicences((l) => l || []);
      if (annonce) toast.error(detail(e, "Lecture des licences impossible"), { id: t });
    }
  }, []);
  useEffect(() => { charger(); }, [charger]);

  const { lignes, tri, basculer } = useTri(licences || [], {
    client: (l) => l.client, formule: (l) => FORMULES[l.formule], mode: (l) => MODES[l.mode], postes: (l) => l.activations.length,
    echeance: (l) => l.echeance, etat: (l) => ETATS[l.etat]?.l, cree: (l) => l.cree_le,
  });

  const modifie = JSON.stringify(saisie) !== JSON.stringify(origine);
  const ouvrir = (type, licence) => {
    const depart = licence ? { client: licence.client, telephone: licence.telephone || "", formule: licence.formule, mode: licence.mode,
                               postes_max: licence.postes_max, echeance: licence.echeance, note: licence.note || "", parc: licence.parc || "", machines_max: licence.machines_max || 10 } : VIDE;
    setSaisie(depart); setOrigine(depart); setFenetre({ type, licence });
  };

  // Lot 623 : le parc distant n'existe qu'avec Pro ou Entreprise
  const parcSaisi = () => { const parc = saisie.formule === "basic" ? "" : saisie.parc; return { parc, machines_max: parc ? Number(saisie.machines_max) || 1 : 0 }; };

  // Création : le code revient UNE fois, on l'affiche dans sa propre fenêtre
  const creer = async () => {
    setEnCours(true);
    const t = toast.loading("Création de la licence en cours…");
    try {
      const r = await apiClient.post("/admin/shumaint-licences", { ...saisie, postes_max: Number(saisie.postes_max) || 1, ...parcSaisi() });
      toast.success("Licence créée", { id: t });
      setFenetre({ type: "code", code: r.data.code, licence: r.data.licence });
      charger();
    } catch (e) { toast.error(detail(e, "Création impossible"), { id: t }); } finally { setEnCours(false); }
  };

  const enregistrer = async () => {
    setEnCours(true);
    const t = toast.loading("Enregistrement en cours…");
    try {
      await apiClient.put(`/admin/shumaint-licences/${fenetre.licence.id}`, {
        client: saisie.client, telephone: saisie.telephone, formule: saisie.formule, postes_max: Number(saisie.postes_max) || 1, echeance: saisie.echeance, note: saisie.note, ...parcSaisi() });
      toast.success("Licence enregistrée", { id: t });
      setFenetre(null); charger();
    } catch (e) { toast.error(detail(e, "Enregistrement impossible"), { id: t }); } finally { setEnCours(false); }
  };

  const changerEtat = async (licence, statut) => {
    const question = statut === "revoquee"
      ? `Désactiver la licence de « ${licence.client} » ? ShuMaint reviendra au socle sur ses postes à leur prochaine vérification (7 jours au plus sans Internet).`
      : `Rétablir la licence de « ${licence.client} » ?`;
    if (!window.confirm(question)) return;
    const t = toast.loading("Changement d'état en cours…");
    try { await apiClient.put(`/admin/shumaint-licences/${licence.id}`, { statut }); toast.success(statut === "revoquee" ? "Licence désactivée" : "Licence rétablie", { id: t }); charger(); }
    catch (e) { toast.error(detail(e, "Changement impossible"), { id: t }); }
  };

  const nouveauCode = async (licence) => {
    if (!window.confirm(`Remplacer le code d'activation de « ${licence.client} » ? L'ancien code ne fonctionnera plus ; les postes déjà activés ne sont pas touchés.`)) return;
    const t = toast.loading("Nouveau code en cours…");
    try {
      const r = await apiClient.post(`/admin/shumaint-licences/${licence.id}/nouveau-code`);
      toast.success("Nouveau code créé", { id: t });
      setFenetre({ type: "code", code: r.data.code, licence: r.data.licence }); charger();
    } catch (e) { toast.error(detail(e, "Nouveau code impossible"), { id: t }); }
  };

  const liberer = async (licence, activation) => {
    if (!window.confirm(`Libérer « ${activation.machine || activation.repere} » ? Sa place redevient disponible et ShuMaint y reviendra au socle.`)) return;
    const t = toast.loading("Libération en cours…");
    try {
      const r = await apiClient.delete(`/admin/shumaint-licences/${licence.id}/activations/${activation.empreinte}`);
      toast.success("Poste libéré", { id: t });
      setFenetre({ type: "postes", licence: r.data }); charger();
    } catch (e) { toast.error(detail(e, "Libération impossible"), { id: t }); }
  };

  const copier = async (texte) => {
    try { await navigator.clipboard.writeText(texte); toast.success("Code copié"); } catch { toast.error("Copie impossible : recopiez le code à la main"); }
  };

  if (!licences) return <p className="text-sm text-slate-500">Patientez…</p>;
  const totalUtilises = lignes.reduce((s, l) => s + l.activations.length, 0);
  const totalPlaces = lignes.reduce((s, l) => s + (l.postes_max || 0), 0);
  const champ = "w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm focus:border-[#1E90FF] focus:outline-none";
  const maj = (cle) => (e) => setSaisie((s) => ({ ...s, [cle]: e.target.value }));

  return (
    <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4" data-testid="rubrique-shumaint-licences">
      <p className="text-xs text-slate-600">
        ShuMaint (maintenance des disques sous Windows) ouvre ses fonctions selon la <b>formule</b> de la licence : <b>Basic</b> (état, optimisation, sauvegarde),
        <b> Pro</b> (+ clonage, migration, partitions, clé USB de démarrage), <b>Entreprise</b> (+ cryptage, récupération, effacement).
        Le <b>code d'activation</b> n'est montré qu'une fois : il est envoyé au client par WhatsApp (Liluvine) si un numéro est renseigné.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => ouvrir("creer")} data-testid="shumaint-nouvelle"
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#1E90FF] px-3 py-1.5 text-sm font-semibold text-white">
          <Plus className="h-4 w-4" aria-hidden="true" /> Nouvelle licence
        </button>
        <button type="button" onClick={() => charger(true)} data-testid="shumaint-actualiser"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50">
          <RefreshCw className="h-4 w-4" aria-hidden="true" /> Actualiser
        </button>
      </div>

      {lignes.length === 0 ? (
        <p className="text-sm text-slate-500">Aucune licence pour l'instant.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-slate-600">
                <ThTri cle="client" tri={tri} onTri={basculer}>Client</ThTri>
                <ThTri cle="formule" tri={tri} onTri={basculer}>Formule</ThTri>
                <ThTri cle="mode" tri={tri} onTri={basculer}>Liée</ThTri>
                <ThTri cle="postes" tri={tri} onTri={basculer} droite>Utilisés</ThTri>
                <th className="p-2 text-right font-semibold">Places</th>
                <ThTri cle="echeance" tri={tri} onTri={basculer}>Échéance</ThTri>
                <ThTri cle="etat" tri={tri} onTri={basculer}>État</ThTri>
                <th className="p-2 font-semibold">Code</th>
                <th className="p-2 font-semibold">Actions</th>
              </tr>
            </thead>
            <tbody>
              {lignes.map((l) => (
                <tr key={l.id} className="border-t border-slate-100">
                  <td className="p-2 font-semibold text-[#0E1F3D]">{l.client}<span className="block text-[11px] font-normal text-slate-500">{l.id}{l.telephone ? ` · ${l.telephone}` : ""}</span></td>
                  <td className="p-2 font-semibold text-[#1E90FF]">{FORMULES[l.formule]}{l.parc ? <span className="block text-[11px] text-violet-700">{PARCS[l.parc]} · {l.machines_max} machines</span> : null}</td>
                  <td className="p-2"><span className="inline-flex items-center gap-1">{l.mode === "cle" ? <Usb className="h-3.5 w-3.5" aria-hidden="true" /> : <Monitor className="h-3.5 w-3.5" aria-hidden="true" />}{MODES[l.mode]}</span></td>
                  <td className="p-2 text-right tabular-nums">{l.activations.length}</td>
                  <td className="p-2 text-right tabular-nums">{l.postes_max}</td>
                  <td className={`p-2 ${l.etat === "echue" ? "font-semibold text-orange-700" : ""}`}>{dateFr(l.echeance)}</td>
                  <td className="p-2"><span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${ETATS[l.etat]?.c}`}>{ETATS[l.etat]?.l}</span></td>
                  <td className="p-2"><span className="font-mono">{l.code_masque}</span><span className="block text-[11px] text-slate-500">{ENVOIS[l.envoi] || ""}</span></td>
                  <td className="p-2">
                    <div className="flex gap-1">
                      <Picto icone={Pencil} titre="Modifier la licence" couleur="bg-sky-50 text-sky-700 hover:bg-sky-100" onClick={() => ouvrir("modifier", l)} testid={`shumaint-modifier-${l.id}`} />
                      <Picto icone={l.mode === "cle" ? Usb : Monitor} titre="Postes ou clés USB activés" couleur="bg-violet-50 text-violet-700 hover:bg-violet-100" onClick={() => setFenetre({ type: "postes", licence: l })} />
                      {l.parc ? <Picto icone={Network} titre="Parc distant et infogérance" couleur="bg-indigo-50 text-indigo-700 hover:bg-indigo-100" onClick={() => setFenetre({ type: "parc", licence: l })} testid={`shumaint-parc-${l.id}`} /> : null}
                      <Picto icone={KeyRound} titre="Nouveau code d'activation" couleur="bg-amber-50 text-amber-700 hover:bg-amber-100" onClick={() => nouveauCode(l)} />
                      {l.statut === "active"
                        ? <Picto icone={Ban} titre="Désactiver la licence" couleur="bg-red-50 text-red-700 hover:bg-red-100" onClick={() => changerEtat(l, "revoquee")} />
                        : <Picto icone={RotateCcw} titre="Rétablir la licence" couleur="bg-emerald-50 text-emerald-700 hover:bg-emerald-100" onClick={() => changerEtat(l, "active")} />}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
            {/* Règle 25 : totaux sous les colonnes de quantités (lignes affichées) */}
            <tfoot>
              <tr className="border-t-2 border-slate-300 bg-slate-50 font-semibold">
                <td className="p-2">{lignes.length} licence{lignes.length > 1 ? "s" : ""}</td><td /><td />
                <td className="p-2 text-right tabular-nums">{totalUtilises}</td>
                <td className="p-2 text-right tabular-nums">{totalPlaces}</td>
                <td colSpan={4} />
              </tr>
            </tfoot>
          </table>
        </div>
      )}

      {/* ---- Fenêtre UNIQUE pour créer ET modifier une licence */}
      <Dialog open={fenetre?.type === "creer" || fenetre?.type === "modifier"} onOpenChange={(o) => !o && setFenetre(null)}>
        <DialogContent className="max-h-[85dvh] max-w-xl overflow-y-auto" data-testid="shumaint-fenetre-licence">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 rounded-lg bg-[#0E1F3D] px-3 py-2 text-white">
              <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-[#1E90FF]"><KeyRound className="h-4 w-4" aria-hidden="true" /></span>
              {fenetre?.type === "creer" ? "Nouvelle licence ShuMaint" : "Modifier la licence"}
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-3 border-l-4 border-[#1E90FF] pl-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <Champ libelle="Client" obligatoire><input value={saisie.client} onChange={maj("client")} maxLength={100} placeholder={EXEMPLE_NOM} className={champ} data-testid="shumaint-client" /></Champ>
              <Champ libelle="Numéro WhatsApp du client" aide="8 chiffres au Burkina Faso ; le code y est envoyé par Liluvine."><input value={saisie.telephone} onChange={maj("telephone")} maxLength={20} inputMode="tel" placeholder="70 12 34 56" className={champ} /></Champ>
              <Champ libelle="Formule" obligatoire>
                <select value={saisie.formule} onChange={maj("formule")} className={champ}>{Object.entries(FORMULES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
              </Champ>
              <Champ libelle="Licence liée" obligatoire aide={fenetre?.type === "modifier" ? "Ne se change plus après la création." : "Au poste : un client. À la clé USB : un technicien qui se déplace."}>
                <select value={saisie.mode} onChange={maj("mode")} disabled={fenetre?.type === "modifier"} className={`${champ} disabled:bg-slate-100`}>{Object.entries(MODES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
              </Champ>
              <Champ libelle={saisie.mode === "cle" ? "Nombre de clés USB" : "Nombre de postes"} obligatoire><input type="number" min={1} max={500} value={saisie.postes_max} onChange={maj("postes_max")} className={`${champ} text-right tabular-nums`} /></Champ>
              {fenetre?.type === "creer" ? (
                <Champ libelle="Durée" obligatoire aide="Comptée à partir d'aujourd'hui.">
                  <select value={saisie.duree} onChange={maj("duree")} className={champ}>{Object.entries(DUREES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
                </Champ>
              ) : (
                <Champ libelle="Échéance" obligatoire aide="Dernier jour de validité."><input type="date" value={saisie.echeance || ""} onChange={maj("echeance")} className={champ} /></Champ>
              )}
            </div>
            {saisie.formule !== "basic" && (
              <div className="grid gap-3 sm:grid-cols-2">
                <Champ libelle="Parc distant" aide="Suivi et maintenance des postes depuis ShuMaint.">
                  <select value={saisie.parc} onChange={maj("parc")} className={champ} data-testid="shumaint-parc">{Object.entries(PARCS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
                </Champ>
                {saisie.parc && <Champ libelle="Nombre maximal de machines" obligatoire><input type="number" min={1} max={500} value={saisie.machines_max} onChange={maj("machines_max")} className={`${champ} text-right tabular-nums`} /></Champ>}
              </div>
            )}
            <Champ libelle="Note interne"><input value={saisie.note} onChange={maj("note")} maxLength={300} className={champ} /></Champ>
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-end gap-2 boutons-distincts">
            {modifie && <span className="mr-auto text-xs font-semibold text-orange-700">Modifié, non enregistré</span>}
            <button type="button" onClick={() => setFenetre(null)} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"><X className="h-4 w-4" aria-hidden="true" /> Fermer</button>
            <button type="button" disabled={enCours || !modifie || !saisie.client.trim()} onClick={fenetre?.type === "creer" ? creer : enregistrer} data-testid="shumaint-enregistrer"
                    className="inline-flex items-center gap-1 rounded-lg bg-[#1E90FF] px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-50">
              <Check className="h-4 w-4" aria-hidden="true" /> {enCours ? "Patientez…" : fenetre?.type === "creer" ? "Créer la licence" : "Enregistrer"}
            </button>
          </div>
        </DialogContent>
      </Dialog>

      {/* ---- Le code d'activation : montré UNE SEULE FOIS */}
      <Dialog open={fenetre?.type === "code"} onOpenChange={(o) => !o && setFenetre(null)}>
        <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto" data-testid="shumaint-fenetre-code">
          <DialogHeader><DialogTitle className="flex items-center gap-2 rounded-lg bg-[#0E1F3D] px-3 py-2 text-white"><KeyRound className="h-4 w-4" aria-hidden="true" /> Code d'activation</DialogTitle></DialogHeader>
          <p className="text-xs text-slate-600">Licence de <b>{fenetre?.licence?.client}</b> — formule <b>{FORMULES[fenetre?.licence?.formule]}</b>, {MODES[fenetre?.licence?.mode]?.toLowerCase()}.</p>
          <p className="select-all rounded-lg bg-slate-100 py-3 text-center font-mono text-2xl font-bold tracking-widest text-[#0E1F3D]" data-testid="shumaint-code">{fenetre?.code}</p>
          <p className="text-xs font-semibold text-orange-700">Ce code ne sera plus jamais affiché : SAWALI n'en garde pas de copie lisible.</p>
          <p className="text-xs text-slate-600">{fenetre?.licence?.telephone ? `Il part par WhatsApp au ${fenetre.licence.telephone} ; si le client ne le reçoit pas (il n'a pas écrit à Liluvine dans les 24 h), transmettez-le vous-même.` : "Aucun numéro WhatsApp : transmettez-le vous-même au client."}</p>
          <p className="text-xs text-slate-600">Dans ShuMaint : menu « Abonnement », saisir le code, « Activer ».</p>
          <div className="flex justify-end gap-2 boutons-distincts">
            <button type="button" onClick={() => copier(fenetre.code)} className="inline-flex items-center gap-1 rounded-lg bg-[#1E90FF] px-3 py-1.5 text-sm font-semibold text-white"><Copy className="h-4 w-4" aria-hidden="true" /> Copier le code</button>
            <button type="button" onClick={() => setFenetre(null)} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"><X className="h-4 w-4" aria-hidden="true" /> Fermer</button>
          </div>
        </DialogContent>
      </Dialog>

      {/* ---- Postes ou clés USB activés d'une licence */}
      <Dialog open={fenetre?.type === "postes"} onOpenChange={(o) => !o && setFenetre(null)}>
        <DialogContent className="max-h-[85dvh] max-w-xl overflow-y-auto" data-testid="shumaint-fenetre-postes">
          <DialogHeader><DialogTitle className="flex items-center gap-2 rounded-lg bg-[#0E1F3D] px-3 py-2 text-white"><Monitor className="h-4 w-4" aria-hidden="true" /> {fenetre?.licence?.mode === "cle" ? "Clés USB activées" : "Postes activés"} — {fenetre?.licence?.client}</DialogTitle></DialogHeader>
          {(fenetre?.licence?.activations || []).length === 0 ? (
            <p className="text-sm text-slate-500">Aucune activation pour l'instant.</p>
          ) : (
            <table className="w-full text-xs">
              <thead><tr className="text-left text-slate-600"><th className="p-2">Machine</th><th className="p-2">Repère</th><th className="p-2">Version</th><th className="p-2">Dernier contact</th><th className="p-2">Adresse IP</th><th className="p-2">Action</th></tr></thead>
              <tbody>
                {fenetre.licence.activations.map((a) => (
                  <tr key={a.empreinte} className="border-t border-slate-100">
                    <td className="p-2 font-semibold text-[#0E1F3D]">{a.machine || "—"}</td><td className="p-2 font-mono">{a.repere}</td><td className="p-2">{a.version || "—"}</td>
                    <td className="p-2">{dateHeure(a.derniere)}</td><td className="p-2">{a.ip || "—"}</td>
                    <td className="p-2"><Picto icone={Trash2} titre="Libérer cette place" couleur="bg-red-50 text-red-700 hover:bg-red-100" onClick={() => liberer(fenetre.licence, a)} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="text-[11px] text-slate-500">La machine et l'adresse IP sont relevées à chaque vérification ; le nom de machine est déclaré par le logiciel (simple indice).</p>
          <div className="flex justify-end"><button type="button" onClick={() => setFenetre(null)} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"><X className="h-4 w-4" aria-hidden="true" /> Fermer</button></div>
        </DialogContent>
      </Dialog>
      {fenetre?.type === "parc" && <ShuMaintParcDistant licence={fenetre.licence} fermer={() => setFenetre(null)} />}
      {/* Lot 590 — suivi des postes : santé des disques, place libre, dernière sauvegarde */}
      <ShuMaintTarifsSection />
      <ShuMaintPostesSection />
      <ShuMaintMachinesSection />
      <ShuMaintRapportsSection />
      {/* Lot 592 — information : le sondage réseau des postes Entreprise est interprété par l'IA (rien à régler ici) */}
      <p className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-600" data-testid="shumaint-sondage-reseau-info">
        <b>Sondage Réseau (formule Entreprise)</b> : ShuMaint mesure la connexion du poste (carte, box, fournisseur d'accès, débits, chemin vers Internet)
        et SAWALI en renvoie l'interprétation par l'IA : verdict, point d'étranglement, causes probables, actions à mener. Seuls des chiffres partent
        vers l'IA (aucune adresse, aucun nom de réseau) ; 12 analyses par heure et par licence au plus. Les autres formules gardent le diagnostic local de ShuMaint.
      </p>
    </div>
  );
}
