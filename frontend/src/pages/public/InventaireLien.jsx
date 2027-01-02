/*
  Lot 729 — page ouverte par le LIEN d'un inventaire clôturé (/inventaire/<jeton>) : numéro WhatsApp, code reçu,
  puis galerie des photos du pointage et documents à télécharger. API : /public/inventaire/{jeton}/…
*/
import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, Download, KeyRound, RefreshCw, Send } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const BOUTON = "inline-flex min-h-[44px] items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold disabled:opacity-40";
const erreurDe = (e) => e?.response?.data?.detail || "Action impossible : réessayez.";
const quand = (d) => new Date(d).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });

export default function InventaireLien() {
  const { jeton } = useParams();
  const API = `/public/inventaire/${encodeURIComponent(jeton)}`;
  const [nom, setNom] = useState("");
  const [refus, setRefus] = useState("");
  const [telephone, setTelephone] = useState("");
  const [code, setCode] = useState("");
  const [demande, setDemande] = useState(false);
  const [session, setSession] = useState("");
  const [contenu, setContenu] = useState(null);
  const [vue, setVue] = useState(null);
  const [grand, setGrand] = useState(false);
  const [occupe, setOccupe] = useState(false);

  useEffect(() => { apiClient.get(API).then(({ data }) => setNom(data.nom)).catch((e) => setRefus(erreurDe(e))); }, [API]);

  const agir = async (message, travail, reussi) => {
    setOccupe(true);
    const t = toast.loading(message);
    try { await travail(); if (reussi) toast.success(reussi, { id: t }); else toast.dismiss(t); }
    catch (e) { toast.error(erreurDe(e), { id: t }); if (e?.response?.status === 401) { setSession(""); setContenu(null); setVue(null); } }
    finally { setOccupe(false); }
  };
  const entetes = useCallback((extra = {}) => ({ headers: { "X-Inventaire-Session": session }, ...extra }), [session]);
  const lire = useCallback(async (s) => { const { data } = await apiClient.get(`${API}/contenu`, { headers: { "X-Inventaire-Session": s } }); setContenu(data); }, [API]);

  const demander = () => agir("Envoi du code en cours…", async () => { await apiClient.post(`${API}/code`, { telephone }); setDemande(true); }, "Si ce numéro est autorisé, le code arrive sur WhatsApp");
  const verifier = () => agir("Vérification en cours…", async () => {
    const { data } = await apiClient.post(`${API}/verification`, { telephone, code });
    setSession(data.session); await lire(data.session);
  }, "Connexion réussie");
  const voir = (p) => agir("Chargement de la photo…", async () => {
    const { data } = await apiClient.get(`${API}/photos/${p.id}`, entetes());
    setGrand(false); setVue({ photo: p, pages: data.pages });
  });
  const telecharger = (d) => agir("Préparation du fichier en cours…", async () => {
    const { data } = await apiClient.get(`${API}/documents/${d.id}`, entetes({ responseType: "blob" }));
    const lien = document.createElement("a");
    lien.href = URL.createObjectURL(data); lien.download = d.fichier; lien.click();
    setTimeout(() => URL.revokeObjectURL(lien.href), 60000);
  }, "Fichier prêt");
  const rang = vue ? contenu.photos.findIndex((p) => p.id === vue.photo.id) : -1;

  if (refus) return <p className="mx-auto max-w-md p-6 text-center text-rose-700">{refus}</p>;
  return (
    <main className="mx-auto max-w-4xl space-y-4 p-4">
      <h1 className="text-xl font-bold text-[#0E1F3D]">Inventaire {contenu?.nom || nom}</h1>
      {!contenu ? (
        <div className="mx-auto max-w-md space-y-3 rounded-xl border bg-white p-4">
          <label className="block text-sm font-bold text-[#0E1F3D]">Votre numéro WhatsApp *
            <input type="tel" inputMode="tel" className="mt-1 block w-full rounded-lg border px-3 py-2 font-normal" value={telephone} onChange={(e) => setTelephone(e.target.value)} placeholder="70 00 00 00" />
          </label>
          <button type="button" className={`${BOUTON} w-full bg-[#1E90FF] text-white`} disabled={occupe || telephone.replace(/\D/g, "").length < 8} onClick={demander}><Send className="h-4 w-4" /> Recevoir Mon Code</button>
          {demande && (
            <>
              <label className="block text-sm font-bold text-[#0E1F3D]">Code reçu (6 chiffres) *
                <input inputMode="numeric" autoComplete="one-time-code" maxLength={6} className="mt-1 block w-full rounded-lg border px-3 py-2 text-center text-lg font-normal tracking-widest" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
              </label>
              <button type="button" className={`${BOUTON} w-full bg-emerald-700 text-white`} disabled={occupe || code.length !== 6} onClick={verifier}><KeyRound className="h-4 w-4" /> Entrer</button>
            </>
          )}
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm">Connecté : <b>{contenu.moi}</b>{contenu.cloture_le && ` · clôturé le ${quand(contenu.cloture_le)}`}</p>
            <button type="button" className={`${BOUTON} border`} disabled={occupe} onClick={() => agir("Actualisation en cours…", () => lire(session), "Page actualisée")}><RefreshCw className="h-4 w-4" /> Actualiser</button>
          </div>
          <section className="rounded-xl border bg-white p-3">
            <h2 className="font-bold text-[#0E1F3D]">Documents</h2>
            {contenu.documents.length === 0 && <p className="text-sm text-slate-600">Aucun document pour le moment.</p>}
            <ul className="divide-y">
              {contenu.documents.map((d) => (
                <li key={d.id} className="flex items-center justify-between gap-2 py-2 text-sm">
                  <span className="min-w-0"><b className="block text-[#0E1F3D]">{d.libelle}</b><span className="block break-all">{d.fichier} · {quand(d.le)}</span></span>
                  <button type="button" title="Télécharger" aria-label={`Télécharger ${d.libelle}`} className={`${BOUTON} border text-[#1E90FF]`} disabled={occupe} onClick={() => telecharger(d)}><Download className="h-4 w-4" /></button>
                </li>
              ))}
            </ul>
          </section>
          <section className="rounded-xl border bg-white p-3">
            <h2 className="font-bold text-[#0E1F3D]">Photos Du Pointage ({contenu.photos.length})</h2>
            <ul className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-4">
              {contenu.photos.map((p) => (
                <li key={p.id}>
                  <button type="button" className="w-full overflow-hidden rounded-lg border text-left" aria-label={`Voir la photo ${p.rang}`} onClick={() => voir(p)}>
                    {p.vignette && <img src={p.vignette} alt="" className="h-40 w-full bg-slate-100 object-cover object-top" />}
                    <span className="block px-2 py-1 text-xs"><b className="block text-[#0E1F3D]">{p.rang}. {p.nom}</b>{quand(p.recue_le)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
      <Dialog open={!!vue} onOpenChange={(o) => !o && setVue(null)}>
        <DialogContent className="max-w-xl max-h-[85dvh] gap-2 p-3">
          {vue && (
            <>
              <DialogHeader><DialogTitle className="text-base text-[#0E1F3D]">Photo {vue.photo.rang} — {vue.photo.nom}</DialogTitle></DialogHeader>
              <p className="text-xs text-slate-600">Touchez l'image pour {grand ? "la réduire" : "l'agrandir"}.</p>
              <div className="max-h-[60dvh] overflow-auto">
                {vue.pages.map((src, i) => <img key={i} src={src} alt={`Page ${i + 1}`} onClick={() => setGrand(!grand)} className={grand ? "w-[250%] max-w-none" : "w-full"} />)}
              </div>
              <div className="flex justify-between">
                <button type="button" className={`${BOUTON} border`} disabled={occupe || rang <= 0} onClick={() => voir(contenu.photos[rang - 1])}><ChevronLeft className="h-4 w-4" /> Précédente</button>
                <button type="button" className={`${BOUTON} border`} disabled={occupe || rang < 0 || rang >= contenu.photos.length - 1} onClick={() => voir(contenu.photos[rang + 1])}>Suivante <ChevronRight className="h-4 w-4" /></button>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>
    </main>
  );
}
