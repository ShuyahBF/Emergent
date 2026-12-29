import OptionsNotifWa from "@/components/OptionsNotifWa";   // Lot 453 : notifications WhatsApp désactivables
import React, { useEffect, useMemo, useRef, useState } from "react";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/contexts/AuthContext";
import { Plus, X, RefreshCw, Trash2, Wrench, Mic, MicOff, Square, Play, Pause, Building2, FileText, Printer, Pencil, ReceiptText, Download, Unlock, Lock, AlertTriangle, ChevronDown, ChevronUp, CalendarClock, CheckCircle2, Banknote } from "lucide-react";
import { toast } from "sonner";
import { saisieMajuscules } from "@/lib/saisieMajuscules";
import ChampClientRecherche from "@/components/ChampClientRecherche";
// Lot 668 (règle 19) : toutes les colonnes triables ; la page s'ouvre triée par date/heure décroissante
import ThTri from "@/components/ThTri";
import { useTri } from "@/lib/tri";
import { ACCES_FACTURES, TRI_INITIAL_INTERVENTIONS, accesInterventions } from "@/lib/triInterventions";

import { RefreshCw as Ico15RefreshCw, X as Ico15X } from "lucide-react";
const ELEVATED = new Set(["Moderation", "Administrateur", "Superviseur"]);
const ADMIN_LEVEL = new Set(["Administrateur", "Superviseur"]);
function isElevated(user) {
  if (!user) return false;
  if (user.role === "admin" || user.role === "superviseur") return true;
  return ELEVATED.has(user.tracked_role);
}
function canDelete(user) {
  if (!user) return false;
  if (user.role === "admin" || user.role === "superviseur") return true;
  return ADMIN_LEVEL.has(user.tracked_role);
}

const STATUSES = [
  { value: "planned", label: "Planifiée", color: "bg-sky-100 text-sky-700" },
  { value: "in_progress", label: "En cours", color: "bg-amber-100 text-amber-700" },
  { value: "completed", label: "Terminée", color: "bg-emerald-100 text-emerald-700" },
  { value: "cancelled", label: "Annulée", color: "bg-slate-100 text-slate-600" },
];

export default function ClientInterventions() {
  const { user } = useAuth();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [clients, setClients] = useState([]);
  // Rapporteur — registre de contacts (Centre de Messagerie) du client connecté.
  const [contacts, setContacts] = useState([]);
  // Iter34y — Filtre par client lié (en-tête de colonne)
  const [clientFilter, setClientFilter] = useState("all");
  // Iter43-fix — Filtre temporel + taux horaire + bouton Imprimer
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [hourlyRate, setHourlyRate] = useState(15000);
  const [printing, setPrinting] = useState(false);
  // Iter43-fix4 — Facturation des interventions
  const [selected, setSelected] = useState(() => new Set());
  const [generating, setGenerating] = useState(false);
  const [editing, setEditing] = useState(null);
  const [unlockBusy, setUnlockBusy] = useState(null);
  // Iter43-fix6 — Liste des factures émises + suivi paiement
  const [invoices, setInvoices] = useState([]);
  const [showInvoices, setShowInvoices] = useState(false);
  const [invoicesLoading, setInvoicesLoading] = useState(false);
  const [editingInvoice, setEditingInvoice] = useState(null);

  const load = async () => {
    setLoading(true);
    try {
      const [r, rRate] = await Promise.all([
        apiClient.get("/me/interventions"),
        apiClient.get("/me/interventions/hourly-rate").catch(() => ({ data: { hourly_rate_xof: 15000 } })),
      ]);
      setItems(r.data || []);
      setHourlyRate(rRate.data?.hourly_rate_xof || 15000);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Erreur de chargement");
    } finally { setLoading(false); }
  };
  const loadClients = async () => {
    try {
      const r = await apiClient.get("/me/clients");
      setClients(r.data || []);
    } catch { /* noop */ }
  };
  const loadContacts = async () => {
    try {
      const r = await apiClient.get("/me/contacts");
      setContacts(r.data || []);
    } catch { /* noop */ }
  };
  // Iter43-fix6 — Charge les factures émises (admin/sup voient tout, tenant voit les siennes)
  const loadInvoices = async () => {
    setInvoicesLoading(true);
    try {
      const r = await apiClient.get("/me/invoices/from-interventions", { params: { limit: 500 } });
      setInvoices(r.data || []);
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Erreur chargement factures");
    } finally { setInvoicesLoading(false); }
  };
  useEffect(() => { load(); loadClients(); loadContacts(); }, []);

  const clientLabel = (cid) => {
    const c = clients.find((x) => x.id === cid);
    return c ? (c.company || c.full_name || c.id?.slice(0, 8)) : "—";
  };

  const filtered = useMemo(() => {
    return items.filter((i) => {
      // Filtre client
      if (clientFilter !== "all" && i.client_id !== clientFilter) return false;
      // Filtre statut
      if (statusFilter !== "all" && i.status !== statusFilter) return false;
      // Filtre dates
      const d = (i.intervention_date || "").slice(0, 10);
      if (fromDate && d < fromDate) return false;
      if (toDate && d > toDate) return false;
      return true;
    });
  }, [items, clientFilter, statusFilter, fromDate, toDate]);

  // Lot 668 — tri des lignes AFFICHÉES (après les filtres) : un clic sur un en-tête = croissant, puis décroissant, puis ordre d'origine.
  // À l'ouverture : date/heure décroissante (la plus récente en haut). On trie sur le texte affiché (nom du client, libellé du statut).
  const accesTri = accesInterventions(clientLabel, (s) => (STATUSES.find((x) => x.value === s) || { label: s }).label);
  const { lignes: triees, tri, basculer } = useTri(filtered, accesTri, TRI_INITIAL_INTERVENTIONS);

  // Iter43-fix — Totaux affichés pour le set filtré
  const totals = useMemo(() => {
    const dur = filtered.reduce((acc, i) => acc + (Number(i.duration_hours) || 0), 0);
    return { hours: dur, cost: Math.round(dur * (Number(hourlyRate) || 0)) };
  }, [filtered, hourlyRate]);

  const formatXof = (n) => (Number(n) || 0).toLocaleString("fr-FR").replaceAll(",", " ");

  // Iter43-fix — Admin/Sup uniquement : voient les coûts + peuvent imprimer
  // Iter43-fix4 — Admin/Sup uniquement : voient les coûts + peuvent imprimer
  // Iter43-fix8 — Élargi aux tracked-users ayant le rôle "Administrateur" ou
  // "Superviseur" côté tenant (canDelete couvre ce cas) afin qu'ils puissent
  // également éditer/facturer les interventions de leur organisation.
  const isAdminOrSup = user?.role === "admin" || user?.role === "superviseur" || ADMIN_LEVEL.has(user?.tracked_role);

  const printPdf = async () => {
    setPrinting(true);
    try {
      const params = {};
      if (fromDate) params.from = fromDate;
      if (toDate) params.to = toDate;
      if (clientFilter !== "all") params.client_id = clientFilter;
      if (statusFilter !== "all") params.status = statusFilter;
      const r = await apiClient.get("/me/interventions/pdf", { params, responseType: "blob" });
      const blobUrl = URL.createObjectURL(r.data);
      const w = window.open(blobUrl, "_blank", "noopener");
      if (w) setTimeout(() => URL.revokeObjectURL(blobUrl), 8000);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Impossible d'imprimer");
    } finally { setPrinting(false); }
  };

  // Iter43-fix4 — Sélection multi + génération facture(s) groupées par tenant
  const toggleSelect = (id) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };
  const selectableIds = useMemo(() => filtered.filter((i) => !i.invoiced).map((i) => i.id), [filtered]);
  const allSelected = selectableIds.length > 0 && selectableIds.every((id) => selected.has(id));
  const toggleSelectAll = () => {
    setSelected((prev) => {
      if (allSelected) return new Set();
      return new Set(selectableIds);
    });
  };
  const selectedCount = selected.size;

  const downloadInvoicePdf = async (invoice) => {
    try {
      const r = await apiClient.get(`/me/invoices/from-interventions/${invoice.id}/pdf`, { responseType: "blob" });
      const blobUrl = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = `${invoice.invoice_number || "facture"}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(blobUrl), 8000);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Impossible de télécharger la facture");
    }
  };

  const downloadInvoiceByIdNumber = async (intervention) => {
    if (!intervention?.invoice_id) return;
    await downloadInvoicePdf({ id: intervention.invoice_id, invoice_number: intervention.invoice_number });
  };

  const generateInvoices = async () => {
    if (selected.size === 0) { toast.error("Sélectionnez au moins une intervention"); return; }
    const ids = Array.from(selected);
    if (!window.confirm(`Générer la/les facture(s) pour ${ids.length} intervention(s) ?\n\nLes interventions seront verrouillées (grisées) et regroupées par client.`)) return;
    setGenerating(true);
    try {
      const r = await apiClient.post("/me/invoices/from-interventions", { intervention_ids: ids });
      const newInvoices = r.data?.invoices || [];
      toast.success(`${newInvoices.length} facture(s) générée(s) — téléchargement…`);
      // Télécharge automatiquement chaque facture
      for (const inv of newInvoices) {
        await downloadInvoicePdf(inv);
      }
      setSelected(new Set());
      await load();
      await loadInvoices();
      setShowInvoices(true);
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Erreur génération facture");
    } finally { setGenerating(false); }
  };

  const unlockIntervention = async (i) => {
    if (!window.confirm(`Déverrouiller l'intervention « ${i.title} » ?\n\nNB : la facture ${i.invoice_number || ""} reste valide ; déverrouillez uniquement pour corriger une erreur.`)) return;
    setUnlockBusy(i.id);
    try {
      await apiClient.post(`/admin/interventions/${i.id}/unlock-invoice`);
      toast.success("Intervention déverrouillée");
      await load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Erreur déverrouillage");
    } finally { setUnlockBusy(null); }
  };

  const distinctClientIds = useMemo(() => {
    const set = new Set();
    items.forEach((i) => i.client_id && set.add(i.client_id));
    return Array.from(set);
  }, [items]);

  const del = async (id) => {
    if (!window.confirm("Supprimer cette intervention ?")) return;
    try {
      await apiClient.delete(`/me/interventions/${id}`);
      toast.success("Intervention supprimée");
      await load();
    } catch (err) { toast.error(err?.response?.data?.detail || "Erreur"); }
  };

  const elevated = isElevated(user);
  const deletable = canDelete(user);

  return (
    <div className="space-y-6" data-testid="client-interventions-page">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <h1 className="text-2xl font-display font-bold">Historique de nos interventions</h1>
          <p className="text-sm text-slate-500">Détail de toutes les interventions réalisées — filtrez par client, statut ou période.</p>
          {isAdminOrSup && (
            <p className="text-[11px] text-slate-500 mt-1">
              Taux horaire appliqué : <strong className="text-slate-700">{formatXof(hourlyRate)} XOF/h</strong>
            </p>
          )}
        </div>
        <div className="flex gap-2 flex-wrap">
          <button onClick={load} disabled={loading} className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 px-3 py-2 text-sm disabled:opacity-60" data-testid="interventions-refresh">
            <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} /> Actualiser
          </button>
          {isAdminOrSup && (
            <button onClick={printPdf} disabled={printing || loading}
                    className="inline-flex items-center gap-2 rounded-lg bg-slate-800 hover:bg-slate-900 text-white px-3 py-2 text-sm disabled:opacity-60"
                    data-testid="interventions-print-btn"
                    title="Génère un PDF avec colonne Coût et total cumulé">
              <Printer className={`h-4 w-4 ${printing ? "animate-pulse" : ""}`} />
              {printing ? "Génération…" : "Imprimer (PDF)"}
            </button>
          )}
          {isAdminOrSup && (
            <button onClick={generateInvoices} disabled={generating || selectedCount === 0}
                    className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white px-3 py-2 text-sm disabled:opacity-50"
                    data-testid="interventions-invoice-btn"
                    title="Génère une facture par client à partir des interventions sélectionnées">
              <ReceiptText className={`h-4 w-4 ${generating ? "animate-pulse" : ""}`} />
              {generating ? "Génération…" : `Générer facture(s)${selectedCount > 0 ? ` (${selectedCount})` : ""}`}
            </button>
          )}
          {elevated && (
            <button onClick={() => setShowCreate(true)} className="inline-flex items-center gap-2 rounded-lg bg-sawali-blue text-white px-4 py-2 text-sm hover:bg-sawali-blue-light" data-testid="interventions-create-btn">
              <Plus className="h-4 w-4" /> Nouvelle intervention
            </button>
          )}
        </div>
      </div>

      {/* Iter43-fix — Filtres période + statut */}
      <div className="flex items-end flex-wrap gap-3 rounded-xl bg-slate-50 ring-1 ring-slate-200 p-3" data-testid="interventions-filters">
        <label className="text-xs">
          <span className="block text-slate-600 mb-1">Du</span>
          <input type="date" value={fromDate} onChange={(e) => setFromDate(e.target.value)}
                 className="rounded border border-slate-300 px-2 py-1.5 text-sm bg-white"
                 data-testid="interventions-filter-from" />
        </label>
        <label className="text-xs">
          <span className="block text-slate-600 mb-1">Au</span>
          <input type="date" value={toDate} onChange={(e) => setToDate(e.target.value)}
                 className="rounded border border-slate-300 px-2 py-1.5 text-sm bg-white"
                 data-testid="interventions-filter-to" />
        </label>
        <label className="text-xs">
          <span className="block text-slate-600 mb-1">Statut</span>
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}
                  className="rounded border border-slate-300 px-2 py-1.5 text-sm bg-white"
                  data-testid="interventions-filter-status">
            <option value="all">Tous</option>
            {STATUSES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
        </label>
        {(fromDate || toDate || statusFilter !== "all" || clientFilter !== "all") && (
          <button onClick={() => { setFromDate(""); setToDate(""); setStatusFilter("all"); setClientFilter("all"); }}
                  className="text-xs px-2 py-1.5 rounded ring-1 ring-slate-300 bg-white hover:bg-slate-100"
                  data-testid="interventions-filter-reset">
            <Ico15RefreshCw className="inline-block h-4 w-4 shrink-0 mr-1" aria-hidden="true" />Réinitialiser</button>
        )}
        <div className="ml-auto text-xs text-slate-700">
          <span className="text-slate-500">Total affiché :</span>{" "}
          <strong className="text-slate-900" data-testid="interventions-total-count">{filtered.length}</strong> intervention(s) ·{" "}
          <strong className="text-slate-900" data-testid="interventions-total-hours">{totals.hours.toFixed(2)} h</strong>
          {isAdminOrSup && (
            <> · <strong className="text-emerald-700" data-testid="interventions-total-cost">{formatXof(totals.cost)} XOF</strong></>
          )}
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white overflow-x-auto">
        <table className="w-full text-sm min-w-[960px]">
          <thead className="bg-slate-50 text-xs uppercase text-slate-600">
            <tr>
              {isAdminOrSup && (
                <th className="px-3 py-3 w-10">
                  <input type="checkbox" checked={allSelected} onChange={toggleSelectAll}
                         className="h-4 w-4 rounded border-slate-300 cursor-pointer"
                         data-testid="interventions-select-all"
                         title={allSelected ? "Tout désélectionner" : "Tout sélectionner (non-facturées)"} />
                </th>
              )}
              <ThTri cle="reference" tri={tri} onTri={basculer} className="text-left px-4 py-3" classeBouton="uppercase">Référence</ThTri>
              <ThTri cle="titre" tri={tri} onTri={basculer} className="text-left px-4 py-3" classeBouton="uppercase">Titre</ThTri>
              {/* « Client lié » : le bouton trie, la liste à côté filtre (elle ne déclenche pas le tri) */}
              <ThTri cle="client" tri={tri} onTri={basculer} className="text-left px-4 py-3 whitespace-nowrap" classeBouton="uppercase" apres={
                  <select
                    value={clientFilter}
                    onChange={(e) => setClientFilter(e.target.value)}
                    className="ml-2 rounded border border-slate-300 px-1.5 py-0.5 text-[10px] font-normal normal-case bg-white"
                    data-testid="interventions-filter-client"
                    title="Filtrer par Client lié"
                  >
                    <option value="all">Tous ({items.length})</option>
                    {distinctClientIds.map((cid) => (
                      <option key={cid} value={cid}>{clientLabel(cid)} ({items.filter((i) => i.client_id === cid).length})</option>
                    ))}
                  </select>
              }>
                <Building2 className="h-3 w-3" /> Client lié
              </ThTri>
              <ThTri cle="date" tri={tri} onTri={basculer} className="text-left px-4 py-3" classeBouton="uppercase">Date</ThTri>
              <ThTri cle="rapporteur" tri={tri} onTri={basculer} className="text-left px-4 py-3" classeBouton="uppercase">Rapporteur</ThTri>
              <ThTri cle="technicien" tri={tri} onTri={basculer} className="text-left px-4 py-3" classeBouton="uppercase">Technicien</ThTri>
              <ThTri cle="duree" tri={tri} onTri={basculer} droite className="px-4 py-3 whitespace-nowrap" classeBouton="uppercase"><span data-testid="interventions-col-duration">Durée (h)</span></ThTri>
              <ThTri cle="statut" tri={tri} onTri={basculer} className="text-left px-4 py-3" classeBouton="uppercase">Statut</ThTri>
              <ThTri cle="facture" tri={tri} onTri={basculer} className="text-left px-4 py-3 whitespace-nowrap" classeBouton="uppercase">N° Facture</ThTri>
              {/* « Note vocale » (lecteur audio) et « Actions » n'ont pas de valeur comparable : non triables */}
              <th className="text-left px-4 py-3">Note vocale</th>
              {(deletable || isAdminOrSup) && <th className="text-right px-4 py-3">Actions</th>}
            </tr>
          </thead>
          <tbody>
            {loading && <tr><td colSpan={12} className="px-4 py-10 text-center text-slate-500">Chargement…</td></tr>}
            {!loading && filtered.length === 0 && (
              <tr><td colSpan={12} className="px-4 py-10 text-center text-slate-500">{clientFilter === "all" && !fromDate && !toDate && statusFilter === "all" ? "Aucune intervention enregistrée." : "Aucune intervention pour ces critères."}</td></tr>
            )}
            {triees.map((i) => {
              const status = STATUSES.find((s) => s.value === i.status) || { label: i.status, color: "bg-slate-100 text-slate-700" };
              const dh = Number(i.duration_hours) || 0;
              const invoiced = !!i.invoiced;
              const isChecked = selected.has(i.id);
              return (
                <tr key={i.id}
                    className={`border-t border-slate-100 ${invoiced ? "bg-slate-50 text-slate-400" : "hover:bg-sky-50/60"}`}
                    data-testid={`intervention-row-${i.id}`}>
                  {isAdminOrSup && (
                    <td className="px-3 py-3 w-10">
                      <input type="checkbox" checked={isChecked} onChange={() => toggleSelect(i.id)}
                             disabled={invoiced}
                             className="h-4 w-4 rounded border-slate-300 cursor-pointer disabled:cursor-not-allowed"
                             data-testid={`intervention-select-${i.id}`}
                             title={invoiced ? "Déjà facturée — déverrouillez d'abord" : "Sélectionner"} />
                    </td>
                  )}
                  <td className="px-4 py-3 text-xs font-mono text-slate-500">{i.intervention_number || "—"}</td>
                  <td className={`px-4 py-3 font-medium ${invoiced ? "" : "text-slate-800"}`}>
                    {i.title}
                    {i.description && <p className="text-xs text-slate-500 font-normal mt-0.5 line-clamp-1">{i.description}</p>}
                    {/* Lot 54 — intervention issue d'un ticket : début (création) et fin (clôture), lien vers le ticket */}
                    {i.source_ticket_id && (
                      <p className="text-[11px] text-slate-500 font-normal mt-0.5" data-testid={`intervention-ticket-${i.id}`}>
                        {i.date_heure_debut && <>Du {new Date(i.date_heure_debut).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })} </>}
                        {i.date_heure_fin && <>au {new Date(i.date_heure_fin).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })} · </>}
                        <a href={i.ticket_url || `/portal/tickets?numero=${encodeURIComponent(i.source_ticket_number || "")}`}
                           className="text-sawali-blue underline">Ticket {i.source_ticket_number || ""}</a>
                      </p>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs">
                    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 ring-1 ${invoiced ? "bg-slate-100 text-slate-500 ring-slate-200" : "bg-emerald-50 text-emerald-700 ring-emerald-200"}`}
                          data-testid={`intervention-client-${i.id}`}>
                      <Building2 className="h-3 w-3" /> {clientLabel(i.client_id)}
                    </span>
                  </td>
                  <td className="px-4 py-3">{i.intervention_date && new Date(i.intervention_date).toLocaleDateString("fr-FR")}</td>
                  <td className="px-4 py-3">{i.reporter_name || "-"}</td>
                  <td className="px-4 py-3">{i.technician || "-"}</td>
                  <td className="px-4 py-3 text-right font-mono text-xs" data-testid={`intervention-duration-${i.id}`}>
                    {dh > 0 ? dh.toFixed(2) : "—"}
                  </td>
                  <td className="px-4 py-3"><span className={`text-xs px-2 py-1 rounded ${status.color}`}>{status.label}</span></td>
                  <td className="px-4 py-3">
                    {invoiced ? (
                      <button type="button" onClick={() => downloadInvoiceByIdNumber(i)}
                              className="inline-flex items-center gap-1 text-[11px] font-mono px-2 py-1 rounded ring-1 ring-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100"
                              data-testid={`intervention-invoice-link-${i.id}`}
                              title="Télécharger la facture (PDF)">
                        <Lock className="h-3 w-3" />
                        {i.invoice_number || "—"}
                        <Download className="h-3 w-3" />
                      </button>
                    ) : (
                      <span className="text-[10px] text-slate-400">—</span>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    {i.voice_note_url ? (
                      <div className="space-y-1">
                        <audio controls src={i.voice_note_url} className="h-8 max-w-[180px]" data-testid={`intervention-audio-${i.id}`} />
                        {i.voice_note_transcript && (
                          <p className="text-[10px] text-slate-600 italic line-clamp-2 max-w-[220px]" title={i.voice_note_transcript} data-testid={`intervention-transcript-${i.id}`}>
                            « {i.voice_note_transcript} »
                          </p>
                        )}
                      </div>
                    ) : <span className="text-[10px] text-slate-400">—</span>}
                  </td>
                  {(deletable || isAdminOrSup) && (
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-2 justify-end flex-wrap">
                        {isAdminOrSup && !invoiced && (
                          <button onClick={() => setEditing(i)}
                                  className="inline-flex items-center gap-1 text-xs text-sky-700 hover:underline"
                                  data-testid={`intervention-edit-${i.id}`}
                                  title="Modifier (tenant / durée / etc.)">
                            <Pencil className="h-3.5 w-3.5" /> Modifier
                          </button>
                        )}
                        {isAdminOrSup && invoiced && (
                          <button onClick={() => unlockIntervention(i)}
                                  disabled={unlockBusy === i.id}
                                  className="inline-flex items-center gap-1 text-xs text-amber-700 hover:underline disabled:opacity-50"
                                  data-testid={`intervention-unlock-${i.id}`}
                                  title="Déverrouille l'intervention (la facture reste valide)">
                            <Unlock className="h-3.5 w-3.5" /> {unlockBusy === i.id ? "…" : "Déverrouiller"}
                          </button>
                        )}
                        {deletable && !invoiced && (
                          <button onClick={() => del(i.id)} className="inline-flex items-center gap-1 text-xs text-rose-600 hover:underline" data-testid={`intervention-delete-${i.id}`}>
                            <Trash2 className="h-3.5 w-3.5" /> Supprimer
                          </button>
                        )}
                      </div>
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {showCreate && (
        <CreateInterventionModal
          user={user}
          clients={clients}
          contacts={contacts}
          onContactCreated={loadContacts}
          onClose={() => setShowCreate(false)}
          onCreated={() => { setShowCreate(false); load(); }}
        />
      )}

      {/* Iter43-fix6 — Section repliable : Factures émises + suivi paiement */}
      {isAdminOrSup && (
        <InvoicesPanel
          open={showInvoices}
          onToggle={() => {
            const next = !showInvoices;
            setShowInvoices(next);
            if (next && invoices.length === 0) loadInvoices();
          }}
          invoices={invoices}
          loading={invoicesLoading}
          onRefresh={loadInvoices}
          onEdit={(inv) => setEditingInvoice(inv)}
          onDownload={downloadInvoicePdf}
        />
      )}

      {editingInvoice && (
        <EditInvoicePaymentModal
          invoice={editingInvoice}
          onClose={() => setEditingInvoice(null)}
          onSaved={() => { setEditingInvoice(null); loadInvoices(); }}
        />
      )}

      {editing && (
        <EditInterventionModal
          intervention={editing}
          clients={clients}
          contacts={contacts}
          onContactCreated={loadContacts}
          onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); load(); }}
        />
      )}
    </div>
  );
}

// ============================================================
// Iter34y — Create intervention modal with Client picker + voice note
// ============================================================
const CreateInterventionModal = ({ user, clients, contacts, onContactCreated, onClose, onCreated }) => {
  const [form, setForm] = useState({
    title: "",
    description: "",
    intervention_date: new Date().toISOString().slice(0, 10),
    technician: "",
    status: "completed",
    duration_hours: "",
    date_heure_debut: "",
    date_heure_fin: "",
    client_id: user?.client_id || user?.parent_client_id || user?.id || "",
    voice_note_url: "",
    voice_note_transcript: "",
    reporter_name: "",
    reporter_contact_id: null,
    notifier_contact: true,          // lot 453
    notifier_responsable: true,
  });
  const [saving, setSaving] = useState(false);

  const submit = async () => {
    if (!form.client_id) { toast.error("Client lié requis"); return; }
    if (!form.title.trim()) { toast.error("Le titre est requis"); return; }
    if (!form.intervention_date) { toast.error("Date requise"); return; }
    if (!form.reporter_name.trim()) { toast.error("Rapporteur requis"); return; }
    setSaving(true);
    try {
      const payload = {
        client_id: form.client_id,
        title: form.title.trim(),
        description: form.description || null,
        status: form.status,
        intervention_date: new Date(form.intervention_date).toISOString(),
        technician: form.technician || null,
        duration_hours: form.duration_hours ? Number(form.duration_hours) : null,
        date_heure_debut: form.date_heure_debut || null,
        date_heure_fin: form.date_heure_fin || null,
        attachments: [],
        voice_note_url: form.voice_note_url || null,
        voice_note_transcript: form.voice_note_transcript || null,
        reporter_name: form.reporter_name.trim(),
        reporter_contact_id: form.reporter_contact_id || null,
        notifier_contact: form.notifier_contact !== false,          // lot 453
        notifier_responsable: form.notifier_responsable !== false,
      };
      await apiClient.post("/me/interventions", payload);
      toast.success("Intervention créée");
      onCreated();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Erreur lors de la création");
    } finally { setSaving(false); }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40" onClick={(e) => e.target === e.currentTarget && onClose()} data-testid="intervention-create-modal">
      <div className="w-full max-w-lg rounded-2xl bg-white shadow-2xl p-6 space-y-4 max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-display font-bold inline-flex items-center gap-2">
            <Wrench className="h-5 w-5 text-sawali-blue" /> Nouvelle intervention
          </h2>
          <button onClick={onClose} className="text-slate-500 hover:text-slate-900" data-testid="intervention-create-close"><X className="h-4 w-4" /></button>
        </div>
        <div>
          <label className="block text-xs font-semibold mb-1 inline-flex items-center gap-1">
            <Building2 className="h-3 w-3 text-sawali-blue" /> Client lié *
          </label>
          <ChampClientRecherche clients={clients} valeur={form.client_id} testId="intervention-field-client"
            libelle={(c) => `${c.company || c.full_name || c.name || "(sans nom)"}${c.client_code ? ` · ${c.client_code}` : ""}`}
            onChoisir={(id) => setForm({ ...form, client_id: id, reporter_name: "", reporter_contact_id: null })} />
        </div>

        <ReporterField
          contacts={contacts}
          companyLabel={clients.find((c) => c.id === form.client_id)?.company || clients.find((c) => c.id === form.client_id)?.full_name}
          clientId={form.client_id}
          name={form.reporter_name}
          onChange={(name, contactId) => setForm({ ...form, reporter_name: name, reporter_contact_id: contactId })}
          onContactCreated={onContactCreated}
        />
        <OptionsNotifWa contact={form.notifier_contact} responsable={form.notifier_responsable} onChange={(v) => setForm({ ...form, ...v })} />

        <div>
          <label className="block text-xs font-semibold mb-1">Titre *</label>
          <input value={form.title} onChange={(e) => saisieMajuscules(e, (v) => setForm({ ...form, title: v }))} placeholder="MISE À JOUR DU LOGICIEL COMPTABLE" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" data-testid="intervention-field-title" />
        </div>
        <div>
          <label className="block text-xs font-semibold mb-1">Description</label>
          <textarea value={form.description} onChange={(e) => saisieMajuscules(e, (v) => setForm({ ...form, description: v }))} rows={3} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" data-testid="intervention-field-description" />
        </div>
        <div className="grid sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-semibold mb-1">Date *</label>
            <input type="date" value={form.intervention_date} onChange={(e) => setForm({ ...form, intervention_date: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" data-testid="intervention-field-date" />
          </div>
          <div>
            <label className="block text-xs font-semibold mb-1">Statut</label>
            <select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" data-testid="intervention-field-status">
              {STATUSES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold mb-1">Technicien</label>
            <input value={form.technician} onChange={(e) => saisieMajuscules(e, (v) => setForm({ ...form, technician: v }))} placeholder="NOM DU TECHNICIEN" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" data-testid="intervention-field-technician" />
          </div>
          <DurationField value={form.duration_hours} onChange={(v) => setForm((f) => ({ ...f, duration_hours: v }))}
                         debut={form.date_heure_debut} fin={form.date_heure_fin}
                         onPlage={(d, f2) => setForm((f) => (f.date_heure_debut === d && f.date_heure_fin === f2 ? f : { ...f, date_heure_debut: d, date_heure_fin: f2 }))} />
        </div>

        <VoiceNoteRecorder
          value={form.voice_note_url}
          transcript={form.voice_note_transcript}
          onChange={(url) => setForm((f) => ({ ...f, voice_note_url: url }))}
          onTranscriptChange={(t) => setForm((f) => ({ ...f, voice_note_transcript: t }))}
        />

        <div className="flex justify-end gap-2 pt-2">
          <button onClick={onClose} className="text-sm rounded-lg bg-slate-100 hover:bg-slate-200 px-4 py-2"><Ico15X className="inline-block h-4 w-4 shrink-0 mr-1" aria-hidden="true" />Annuler</button>
          <button onClick={submit} disabled={saving} className="text-sm rounded-lg bg-sawali-blue hover:bg-sawali-blue-light text-white px-4 py-2 disabled:opacity-50" data-testid="intervention-create-save">
            {saving ? "Création…" : "Créer"}
          </button>
        </div>
      </div>
    </div>
  );
};

// ============================================================
// Iter34y — Voice note recorder (MediaRecorder → /me/upload-audio)
// Returns the absolute URL of the stored audio in onChange.
// Iter34z — Adds optional automatic transcription via /transcribe so the
// user sees the spoken text right under the audio player. The transcript
// is stored in the parent form state via onTranscriptChange.
// ============================================================
function VoiceNoteRecorder({ value, transcript, onChange, onTranscriptChange }) {
  const [recording, setRecording] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const mediaRef = useRef(null);
  const chunksRef = useRef([]);
  const lastBlobRef = useRef(null);

  const transcribe = async (blob) => {
    if (!blob) return;
    setTranscribing(true);
    try {
      const fd = new FormData();
      const mime = (blob.type || "audio/webm").split(";")[0];
      const ext = mime.split("/")[1] || "webm";
      fd.append("file", blob, `intervention-${Date.now()}.${ext}`);
      fd.append("language", "fr");
      const r = await apiClient.post("/transcribe", fd, { headers: { "Content-Type": "multipart/form-data" } });
      if (r.data?.text) {
        onTranscriptChange?.(r.data.text);
        toast.success("Transcription terminée");
      } else {
        toast.warning("Transcription vide");
      }
    } catch (err) {
      const detail = err?.response?.data?.detail;
      if (err?.response?.status === 503) {
        toast.info("Transcription non configurée (clé OpenAI manquante). La note vocale est sauvegardée sans texte.");
      } else {
        toast.error(detail || "Transcription échouée");
      }
    } finally { setTranscribing(false); }
  };

  const start = async () => {
    if (!navigator.mediaDevices?.getUserMedia || typeof window.MediaRecorder === "undefined") {
      toast.error("Votre navigateur ne supporte pas l'enregistrement audio.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
      const mime = candidates.find((m) => window.MediaRecorder.isTypeSupported && window.MediaRecorder.isTypeSupported(m)) || "";
      const rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
      chunksRef.current = [];
      rec.ondataavailable = (e) => e.data && e.data.size && chunksRef.current.push(e.data);
      rec.onstop = async () => {
        const blob = new Blob(chunksRef.current, { type: rec.mimeType || "audio/webm" });
        stream.getTracks().forEach((t) => t.stop());
        lastBlobRef.current = blob;
        setUploading(true);
        try {
          const fd = new FormData();
          const ext = (rec.mimeType || "audio/webm").split(";")[0].split("/")[1] || "webm";
          fd.append("file", blob, `intervention-${Date.now()}.${ext}`);
          const r = await apiClient.post("/me/upload", fd, { headers: { "Content-Type": "multipart/form-data" } });
          if (r.data?.public_url || r.data?.url) {
            onChange(r.data.public_url || r.data.url);
            onTranscriptChange?.("");   // lot 524 : une note réenregistrée remplace aussi l'ancienne transcription
            toast.success("Note vocale enregistrée");
            // Fire-and-forget transcription
            transcribe(blob);
          } else {
            toast.error("Upload échoué");
          }
        } catch (err) {
          toast.error(err?.response?.data?.detail || "Erreur upload audio");
        } finally { setUploading(false); }
      };
      rec.start();
      mediaRef.current = rec;
      setRecording(true);
    } catch (err) {
      toast.error("Accès au micro refusé");
    }
  };
  const stop = () => {
    if (mediaRef.current && mediaRef.current.state !== "inactive") {
      mediaRef.current.stop();
      mediaRef.current = null;
    }
    setRecording(false);
  };

  const retranscribe = () => {
    if (lastBlobRef.current) transcribe(lastBlobRef.current);
    else toast.info("Aucun audio à retranscrire (réenregistrez la note vocale)");
  };

  return (
    <div className="rounded-lg ring-1 ring-amber-200 bg-amber-50/50 p-3 space-y-2" data-testid="intervention-voice-note">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <label className="text-xs font-semibold inline-flex items-center gap-1 text-amber-900">
          <Mic className="h-3.5 w-3.5" /> Note vocale (facultative)
        </label>
        {!recording && !uploading && (
          <button type="button" onClick={start} className="inline-flex items-center gap-1.5 rounded-lg bg-amber-600 text-white text-xs px-3 py-1.5 hover:bg-amber-700" data-testid="intervention-voice-start">
            <Mic className="h-3 w-3" /> {value ? "Réenregistrer" : "Démarrer"}
          </button>
        )}
        {recording && (
          <button type="button" onClick={stop} className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 text-white text-xs px-3 py-1.5 hover:bg-rose-700 animate-pulse" data-testid="intervention-voice-stop">
            <Square className="h-3 w-3" /> Arrêter
          </button>
        )}
        {uploading && (
          <span className="inline-flex items-center gap-1.5 text-xs text-amber-700"><RefreshCw className="h-3 w-3 animate-spin" /> Upload en cours…</span>
        )}
      </div>
      {value && (
        <div className="flex items-center gap-2">
          <audio controls src={value} className="flex-1 h-8" data-testid="intervention-voice-preview" />
          <button type="button" onClick={() => { onChange(""); onTranscriptChange?.(""); lastBlobRef.current = null; }} className="text-xs text-rose-600 hover:underline inline-flex items-center gap-1" data-testid="intervention-voice-remove">
            <MicOff className="h-3 w-3" /> Supprimer La Note
          </button>
        </div>
      )}
      {/* Iter34z — Transcription preview + editable area */}
      {(value || transcribing || (transcript || "")) && (
        <div className="rounded-md bg-white ring-1 ring-amber-100 p-2 space-y-1">
          <div className="flex items-center justify-between gap-2">
            <label className="text-[10px] uppercase tracking-wider text-amber-800 font-semibold flex items-center gap-1">
              <FileText className="h-2.5 w-2.5" /> Transcription
              {transcribing && <RefreshCw className="h-2.5 w-2.5 animate-spin" />}
            </label>
            {lastBlobRef.current && !transcribing && (
              <button type="button" onClick={retranscribe} className="text-[10px] text-amber-700 hover:underline" data-testid="intervention-voice-retranscribe">Re-transcrire</button>
            )}
          </div>
          <textarea
            value={transcript || ""}
            onChange={(e) => onTranscriptChange?.(e.target.value)}
            rows={2}
            placeholder={transcribing ? "Transcription en cours…" : "La transcription apparaîtra ici. Vous pouvez l'éditer librement."}
            disabled={transcribing}
            className="w-full text-xs rounded border border-amber-100 px-2 py-1 resize-y bg-amber-50/30"
            data-testid="intervention-voice-transcript"
          />
        </div>
      )}
    </div>
  );
}


// ============================================================
// Rapporteur — recherche parmi les contacts du registre (Centre de
// Messagerie) du client, avec proposition de création du contact quand le
// nom saisi ne correspond à aucun contact existant. Toujours en MAJUSCULES
// (normalisé aussi côté backend, voir models.InterventionCreate/Update).
// ============================================================
function ReporterField({ contacts, companyLabel, clientId, name, onChange, onContactCreated }) {
  const [query, setQuery] = useState(name || "");
  const [open, setOpen] = useState(false);
  const [pendingCreate, setPendingCreate] = useState(false);
  const [creating, setCreating] = useState(false);

  useEffect(() => { setQuery(name || ""); }, [name]);

  const norm = (s) => (s || "").trim().toUpperCase();

  // Un utilisateur élevé gère plusieurs sociétés-clientes ("Client lié") : le
  // registre de contacts doit rester scopé au client sélectionné. Le
  // rapprochement se fait sur le champ texte "Société (client)" de la fiche
  // contact (contact.company) comparé au nom du client sélectionné —
  // PAS sur contact.client_id, qui souffre de désalignements historiques
  // documentés côté backend (_resolve_visible_client_ids) et ne correspond
  // pas forcément au "Client lié" réellement affiché à l'écran.
  const clientContacts = useMemo(
    () => (companyLabel ? contacts.filter((c) => norm(c.company) === norm(companyLabel)) : []),
    [contacts, companyLabel]
  );

  const matches = useMemo(() => {
    const q = norm(query);
    const list = q ? clientContacts.filter((c) => norm(c.name).includes(q)) : clientContacts;
    return list.slice(0, 8);
  }, [clientContacts, query]);

  const exact = clientContacts.find((c) => norm(c.name) === norm(query));

  const pick = (contact) => {
    const upper = norm(contact.name);
    setQuery(upper);
    onChange(upper, contact.id);
    setOpen(false);
    setPendingCreate(false);
  };

  const typeInput = (v) => {
    const upper = v.toUpperCase();
    setQuery(upper);
    onChange(upper, null);
    setPendingCreate(false);
  };

  const createContact = async () => {
    const trimmed = query.trim();
    if (!trimmed) return;
    setCreating(true);
    try {
      const r = await apiClient.post("/me/contacts", { name: trimmed, client_id: clientId, company: companyLabel || "" });
      const created = r.data;
      toast.success("Contact ajouté au registre");
      onChange(norm(trimmed), created?.id || null);
      onContactCreated?.();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Erreur lors de la création du contact");
    } finally { setCreating(false); setPendingCreate(false); }
  };

  return (
    <div>
      <label className="block text-xs font-semibold mb-1 inline-flex items-center gap-1">
        <Building2 className="h-3 w-3 text-sawali-blue" /> Rapporteur *
      </label>
      <div className="relative">
        <input
          value={query}
          onChange={(e) => saisieMajuscules(e, typeInput)}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          disabled={!companyLabel}
          placeholder={companyLabel ? "RECHERCHER UN CONTACT…" : "SÉLECTIONNEZ D'ABORD UN CLIENT"}
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100 disabled:cursor-not-allowed"
          data-testid="intervention-field-reporter"
        />
        {open && companyLabel && (
          <div className="absolute z-10 left-0 right-0 mt-1 rounded-lg border border-slate-200 bg-white shadow-lg max-h-56 overflow-auto" data-testid="intervention-reporter-suggestions">
            {matches.map((c) => (
              <button type="button" key={c.id} onMouseDown={() => pick(c)}
                      className="w-full text-left px-3 py-2 text-sm hover:bg-sky-50 flex items-center gap-2">
                {c.name}{c.company ? <span className="text-xs text-slate-400">· {c.company}</span> : null}
              </button>
            ))}
            {matches.length === 0 && (
              <div className="px-3 py-2 text-xs text-slate-400">Aucun contact — continuez à taper</div>
            )}
            {query.trim() && !exact && (
              <button type="button" onMouseDown={() => setPendingCreate(true)}
                      className="w-full text-left px-3 py-2 text-sm text-sawali-blue hover:bg-sky-50 border-t border-slate-100 font-medium"
                      data-testid="intervention-reporter-use-new">
                + Utiliser « {norm(query)} » (pas encore dans le registre)
              </button>
            )}
          </div>
        )}
      </div>
      <p className="text-[10px] text-slate-500 mt-1">
        Contacts du registre{companyLabel ? ` de ${companyLabel}` : ""} — Centre de Messagerie.
      </p>
      {exact && !pendingCreate && (
        <p className="text-[10px] text-emerald-600 mt-1">Trouvé dans le registre de contacts.</p>
      )}
      {pendingCreate && !exact && query.trim() && (
        <div className="mt-2 rounded-lg bg-amber-50 ring-1 ring-amber-200 p-2 text-xs text-amber-900 space-y-2" data-testid="intervention-reporter-create-banner">
          <p>Aucun contact « <strong>{norm(query)}</strong> » dans le registre{companyLabel ? ` de ${companyLabel}` : ""}. Voulez-vous l'ajouter ?</p>
          <div className="flex gap-2">
            <button type="button" onClick={createContact} disabled={creating}
                    className="rounded bg-amber-600 text-white px-2 py-1 text-xs hover:bg-amber-700 disabled:opacity-50"
                    data-testid="intervention-reporter-create-yes">
              {creating ? "Ajout…" : "Ajouter au registre"}
            </button>
            <button type="button" onClick={() => setPendingCreate(false)}
                    className="rounded bg-white ring-1 ring-amber-300 px-2 py-1 text-xs hover:bg-amber-100"
                    data-testid="intervention-reporter-create-no">
              Non, juste pour cette fois
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

// ============================================================
// Lot 286 : date enregistrée (avec ou sans fuseau) → valeur d'un champ datetime-local « AAAA-MM-JJTHH:MM » en heure locale
function versDatetimeLocal(v) {
  if (!v) return "";
  if (!/(Z|[+-]\d\d:?\d\d)$/.test(v)) return String(v).slice(0, 16);   // déjà une heure locale
  const d = new Date(v);
  if (isNaN(d.getTime())) return "";
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

// Durée — saisie directe (pas de 0.25h) ou calcul automatique à partir d'un
// Début/Fin. Le résultat calculé est TOUJOURS arrondi au quart d'heure
// INFÉRIEUR (jamais vers le haut) pour ne pas sur-facturer le client.
// ============================================================
// Lot 286 : `debut` / `fin` = plage déjà enregistrée (réouverture : on revient en mode « Début → Fin » avec les dates) ;
// `onPlage(debut, fin)` remonte la plage au formulaire pour qu'elle soit enregistrée avec l'intervention.
function DurationField({ value, onChange, debut = "", fin = "", onPlage }) {
  const [mode, setMode] = useState(debut || fin ? "range" : "simple");
  const [start, setStart] = useState(debut || "");
  const [end, setEnd] = useState(fin || "");

  // Toute modification de la plage est remontée au formulaire (vide en mode « Durée »)
  useEffect(() => {
    onPlage?.(mode === "range" ? start : "", mode === "range" ? end : "");
  }, [start, end, mode]);

  const floorQuarterHour = (hours) => Math.floor(hours * 4) / 4;

  useEffect(() => {
    if (mode !== "range" || !start || !end) return;
    const s = new Date(start), e = new Date(end);
    if (isNaN(s.getTime()) || isNaN(e.getTime()) || e <= s) return;
    const hours = (e - s) / 3600000;
    onChange(String(floorQuarterHour(hours)));
  }, [start, end, mode]);

  return (
    <div>
      <div className="flex items-center justify-between mb-1">
        <label className="block text-xs font-semibold">Durée (heures)</label>
        <div className="inline-flex rounded-md ring-1 ring-slate-300 overflow-hidden text-[10px]">
          <button type="button" onClick={() => setMode("simple")}
                  className={`px-2 py-1 ${mode === "simple" ? "bg-sawali-blue text-white" : "bg-white text-slate-600"}`}
                  data-testid="intervention-duration-mode-simple">
            Durée
          </button>
          <button type="button" onClick={() => setMode("range")}
                  className={`px-2 py-1 ${mode === "range" ? "bg-sawali-blue text-white" : "bg-white text-slate-600"}`}
                  data-testid="intervention-duration-mode-range">
            Début → Fin
          </button>
        </div>
      </div>
      {mode === "simple" ? (
        <input type="number" step="0.25" value={value}
               onChange={(e) => onChange(e.target.value)}
               placeholder="2.5" className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
               data-testid="intervention-field-duration" />
      ) : (
        <div className="space-y-2 rounded-lg bg-slate-50 ring-1 ring-slate-200 p-2">
          <input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)}
                 className="w-full rounded border border-slate-300 px-2 py-1.5 text-xs"
                 data-testid="intervention-duration-start" />
          <input type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)}
                 className="w-full rounded border border-slate-300 px-2 py-1.5 text-xs"
                 data-testid="intervention-duration-end" />
          <p className="text-[11px] text-slate-600">
            = {value || "—"} h <span className="text-slate-400">(arrondi au quart d'heure inférieur)</span>
          </p>
        </div>
      )}
    </div>
  );
}

// ============================================================
// Iter43-fix4 — Modale d'édition Admin/Superviseur d'une intervention
// Permet de corriger : client (tenant), titre, statut, date, technicien,
// durée. Les interventions facturées sont rejetées par le backend (409)
// et le bouton « Modifier » est masqué côté UI dans ce cas.
// ============================================================
const EditInterventionModal = ({ intervention, clients, contacts, onContactCreated, onClose, onSaved }) => {
  const [form, setForm] = useState({
    client_id: intervention.client_id || "",
    title: intervention.title || "",
    description: intervention.description || "",
    status: intervention.status || "completed",
    intervention_date: (intervention.intervention_date || "").slice(0, 10),
    technician: intervention.technician || "",
    duration_hours: intervention.duration_hours ?? "",
    date_heure_debut: versDatetimeLocal(intervention.date_heure_debut),   // lot 286
    date_heure_fin: versDatetimeLocal(intervention.date_heure_fin),
    reporter_name: intervention.reporter_name || "",
    reporter_contact_id: intervention.reporter_contact_id || null,
    notifier_contact: intervention.notifier_contact !== false,          // lot 453
    notifier_responsable: intervention.notifier_responsable !== false,
    // Lot 524 — la note vocale se gère aussi après la création : ajouter, supprimer ou réenregistrer
    voice_note_url: intervention.voice_note_url || "",
    voice_note_transcript: intervention.voice_note_transcript || "",
  });
  const [saving, setSaving] = useState(false);

  const submit = async () => {
    if (!form.client_id) { toast.error("Client lié requis"); return; }
    if (!form.title.trim()) { toast.error("Titre requis"); return; }
    if (!form.reporter_name.trim()) { toast.error("Rapporteur requis"); return; }
    setSaving(true);
    try {
      const payload = {
        client_id: form.client_id,
        title: form.title.trim(),
        description: form.description || null,
        status: form.status,
        intervention_date: form.intervention_date ? new Date(form.intervention_date).toISOString() : null,
        technician: form.technician || null,
        duration_hours: form.duration_hours === "" || form.duration_hours === null
          ? null
          : Number(form.duration_hours),
        reporter_name: form.reporter_name.trim(),
        reporter_contact_id: form.reporter_contact_id || null,
        notifier_contact: form.notifier_contact !== false,          // lot 453
        notifier_responsable: form.notifier_responsable !== false,
        // Lot 286 : plage Début → Fin ("" = effacée, car la mise à jour ignore les valeurs nulles)
        date_heure_debut: form.date_heure_debut || "",
        date_heure_fin: form.date_heure_fin || "",
        // Lot 524 — note vocale : "" = supprimée (le serveur retire alors la note et sa transcription)
        voice_note_url: form.voice_note_url || "",
        voice_note_transcript: form.voice_note_url ? (form.voice_note_transcript || "") : "",
      };
      toast.info("Enregistrement en cours…");
      await apiClient.put(`/admin/interventions/${intervention.id}`, payload);
      toast.success("Intervention mise à jour");
      onSaved();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Erreur lors de la mise à jour");
    } finally { setSaving(false); }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40"
         onClick={(e) => e.target === e.currentTarget && onClose()}
         data-testid="intervention-edit-modal">
      <div className="w-full max-w-lg rounded-2xl bg-white shadow-2xl p-6 space-y-4 max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-display font-bold inline-flex items-center gap-2">
            <Pencil className="h-5 w-5 text-sawali-blue" /> Modifier intervention
            {intervention.intervention_number && (
              <span className="text-xs font-mono text-slate-500">· {intervention.intervention_number}</span>
            )}
          </h2>
          <button onClick={onClose} className="text-slate-500 hover:text-slate-900" data-testid="intervention-edit-close">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div>
          <label className="block text-xs font-semibold mb-1 inline-flex items-center gap-1">
            <Building2 className="h-3 w-3 text-sawali-blue" /> Client lié *
          </label>
          <ChampClientRecherche clients={clients} valeur={form.client_id} testId="intervention-edit-field-client"
            libelle={(c) => `${c.company || c.full_name || c.name || "(sans nom)"}${c.client_code ? ` · ${c.client_code}` : ""}`}
            onChoisir={(id) => setForm({ ...form, client_id: id, reporter_name: "", reporter_contact_id: null })} />
          <p className="text-[10px] text-slate-500 mt-1">Le tenant détermine le taux horaire appliqué lors de la facturation.</p>
        </div>

        <ReporterField
          contacts={contacts}
          companyLabel={clients.find((c) => c.id === form.client_id)?.company || clients.find((c) => c.id === form.client_id)?.full_name}
          clientId={form.client_id}
          name={form.reporter_name}
          onChange={(name, contactId) => setForm({ ...form, reporter_name: name, reporter_contact_id: contactId })}
          onContactCreated={onContactCreated}
        />
        <OptionsNotifWa contact={form.notifier_contact} responsable={form.notifier_responsable} onChange={(v) => setForm({ ...form, ...v })} />

        <div>
          <label className="block text-xs font-semibold mb-1">Titre *</label>
          <input value={form.title}
                 onChange={(e) => saisieMajuscules(e, (v) => setForm({ ...form, title: v }))}
                 className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                 data-testid="intervention-edit-field-title" />
        </div>

        <div>
          <label className="block text-xs font-semibold mb-1">Description</label>
          <textarea value={form.description}
                    onChange={(e) => saisieMajuscules(e, (v) => setForm({ ...form, description: v }))}
                    rows={3}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    data-testid="intervention-edit-field-description" />
        </div>

        <div className="grid sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-semibold mb-1">Date</label>
            <input type="date" value={form.intervention_date}
                   onChange={(e) => setForm({ ...form, intervention_date: e.target.value })}
                   className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                   data-testid="intervention-edit-field-date" />
          </div>
          <div>
            <label className="block text-xs font-semibold mb-1">Statut</label>
            <select value={form.status}
                    onChange={(e) => setForm({ ...form, status: e.target.value })}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                    data-testid="intervention-edit-field-status">
              {STATUSES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold mb-1">Technicien</label>
            <input value={form.technician}
                   onChange={(e) => saisieMajuscules(e, (v) => setForm({ ...form, technician: v }))}
                   className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                   data-testid="intervention-edit-field-technician" />
          </div>
          <DurationField value={form.duration_hours} onChange={(v) => setForm((f) => ({ ...f, duration_hours: v }))}
                         debut={form.date_heure_debut} fin={form.date_heure_fin}
                         onPlage={(d, f2) => setForm((f) => (f.date_heure_debut === d && f.date_heure_fin === f2 ? f : { ...f, date_heure_debut: d, date_heure_fin: f2 }))} />
        </div>

        {/* Lot 524 — note vocale modifiable : « Démarrer » (ajouter ou réenregistrer : la nouvelle remplace l'ancienne), « Supprimer ». */}
        {/* Effective au clic sur « Enregistrer ». */}
        <VoiceNoteRecorder
          value={form.voice_note_url}
          transcript={form.voice_note_transcript}
          onChange={(url) => setForm((f) => ({ ...f, voice_note_url: url }))}
          onTranscriptChange={(t) => setForm((f) => ({ ...f, voice_note_transcript: t }))}
        />

        <div className="flex justify-end gap-2 pt-2">
          <button onClick={onClose} className="text-sm rounded-lg bg-slate-100 hover:bg-slate-200 px-4 py-2">
            <Ico15X className="inline-block h-4 w-4 shrink-0 mr-1" aria-hidden="true" />Annuler</button>
          <button onClick={submit} disabled={saving}
                  className="text-sm rounded-lg bg-sawali-blue hover:bg-sawali-blue-light text-white px-4 py-2 disabled:opacity-50"
                  data-testid="intervention-edit-save">
            {saving ? "Enregistrement…" : "Enregistrer"}
          </button>
        </div>
      </div>
    </div>
  );
};

// ============================================================
// Iter43-fix6 — Panneau "Factures émises" + édition dépôt/paiement
// ============================================================
const fmtXof = (n) => (Number(n) || 0).toLocaleString("fr-FR").replaceAll(",", " ");
const fmtIsoDateTime = (iso) => {
  if (!iso) return "—";
  try { return new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }); }
  catch { return iso; }
};

const InvoicesPanel = ({ open, onToggle, invoices, loading, onRefresh, onEdit, onDownload }) => {
  // Lot 668 — colonnes triables (règle 19) ; sans clic, l'ordre reçu du serveur est gardé
  const { lignes: facturesTriees, tri, basculer } = useTri(invoices, ACCES_FACTURES);
  const overdueCount = invoices.filter((i) => (i.days_overdue ?? 0) > 0).length;
  const paidCount = invoices.filter((i) => i.payment_status === "paid").length;
  const unpaidCount = invoices.filter((i) => i.payment_status === "unpaid").length;
  return (
    <div className="rounded-xl border border-slate-200 bg-white" data-testid="invoices-panel">
      <button type="button"
              onClick={onToggle}
              className="w-full flex items-center justify-between gap-3 px-4 py-3 hover:bg-slate-50"
              data-testid="invoices-panel-toggle">
        <div className="flex items-center gap-2">
          <ReceiptText className="h-4 w-4 text-sawali-blue" />
          <span className="font-semibold text-slate-800">Factures émises</span>
          <span className="text-xs text-slate-500">({invoices.length})</span>
          {overdueCount > 0 && (
            <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full bg-rose-100 text-rose-700 ring-1 ring-rose-300 font-semibold"
                  data-testid="invoices-overdue-badge">
              <span className="inline-block h-1.5 w-1.5 rounded-full bg-rose-500" />
              {overdueCount} en retard
            </span>
          )}
          {paidCount > 0 && (
            <span className="text-[11px] px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200">
              {paidCount} payée(s)
            </span>
          )}
          {unpaidCount > 0 && (
            <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-50 text-amber-800 ring-1 ring-amber-200">
              {unpaidCount} en attente
            </span>
          )}
        </div>
        {open ? <ChevronUp className="h-4 w-4 text-slate-500" /> : <ChevronDown className="h-4 w-4 text-slate-500" />}
      </button>
      {open && (
        <div className="border-t border-slate-100 p-3">
          <div className="flex justify-end mb-2">
            <button onClick={onRefresh} disabled={loading}
                    className="inline-flex items-center gap-2 text-xs rounded-lg border border-slate-300 bg-white hover:bg-slate-50 px-3 py-1.5 disabled:opacity-60"
                    data-testid="invoices-refresh">
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} /> Actualiser
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm min-w-[820px]">
              <thead className="bg-slate-50 text-xs uppercase text-slate-600">
                <tr>
                  <ThTri cle="numero" tri={tri} onTri={basculer} className="text-left px-3 py-2 whitespace-nowrap" classeBouton="uppercase">N° Facture</ThTri>
                  <ThTri cle="tenant" tri={tri} onTri={basculer} className="text-left px-3 py-2" classeBouton="uppercase">Tenant</ThTri>
                  <ThTri cle="total" tri={tri} onTri={basculer} droite className="px-3 py-2 whitespace-nowrap" classeBouton="uppercase">Total (XOF)</ThTri>
                  <ThTri cle="depot" tri={tri} onTri={basculer} className="text-left px-3 py-2" classeBouton="uppercase">Dépôt</ThTri>
                  <ThTri cle="echeance" tri={tri} onTri={basculer} className="text-left px-3 py-2" classeBouton="uppercase">Échéance</ThTri>
                  <ThTri cle="paiement" tri={tri} onTri={basculer} className="text-left px-3 py-2" classeBouton="uppercase">Paiement</ThTri>
                  <ThTri cle="retard" tri={tri} onTri={basculer} className="text-left px-3 py-2" classeBouton="uppercase">Retard</ThTri>
                  <th className="text-right px-3 py-2">Actions</th>
                </tr>
              </thead>
              <tbody>
                {loading && (
                  <tr><td colSpan={8} className="text-center py-6 text-slate-400">Chargement…</td></tr>
                )}
                {!loading && invoices.length === 0 && (
                  <tr><td colSpan={8} className="text-center py-6 text-slate-400 italic">Aucune facture émise.</td></tr>
                )}
                {!loading && facturesTriees.map((inv) => {
                  const od = inv.days_overdue;
                  const paid = inv.payment_status === "paid";
                  const isOverdue = (od ?? 0) > 0 && !paid;
                  return (
                    <tr key={inv.id}
                        className={`border-t border-slate-100 ${isOverdue ? "bg-rose-50/40" : ""} ${paid ? "text-slate-500" : ""}`}
                        data-testid={`invoice-row-${inv.id}`}>
                      <td className="px-3 py-2 font-mono text-xs">
                        <button type="button" onClick={() => onDownload(inv)}
                                className="inline-flex items-center gap-1 text-emerald-700 hover:underline"
                                data-testid={`invoice-download-${inv.id}`}
                                title="Télécharger PDF">
                          {inv.invoice_number}
                          <Download className="h-3 w-3" />
                        </button>
                      </td>
                      <td className="px-3 py-2 text-xs">{inv.tenant_name || "—"}</td>
                      <td className="px-3 py-2 text-right font-mono text-xs">{fmtXof(inv.total_xof)}</td>
                      <td className="px-3 py-2 text-xs whitespace-nowrap">
                        {inv.deposited_at ? (
                          <span className="inline-flex items-center gap-1 text-slate-700">
                            <CalendarClock className="h-3 w-3" /> {fmtIsoDateTime(inv.deposited_at)}
                          </span>
                        ) : <span className="italic text-amber-600" title="Renseigner pour activer le suivi du délai de paiement">non renseigné</span>}
                      </td>
                      <td className="px-3 py-2 text-xs">{inv.due_days ?? 30} j</td>
                      <td className="px-3 py-2 text-xs whitespace-nowrap">
                        {paid ? (
                          <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                            <CheckCircle2 className="h-3 w-3" /> {fmtIsoDateTime(inv.paid_at)}
                          </span>
                        ) : <span className="italic text-slate-400">non payée</span>}
                      </td>
                      <td className="px-3 py-2 text-xs">
                        {paid ? (
                          <span className="text-emerald-600">—</span>
                        ) : od === null || od === undefined ? (
                          <span className="text-slate-400">—</span>
                        ) : od > 0 ? (
                          <span className="inline-flex items-center gap-1 text-rose-700 font-semibold" data-testid={`invoice-overdue-${inv.id}`}>
                            <span className="inline-block h-1.5 w-1.5 rounded-full bg-rose-500 animate-pulse" />
                            {od} j de retard
                          </span>
                        ) : (
                          <span className="text-slate-500">En cours</span>
                        )}
                      </td>
                      <td className="px-3 py-2 text-right">
                        <button onClick={() => onEdit(inv)}
                                className="inline-flex items-center gap-1 text-xs text-sawali-blue hover:underline"
                                data-testid={`invoice-edit-${inv.id}`}>
                          <Pencil className="h-3 w-3" /> Saisir / Modifier
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};

// ISO datetime helpers — converts between <input type="datetime-local"> and ISO UTC.
const isoToLocalInput = (iso) => {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return "";
    const off = d.getTimezoneOffset() * 60_000;
    return new Date(d.getTime() - off).toISOString().slice(0, 16);
  } catch { return ""; }
};
const localInputToIso = (local) => {
  if (!local) return null;
  try {
    const d = new Date(local);
    if (isNaN(d.getTime())) return null;
    return d.toISOString();
  } catch { return null; }
};

const EditInvoicePaymentModal = ({ invoice, onClose, onSaved }) => {
  const [deposited, setDeposited] = useState(isoToLocalInput(invoice.deposited_at));
  const [paid, setPaid] = useState(isoToLocalInput(invoice.paid_at));
  const [dueDays, setDueDays] = useState(invoice.due_days ?? 30);
  // Lot 57.8 — Mode de règlement (PI-SPI = référence bancaire obligatoire)
  const [mode, setMode] = useState(invoice.paid_mode || "");
  const [refBanque, setRefBanque] = useState(invoice.paid_reference || "");
  const [saving, setSaving] = useState(false);

  const setDepositedNow = () => setDeposited(isoToLocalInput(new Date().toISOString()));
  const setPaidNow = () => setPaid(isoToLocalInput(new Date().toISOString()));

  const submit = async () => {
    setSaving(true);
    try {
      const payload = {
        due_days: Number(dueDays) || 30,
      };
      if (deposited) payload.deposited_at = localInputToIso(deposited);
      else payload.clear_deposited_at = true;
      if (paid) payload.paid_at = localInputToIso(paid);
      else payload.clear_paid_at = true;
      // Lot 57.8 — Mode de règlement et référence bancaire (obligatoire en PI-SPI)
      if (paid && mode) {
        if (mode === "PISPI" && !refBanque.trim()) { toast.error("Référence bancaire PI-SPI obligatoire"); setSaving(false); return; }
        payload.mode_reglement = mode;
        if (refBanque.trim()) payload.reference_bancaire = refBanque.trim();
      }
      await apiClient.put(`/admin/invoices/from-interventions/${invoice.id}`, payload);
      toast.success("Facture mise à jour");
      onSaved();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Erreur");
    } finally { setSaving(false); }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40"
         onClick={(e) => e.target === e.currentTarget && onClose()}
         data-testid="invoice-edit-modal">
      <div className="w-full max-w-md rounded-2xl bg-white shadow-2xl p-6 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-display font-bold inline-flex items-center gap-2">
            <Banknote className="h-5 w-5 text-sawali-blue" />
            <span>Facture {invoice.invoice_number}</span>
          </h2>
          <button onClick={onClose} className="text-slate-500 hover:text-slate-900" data-testid="invoice-edit-close">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="rounded-lg bg-slate-50 p-3 text-xs space-y-1">
          <p><span className="text-slate-500">Tenant :</span> <strong>{invoice.tenant_name || "—"}</strong></p>
          <p><span className="text-slate-500">Total :</span> <strong>{fmtXof(invoice.total_xof)} XOF</strong></p>
        </div>

        <div>
          <label className="block text-xs font-semibold mb-1 inline-flex items-center gap-1">
            <CalendarClock className="h-3 w-3 text-amber-600" /> Date / heure de dépôt
          </label>
          <div className="flex items-center gap-2">
            <input type="datetime-local"
                   value={deposited}
                   onChange={(e) => setDeposited(e.target.value)}
                   className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
                   data-testid="invoice-edit-deposited-at" />
            <button type="button" onClick={setDepositedNow}
                    className="text-xs px-2 py-2 rounded ring-1 ring-slate-300 bg-white hover:bg-slate-100"
                    data-testid="invoice-edit-deposited-now"
                    title="Renseigner la date actuelle">
              Maintenant
            </button>
          </div>
          <p className="text-[10px] text-slate-500 mt-1">Le retard de paiement se calcule à partir de cette date + l'échéance.</p>
        </div>

        <div>
          <label className="block text-xs font-semibold mb-1">Échéance (jours après dépôt)</label>
          <input type="number" min="0" max="365"
                 value={dueDays}
                 onChange={(e) => setDueDays(e.target.value)}
                 className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                 data-testid="invoice-edit-due-days" />
        </div>

        <div>
          <label className="block text-xs font-semibold mb-1 inline-flex items-center gap-1">
            <CheckCircle2 className="h-3 w-3 text-emerald-600" /> Date / heure de paiement
          </label>
          <div className="flex items-center gap-2">
            <input type="datetime-local"
                   value={paid}
                   onChange={(e) => setPaid(e.target.value)}
                   className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
                   data-testid="invoice-edit-paid-at" />
            <button type="button" onClick={setPaidNow}
                    className="text-xs px-2 py-2 rounded ring-1 ring-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-emerald-700"
                    data-testid="invoice-edit-paid-now"
                    title="Marquer comme payée maintenant">
              Marquer payée
            </button>
          </div>
          <p className="text-[10px] text-slate-500 mt-1">Laisser vide tant que la facture n'a pas été réglée.</p>
        </div>

        {/* Lot 57.8 — Mode de règlement (PI-SPI : référence bancaire de l'opération obligatoire) */}
        {paid && (
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-xs font-semibold mb-1">Mode de règlement</label>
              <select value={mode} onChange={(e) => setMode(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" data-testid="invoice-edit-mode">
                <option value="">—</option>
                <option value="PISPI">PI-SPI (paiement instantané)</option>
                <option value="VIREMENT">Virement</option>
                <option value="ESPECES">Espèces</option>
                <option value="CHEQUE">Chèque</option>
                <option value="MOBILE_MONEY">Mobile money</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">Référence bancaire</label>
              <input value={refBanque} onChange={(e) => setRefBanque(e.target.value)} className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm" data-testid="invoice-edit-ref-banque" />
            </div>
          </div>
        )}

        <div className="flex justify-end gap-2 pt-2">
          <button onClick={onClose} className="text-sm rounded-lg bg-slate-100 hover:bg-slate-200 px-4 py-2"><Ico15X className="inline-block h-4 w-4 shrink-0 mr-1" aria-hidden="true" />Annuler</button>
          <button onClick={submit} disabled={saving}
                  className="text-sm rounded-lg bg-sawali-blue hover:bg-sawali-blue-light text-white px-4 py-2 disabled:opacity-50"
                  data-testid="invoice-edit-save">
            {saving ? "Enregistrement…" : "Enregistrer"}
          </button>
        </div>
      </div>
    </div>
  );
};

