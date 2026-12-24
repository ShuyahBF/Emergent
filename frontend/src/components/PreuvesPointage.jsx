/*
  Lot 615 — pièces justificatives des pointages : voir les photos archivées (numéro « PH-année-numéro » repris sur le PDF),
  corriger la date ou le médecin d'une page, et relire l'historique de toutes les modifications.
*/
import React, { useEffect, useState } from "react";
import { History, Image as ImageIcon, Lock, Paperclip, Save, UserCheck, X, ZoomIn, ZoomOut } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { useTri } from "@/lib/tri";
import ThTri from "@/components/ThTri";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const API = "/admin/pointage-consultations";
const bouton = "inline-flex items-center gap-1.5 rounded-md px-3 py-2 text-sm font-semibold disabled:opacity-40";
const saisie = "rounded border border-slate-300 bg-white px-2 py-1 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF]";
const erreurDe = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const quand = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "medium" }) : "");

/** Fenêtre des photos d'un envoi ; `page` = n'afficher que celle de cette page. Un clic sur la photo l'agrandit. */
export function PhotosPointage({ envoi, page, onClose }) {
  const [photos, setPhotos] = useState(null);
  const [zoom, setZoom] = useState(false);

  useEffect(() => {
    if (!envoi) return undefined;
    let actif = true;
    const adresses = [];
    setPhotos(null); setZoom(false);
    (async () => {
      try {
        const { data } = await apiClient.get(`${API}/${envoi}/photos`);
        const choisies = data.photos.filter((p) => !page || p.page === page);
        const images = await Promise.all(choisies.map(async (p) => {
          const url = URL.createObjectURL((await apiClient.get(`/admin/pointage-photos/${p.ref}`, { responseType: "blob" })).data);
          adresses.push(url);
          return { ...p, url };
        }));
        if (actif) setPhotos(images);
      } catch (e) { toast.error(erreurDe(e, "Photos indisponibles")); if (actif) setPhotos([]); }
    })();
    return () => { actif = false; adresses.forEach((u) => URL.revokeObjectURL(u)); };
  }, [envoi, page]);

  return (
    <Dialog open={!!envoi} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[85dvh] max-w-xl overflow-auto">
        <DialogHeader><DialogTitle>Photos Archivées</DialogTitle></DialogHeader>
        {photos === null && <p className="text-sm">Chargement des photos…</p>}
        {photos?.length === 0 && <p className="text-sm text-slate-600">Aucune photo archivée (envoi reçu avant l'archivage des preuves).</p>}
        <div className="flex flex-wrap justify-between gap-2">
          {photos?.length > 0 && <button type="button" className={`${bouton} border border-slate-300`} onClick={() => setZoom(!zoom)}>{zoom ? <ZoomOut className="h-4 w-4" aria-hidden="true" /> : <ZoomIn className="h-4 w-4" aria-hidden="true" />}{zoom ? "Réduire" : "Agrandir"}</button>}
          <button type="button" className={`${bouton} border border-slate-300`} onClick={onClose}><X className="h-4 w-4" aria-hidden="true" />Fermer</button>
        </div>
        {photos?.map((p) => (
          <figure key={p.ref} className="space-y-1">
            <figcaption className="text-sm"><b className="text-[#1E90FF]">{p.ref}</b> · page {p.page} · reçue le {quand(p.le)}</figcaption>
            <div className="max-h-[60dvh] overflow-auto rounded border border-slate-300">
              <img src={p.url} alt={`Photo ${p.ref}`} onClick={() => setZoom(!zoom)} className={zoom ? "max-w-none cursor-zoom-out" : "w-full cursor-zoom-in"} />
            </div>
          </figure>
        ))}
      </DialogContent>
    </Dialog>
  );
}

/** Bouton « Joindre La Photo » d'une page lue avant l'archivage (en-tête de page et onglet « Photo/Image »). */
function JoindrePhoto({ envoi, page, onEnregistre }) {
  const joindre = async (fichier) => {
    if (!fichier) return;
    const corps = new FormData();
    corps.append("photo", fichier);
    const t = toast.loading("Envoi de la photo en cours…");
    try {
      const { data } = await apiClient.post(`${API}/${envoi}/pages/${page}/photo`, corps, { headers: { "Content-Type": "multipart/form-data" } });
      onEnregistre(data);
      toast.success("Photo jointe et numérotée", { id: t });
    } catch (e) { toast.error(erreurDe(e, "Envoi impossible"), { id: t }); }
  };
  return (
    <label className={`${bouton} cursor-pointer border border-violet-400 bg-white text-violet-700`}><Paperclip className="h-4 w-4" aria-hidden="true" />Joindre La Photo
      <input type="file" accept="image/*" className="sr-only" onChange={(e) => { joindre(e.target.files?.[0]); e.target.value = ""; }} /></label>
  );
}

/** En-tête d'une page : date et médecin modifiables (bouton actif seulement après un changement), et sa photo. */
export function PageEntete({ doc, page, nbLignes, fige, onVoir, onEnregistre }) {
  const [date, setDate] = useState(page.date || "");
  const [medecin, setMedecin] = useState(page.medecin || "");
  useEffect(() => { setDate(page.date || ""); setMedecin(page.medecin || ""); }, [page.date, page.medecin]);
  const change = date !== (page.date || "") || medecin !== (page.medecin || "");

  const enregistrer = async () => {
    const t = toast.loading("Enregistrement en cours…");
    try {
      const { data } = await apiClient.put(`${API}/${doc.id}/pages/${page.page}`, { date, medecin });
      onEnregistre(data);
      toast.success("Page enregistrée. Relancez « Chercher Les Reçus » pour rapprocher avec la nouvelle date.", { id: t });
    } catch (e) { toast.error(erreurDe(e, "Enregistrement impossible"), { id: t }); }
  };

  return (
    <div className="flex flex-wrap items-end gap-2 text-sm" data-testid={`page-${page.page}`}>
      <b className="pb-1.5">Page {page.page}</b>
      {page.close && <span className="inline-flex items-center gap-1 pb-1.5 font-semibold text-emerald-700"><Lock className="h-4 w-4" aria-hidden="true" />Clôturée</span>}
      <label><span className="block text-xs font-semibold text-slate-700">Médecin</span><input className={`${saisie} w-56`} value={medecin} disabled={fige} onChange={(e) => setMedecin(e.target.value.toUpperCase())} /></label>
      <label><span className="block text-xs font-semibold text-slate-700">Date de la page</span><input type="date" className={saisie} value={date} disabled={fige} onChange={(e) => setDate(e.target.value)} /></label>
      <button type="button" className={`${bouton} bg-[#1E90FF] text-white`} disabled={fige || !change} onClick={enregistrer}><Save className="h-4 w-4" aria-hidden="true" />Enregistrer La Page</button>
      {page.photo && <button type="button" className={`${bouton} border border-slate-300 bg-white`} onClick={() => onVoir(page.page)}><ImageIcon className="h-4 w-4 text-violet-700" aria-hidden="true" />{page.photo}</button>}
      {!page.photo && !fige && <JoindrePhoto envoi={doc.id} page={page.page} onEnregistre={onEnregistre} />}
      <span className="pb-1.5 text-slate-600">{nbLignes} ligne(s){page.total_ecrit ? <span className="text-orange-700"> · total écrit sur la page : {Number(page.total_ecrit).toLocaleString("fr-FR")}</span> : null}</span>
      {change && <span className="pb-1.5 font-semibold text-orange-700">Modifié, non enregistré</span>}
    </div>
  );
}

/** Historique d'une lecture : qui a modifié quoi, avec l'ancienne et la nouvelle valeur (toutes les colonnes triables). */
export function HistoriquePointage({ envoi, onClose }) {
  const [lignes, setLignes] = useState(null);
  useEffect(() => {
    if (!envoi) return;
    setLignes(null);
    apiClient.get(`${API}/${envoi}/historique`)
      .then(({ data }) => setLignes(data.modifications.flatMap((m) => m.details.map((d, i) => ({ ...d, id: `${m.id}-${i}`, le: m.le, par: m.par, action: m.action })))))
      .catch((e) => { toast.error(erreurDe(e, "Historique indisponible")); setLignes([]); });
  }, [envoi]);
  const t = useTri(lignes || [], { le: (l) => l.le, par: (l) => l.par, action: (l) => l.action, repere: (l) => l.repere || "", champ: (l) => l.champ, avant: (l) => String(l.avant ?? ""), apres: (l) => String(l.apres ?? "") });

  return (
    <Dialog open={!!envoi} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[85dvh] max-w-xl overflow-auto">
        <DialogHeader><DialogTitle>Historique Des Modifications</DialogTitle></DialogHeader>
        {lignes === null && <p className="text-sm">Chargement…</p>}
        {lignes?.length === 0 && <p className="flex items-center gap-2 text-sm text-slate-600"><History className="h-4 w-4" aria-hidden="true" />Aucune modification.</p>}
        {lignes?.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-xs">
              <thead className="bg-slate-100 text-left"><tr>
                {[["le", "Date et heure"], ["par", "Par"], ["action", "Action"], ["repere", "Concerne"], ["champ", "Champ"], ["avant", "Avant"], ["apres", "Après"]]
                  .map(([c, l]) => <ThTri key={c} cle={c} tri={t.tri} onTri={t.basculer}>{l}</ThTri>)}
              </tr></thead>
              <tbody>
                {t.lignes.map((l) => (
                  <tr key={l.id} className="border-t border-slate-200 align-top">
                    <td className="p-2">{quand(l.le)}</td><td className="p-2">{l.par}</td><td className="p-2">{l.action}</td><td className="p-2">{l.repere}</td>
                    <td className="p-2 font-semibold">{l.champ}</td><td className="p-2 text-red-700">{String(l.avant ?? "")}</td><td className="p-2 text-emerald-700">{String(l.apres ?? "")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex justify-end"><button type="button" className={`${bouton} border border-slate-300`} onClick={onClose}><X className="h-4 w-4" aria-hidden="true" />Fermer</button></div>
      </DialogContent>
    </Dialog>
  );
}

/** La photo archivée d'une page, chargée en mémoire du navigateur (libérée en quittant). */
function usePhotoPage(envoi, page, onAbsente) {
  const [photo, setPhoto] = useState(null);
  useEffect(() => {
    if (!envoi) return undefined;
    let actif = true;
    let adresse = "";
    setPhoto(null);
    (async () => {
      try {
        const { data } = await apiClient.get(`${API}/${envoi}/photos`);
        const p = data.photos.find((x) => x.page === page);
        if (!p) { toast.error("Aucune photo archivée pour cette page"); setPhoto(false); onAbsente?.(); return; }
        adresse = URL.createObjectURL((await apiClient.get(`/admin/pointage-photos/${p.ref}`, { responseType: "blob" })).data);
        if (actif) setPhoto({ ...p, url: adresse });
      } catch (e) { toast.error(erreurDe(e, "Photo indisponible")); setPhoto(false); onAbsente?.(); }
    })();
    return () => { actif = false; if (adresse) URL.revokeObjectURL(adresse); };
  }, [envoi, page]); // eslint-disable-line react-hooks/exhaustive-deps
  return photo;
}

/** Lot 616 — la photo d'une page affichée en bas à droite, à côté du tableau : on la lit tout en corrigeant. */
export function PhotoFlottante({ envoi, page, onClose }) {
  const [zoom, setZoom] = useState(false);
  const photo = usePhotoPage(envoi, page, onClose);
  useEffect(() => { setZoom(false); }, [envoi, page]);

  if (!envoi) return null;
  return (
    <aside className="fixed bottom-2 right-2 z-40 flex h-[55dvh] w-[calc(100vw-1rem)] max-w-xl flex-col rounded-lg border-2 border-[#0E1F3D] bg-white shadow-xl" data-testid="photo-flottante">
      <div className="flex items-center gap-2 bg-[#0E1F3D] px-3 py-1 text-sm text-white">
        <b className="flex-1">{photo ? `${photo.ref} · page ${photo.page}` : "Chargement de la photo…"}</b>
        <button type="button" className="rounded p-2 hover:bg-white/10" title={zoom ? "Réduire" : "Agrandir"} aria-label={zoom ? "Réduire" : "Agrandir"} onClick={() => setZoom(!zoom)}>{zoom ? <ZoomOut className="h-4 w-4" /> : <ZoomIn className="h-4 w-4" />}</button>
        <button type="button" className="rounded p-2 hover:bg-white/10" title="Fermer la photo" aria-label="Fermer la photo" onClick={onClose}><X className="h-4 w-4" /></button>
      </div>
      <div className="flex-1 overflow-auto">{photo && <img src={photo.url} alt={`Photo ${photo.ref}`} onClick={() => setZoom(!zoom)} className={zoom ? "w-[200%] max-w-none cursor-zoom-out" : "w-full cursor-zoom-in"} />}</div>
    </aside>
  );
}

/** Lot 618 — onglet « Photo/Image » : la page d'origine en pleine largeur, pour la comparer aux lignes. */
export function OngletPhoto({ doc, page, onPage, onEnregistre }) {
  const [zoom, setZoom] = useState(false);
  const fiche = doc.pages.find((p) => p.page === page) || doc.pages[0];
  const photo = usePhotoPage(fiche?.photo ? doc.id : null, fiche?.page);
  return (
    <div className="space-y-2" data-testid="onglet-photo">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <label className="inline-flex items-center gap-2 font-semibold text-slate-700">Page
          <select className={`${saisie} w-56`} value={fiche?.page || ""} onChange={(e) => onPage(Number(e.target.value))}>
            {doc.pages.map((p) => <option key={p.page} value={p.page}>{`Page ${p.page}${p.photo ? ` · ${p.photo}` : " · sans photo"}`}</option>)}
          </select>
        </label>
        {fiche?.photo && <button type="button" className={`${bouton} border border-slate-300 bg-white`} onClick={() => setZoom(!zoom)}>{zoom ? <ZoomOut className="h-4 w-4" aria-hidden="true" /> : <ZoomIn className="h-4 w-4" aria-hidden="true" />}{zoom ? "Réduire" : "Agrandir"}</button>}
        {fiche && !fiche.photo && !fiche.close && <JoindrePhoto envoi={doc.id} page={fiche.page} onEnregistre={onEnregistre} />}
      </div>
      {fiche && !fiche.photo && <p className="text-sm text-slate-600">Aucune photo archivée pour cette page (lecture faite avant l'archivage).</p>}
      {fiche?.photo && <div className="max-h-[80dvh] overflow-auto rounded-md border border-slate-300 bg-white">
        {photo ? <img src={photo.url} alt={`Photo ${photo.ref}`} onClick={() => setZoom(!zoom)} className={zoom ? "w-[200%] max-w-none cursor-zoom-out" : "w-full cursor-zoom-in"} /> : <p className="p-3 text-sm">{photo === false ? "Photo indisponible." : "Chargement de la photo…"}</p>}
      </div>}
    </div>
  );
}

/** Lot 616 — choix d'un patient parmi ceux dont le nom ressemble à celui saisi (colonnes triables). */
export function ChoixPatient({ choix, onChoisir, onClose }) {
  const t = useTri(choix?.patients || [], { numero: (p) => Number(p.numero), nom: (p) => p.nom });
  return (
    <Dialog open={!!choix} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[85dvh] max-w-md overflow-auto">
        <DialogHeader><DialogTitle>Choisir Le Patient</DialogTitle></DialogHeader>
        <p className="text-sm text-slate-600">Noms proches de « {choix?.nom} », du plus ressemblant au moins ressemblant.</p>
        <table className="w-full text-sm">
          <thead className="bg-slate-100 text-left"><tr>
            <ThTri cle="numero" tri={t.tri} onTri={t.basculer} droite>ID patient</ThTri>
            <ThTri cle="nom" tri={t.tri} onTri={t.basculer}>Identité</ThTri>
            <th className="p-2"><span className="sr-only">Choisir</span></th>
          </tr></thead>
          <tbody>
            {t.lignes.map((p) => (
              <tr key={p.numero} className="border-t border-slate-200">
                <td className="p-2 text-right font-semibold tabular-nums text-[#1E90FF]">{p.numero}</td>
                <td className="p-2">{p.nom}</td>
                <td className="p-1 text-right"><button type="button" className="rounded p-2 text-emerald-700 hover:bg-emerald-50" title={`Choisir ${p.nom}`} aria-label={`Choisir ${p.nom}`} onClick={() => onChoisir(p)}><UserCheck className="h-4 w-4" /></button></td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="flex justify-end"><button type="button" className={`${bouton} border border-slate-300`} onClick={onClose}><X className="h-4 w-4" aria-hidden="true" />Fermer</button></div>
      </DialogContent>
    </Dialog>
  );
}
