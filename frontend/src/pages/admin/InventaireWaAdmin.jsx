/*
  Lot 722 — INVENTAIRE PAR WHATSAPP : les compteurs envoient à Liluvine les photos de leurs pages annotées.
  Ici : ouvrir un inventaire (JSON exporté par Aizenta + numéros autorisés), suivre les photos reçues, récupérer le JSON complété.
  API : /admin/inventaire-wa (backend/routes/inventaire_wa.py).
*/
import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Download, Eye, FileJson, FileSpreadsheet, Lock, LockOpen, MinusCircle, ChevronLeft, ChevronRight, Plus, RefreshCw, RotateCcw, Save, Undo2 } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import ChampClientRecherche from "@/components/ChampClientRecherche";
import InventaireCloture from "./InventaireCloture";
import InventaireAizenta from "./InventaireAizenta";
import JaugeInventaire from "./JaugeInventaire";
import InventaireCorrections from "./InventaireCorrections";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const API = "/admin/inventaire-wa";
const BOUTON = "inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-semibold disabled:opacity-40";
const erreurDe = (e) => e?.response?.data?.detail || "Action impossible : réessayez.";
const enTexte = (liste) => (liste || []).map((m) => `${m.numero} ; ${m.nom}`).join("\n");

export default function InventaireWaAdmin() {
  const [campagnes, setCampagnes] = useState([]);
  const [choisie, setChoisie] = useState("");
  const [detail, setDetail] = useState(null);
  const [nom, setNom] = useState("");
  const [numeros, setNumeros] = useState("");
  const [clients, setClients] = useState([]);       // lot 737 : client (tenant) de l'inventaire
  const [client, setClient] = useState("");
  const [fiche, setFiche] = useState({ client: "", nom: "" });   // saisie de l'inventaire affiché
  const [responsable, setResponsable] = useState("");
  const [controle, setControle] = useState(null);   // lot 732 : photos reçues par SAWALI, par expéditeur
  const [fichier, setFichier] = useState(null);
  const [liste, setListe] = useState("");          // numéros de l'inventaire affiché (modifiables)
  const [occupe, setOccupe] = useState(false);
  const [vue, setVue] = useState(null);            // lot 725 : photo affichée { photo, pages }
  const [grand, setGrand] = useState(false);       // image agrandie (on la fait défiler du doigt)

  const lireCampagnes = useCallback(async () => {
    const { data } = await apiClient.get(API);
    setCampagnes(data.campagnes || []);
    setChoisie((c) => c || data.campagnes?.[0]?.id || "");
  }, []);

  const lireDetail = useCallback(async (id) => {
    if (!id) { setDetail(null); return null; }
    const { data } = await apiClient.get(`${API}/${id}`);
    setDetail(data);
    return data;
  }, []);

  useEffect(() => { lireCampagnes().catch((e) => toast.error(erreurDe(e))); }, [lireCampagnes]);
  useEffect(() => { apiClient.get("/me/clients").then((r) => setClients(r.data || [])).catch(() => {}); }, []);
  useEffect(() => {
    // l'avancement se relit tout seul toutes les 15 s tant que la page est ouverte
    lireDetail(choisie).then((d) => { setListe(enTexte(d?.correspondants)); setFiche({ client: d?.client?.id || "", nom: d?.nom || "" }); }).catch((e) => toast.error(erreurDe(e)));
    const t = setInterval(() => lireDetail(choisie).catch(() => {}), 15000);
    return () => clearInterval(t);
  }, [choisie, lireDetail]);

  const agir = async (enCours, travail) => {
    setOccupe(true);
    const id = toast.loading(enCours);
    try { await travail(); toast.success("C'est fait.", { id }); }
    catch (e) { toast.error(erreurDe(e), { id }); }
    finally { setOccupe(false); }
  };

  const creer = () => agir("Ouverture de l'inventaire en cours…", async () => {
    const form = new FormData();
    form.append("fichier", fichier); form.append("nom", nom); form.append("correspondants", numeros); form.append("responsable", responsable); form.append("client_id", client);
    const { data } = await apiClient.post(API, form, { headers: { "Content-Type": "multipart/form-data" } });
    setNom(""); setNumeros(""); setResponsable(""); setFichier(null); setClient("");
    await lireCampagnes(); setChoisie(data.id);
  });

  const modifier = (corps) => agir("Enregistrement en cours…", async () => {
    const { data } = await apiClient.put(`${API}/${choisie}`, corps);
    setListe(enTexte(data.correspondants));
    await Promise.all([lireCampagnes(), lireDetail(choisie)]);
  });

  const telecharger = (chemin, nomFichier) => agir("Préparation du fichier en cours…", async () => {
    const { data } = await apiClient.get(`${API}/${choisie}/${chemin}`, { responseType: "blob" });
    const lien = document.createElement("a");
    lien.href = URL.createObjectURL(data);
    if (nomFichier) { lien.download = nomFichier; } else { lien.target = "_blank"; }
    lien.click();
    setTimeout(() => URL.revokeObjectURL(lien.href), 60000);
  });

  // Lot 725 — la page photographiée s'affiche dans une fenêtre, avec passage à la photo précédente / suivante
  const voir = (p) => agir("Chargement de la photo…", async () => {
    const { data } = await apiClient.get(`${API}/${choisie}/photos/${p.id}/images`);
    setGrand(false);
    setVue({ photo: p, pages: data.pages });
  });
  const rangVue = vue ? detail?.photos.findIndex((p) => p.id === vue.photo.id) : -1;

  // Lot 726 — vignettes : relues seulement quand la liste des photos change
  const [vignettes, setVignettes] = useState({});
  const lesPhotos = (detail?.photos || []).map((p) => p.id).join(",");
  useEffect(() => {
    if (!choisie || !lesPhotos) { setVignettes({}); return undefined; }
    let actif = true;
    apiClient.get(`${API}/${choisie}/vignettes`)
      .then(({ data }) => actif && setVignettes(data.vignettes || {}))
      .catch((e) => toast.error(erreurDe(e)));
    return () => { actif = false; };
  }, [choisie, lesPhotos]);

  const surPhoto = (p, action) => agir("En cours…", async () => {
    await apiClient.post(`${API}/${choisie}/photos/${p.id}/${action}`);
    await lireDetail(choisie);
  });

  const base = (detail?.fichier || "inventaire").replace(/\.json$/i, "");

  return (
    <div className="space-y-4" data-testid="inventaire-wa">
      <div>
        <h1 className="text-2xl font-bold text-[#0E1F3D]">Inventaire Par WhatsApp</h1>
        <p className="text-sm text-slate-700">Les compteurs envoient à Liluvine les photos de leurs pages annotées. Le mot « état » leur donne ce qui reste à recevoir.</p>
      </div>

      <div className="rounded-xl border bg-white p-4 space-y-3">
        <h2 className="font-bold text-[#0E1F3D]">Ouvrir Un Inventaire</h2>
        <div className="text-sm font-bold text-[#0E1F3D]">Client de l'inventaire
          <ChampClientRecherche clients={clients} valeur={client} onChoisir={setClient} testId="inventaire-client" />
        </div>
        <div className="grid gap-3 md:grid-cols-2">
          <label className="text-sm font-bold text-[#0E1F3D]">Nom de l'inventaire *
            <input className="mt-1 block w-full rounded-lg border px-3 py-2 font-normal" value={nom} onChange={(e) => setNom(e.target.value)} placeholder="WDD — fin d'exercice 2026" />
          </label>
          <label className="text-sm font-bold text-[#0E1F3D]">JSON exporté par Aizenta *
            <input type="file" accept=".json,application/json" className="mt-1 block w-full text-sm font-normal" onChange={(e) => setFichier(e.target.files?.[0] || null)} />
          </label>
        </div>
        <label className="block text-sm font-bold text-[#0E1F3D]">Numéros WhatsApp autorisés * (un par ligne : numéro ; prénom)
          <textarea rows={4} className="mt-1 block w-full rounded-lg border px-3 py-2 font-mono font-normal" value={numeros} onChange={(e) => setNumeros(e.target.value)} placeholder="70 00 00 00 ; Awa" />
        </label>
        <label className="block text-sm font-bold text-[#0E1F3D]">Responsable de l'inventaire (numéro ; nom) — reçoit le lien à la clôture
          <input className="mt-1 block w-full rounded-lg border px-3 py-2 font-mono font-normal" value={responsable} onChange={(e) => setResponsable(e.target.value)} placeholder="70 00 00 00 ; BADINI Awa" />
        </label>
        <button type="button" className={`${BOUTON} bg-[#1E90FF] text-white`} disabled={occupe || !nom.trim() || !fichier || !numeros.trim()} onClick={creer}><Plus className="h-4 w-4" /> Ouvrir L'Inventaire</button>
      </div>

      {campagnes.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <label className="text-sm font-bold text-[#0E1F3D]">Inventaire
            <select className="ml-2 rounded-lg border px-3 py-2 font-normal" value={choisie} onChange={(e) => setChoisie(e.target.value)}>
              {campagnes.map((c) => <option key={c.id} value={c.id}>{c.nom}{c.ouverte ? "" : " (clos)"}</option>)}
            </select>
          </label>
          <button type="button" className={`${BOUTON} border`} disabled={occupe} onClick={() => agir("Actualisation en cours…", () => lireDetail(choisie))}><RefreshCw className="h-4 w-4" /> Actualiser</button>
        </div>
      )}

      {detail && (
        <div className="rounded-xl border bg-white p-4 space-y-3">
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-lg font-bold text-[#0E1F3D]"><CheckCircle2 className="mr-1 inline h-5 w-5 text-emerald-700" />{detail.comptees} lignes comptées sur {detail.total}</span>
            <button type="button" className={`${BOUTON} border`} disabled={occupe} onClick={() => modifier({ ouverte: !detail.ouverte })}>
              {detail.ouverte ? <><Lock className="h-4 w-4" /> Clore</> : <><LockOpen className="h-4 w-4" /> Rouvrir</>}
            </button>
            <button type="button" className={`${BOUTON} bg-emerald-700 text-white`} disabled={occupe} onClick={() => telecharger("fichier/json", `${base}.complete.json`)}><FileJson className="h-4 w-4" /> JSON Complété</button>
            <button type="button" className={`${BOUTON} border`} disabled={occupe} onClick={() => telecharger("fichier/csv", `${base}.rapport.csv`)}><FileSpreadsheet className="h-4 w-4" /> Rapport CSV</button>
          </div>
          {/* Lot 737 — client et nom : ils donnent le dossier de rangement des pages (Client / Inventaire / Numéro) */}
          <div className="grid gap-3 md:grid-cols-2">
            <div className="text-sm font-bold text-[#0E1F3D]">Client de l'inventaire
              <ChampClientRecherche key={detail.id} clients={clients} valeur={fiche.client} onChoisir={(id) => setFiche((f) => ({ ...f, client: id }))} testId="inventaire-client-fiche" />
            </div>
            <label className="text-sm font-bold text-[#0E1F3D]">Nom de l'inventaire
              <input className="mt-1 block w-full rounded-lg border px-3 py-2 font-normal" value={fiche.nom} onChange={(e) => setFiche((f) => ({ ...f, nom: e.target.value }))} />
            </label>
          </div>
          {(() => {
            const change = fiche.client !== (detail.client?.id || "") || (fiche.nom.trim() !== "" && fiche.nom.trim() !== detail.nom);
            return (
              <div className="flex items-center gap-2">
                <button type="button" className={`${BOUTON} bg-[#1E90FF] text-white`} disabled={occupe || !change} onClick={() => modifier({ client_id: fiche.client, nom: fiche.nom })}><Save className="h-4 w-4" /> Enregistrer La Fiche</button>
                {change && <span className="text-sm text-amber-700">modifié, non enregistré</span>}
              </div>
            );
          })()}

          {/* Lot 746 — avancement de la lecture des photos (relu toutes les 15 s) */}
          {detail.photos?.some((p) => !p.ecartee && p.etat === "recue") && (
            <JaugeInventaire titre="Lecture des photos" fait={detail.photos.filter((p) => !p.ecartee && p.etat === "lue").length} total={detail.photos.filter((p) => !p.ecartee).length} />
          )}
          <InventaireCorrections key={`ecarts-${detail.id}`} api={`${API}/${detail.id}`} active={!!detail.corrections} occupe={occupe} modifier={modifier} />
          <InventaireCloture key={detail.id} api={`${API}/${detail.id}`} detail={detail} occupe={occupe} modifier={modifier} />
          <InventaireAizenta key={`aizenta-${detail.id}`} api={`${API}/${detail.id}/aizenta`} />

          {/* Lot 733 — état par expéditeur : photos et pages couvertes */}
          {detail.par_expediteur?.length > 0 && (
            <div className="rounded-lg border bg-white p-3 text-sm">
              <b className="text-[#0E1F3D]">Par expéditeur</b>
              <ul>{detail.par_expediteur.map((l) => <li key={l}>{l}</li>)}</ul>
            </div>
          )}

          {/* Lot 732 — ce que SAWALI a reçu de chaque numéro, et reprise des photos absentes de l'inventaire */}
          <div className="rounded-lg border bg-white p-3 text-sm">
            <button type="button" className={`${BOUTON} bg-emerald-700 text-white`} disabled={occupe || !detail.ouverte}
              onClick={() => agir("Comparaison avec les messages reçus en cours…", async () => {
                const { data } = await apiClient.post(`${API}/${choisie}/recuperer`);
                setControle({ cid: choisie, ...data });
                await lireDetail(choisie);
              })}>Récupérer Les Photos Manquantes</button>
            {controle?.cid === choisie && (
              <ul className="mt-2">
                {controle.expediteurs.map((e) => (
                  <li key={e.nom}><b className="text-[#0E1F3D]">{e.nom} : </b>{e.recus} photo(s) reçue(s) par SAWALI, {e.deja} déjà dans l'inventaire, {e.recuperees} récupérée(s){e.illisibles > 0 && <span className="text-rose-700">, {e.illisibles} à renvoyer</span>}</li>
                ))}
              </ul>
            )}
          </div>

          {/* Lot 734 — pages reçues, d'après le numéro imprimé en bas de chaque feuille */}
          {detail.pages_liste?.total > 0 && (
            <div className="rounded-lg border bg-white p-3 text-sm">
              <p><b className="text-[#0E1F3D]">Pages de la liste : </b>{detail.pages_liste.recues} reçues sur {detail.pages_liste.total} : {detail.pages_liste.liste}</p>
              {detail.pages_liste.manquantes && <p><b className="text-[#0E1F3D]">Manquantes : </b>{detail.pages_liste.manquantes}</p>}
              {detail.pages_liste.magasin && <p><b className="text-[#0E1F3D]">Liste magasin : </b>pages {detail.pages_liste.magasin}</p>}
            </div>
          )}

          {detail.restants && <p className="text-sm"><b className="text-[#0E1F3D]">N° sans quantité : </b>{detail.restants}</p>}

          {detail.photos.length > 0 && (
            <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6" aria-label="Photos reçues">
              {detail.photos.map((p) => (
                <li key={p.id} className={p.ecartee ? "opacity-50" : ""}>
                  <button type="button" className="w-full overflow-hidden rounded-lg border text-left hover:border-[#1E90FF]" title="Voir la photo" aria-label={`Voir la photo ${p.rang} de ${p.nom}`} onClick={() => voir(p)}>
                    {vignettes[p.id]
                      ? <img src={vignettes[p.id]} alt="" className="h-40 w-full bg-slate-100 object-cover object-top" />
                      : <span className="flex h-40 items-center justify-center bg-slate-100 text-xs text-slate-600">Chargement…</span>}
                    <span className="block px-2 py-1 text-xs">
                      <b className="block text-[#0E1F3D]">{p.rang}. {p.nom}{p.ecartee ? " (écartée)" : ""}</b>
                      <span className="block text-black">{new Date(p.recue_le).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}

          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left font-bold text-[#0E1F3D]">
                <th className="p-2 text-right">Photo</th><th className="p-2">Envoyée par</th><th className="p-2">Reçue à</th><th className="p-2">État</th>
                <th className="p-2">N° couverts</th><th className="p-2 text-right">Lues</th><th className="p-2 text-right">Comptées</th><th className="p-2">Actions</th>
              </tr></thead>
              <tbody>
                {detail.photos.map((p) => (
                  <tr key={p.id} className={`border-t ${p.ecartee ? "opacity-50 line-through" : ""}`}>
                    <td className="p-2 text-right tabular-nums">
                      <button type="button" title="Voir la photo" aria-label={`Voir la photo ${p.rang}`} className="inline-flex items-center gap-1 p-2 font-semibold text-[#1E90FF]" onClick={() => voir(p)}><Eye className="h-4 w-4" />{p.rang}</button>
                    </td><td className="p-2">{p.nom}</td>
                    <td className="p-2">{new Date(p.recue_le).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}</td>
                    <td className={`p-2 ${p.etat === "echec" ? "text-rose-700" : ""}`}>{p.ecartee ? "Écartée" : p.etat === "lue" ? "Lue" : p.etat === "echec" ? `Échec : ${p.erreur}` : "Lecture en cours…"}</td>
                    <td className="p-2">{p.bilan?.premier != null ? `${p.bilan.premier} à ${p.bilan.dernier}` : "—"}</td>
                    <td className="p-2 text-right tabular-nums">{p.bilan?.lues ?? "—"}</td><td className="p-2 text-right tabular-nums">{p.bilan?.comptees ?? "—"}</td>
                    <td className="p-2 whitespace-nowrap">
                      <button type="button" title="Relire la photo" aria-label="Relire la photo" className="p-2 text-[#0E1F3D]" disabled={occupe} onClick={() => surPhoto(p, "relire")}><RotateCcw className="h-4 w-4" /></button>
                      <button type="button" title={p.ecartee ? "Reprendre la photo" : "Écarter la photo"} aria-label={p.ecartee ? "Reprendre la photo" : "Écarter la photo"} className="p-2 text-rose-700" disabled={occupe}
                        onClick={() => surPhoto(p, p.ecartee ? "reprendre" : "ecarter")}>{p.ecartee ? <Undo2 className="h-4 w-4" /> : <MinusCircle className="h-4 w-4" />}</button>
                    </td>
                  </tr>
                ))}
                {detail.photos.length === 0 && <tr><td colSpan={8} className="p-3 text-center text-slate-600">Aucune photo reçue.</td></tr>}
              </tbody>
              {detail.photos.length > 0 && (
                <tfoot><tr className="border-t font-bold">
                  <td className="p-2" colSpan={5}>{detail.photos.length} photo(s)</td>
                  <td className="p-2 text-right tabular-nums">{detail.photos.reduce((s, p) => s + (p.bilan?.lues || 0), 0)}</td>
                  <td className="p-2 text-right tabular-nums">{detail.photos.reduce((s, p) => s + (p.bilan?.comptees || 0), 0)}</td><td />
                </tr></tfoot>
              )}
            </table>
          </div>

          <label className="block text-sm font-bold text-[#0E1F3D]">Numéros autorisés
            <textarea rows={4} className="mt-1 block w-full rounded-lg border px-3 py-2 font-mono font-normal" value={liste} onChange={(e) => setListe(e.target.value)} />
          </label>
          <div className="flex items-center gap-2">
            <button type="button" className={`${BOUTON} bg-[#1E90FF] text-white`} disabled={occupe || liste === enTexte(detail.correspondants)} onClick={() => modifier({ correspondants: liste })}><Save className="h-4 w-4" /> Enregistrer Les Numéros</button>
            {liste !== enTexte(detail.correspondants) && <span className="text-sm text-amber-700">modifié, non enregistré</span>}
          </div>

          <details><summary className="cursor-pointer text-sm font-bold text-[#0E1F3D]"><Download className="mr-1 inline h-4 w-4" />Compte rendu du pointage</summary>
            <pre className="mt-2 whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm">{detail.compte_rendu}</pre>
          </details>
        </div>
      )}
      <Dialog open={!!vue} onOpenChange={(ouvert) => !ouvert && setVue(null)}>
        <DialogContent className="max-w-xl max-h-[85dvh] gap-2 p-3">
          {vue && (
            <>
              <DialogHeader>
                <DialogTitle className="text-base text-[#0E1F3D]">
                  Photo {vue.photo.rang} — {vue.photo.nom}{vue.photo.bilan?.premier != null && ` — N° ${vue.photo.bilan.premier} à ${vue.photo.bilan.dernier}`}
                </DialogTitle>
              </DialogHeader>
              <p className="text-xs text-slate-600">Touchez l'image pour {grand ? "la réduire" : "l'agrandir"}.</p>
              <div className="max-h-[60dvh] overflow-auto">
                {vue.pages.map((src, i) => (
                  <img key={i} src={src} alt={`Photo ${vue.photo.rang}, page ${i + 1}`} onClick={() => setGrand(!grand)} className={grand ? "w-[250%] max-w-none" : "w-full"} />
                ))}
              </div>
              <div className="flex justify-between">
                <button type="button" className={`${BOUTON} border`} disabled={occupe || rangVue <= 0} onClick={() => voir(detail.photos[rangVue - 1])}><ChevronLeft className="h-4 w-4" /> Précédente</button>
                <button type="button" className={`${BOUTON} border`} disabled={occupe || rangVue < 0 || rangVue >= detail.photos.length - 1} onClick={() => voir(detail.photos[rangVue + 1])}>Suivante <ChevronRight className="h-4 w-4" /></button>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
