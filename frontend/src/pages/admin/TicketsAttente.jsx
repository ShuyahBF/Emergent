// ============================================================================
// Lot 632 — TICKETS D'ATTENTE délivrés par Liluvine (« @ticket » dans une consigne), sur WhatsApp ou pendant un appel.
// La liste dit qui attend, depuis quand, et permet de noter « Rappelé ». Affiché sur l'écran « Consignes à Liluvine ».
// Backend : GET /admin/liluvine-tickets, POST /admin/liluvine-tickets/{id}/rappele.
// Lot 662 : « Appeler » envoie le ticket sur les écrans de file d'attente (avec le guichet), « Nouveau Ticket » en crée un pour une personne
// venue sur place. POST /admin/liluvine-tickets/{id}/appeler, POST /admin/file-attente/tickets.
// ============================================================================
import React, { useCallback, useEffect, useState } from "react";
import { Check, Megaphone, MessageCircle, Phone, Plus, RefreshCw, Store, Ticket, Undo2 } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import ThTri from "@/components/ThTri";
import { useTri } from "@/lib/tri";

const PERIODES = [[1, "Aujourd'hui"], [7, "7 derniers jours"], [30, "30 derniers jours"], [365, "12 derniers mois"]];
const quand = (iso) => (iso ? new Date(`${iso}Z`).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "");

export default function TicketsAttente() {
  const [liste, setListe] = useState(null);
  const [jours, setJours] = useState(7);
  const [choisi, setChoisi] = useState("");
  const [guichet, setGuichet] = useState("");          // lot 662 : guichet où les tickets sont appelés (« 1 », « Caisse 2 »…)

  const charger = useCallback(async (annonce = true) => {
    if (annonce) toast("Lecture des tickets en cours…");
    try {
      const r = await apiClient.get("/admin/liluvine-tickets", { params: { jours } });
      setListe(r.data.tickets);
      if (annonce) toast.success(`${r.data.tickets.length} ticket(s), dont ${r.data.en_attente} en attente.`);
    } catch (e) { setListe([]); toast.error(e?.response?.data?.detail || "Lecture des tickets impossible"); }
  }, [jours]);
  useEffect(() => { setListe(null); charger(false); }, [charger]);

  const marquer = async (t, rappele) => {
    toast("Enregistrement en cours…");
    try {
      const r = await apiClient.post(`/admin/liluvine-tickets/${t.id}/rappele`, { rappele });
      setListe((l) => l.map((x) => (x.id === t.id ? { ...x, ...r.data.ticket } : x)));
      toast.success(rappele ? `Ticket ${t.numero} : terminé (il quitte les écrans).` : `Ticket ${t.numero} : remis en attente.`);
    } catch (e) { toast.error(e?.response?.data?.detail || "Action impossible"); }
  };

  // Lot 662 — appeler un ticket : il s'affiche en grand sur les écrans de file d'attente (signal sonore) ; appeler de nouveau relance le signal
  const appeler = async (t, appele) => {
    toast(appele ? "Appel du ticket en cours…" : "Annulation de l'appel en cours…");
    try {
      const r = await apiClient.post(`/admin/liluvine-tickets/${t.id}/appeler`, { guichet, appele });
      setListe((l) => l.map((x) => (x.id === t.id ? { ...x, ...r.data.ticket } : x)));
      toast.success(appele ? `Ticket ${t.numero} appelé${guichet ? ` au guichet ${guichet}` : ""} : il s'affiche sur les écrans.` : `Ticket ${t.numero} : appel annulé.`);
    } catch (e) { toast.error(e?.response?.data?.detail || "Appel impossible"); }
  };
  // Lot 662 — ticket pour une personne venue sur place (sans téléphone)
  const nouveau = async () => {
    toast("Création du ticket en cours…");
    try {
      const r = await apiClient.post("/admin/file-attente/tickets", {});
      setListe((l) => [r.data.ticket, ...(l || [])]);
      toast.success(`Ticket ${r.data.ticket.numero} créé : donnez le numéro ${r.data.court} à la personne.`);
    } catch (e) { toast.error(e?.response?.data?.detail || "Création impossible"); }
  };
  const etat = (t) => (t.rappele ? "termine" : t.appele_le ? "appele" : "attente");

  const { lignes, tri, basculer } = useTri(liste || [], {
    date: (t) => t.donne_le, numero: (t) => t.numero, telephone: (t) => t.telephone, client: (t) => t.client_lie || "",
    canal: (t) => t.canal, statut: (t) => etat(t),
  });
  const attente = (liste || []).filter((t) => !t.rappele).length;

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-3" data-testid="tickets-attente">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="inline-flex items-center gap-1 text-base font-bold"><Ticket className="h-4 w-4 text-sawali-blue" /> Tickets d'attente</h2>
        <select value={jours} onChange={(e) => setJours(Number(e.target.value))} aria-label="Période" className="rounded-lg border border-slate-300 px-2 py-1 text-sm">
          {PERIODES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1 rounded-full border border-slate-300 px-3 py-1 text-sm"><RefreshCw className="w-4 h-4" /> Actualiser</button>
        {liste && <span className="text-sm text-amber-700 font-semibold">{attente} en attente</span>}
        <button type="button" onClick={nouveau} title="Créer un ticket pour une personne venue sur place" className="ml-auto inline-flex items-center gap-1 rounded-full bg-sawali-blue px-3 py-1 text-sm font-semibold text-white"><Plus className="w-4 h-4" /> Nouveau Ticket</button>
        <label className="inline-flex items-center gap-1 text-sm">Guichet
          <input value={guichet} onChange={(e) => setGuichet(e.target.value)} maxLength={20} placeholder="1" aria-label="Guichet où les tickets sont appelés" className="w-24 rounded-lg border border-slate-300 px-2 py-1 text-sm" />
        </label>
      </div>
      {!liste ? <p className="mt-2 text-sm text-slate-500">Lecture en cours…</p> : liste.length === 0
        ? <p className="mt-2 text-sm text-slate-500">Aucun ticket sur cette période.</p> : (
        <div className="mt-2 overflow-x-auto"><table className="w-full text-sm">
          <thead className="bg-slate-50 text-slate-700"><tr>
            <ThTri cle="date" tri={tri} onTri={basculer}>Donné le</ThTri><ThTri cle="numero" tri={tri} onTri={basculer}>Ticket</ThTri>
            <ThTri cle="telephone" tri={tri} onTri={basculer}>Numéro WhatsApp</ThTri><ThTri cle="client" tri={tri} onTri={basculer}>Client lié</ThTri>
            <ThTri cle="canal" tri={tri} onTri={basculer}>Donné par</ThTri><ThTri cle="statut" tri={tri} onTri={basculer}>Statut</ThTri><th className="p-2 text-left">Action</th>
          </tr></thead>
          <tbody>{lignes.map((t) => (
            <tr key={t.id} onClick={() => setChoisi(t.id)} aria-selected={choisi === t.id} className={`border-t cursor-pointer hover:bg-sky-400/15 ${choisi === t.id ? "ligne-selectionnee" : ""}`} data-testid="ticket-ligne">
              <td className="p-2 whitespace-nowrap">{quand(t.donne_le)}</td>
              <td className="p-2 font-mono font-semibold text-sawali-blue whitespace-nowrap">{t.numero}</td>
              <td className="p-2 whitespace-nowrap">{t.telephone ? `+${t.telephone}` : "—"}</td>
              <td className="p-2">{t.client_lie || "—"}</td>
              <td className="p-2 whitespace-nowrap"><span className="inline-flex items-center gap-1">{t.canal === "appel" ? <><Phone className="h-3 w-3" /> Appel</> : t.canal === "guichet" ? <><Store className="h-3 w-3" /> Guichet</> : <><MessageCircle className="h-3 w-3" /> Message</>}</span></td>
              <td className="p-2"><span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${etat(t) === "termine" ? "bg-emerald-100 text-emerald-800" : etat(t) === "appele" ? "bg-sky-100 text-sky-800" : "bg-amber-100 text-amber-800"}`}
                title={t.rappele ? `Par ${t.rappele_par || "?"} le ${quand(t.rappele_le)}` : t.appele_le ? `Appelé par ${t.appele_par || "?"} le ${quand(t.appele_le)}` : ""}>
                {etat(t) === "termine" ? "✓ Terminé" : etat(t) === "appele" ? `📣 Appelé${t.guichet ? ` · guichet ${t.guichet}` : ""}` : "⏳ En attente"}</span></td>
              <td className="p-2 whitespace-nowrap">
                {!t.rappele && (
                  <button type="button" onClick={() => appeler(t, true)} title={t.appele_le ? "Appeler de nouveau (relance le signal sur les écrans)" : "Appeler ce ticket sur les écrans de file d'attente"}
                          className="mr-1 inline-flex items-center gap-1 rounded-full border border-sky-300 px-2 py-0.5 text-xs text-sky-800"><Megaphone className="w-3 h-3" /> {t.appele_le ? "Rappeler" : "Appeler"}</button>
                )}
                <button type="button" onClick={() => marquer(t, !t.rappele)} className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs ${t.rappele ? "border-slate-300 text-slate-700" : "border-emerald-300 text-emerald-800"}`}>
                  {t.rappele ? <><Undo2 className="w-3 h-3" /> En attente</> : <><Check className="w-3 h-3" /> Terminé</>}
                </button>
              </td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </section>
  );
}
