// LooisSqlDistant.jsx — Lot 446 : page « Loois SQL distant → Requêtes SQL distantes » (menu regroupé au lot 449) (administrateur, utilisable sur téléphone).
//
// Demande du propriétaire (18/11/2026) : version Android du module de requêtes HFSQL distantes. Option retenue : une PAGE de l'administration
// SAWALI, ouverte dans le navigateur du téléphone (puis, plus tard, dans une application hybride avec verrou par empreinte).
//
// En résumé (pour un développeur WinDev) :
//   1. l'administrateur se connecte à SAWALI (code à usage unique) : son compte remplace la clé « SQL à distance » — AUCUNE clé n'est gardée sur le téléphone ;
//   2. il choisit un client (liste des clients dont le service Windows Loois est vu), tape sa requête (SELECT / INSERT / UPDATE / DELETE) ;
//   3. SAWALI la dépose ; UNE SEULE machine du client l'exécute ; l'écran suit l'avancement (attente → prise → terminée) et affiche le résultat
//      avec le NOM de la machine qui a répondu ;
//   4. toute MODIFICATION (INSERT / UPDATE / DELETE) passe par une confirmation renforcée : fenêtre avec rappel du client et de la requête,
//      et saisie du mot « MODIFIER » (un doigt qui glisse ne suffit pas).
// Routes : /api/admin/loois-sql/{clients, requetes, requetes/{id}} (backend/routes/loois_sql_distant.py).
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { Activity, AlertTriangle, HelpCircle, ArrowUp, Ban, CheckCircle2, Clock, History, Play, Plus, RefreshCw, Save, Server, ShieldCheck, Star, X, XCircle } from "lucide-react";
import { apiClient } from "@/lib/api";
import { useTri } from "@/lib/tri";
import ThTri from "@/components/ThTri";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const BASE = "/admin/loois-sql";
const MOT_CONFIRMATION = "MODIFIER";
const ETATS_FINAUX = ["terminee", "echec", "expiree", "sans_reponse", "arretee", "refusee"];
// Lot 507 : on ne force l'arrêt que d'une requête NON finie (même règle que le serveur : `peut_arreter`)
const peutArreter = (etat) => etat === "attente" || etat === "prise";

// Libellé, couleur et pictogramme de chaque état (règle 16 : jamais la couleur seule)
const ETATS = {
  attente: { texte: "En attente d'une machine", classe: "text-amber-700 bg-amber-50", Icone: Clock },
  prise: { texte: "Prise par une machine", classe: "text-sky-700 bg-sky-50", Icone: Server },
  terminee: { texte: "Terminée", classe: "text-emerald-700 bg-emerald-50", Icone: CheckCircle2 },
  echec: { texte: "Échec", classe: "text-red-700 bg-red-50", Icone: XCircle },
  expiree: { texte: "Expirée (non exécutée)", classe: "text-orange-700 bg-orange-50", Icone: AlertTriangle },
  sans_reponse: { texte: "Sans réponse de la machine", classe: "text-orange-700 bg-orange-50", Icone: AlertTriangle },
  arretee: { texte: "Arrêtée de force", classe: "text-slate-800 bg-slate-200", Icone: Ban },
  refusee: { texte: "Refusée au contrôle", classe: "text-red-700 bg-red-50", Icone: XCircle },
};

// Lot 507 : libellé et couleur de chaque événement de la trace (jamais la couleur seule : texte + pictogramme)
const EVENEMENTS_TRACE = {
  deposee: { texte: "Requête déposée", classe: "text-sky-700 bg-sky-50", Icone: Plus },
  prise: { texte: "Prise par une machine", classe: "text-sky-700 bg-sky-50", Icone: Server },
  resultat: { texte: "Résultat reçu", classe: "text-emerald-700 bg-emerald-50", Icone: CheckCircle2 },
  resultat_refuse: { texte: "Résultat refusé", classe: "text-red-700 bg-red-50", Icone: XCircle },
  refusee: { texte: "Refusée au contrôle", classe: "text-red-700 bg-red-50", Icone: XCircle },
  expiree: { texte: "Expirée (aucune machine)", classe: "text-orange-700 bg-orange-50", Icone: AlertTriangle },
  sans_reponse: { texte: "Sans réponse de la machine", classe: "text-orange-700 bg-orange-50", Icone: AlertTriangle },
  arretee: { texte: "Arrêt forcé", classe: "text-slate-800 bg-slate-200", Icone: Ban },
  ecoute: { texte: "Machine à l'écoute", classe: "text-emerald-700 bg-emerald-50", Icone: Server },
};

// Nature de la requête d'après son premier mot (même règle que le serveur : le contrôle réel est refait côté serveur)
const natureSql = (sql) => (/^\s*select\b/i.test(sql || "") ? "SELECT" : "MODIF");

// Date ISO → « JJ/MM/AAAA HH:MM:SS » (heure de Ouagadougou = UTC)
const dateHeure = (iso) => {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString("fr-FR", { timeZone: "Africa/Ouagadougou", dateStyle: "short", timeStyle: "medium" });
};

// Pastille d'état (couleur + pictogramme + texte)
function PastilleEtat({ etat }) {
  const e = ETATS[etat] || { texte: etat || "—", classe: "text-slate-700 bg-slate-100", Icone: Clock };
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${e.classe}`}>
      <e.Icone className="h-3.5 w-3.5" aria-hidden="true" />{e.texte}
    </span>
  );
}

// Tableau d'un résultat (colonnes triables, règle 19 ; défilement dans le cadre au-delà de 30 lignes, règle 24 : géré globalement)
function TableauResultat({ colonnes, lignes }) {
  const objets = useMemo(() => lignes.map((l) => Object.fromEntries(colonnes.map((c, i) => [c, l[i]]))), [colonnes, lignes]);
  const acces = useMemo(() => Object.fromEntries(colonnes.map((c) => [c, (o) => {
    const n = Number(o[c]);
    return o[c] !== "" && o[c] !== null && !Number.isNaN(n) && /^-?\d+([.,]\d+)?$/.test(String(o[c]).trim()) ? n : o[c];
  }])), [colonnes]);
  const { lignes: triees, tri, basculer } = useTri(objets, acces);
  if (!colonnes.length) return null;
  return (
    <div className="overflow-x-auto rounded border border-slate-200">
      <table className="min-w-full text-sm" data-testid="resultat-sql">
        <thead className="bg-sky-50 text-sky-900">
          <tr>{colonnes.map((c) => <ThTri key={c} cle={c} tri={tri} onTri={basculer} className="text-left whitespace-nowrap">{c}</ThTri>)}</tr>
        </thead>
        <tbody>
          {triees.map((o, i) => (
            <tr key={i} className="border-t border-slate-100">
              {colonnes.map((c) => <td key={c} className="p-2 whitespace-nowrap">{String(o[c] ?? "")}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// Même règle de comparaison que le serveur : casse et espaces ignorés
const meme = (a, b) => String(a || "").trim().toLowerCase() === String(b || "").trim().toLowerCase();

// Fenêtre « Machines du client » (lots 447 et 449) : l'administrateur INTERDIT des noms de machines pour un client (une machine interdite ne reçoit jamais de
// requête distante) et désigne des machines FAVORITES (ordre = priorité) : une favorite en ligne a la priorité pendant 4 s, puis la requête passe à la prochaine
// machine disponible. Enregistrement par un bouton explicite, actif seulement quand une liste a changé (règle 15).
function FenetreMachines({ client, onFermer, onEnregistre }) {
  const [interdites, setInterdites] = useState(client.interdites || []);
  const [favorites, setFavorites] = useState(client.favorites || []);
  const [nouveau, setNouveau] = useState("");
  const [enCours, setEnCours] = useState(false);
  const interditesModifiees = JSON.stringify([...interdites].sort()) !== JSON.stringify([...(client.interdites || [])].sort());
  const favoritesModifiees = JSON.stringify(favorites) !== JSON.stringify(client.favorites || []);   // l'ORDRE compte pour les favorites
  const modifie = interditesModifiees || favoritesModifiees;
  // Machines vues par le service du client + machines interdites ou favorites (même absentes : on doit pouvoir les modifier)
  const toutes = useMemo(() => {
    const liste = [...client.machines];
    [...interdites, ...favorites].forEach((m) => { if (!liste.some((x) => meme(x, m))) liste.push(m); });
    return liste.sort((a, b) => a.localeCompare(b, "fr", { sensitivity: "base", numeric: true }));
  }, [client.machines, interdites, favorites]);
  const estInterdite = (m) => interdites.some((x) => meme(x, m));
  const estFavorite = (m) => favorites.some((x) => meme(x, m));
  const rang = (m) => favorites.findIndex((x) => meme(x, m));
  // Interdire une machine la retire des favorites (une machine interdite ne répond jamais)
  const basculer = (m) => {
    if (!estInterdite(m)) setFavorites((l) => l.filter((x) => !meme(x, m)));
    setInterdites((l) => (estInterdite(m) ? l.filter((x) => !meme(x, m)) : [...l, m]));
  };
  const basculerFavorite = (m) => setFavorites((l) => (estFavorite(m) ? l.filter((x) => !meme(x, m)) : [...l, m]));
  const monter = (m) => setFavorites((l) => {
    const i = l.findIndex((x) => meme(x, m));
    if (i <= 0) return l;
    const copie = [...l];
    [copie[i - 1], copie[i]] = [copie[i], copie[i - 1]];
    return copie;
  });
  const ajouter = () => {
    const n = nouveau.trim();
    if (!n) return;
    if (!estInterdite(n)) { setInterdites((l) => [...l, n]); setFavorites((l) => l.filter((x) => !meme(x, n))); }
    setNouveau("");
  };
  const enregistrer = async () => {
    setEnCours(true);
    const t = toast.loading("Enregistrement des machines en cours…");
    try {
      const code = encodeURIComponent(client.code);
      if (interditesModifiees) await apiClient.put(`${BASE}/machines-interdites/${code}`, { machines: interdites });
      if (favoritesModifiees) await apiClient.put(`${BASE}/machines-favorites/${code}`, { machines: favorites });
      toast.success(`Enregistré pour ${client.code} : ${interdites.length} interdite(s), ${favorites.length} favorite(s).`, { id: t });
      onEnregistre();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Enregistrement impossible.", { id: t });
    } finally { setEnCours(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onFermer()}>
      <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto" data-testid="fenetre-machines">
        <DialogHeader>
          <DialogTitle>Machines du client {client.code}</DialogTitle>
          <DialogDescription>
            Une machine <b>interdite</b> ne reçoit jamais de requête distante de ce client. Une machine <b>favorite</b> en ligne passe en premier (4 secondes) ;
            si elle ne répond pas, la requête passe à la prochaine machine disponible. L'ordre des favorites est leur priorité.
          </DialogDescription>
        </DialogHeader>
        <ul className="divide-y divide-slate-100 rounded border border-slate-200">
          {toutes.map((m) => (
            <li key={m} className="flex flex-wrap items-center justify-between gap-2 p-2">
              <span className="flex min-w-0 items-center gap-2 text-sm">
                {estInterdite(m) ? <Ban className="h-4 w-4 shrink-0 text-red-600" aria-hidden="true" />
                  : estFavorite(m) ? <Star className="h-4 w-4 shrink-0 fill-amber-400 text-amber-500" aria-hidden="true" />
                  : <Server className="h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />}
                <b className={`truncate ${estInterdite(m) ? "text-red-700 line-through" : "text-slate-800"}`}>{m}</b>
                <span className="text-xs text-slate-500">
                  {estInterdite(m) ? "interdite" : estFavorite(m) ? `favorite n° ${rang(m) + 1}` : "autorisée"}
                  {client.machines.some((x) => meme(x, m)) ? "" : " · non vue récemment"}
                </span>
              </span>
              <span className="flex flex-wrap items-center gap-1">
                {!estInterdite(m) && (
                  <button type="button" onClick={() => basculerFavorite(m)} data-testid={`favorite-${m}`}
                          title={estFavorite(m) ? `Retirer ${m} des favorites` : `Mettre ${m} en favorite`}
                          className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-xs font-medium ${estFavorite(m) ? "border-amber-500 bg-amber-50 text-amber-800" : "border-slate-400 bg-white text-slate-700"}`}>
                    <Star className={`h-3.5 w-3.5 ${estFavorite(m) ? "fill-amber-400" : ""}`} aria-hidden="true" />{estFavorite(m) ? "Favorite" : "Favoriser"}
                  </button>
                )}
                {estFavorite(m) && rang(m) > 0 && (
                  <button type="button" onClick={() => monter(m)} data-testid={`monter-${m}`} title={`Donner à ${m} une priorité plus haute`} aria-label={`Monter ${m} dans les favorites`}
                          className="inline-flex items-center rounded border border-sky-400 bg-sky-50 px-2 py-1 text-xs font-medium text-sky-800">
                    <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                )}
                <button type="button" onClick={() => basculer(m)} data-testid={`bascule-${m}`}
                        className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-xs font-medium ${estInterdite(m) ? "border-emerald-500 bg-emerald-50 text-emerald-800" : "border-red-400 bg-red-50 text-red-800"}`}>
                  {estInterdite(m) ? <><ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />Autoriser</> : <><Ban className="h-3.5 w-3.5" aria-hidden="true" />Interdire</>}
                </button>
              </span>
            </li>
          ))}
          {!toutes.length && <li className="p-3 text-center text-sm text-slate-500">Aucune machine vue pour ce client. Saisissez un nom ci-dessous pour l'interdire à l'avance.</li>}
        </ul>
        <div className="flex gap-2">
          <input value={nouveau} onChange={(e) => setNouveau(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ajouter()} placeholder="Nom d'une machine à interdire"
                 maxLength={80} autoComplete="off" className="block w-full rounded border border-slate-300 p-2 text-base" data-testid="saisie-machine" />
          <button type="button" onClick={ajouter} className="inline-flex shrink-0 items-center gap-1 rounded border border-red-400 bg-red-50 px-3 py-2 text-sm font-medium text-red-800"><Plus className="h-4 w-4" aria-hidden="true" />Interdire</button>
        </div>
        {modifie && <p className="text-sm text-orange-700"><AlertTriangle className="mr-1 inline h-4 w-4" aria-hidden="true" />Modifié, non enregistré.</p>}
        <div className="boutons-distincts flex flex-wrap justify-end gap-2">
          <button type="button" onClick={onFermer} className="inline-flex items-center gap-1 rounded border border-slate-400 px-3 py-2 text-sm"><X className="h-4 w-4" aria-hidden="true" />Fermer</button>
          <button type="button" onClick={enregistrer} disabled={!modifie || enCours} data-testid="enregistrer-machines"
                  className="inline-flex items-center gap-1 rounded bg-sky-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50"><Save className="h-4 w-4" aria-hidden="true" />Enregistrer</button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

// Résultat complet d'une requête (utilisé sous le formulaire et dans la fenêtre de détail de l'historique)
function VueResultat({ r }) {
  if (!r) return null;
  return (
    <div className="space-y-2" data-testid="vue-resultat">
      <div className="flex flex-wrap items-center gap-2">
        <PastilleEtat etat={r.etat} />
        {r.machine && <span className="text-sm text-slate-700"><Server className="mr-1 inline h-4 w-4 text-sky-600" aria-hidden="true" />Machine : <b className="text-sky-800">{r.machine}</b>{r.machine_ip ? ` (${r.machine_ip})` : ""}</span>}
        {r.base && <span className="text-sm text-slate-700">Base : <b className="text-violet-700">{r.base}</b></span>}
        {r.duree_ms ? <span className="text-xs text-slate-500">{r.duree_ms} ms</span> : null}
      </div>
      {r.message && <p className={`text-sm ${r.ok === false ? "text-red-700" : "text-slate-700"}`}>{r.message}</p>}
      {r.tronque && <p className="text-xs text-orange-700"><AlertTriangle className="mr-1 inline h-3.5 w-3.5" aria-hidden="true" />Résultat tronqué (200 lignes au plus).</p>}
      {r.lignes_affectees > 0 && <p className="text-sm text-emerald-700">Lignes affectées : <b>{r.lignes_affectees}</b></p>}
      <TableauResultat colonnes={r.colonnes || []} lignes={r.lignes || []} />
    </div>
  );
}

// Lot 508 — DIAGNOSTIC « où ça bloque côté Loois distant ? » : trois questions (service à l'écoute ? réponses bloquées ? HFSQL a-t-il exécuté ?) répondues
// d'après ce que SAWALI voit LUI-MÊME (jamais ce que la machine déclare). Relu toutes les 10 secondes pour le client choisi ; couleur + pictogramme + texte.
const ETAT_DIAG = {
  ok: { classe: "border-emerald-300 bg-emerald-50 text-emerald-900", Icone: CheckCircle2, mot: "OK" },
  erreur: { classe: "border-red-300 bg-red-50 text-red-900", Icone: XCircle, mot: "Problème" },
  inconnu: { classe: "border-slate-300 bg-slate-50 text-slate-800", Icone: HelpCircle, mot: "À vérifier" },
};
const ageCourt = (s) => (s == null ? "jamais" : s < 90 ? `il y a ${Math.round(s)} s` : s < 5400 ? `il y a ${Math.round(s / 60)} min` : `il y a ${Math.round(s / 3600)} h`);

// Lot 510 — « Désigner la base » : un service Loois installé sans /docx=, /doc= ni /ekol ne sait pas quel client servir. L'administrateur choisit l'application
// (liste finie) et le code client ; SAWALI le transmet au service de CETTE machine (jamais de texte libre : l'argument est fabriqué par le serveur).
function DesignerBase({ machine, clientCode, consigne, onFait }) {
  const [ouvert, setOuvert] = useState(false);
  const [application, setApplication] = useState("aizenta");
  const [code, setCode] = useState(clientCode || "");
  const [occupe, setOccupe] = useState(false);
  const envoyer = async (retirer = false) => {
    if (occupe) return;
    setOccupe(true);
    const t = toast.loading(retirer ? "Retrait de la consigne en cours…" : "Envoi de la base au service en cours…");
    try {
      const corps = retirer ? { machine, application: "" } : { machine, application, code: application === "ekol" ? "" : code };
      const r = (await apiClient.put(`${BASE}/consigne-service`, corps)).data;
      toast.success(retirer ? "Consigne retirée." : `Base « ${r.argument} » désignée à ${machine} : le service la prend en compte à son prochain tour (quelques secondes).`, { id: t });
      setOuvert(false);
      onFait?.();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Désignation impossible.", { id: t });
    } finally { setOccupe(false); }
  };
  return (
    <div className="mt-1">
      {consigne ? (
        <p className="text-xs text-slate-600" data-testid="consigne-etat">
          Base désignée : <b className="font-mono">{consigne.argument}</b> — {consigne.appliquee_le ? <span className="text-emerald-700">✔ appliquée {dateHeure(consigne.appliquee_le)}</span> : <span className="text-amber-700">en attente (le service la lit à son prochain tour)</span>}
          {" "}<button type="button" onClick={() => envoyer(true)} className="underline text-slate-500">retirer</button>
        </p>
      ) : null}
      <button type="button" onClick={() => setOuvert((v) => !v)} className="mt-1 inline-flex items-center gap-1 rounded border border-orange-400 bg-orange-50 px-2 py-1 text-xs font-semibold text-orange-800" data-testid="designer-base">
        <Server className="h-3.5 w-3.5" aria-hidden="true" />Désigner la base
      </button>
      {ouvert && (
        <div className="mt-2 flex flex-wrap items-end gap-2 rounded border border-slate-200 bg-slate-50 p-2" data-testid="designer-base-form">
          <label className="text-xs">Application
            <select value={application} onChange={(e) => setApplication(e.target.value)} className="ml-1 rounded border border-slate-300 px-1 py-0.5">
              <option value="aizenta">Aizenta (/doc=)</option>
              <option value="biolog">Biolog (/docx=)</option>
              <option value="ekol">e-Kol (/ekol)</option>
            </select>
          </label>
          {application !== "ekol" && (
            <label className="text-xs">Code client
              <input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} maxLength={20} className="ml-1 w-24 rounded border border-slate-300 px-1 py-0.5 font-mono" aria-label="Code client" />
            </label>
          )}
          <button type="button" disabled={occupe || (application !== "ekol" && !code.trim())} onClick={() => envoyer(false)}
            className="inline-flex items-center gap-1 rounded bg-emerald-600 px-2 py-1 text-xs font-semibold text-white disabled:opacity-50">
            <Save className="h-3.5 w-3.5" aria-hidden="true" />Envoyer au service
          </button>
        </div>
      )}
    </div>
  );
}

function DiagnosticLoois({ client, rafraichir }) {
  const [d, setD] = useState(null);
  const charger = useCallback(async (avecToast = false) => {
    if (!client) { setD(null); return; }
    const t = avecToast ? toast.loading("Diagnostic de Loois distant en cours…") : null;
    try {
      const r = (await apiClient.get(`${BASE}/diagnostic`, { params: { client } })).data;
      setD(r);
      if (t) toast.success("Diagnostic relu.", { id: t });
    } catch (e) {
      if (t) toast.error(e?.response?.data?.detail || "Diagnostic impossible.", { id: t });
    }
  }, [client]);
  useEffect(() => { charger(false); const m = setInterval(() => { if (!document.hidden) charger(false); }, 10000); return () => clearInterval(m); }, [charger, rafraichir]);
  if (!client) return null;
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-3 sm:p-4" data-testid="diagnostic-loois">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-semibold text-slate-900"><Activity className="h-4 w-4 text-emerald-600" aria-hidden="true" />Diagnostic de Loois distant — client {client}</h2>
        <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1 rounded border border-sky-400 bg-sky-50 px-2 py-1 text-sm font-medium text-sky-800">
          <RefreshCw className="h-4 w-4" aria-hidden="true" />Actualiser
        </button>
      </div>
      {!d ? <p className="text-sm text-slate-500">Diagnostic en cours…</p> : (
        <div className="space-y-3">
          <div className="grid gap-2 md:grid-cols-3">
            {d.questions.map((qn) => {
              const e = ETAT_DIAG[qn.etat] || ETAT_DIAG.inconnu;
              return (
                <div key={qn.cle} className={`rounded border p-3 text-sm ${e.classe}`} data-testid={`diag-${qn.cle}`}>
                  <p className="mb-1 flex items-center gap-1 font-semibold"><e.Icone className="h-4 w-4 shrink-0" aria-hidden="true" />{qn.question}</p>
                  <p className="mb-1 text-xs font-bold uppercase tracking-wide">{e.mot}</p>
                  <p className="text-xs leading-relaxed">{qn.texte}</p>
                </div>
              );
            })}
          </div>
          {d.machines.length > 0 && (
            <div className="overflow-x-auto">
              <table className="min-w-full text-xs" data-testid="diag-machines">
                <thead className="bg-slate-50 text-left"><tr><th className="p-2">Machine</th><th className="p-2">Signal de présence</th><th className="p-2">Interroge la file</th><th className="p-2">Version du service</th><th className="p-2">Statut</th></tr></thead>
                <tbody>
                  {d.machines.map((m) => (
                    <tr key={m.nom} className="border-t border-slate-100">
                      <td className="p-2 font-semibold text-sky-800">{m.nom}
                        {m.presente && !m.ecoute ? <DesignerBase machine={m.nom} clientCode={client} consigne={m.consigne} onFait={() => charger(false)} /> : (m.consigne ? <DesignerBase machine={m.nom} clientCode={client} consigne={m.consigne} onFait={() => charger(false)} /> : null)}
                      </td>
                      <td className="p-2">{m.presente ? "✔ " : "✖ "}{ageCourt(m.presence_age_s)}</td>
                      <td className="p-2">{m.ecoute ? "✔ " : "✖ "}{ageCourt(m.ecoute_age_s)}</td>
                      <td className="p-2 font-mono">{m.version || "—"}</td>
                      <td className="p-2">{[m.interdite ? "🚫 interdite" : "", m.favorite ? "⭐ favorite" : ""].filter(Boolean).join(" · ") || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {d.derniere_requete && (
            <p className="text-xs text-slate-600">Dernière requête de ce client : <b>{d.derniere_requete.id}</b> · <PastilleEtat etat={d.derniere_requete.etat} /> · déposée {dateHeure(d.derniere_requete.cree_le)}
              {d.derniere_requete.machine ? <> · machine <b>{d.derniere_requete.machine}</b></> : null}</p>
          )}
        </div>
      )}
    </section>
  );
}

// Lot 507 — TRACE des échanges avec Loois distant : qui a déposé quelle requête, quelle machine l'a prise, quand le résultat est arrivé (ou a été refusé),
// quand elle a expiré ou a été arrêtée de force. Jamais le texte SQL ni un résultat (seulement l'identifiant de la requête). Relue toutes les 10 secondes.
function TraceLoois({ clients, rafraichir }) {
  const [lignes, setLignes] = useState([]);
  const [filtre, setFiltre] = useState("");
  const [total, setTotal] = useState(0);
  const charger = useCallback(async (avecToast = false) => {
    const t = avecToast ? toast.loading("Actualisation de la trace en cours…") : null;
    try {
      const r = (await apiClient.get(`${BASE}/trace`, { params: { client: filtre, limite: 200 } })).data;
      setLignes(r.lignes || []); setTotal(r.total || 0);
      if (t) toast.success(`Trace relue : ${(r.lignes || []).length} ligne(s) affichée(s) sur ${r.total || 0}.`, { id: t });
    } catch (e) {
      if (t) toast.error(e?.response?.data?.detail || "Trace illisible.", { id: t });
    }
  }, [filtre]);
  useEffect(() => { charger(false); const m = setInterval(() => { if (!document.hidden) charger(false); }, 10000); return () => clearInterval(m); }, [charger, rafraichir]);
  const { lignes: triees, tri, basculer } = useTri(lignes, {
    quand: (l) => l.quand, client: (l) => l.client, evenement: (l) => (EVENEMENTS_TRACE[l.evenement]?.texte || l.evenement), machine: (l) => l.machine, ip: (l) => l.ip, detail: (l) => l.detail, requete: (l) => l.requete,
  });
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-3 sm:p-4" data-testid="trace-loois">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 font-semibold text-slate-900"><Activity className="h-4 w-4 text-sky-600" aria-hidden="true" />Trace des échanges avec Loois distant
          <span className="text-xs font-normal text-slate-500">({total} gardées, les 500 dernières)</span></h2>
        <div className="flex flex-wrap items-center gap-2">
          <select value={filtre} onChange={(e) => setFiltre(e.target.value)} aria-label="Filtrer la trace par client" className="rounded border border-slate-300 px-2 py-1 text-sm" data-testid="trace-filtre">
            <option value="">Tous les clients</option>
            {clients.map((c) => <option key={c.code} value={c.code}>{c.code}</option>)}
          </select>
          <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1 rounded border border-sky-400 bg-sky-50 px-2 py-1 text-sm font-medium text-sky-800">
            <RefreshCw className="h-4 w-4" aria-hidden="true" />Actualiser
          </button>
        </div>
      </div>
      <p className="mb-2 text-xs text-slate-500">Dépôt, prise par une machine, résultat reçu ou refusé, expiration, arrêt forcé. Jamais le texte de la requête ni son résultat.</p>
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm" data-testid="table-trace">
          <thead className="bg-slate-50">
            <tr>
              <ThTri cle="quand" tri={tri} onTri={basculer} className="text-left">Date</ThTri>
              <ThTri cle="client" tri={tri} onTri={basculer} className="text-left">Client</ThTri>
              <ThTri cle="evenement" tri={tri} onTri={basculer} className="text-left">Événement</ThTri>
              <ThTri cle="machine" tri={tri} onTri={basculer} className="text-left">Machine</ThTri>
              <ThTri cle="ip" tri={tri} onTri={basculer} className="text-left">Adresse IP</ThTri>
              <ThTri cle="detail" tri={tri} onTri={basculer} className="text-left">Détail</ThTri>
              <ThTri cle="requete" tri={tri} onTri={basculer} className="text-left">N° requête</ThTri>
            </tr>
          </thead>
          <tbody>
            {triees.map((l, i) => {
              const e = EVENEMENTS_TRACE[l.evenement] || { texte: l.evenement, classe: "text-slate-700 bg-slate-100", Icone: Clock };
              return (
                <tr key={`${l.quand}-${i}`} className="border-t border-slate-100 hover:bg-sky-400/15">
                  <td className="whitespace-nowrap p-2">{dateHeure(l.quand)}</td>
                  <td className="p-2 font-semibold text-sky-800">{l.client || "—"}</td>
                  <td className="p-2"><span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${e.classe}`}><e.Icone className="h-3.5 w-3.5" aria-hidden="true" />{e.texte}</span></td>
                  <td className="p-2">{l.machine || "—"}</td>
                  <td className="p-2 font-mono text-xs tabular-nums">{l.ip || "—"}</td>
                  <td className="max-w-[20rem] p-2 text-xs text-slate-700">{l.detail || "—"}</td>
                  <td className="p-2 font-mono text-xs text-slate-500">{l.requete || "—"}</td>
                </tr>
              );
            })}
            {!triees.length && <tr><td colSpan={7} className="p-3 text-center text-slate-500">Aucun échange tracé pour le moment.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export default function LooisSqlDistant() {
  const [clients, setClients] = useState([]);
  const [client, setClient] = useState("");
  const [application, setApplication] = useState("");     // lot 671 : clinique ou pharmacie (vide = base du service)
  const [sql, setSql] = useState("");
  const [courante, setCourante] = useState(null);           // requête suivie (dernier résultat)
  const [historique, setHistorique] = useState([]);
  const [detail, setDetail] = useState(null);               // requête ouverte dans la fenêtre de détail
  const [confirmation, setConfirmation] = useState(false);  // fenêtre de confirmation renforcée
  const [motSaisi, setMotSaisi] = useState("");
  const [enCours, setEnCours] = useState(false);
  const [machinesOuvert, setMachinesOuvert] = useState(false);   // fenêtre « Machines du client » (interdictions)
  const [aArreter, setAArreter] = useState(null);               // lot 507 : requête dont on demande l'arrêt forcé (fenêtre de confirmation)
  const [arretEnCours, setArretEnCours] = useState(false);
  const [versionTrace, setVersionTrace] = useState(0);          // lot 507 : incrémenté pour relire la trace tout de suite après une action
  const minuteur = useRef(null);

  // Lecture des clients et de l'historique (bouton « Actualiser » : toast « en cours » puis résultat, règle 17)
  const charger = useCallback(async (avecToast = false) => {
    const t = avecToast ? toast.loading("Actualisation en cours…") : null;
    try {
      const [c, h] = await Promise.all([apiClient.get(`${BASE}/clients`), apiClient.get(`${BASE}/requetes`)]);
      setClients(c.data.clients || []);
      setHistorique(h.data.requetes || []);
      if (t) toast.success(`Actualisé : ${(c.data.clients || []).length} client(s), ${(h.data.requetes || []).length} requête(s) récente(s).`, { id: t });
    } catch (e) {
      const msg = e?.response?.data?.detail || "Lecture impossible.";
      if (t) toast.error(msg, { id: t }); else toast.error(msg);
    }
  }, []);
  useEffect(() => { charger(); return () => clearTimeout(minuteur.current); }, [charger]);

  // Suivi d'une requête déposée : on relit son état toutes les 2 secondes jusqu'à un état final (abandonné si l'écran se ferme)
  const suivre = useCallback((id) => {
    clearTimeout(minuteur.current);
    const tour = async () => {
      try {
        const r = (await apiClient.get(`${BASE}/requetes/${id}`)).data;
        setCourante(r);
        if (ETATS_FINAUX.includes(r.etat)) {
          setEnCours(false);
          charger();
          if (r.etat === "terminee") toast.success(`Terminée par ${r.machine || "une machine"}.`);
          else toast.error(ETATS[r.etat]?.texte || "Requête non terminée.");
          return;
        }
      } catch (e) {
        setEnCours(false);
        toast.error(e?.response?.data?.detail || "Suivi impossible.");
        return;
      }
      minuteur.current = setTimeout(tour, 2000);
    };
    tour();
  }, [charger]);

  // Dépôt de la requête (la confirmation renforcée est transmise pour une modification)
  const deposer = async (confirmeModification) => {
    setEnCours(true);
    setCourante(null);
    const t = toast.loading("Patientez… requête envoyée au client.");
    try {
      const r = (await apiClient.post(`${BASE}/requetes`, { client, application, sql, confirme_modification: confirmeModification })).data;
      toast.success("Requête déposée : une machine du client va la prendre.", { id: t });
      setCourante(r);
      setVersionTrace((v) => v + 1);          // lot 507-508 : trace et diagnostic relus tout de suite
      suivre(r.id);
    } catch (e) {
      setEnCours(false);
      toast.error(e?.response?.data?.detail || "Envoi impossible.", { id: t });
    }
  };

  // Clic sur « Exécuter » : une lecture part tout de suite, une modification demande d'abord la confirmation renforcée
  const executer = () => {
    if (!client) return toast.error("Choisissez d'abord le client.");
    if (!sql.trim()) return toast.error("Saisissez la requête SQL.");
    if (natureSql(sql) === "MODIF") { setMotSaisi(""); setConfirmation(true); return; }
    deposer(false);
  };

  // Lot 507 — FORCER L'ARRÊT d'une requête qui ne répond pas (toast « … en cours » puis résultat) ; l'action est tracée côté serveur
  const confirmerArret = async () => {
    const r = aArreter;
    if (!r || arretEnCours) return;
    setArretEnCours(true);
    const t = toast.loading("Arrêt forcé de la requête en cours…");
    try {
      const rep = (await apiClient.post(`${BASE}/requetes/${r.id}/arreter`)).data;
      toast.success(rep.message || "Requête arrêtée.", { id: t });
      setAArreter(null);
      clearTimeout(minuteur.current);
      setEnCours(false);
      if (courante?.id === r.id) { try { setCourante((await apiClient.get(`${BASE}/requetes/${r.id}`)).data); } catch { /* sans importance */ } }
      charger();
      setVersionTrace((v) => v + 1);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Arrêt impossible.", { id: t });
      setAArreter(null);
      charger();
    } finally { setArretEnCours(false); }
  };

  // Ouvre le détail d'une requête de l'historique (avec ses lignes) dans une fenêtre modale (règle 20)
  const ouvrirDetail = async (id) => {
    try { setDetail((await apiClient.get(`${BASE}/requetes/${id}`)).data); }
    catch (e) { toast.error(e?.response?.data?.detail || "Détail introuvable."); }
  };

  const { lignes: histoTrie, tri, basculer } = useTri(historique, {
    cree_le: (r) => r.cree_le, client: (r) => r.client, etat: (r) => r.etat, machine: (r) => r.machine, sql: (r) => r.sql,
  });
  const clientChoisi = clients.find((c) => c.code === client);

  return (
    <div className="mx-auto max-w-5xl space-y-4 p-3 sm:p-6" data-testid="page-sql-distant">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">🧾 SQL Distant — Bases HFSQL Des Clients</h1>
          <p className="text-sm text-slate-600">
            <ShieldCheck className="mr-1 inline h-4 w-4 text-emerald-600" aria-hidden="true" />
            Connecté avec votre compte SAWALI : aucune clé n'est gardée sur cet appareil. Une seule machine du client exécute la requête.
          </p>
        </div>
        <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1 rounded border border-sky-400 bg-sky-50 px-3 py-2 text-sm font-medium text-sky-800">
          <RefreshCw className="h-4 w-4" aria-hidden="true" />Actualiser
        </button>
      </div>

      {/* Formulaire : client (liste déroulante, règle 10) + requête + bouton d'action principal */}
      <section className="space-y-3 rounded-lg border border-slate-200 bg-white p-3 sm:p-4">
        <label className="block text-sm font-medium text-slate-800">
          Client
          <select value={client} onChange={(e) => setClient(e.target.value)} className="mt-1 block w-full rounded border border-slate-300 p-2 text-base" data-testid="choix-client">
            <option value="">— Choisir le client —</option>
            {clients.map((c) => <option key={c.code} value={c.code}>{c.code} · {c.en_ligne ? "en ligne" : "hors ligne"} · {c.machines.length} machine(s){(c.interdites || []).length ? ` · ${c.interdites.length} interdite(s)` : ""}{(c.favorites || []).length ? ` · ${c.favorites.length} favorite(s)` : ""}</option>)}
          </select>
        </label>
        {/* Lot 671 : un même code peut avoir une clinique ET une pharmacie, chacune avec sa base */}
        <label className="block text-sm font-medium text-slate-800">
          Base visée
          <select value={application} onChange={(e) => setApplication(e.target.value)} className="mt-1 block w-full rounded border border-slate-300 p-2 text-base" data-testid="choix-application">
            <option value="">Base du service (par défaut)</option>
            <option value="biolog">Clinique — Biolog (myAurora)</option>
            <option value="aizenta">Pharmacie — Aizenta (myAizenta)</option>
          </select>
        </label>
        {clientChoisi && (
          <button type="button" onClick={() => setMachinesOuvert(true)} data-testid="bouton-machines"
                  className="inline-flex items-center gap-2 rounded border border-violet-400 bg-violet-50 px-3 py-2 text-sm font-medium text-violet-800">
            <Server className="h-4 w-4" aria-hidden="true" />Machines du client{((clientChoisi.interdites || []).length + (clientChoisi.favorites || []).length) ? ` (${(clientChoisi.interdites || []).length} interdite(s), ${(clientChoisi.favorites || []).length} favorite(s))` : ""}
          </button>
        )}
        {clientChoisi && !clientChoisi.en_ligne && (
          <p className="text-sm text-orange-700"><AlertTriangle className="mr-1 inline h-4 w-4" aria-hidden="true" />Aucune machine de ce client n'a donné signe de vie depuis 12 minutes : la requête risque d'expirer sans être exécutée.</p>
        )}
        <label className="block text-sm font-medium text-slate-800">
          Requête SQL (SELECT, INSERT, UPDATE ou DELETE — UPDATE et DELETE avec WHERE)
          <textarea value={sql} onChange={(e) => setSql(e.target.value)} rows={5} spellCheck={false} placeholder="SELECT * FROM VenteClinique WHERE NumFacture = 'F001'"
                    className="mt-1 block w-full rounded border border-slate-300 p-2 font-mono text-sm" data-testid="saisie-sql" />
        </label>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={executer} disabled={enCours} data-testid="bouton-executer"
                  className="inline-flex items-center gap-2 rounded bg-sky-700 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60">
            {enCours ? <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-white border-t-transparent" /> : <Play className="h-4 w-4" aria-hidden="true" />}
            Exécuter chez le client
          </button>
          {sql.trim() && natureSql(sql) === "MODIF" && <span className="text-sm text-red-700"><AlertTriangle className="mr-1 inline h-4 w-4" aria-hidden="true" />Modification de données : confirmation renforcée demandée.</span>}
        </div>
      </section>

      {/* Lot 508 : où ça bloque côté Loois distant ? (en haut de la page, sous le formulaire) */}
      <DiagnosticLoois client={client} rafraichir={versionTrace} />

      {courante && (
        <section className="rounded-lg border border-slate-200 bg-white p-3 sm:p-4">
          <VueResultat r={courante} />
          {peutArreter(courante.etat) && (
            <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
              <button type="button" onClick={() => setAArreter(courante)} title="Forcer l'arrêt de cette requête" aria-label="Forcer l'arrêt de la requête" data-testid="bouton-arreter"
                      className="inline-flex items-center gap-2 rounded border border-red-500 bg-red-600 px-3 py-2 text-sm font-semibold text-white">
                <Ban className="h-4 w-4" aria-hidden="true" />Forcer l'arrêt
              </button>
              <span className="text-xs text-slate-500">Elle ne répond pas ? Arrêtez-la : elle ne sera plus donnée à aucune machine.</span>
            </div>
          )}
        </section>
      )}

      {/* Historique : colonnes triables ; le détail s'ouvre dans une fenêtre modale */}
      <section className="rounded-lg border border-slate-200 bg-white p-3 sm:p-4">
        <h2 className="mb-2 flex items-center gap-2 font-semibold text-slate-900"><History className="h-4 w-4 text-violet-600" aria-hidden="true" />Dernières requêtes</h2>
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm" data-testid="historique-sql">
            <thead className="bg-slate-50">
              <tr>
                <ThTri cle="cree_le" tri={tri} onTri={basculer} className="text-left">Date</ThTri>
                <ThTri cle="client" tri={tri} onTri={basculer} className="text-left">Client</ThTri>
                <ThTri cle="etat" tri={tri} onTri={basculer} className="text-left">État</ThTri>
                <ThTri cle="machine" tri={tri} onTri={basculer} className="text-left">Machine</ThTri>
                <ThTri cle="sql" tri={tri} onTri={basculer} className="text-left">Requête</ThTri>
                <th className="p-2" />
              </tr>
            </thead>
            <tbody>
              {histoTrie.map((r) => (
                <tr key={r.id} className="border-t border-slate-100 hover:bg-sky-400/15">
                  <td className="whitespace-nowrap p-2">{dateHeure(r.cree_le)}</td>
                  <td className="p-2 font-semibold text-sky-800">{r.client}</td>
                  <td className="p-2"><PastilleEtat etat={r.etat} /></td>
                  <td className="p-2">{r.machine || "—"}</td>
                  <td className="max-w-[16rem] truncate p-2 font-mono text-xs" title={r.sql}>{r.sql}</td>
                  <td className="space-x-1 whitespace-nowrap p-2">
                    {peutArreter(r.etat) && (
                      <button type="button" onClick={() => setAArreter(r)} title="Forcer l'arrêt de cette requête" aria-label="Forcer l'arrêt de la requête"
                              className="inline-flex items-center gap-1 rounded border border-red-500 bg-red-50 px-2 py-1 text-xs font-medium text-red-700">
                        <Ban className="h-3.5 w-3.5" aria-hidden="true" />Arrêter
                      </button>
                    )}
                    <button type="button" onClick={() => ouvrirDetail(r.id)} title="Voir le détail" aria-label="Voir le détail de la requête"
                            className="inline-flex items-center gap-1 rounded border border-violet-400 bg-violet-50 px-2 py-1 text-xs font-medium text-violet-800">
                      <Server className="h-3.5 w-3.5" aria-hidden="true" />Détail
                    </button>
                  </td>
                </tr>
              ))}
              {!histoTrie.length && <tr><td colSpan={6} className="p-3 text-center text-slate-500">Aucune requête récente.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>

      {/* Lot 507 : trace des échanges avec Loois distant */}
      <TraceLoois clients={clients} rafraichir={versionTrace} />

      {/* Lot 507 : confirmation de l'arrêt forcé (règle 20 : fenêtre modale dimensionnée) */}
      <Dialog open={!!aArreter} onOpenChange={(o) => !o && !arretEnCours && setAArreter(null)}>
        <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto" data-testid="fenetre-arret">
          <DialogHeader>
            <DialogTitle className="text-red-700"><Ban className="mr-1 inline h-5 w-5" aria-hidden="true" />Forcer l'arrêt de la requête ?</DialogTitle>
            <DialogDescription>
              Requête <b>{aArreter?.id}</b> du client <b>{aArreter?.client}</b>.{" "}
              {aArreter?.etat === "prise"
                ? <>La machine <b>{aArreter?.machine || "?"}</b> l'a prise mais n'a pas répondu. Si elle l'a déjà exécutée (surtout une modification), l'arrêt ne l'annule pas : vérifiez dans la base. Son éventuel résultat sera refusé.</>
                : <>Aucune machine ne l'a prise : elle ne sera jamais exécutée.</>}
            </DialogDescription>
          </DialogHeader>
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" onClick={() => setAArreter(null)} disabled={arretEnCours} className="inline-flex items-center gap-1 rounded border border-slate-300 px-3 py-2 text-sm"><X className="h-4 w-4" aria-hidden="true" />Annuler</button>
            <button type="button" onClick={confirmerArret} disabled={arretEnCours} data-testid="confirmer-arret"
                    className="inline-flex items-center gap-1 rounded bg-red-600 px-3 py-2 text-sm font-semibold text-white disabled:opacity-60"><Ban className="h-4 w-4" aria-hidden="true" />Confirmer l'arrêt</button>
          </div>
        </DialogContent>
      </Dialog>

      {/* Machines interdites du client choisi (lot 447) */}
      {machinesOuvert && clientChoisi && (
        <FenetreMachines client={clientChoisi} onFermer={() => setMachinesOuvert(false)} onEnregistre={() => { setMachinesOuvert(false); charger(); }} />
      )}

      {/* Fenêtre de détail d'une requête (règle 20) */}
      <Dialog open={!!detail} onOpenChange={(o) => !o && setDetail(null)}>
        <DialogContent className="max-h-[85dvh] max-w-xl overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Requête {detail?.id} · {detail?.client}</DialogTitle>
            <DialogDescription>Déposée le {dateHeure(detail?.cree_le)}</DialogDescription>
          </DialogHeader>
          <pre className="whitespace-pre-wrap rounded bg-slate-50 p-2 font-mono text-xs">{detail?.sql}</pre>
          <VueResultat r={detail} />
          <button type="button" onClick={() => setDetail(null)} className="inline-flex items-center gap-1 self-end rounded border border-slate-400 px-3 py-2 text-sm"><X className="h-4 w-4" aria-hidden="true" />Fermer</button>
        </DialogContent>
      </Dialog>

      {/* Confirmation renforcée d'une MODIFICATION : rappel du client et de la requête, puis saisie du mot « MODIFIER » */}
      <Dialog open={confirmation} onOpenChange={setConfirmation}>
        <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto">
          <DialogHeader>
            <DialogTitle className="text-red-700"><AlertTriangle className="mr-1 inline h-5 w-5" aria-hidden="true" />Confirmer la modification</DialogTitle>
            <DialogDescription>Cette requête va MODIFIER les données du client <b>{client}</b>. Elle ne sera exécutée qu'une seule fois, par une seule machine.</DialogDescription>
          </DialogHeader>
          <pre className="whitespace-pre-wrap rounded bg-red-50 p-2 font-mono text-xs text-red-900">{sql}</pre>
          <label className="block text-sm font-medium">
            Pour confirmer, saisissez le mot <b>{MOT_CONFIRMATION}</b>
            <input value={motSaisi} onChange={(e) => setMotSaisi(e.target.value)} autoComplete="off" autoCapitalize="characters" data-testid="mot-confirmation"
                   className="mt-1 block w-full rounded border border-slate-300 p-2 text-base" />
          </label>
          <div className="boutons-distincts flex flex-wrap justify-end gap-2">
            <button type="button" onClick={() => setConfirmation(false)} className="inline-flex items-center gap-1 rounded border border-slate-400 px-3 py-2 text-sm"><X className="h-4 w-4" aria-hidden="true" />Annuler</button>
            <button type="button" disabled={motSaisi.trim().toUpperCase() !== MOT_CONFIRMATION} data-testid="bouton-confirmer"
                    onClick={() => { setConfirmation(false); deposer(true); }}
                    className="inline-flex items-center gap-1 rounded bg-red-700 px-3 py-2 text-sm font-semibold text-white disabled:opacity-50"><CheckCircle2 className="h-4 w-4" aria-hidden="true" />Modifier les données</button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
