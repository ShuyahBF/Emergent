// ============================================================================
// Lot 547 — SUIVI D'UNE CONSIGNE : messages laissés par les contacts (demande du propriétaire, 12/12/2026).
// Affiché SOUS le tableau des consignes, pour la consigne SÉLECTIONNÉE : les messages laissés pendant cette consigne, du plus récent au plus ancien,
// avec le message, le numéro WhatsApp, l'identité du contact et l'état de l'inscription dans l'agenda Google.
// Accessible à l'administrateur et au superviseur (élément « Consignes » partagé). Le calendrier cible ne se règle que par l'administrateur.
// Backend : GET /admin/liluvine-messages-laisses?consigne_id=, PUT …/reglages, POST …/{id}/traite, POST …/{id}/agenda.
// ============================================================================
import React, { useCallback, useEffect, useState } from "react";
import { CalendarPlus, Check, RefreshCw, Save, Undo2 } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import ThTri from "@/components/ThTri";
import { useTri } from "@/lib/tri";

const ETAT_AGENDA = {
  ok: ["bg-emerald-100 text-emerald-800", "✓ inscrit dans l'agenda"],
  echec: ["bg-red-100 text-red-800", "✗ échec d'inscription"],
  en_attente: ["bg-amber-100 text-amber-800", "inscription en cours"],
  desactive: ["bg-slate-200 text-slate-700", "agenda désactivé"],
};
const quand = (iso) => (iso ? new Date(`${iso}Z`).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "");

export default function MessagesLaissesConsigne({ consigne }) {
  const [liste, setListe] = useState(null);
  const [reglages, setReglages] = useState({ agenda_actif: true, calendrier: "" });
  const [initial, setInitial] = useState("");
  const [peutRegler, setPeutRegler] = useState(false);
  const modifie = JSON.stringify(reglages) !== initial;

  const charger = useCallback(async (annonce = true) => {
    if (annonce) toast("Lecture des messages laissés en cours…");
    try {
      const r = await apiClient.get("/admin/liluvine-messages-laisses", { params: { consigne_id: consigne.id } });
      setListe(r.data.messages); setReglages(r.data.reglages); setInitial(JSON.stringify(r.data.reglages)); setPeutRegler(!!r.data.peut_regler);
      if (annonce) toast.success(`${r.data.messages.length} message(s) laissé(s) pour cette consigne, dont ${r.data.a_traiter} à traiter.`);
    } catch (e) { setListe([]); toast.error(e?.response?.data?.detail || "Lecture des messages laissés impossible"); }
  }, [consigne.id]);
  useEffect(() => { setListe(null); charger(false); }, [charger]);           // un nouveau clic sur une autre consigne recharge la liste

  const enregistrer = async () => {
    toast("Enregistrement de l'agenda en cours…");
    try { const r = await apiClient.put("/admin/liluvine-messages-laisses/reglages", reglages); setReglages(r.data.reglages); setInitial(JSON.stringify(r.data.reglages));
      toast.success(r.data.reglages.agenda_actif ? `Enregistré : les messages iront dans l'agenda ${r.data.reglages.calendrier}.` : "Enregistré : les messages ne seront plus inscrits dans un agenda."); }
    catch (e) { toast.error(e?.response?.data?.detail || "Enregistrement impossible"); }
  };
  const marquer = async (m, traite) => {
    toast(traite ? "Marquage « traité » en cours…" : "Remise « à traiter » en cours…");
    try { const r = await apiClient.post(`/admin/liluvine-messages-laisses/${m.id}/traite`, { traite }); setListe((l) => l.map((x) => (x.id === m.id ? r.data.message : x))); toast.success(traite ? "Message marqué traité." : "Message remis à traiter."); window.dispatchEvent(new Event("sawali:consignes-vu")); }
    catch (e) { toast.error(e?.response?.data?.detail || "Action impossible"); }
  };
  const agenda = async (m) => {
    toast("Inscription dans l'agenda en cours…");
    try { const r = await apiClient.post(`/admin/liluvine-messages-laisses/${m.id}/agenda`); setListe((l) => l.map((x) => (x.id === m.id ? { ...x, agenda: r.data.agenda } : x)));
      if (r.data.agenda.etat === "ok") toast.success(`Inscrit dans l'agenda ${r.data.agenda.calendrier}.`); else toast.error(r.data.agenda.erreur || "Inscription impossible"); }
    catch (e) { toast.error(e?.response?.data?.detail || "Inscription impossible"); }
  };

  // Plus récent d'abord (demande du propriétaire) ; tous les en-têtes restent triables (règle 19)
  const { lignes, tri, basculer } = useTri(liste || [], {
    date: (m) => m.cree_le, contact: (m) => m.nom || "", numero: (m) => `${m.telephone || ""} ${m.client_lie || ""}`, message: (m) => m.message || "",
    agenda: (m) => m.agenda?.etat || "", statut: (m) => (m.statut === "traite" ? "traité" : "à traiter"),
  }, { cle: "date", sens: "desc" });
  const aTraiter = (liste || []).filter((m) => m.statut !== "traite").length;

  return (
    <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-3" data-testid="messages-laisses">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-bold">📩 Messages laissés pour cette consigne</h2>
        {liste && <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${aTraiter ? "bg-red-100 text-red-800" : "bg-emerald-100 text-emerald-800"}`}>{aTraiter} à traiter</span>}
        <button type="button" onClick={() => charger(true)} data-testid="messages-laisses-actualiser" className="ml-auto inline-flex items-center gap-1 rounded-full border border-slate-300 px-3 py-1 text-sm"><RefreshCw className="w-4 h-4" /> Actualiser</button>
      </div>
      <p className="text-xs text-slate-600">Consigne sélectionnée : « {consigne.resume || consigne.instruction} ». Quand un contact écrit après avoir reçu son texte, son message est listé ici (le plus récent en premier) et inscrit dans l'agenda Google à l'heure de reprise.</p>

      <div className="flex flex-wrap items-end gap-3 rounded-lg bg-slate-50 p-2" data-testid="messages-laisses-reglages">
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={reglages.agenda_actif} disabled={!peutRegler} onChange={(e) => setReglages((r) => ({ ...r, agenda_actif: e.target.checked }))} /> Inscrire dans un agenda Google</label>
        <label className="block text-sm font-semibold">Agenda (adresse Google)
          <input value={reglages.calendrier} disabled={!peutRegler || !reglages.agenda_actif} onChange={(e) => setReglages((r) => ({ ...r, calendrier: e.target.value }))} placeholder="sup.alphasofti@gmail.com" data-testid="messages-laisses-calendrier" className="mt-1 block w-72 rounded-lg border border-slate-300 p-2 text-sm font-normal disabled:opacity-60" />
        </label>
        {peutRegler
          ? <><button type="button" onClick={enregistrer} disabled={!modifie} data-testid="messages-laisses-enregistrer" className="inline-flex items-center gap-1 rounded-full bg-emerald-700 px-3 py-1 text-sm font-semibold text-white disabled:opacity-50"><Save className="w-4 h-4" /> Enregistrer</button>
              {modifie && <span className="text-xs text-amber-700">modifié, non enregistré</span>}</>
          : <span className="text-xs text-slate-500">Le calendrier se règle par l'administrateur.</span>}
      </div>

      {liste === null ? <p className="text-sm text-slate-500">Chargement…</p> : (
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead><tr className="text-left text-slate-600">
              <ThTri cle="date" tri={tri} onTri={basculer}>Date et heure</ThTri><ThTri cle="message" tri={tri} onTri={basculer}>Message laissé</ThTri>
              <ThTri cle="numero" tri={tri} onTri={basculer}>Numéro WhatsApp</ThTri><ThTri cle="contact" tri={tri} onTri={basculer}>Contact</ThTri>
              <ThTri cle="agenda" tri={tri} onTri={basculer}>Agenda</ThTri><ThTri cle="statut" tri={tri} onTri={basculer}>Statut</ThTri><th className="p-2">Actions</th>
            </tr></thead>
            <tbody>
              {lignes.map((m) => {
                const [classe, libelle] = ETAT_AGENDA[m.agenda?.etat] || ETAT_AGENDA.en_attente;
                return (
                  <tr key={m.id} className="border-t align-top hover:bg-sky-400/15" data-testid="message-laisse">
                    <td className="p-2 whitespace-nowrap text-slate-600">{quand(m.cree_le)}</td>
                    <td className="p-2 max-w-md whitespace-pre-wrap">{m.message}</td>
                    <td className="p-2 whitespace-nowrap font-semibold text-sky-800">{m.telephone ? `+${m.telephone}` : "—"}
                      {m.client_lie && <span className="block text-[11px] font-semibold text-emerald-700" title="Client lié à ce contact" data-testid="message-client-lie">🏢 {m.client_lie}</span>}</td>
                    <td className="p-2">{m.nom || "—"}</td>
                    <td className="p-2"><span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${classe}`} title={m.agenda?.erreur || m.agenda?.calendrier || ""}>{libelle}</span></td>
                    <td className="p-2"><span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${m.statut === "traite" ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"}`}>{m.statut === "traite" ? "✓ traité" : "à traiter"}</span></td>
                    <td className="p-2"><div className="flex gap-2">
                      {m.statut === "traite"
                        ? <button type="button" onClick={() => marquer(m, false)} title="Remettre à traiter" aria-label="Remettre à traiter" className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-slate-300 text-slate-700"><Undo2 className="w-4 h-4" /></button>
                        : <button type="button" onClick={() => marquer(m, true)} title="Marquer traité (message remis)" aria-label="Marquer traité" data-testid="message-laisse-traite" className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-emerald-700 text-white"><Check className="w-4 h-4" /></button>}
                      {m.agenda?.etat !== "ok" && m.agenda?.etat !== "desactive" && <button type="button" onClick={() => agenda(m)} title="Inscrire dans l'agenda" aria-label="Inscrire dans l'agenda" className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-sky-700 text-white"><CalendarPlus className="w-4 h-4" /></button>}
                    </div></td>
                  </tr>);
              })}
              {lignes.length === 0 && <tr><td colSpan={7} className="p-2 text-slate-500">Aucun message laissé pour cette consigne.</td></tr>}
            </tbody>
          </table>
        </div>)}
    </section>
  );
}
