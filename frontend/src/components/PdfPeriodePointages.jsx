/*
  Lot 611 — UN SEUL PDF par client et par période. Chaque demande RELIT d'abord tous les reçus des envois de la période
  (colonne « Matricule » de VenteClinique), compare, puis fabrique le PDF. Les lignes envoyées deux fois ne sont comptées qu'une fois.
*/
import React, { useEffect, useState } from "react";
import { FileStack, FileText, X } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import JaugeTraitement from "@/components/JaugeTraitement";

const API = "/admin/pointage-globaux";
const bouton = "inline-flex items-center gap-1.5 rounded-md px-3 py-2 text-sm font-semibold disabled:opacity-40";
const saisie = "w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm";
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const erreurDe = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);

export default function PdfPeriodePointages({ clients = [], apresRelecture }) {
  const [ouvert, setOuvert] = useState(false);
  const [client, setClient] = useState("");
  const [du, setDu] = useState(() => iso(new Date(new Date().getFullYear(), new Date().getMonth(), 1)));
  const [au, setAu] = useState(() => iso(new Date()));
  const [travail, setTravail] = useState(null);      // { id, etat, avancement, etape, erreur, bilan }

  const telecharger = async (t) => {
    const { data } = await apiClient.get(`${API}/${t.id}/pdf`, { responseType: "blob" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(data);
    a.download = `pointages-${t.client}-${t.du}-au-${t.au}.pdf`;
    a.click();
  };

  // Suivi de la relecture toutes les 2 secondes, puis téléchargement tout seul quand elle est finie
  useEffect(() => {
    if (!travail || travail.etat !== "recherche") return undefined;
    const minuteur = setTimeout(async () => {
      try {
        const { data } = await apiClient.get(`${API}/${travail.id}`);
        setTravail(data);
        if (data.etat === "pret") {
          await telecharger(data);
          toast.success(data.bilan);
          apresRelecture?.();
        }
        if (data.etat === "echec") toast.error(data.erreur);
      } catch (e) { setTravail((t) => ({ ...t })); }   // coupure passagère : on redemande
    }, 2000);
    return () => clearTimeout(minuteur);
  }, [travail]); // eslint-disable-line react-hooks/exhaustive-deps

  const lancer = async () => {
    const t = toast.loading("Préparation en cours…");
    try {
      const { data } = await apiClient.post(API, { client, du, au });
      setTravail(data);
      toast.success(`Relecture de ${data.lectures} envoi(s) lancée`, { id: t });
    } catch (e) { toast.error(erreurDe(e, "Impossible de préparer le PDF"), { id: t }); }
  };

  const occupe = travail?.etat === "recherche";
  return (
    <>
      <button type="button" className={`${bouton} border border-slate-300 bg-white`} onClick={() => setOuvert(true)}><FileStack className="h-4 w-4 text-[#1E90FF]" aria-hidden="true" />PDF Par Client Et Période</button>
      <Dialog open={ouvert} onOpenChange={setOuvert}>
        <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto">
          <DialogHeader><DialogTitle>PDF Par Client Et Période</DialogTitle></DialogHeader>
          <div className="space-y-3 text-sm">
            <label className="block"><span className="text-xs font-semibold">Client (base Biolog) *</span>
              <select className={saisie} value={client} disabled={occupe} onChange={(e) => { setClient(e.target.value); setTravail(null); }}>
                <option value="">— Choisir —</option>
                {clients.map((c) => <option key={c.code} value={c.code}>{`${c.code} — ${c.en_ligne ? "en ligne" : "hors ligne"}`}</option>)}
              </select></label>
            <div className="grid grid-cols-2 gap-2">
              <label className="block"><span className="text-xs font-semibold">Consultations du *</span><input type="date" className={saisie} value={du} disabled={occupe} onChange={(e) => { setDu(e.target.value); setTravail(null); }} /></label>
              <label className="block"><span className="text-xs font-semibold">au *</span><input type="date" className={saisie} value={au} disabled={occupe} onChange={(e) => { setAu(e.target.value); setTravail(null); }} /></label>
            </div>
            <p className="text-xs text-slate-600">Tous les envois du client sont relus dans VenteClinique avant la fabrication. La date retenue est celle écrite sur la page (à défaut, celle de l'envoi).</p>
            {occupe && <JaugeTraitement avancement={travail.avancement} etape={travail.etape} depuis={travail.cree_le} />}
            {travail?.etat === "echec" && <p className="font-semibold text-red-700" role="alert">{travail.erreur}</p>}
            {travail?.etat === "pret" && <p className="font-semibold text-emerald-700">{travail.bilan}</p>}
            <div className="flex flex-wrap justify-end gap-2">
              <button type="button" onClick={() => setOuvert(false)} className={`${bouton} border border-slate-300`}><X className="h-4 w-4" aria-hidden="true" />Fermer</button>
              {travail?.etat === "pret" && <button type="button" onClick={() => telecharger(travail).catch(() => toast.error("PDF indisponible"))} className={`${bouton} border border-slate-300`}><FileText className="h-4 w-4" aria-hidden="true" />Télécharger De Nouveau</button>}
              <button type="button" onClick={lancer} disabled={!client || !du || !au || au < du || occupe} className={`${bouton} bg-emerald-600 text-white`}><FileStack className="h-4 w-4" aria-hidden="true" />Relire Et Générer</button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
