// Lot 590 — Suivi des postes ShuMaint (formule Entreprise) : santé des disques, place libre, dernière sauvegarde planifiée.
// Chaque poste transmet son état à chaque lancement de ShuMaint et après chaque sauvegarde planifiée (route /api/shumaint/etat-poste).
// Tableau en LECTURE SEULE, colonnes triables (règle 19), détail d'un poste dans une fenêtre (règle 20), bouton « Actualiser » avec toasts (règle 17).
import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Eye, HelpCircle, RefreshCw, X } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { useTri } from "@/lib/tri";
import ThTri from "@/components/ThTri";
import BoutonHistorique from "@/components/ShuMaintHistorique";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

// Verdict : toujours un texte et un pictogramme, jamais la couleur seule (règle 16)
const VERDICTS = {
  bon: { l: "Bon", c: "bg-emerald-50 text-emerald-800", i: CheckCircle2, rang: 0 },
  inconnu: { l: "Inconnu", c: "bg-slate-100 text-slate-700", i: HelpCircle, rang: 1 },
  surveiller: { l: "À surveiller", c: "bg-amber-50 text-amber-800", i: AlertTriangle, rang: 2 },
  critique: { l: "CRITIQUE", c: "bg-red-50 text-red-800", i: AlertTriangle, rang: 3 },
};
const ALERTES = { envoye: "✓ alerte envoyée par WhatsApp", echec: "⚠ alerte non remise : prévenir le client", en_cours: "… envoi en cours", sans_numero: "— pas de numéro : prévenir le client" };
const dateHeure = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "—");
const go = (octets) => (octets ? `${(octets / 1024 ** 3).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} Go` : "—");
const nombre = (v, suffixe = "") => (v === null || v === undefined ? "—" : `${Number(v).toLocaleString("fr-FR")}${suffixe}`);

function Verdict({ v }) {
  const d = VERDICTS[v] || VERDICTS.inconnu;
  const Icone = d.i;
  return <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-semibold ${d.c}`}><Icone className="h-3.5 w-3.5" aria-hidden="true" />{d.l}</span>;
}

export default function ShuMaintPostesSection() {
  const [postes, setPostes] = useState(null);
  const [detail, setDetail] = useState(null);

  // Lecture ; `annonce` = bouton « Actualiser » (toast « en cours » puis résultat)
  const charger = useCallback(async (annonce = false) => {
    const t = annonce ? toast.loading("Actualisation des postes ShuMaint en cours…") : null;
    try {
      const r = await apiClient.get("/admin/shumaint-postes");
      const liste = r.data.postes || [];
      setPostes(liste);
      if (annonce) toast.success(`Postes relus : ${liste.length} (${liste.filter((p) => p.verdict === "critique").length} critique(s))`, { id: t });
    } catch (e) {
      setPostes((l) => l || []);
      if (annonce) toast.error("Lecture des postes impossible", { id: t });
    }
  }, []);
  useEffect(() => { charger(); }, [charger]);

  const { lignes, tri, basculer } = useTri(postes || [], {
    client: (p) => p.client, machine: (p) => p.machine, verdict: (p) => (VERDICTS[p.verdict] || VERDICTS.inconnu).rang, libre: (p) => p.libre_mini,
    sauvegarde: (p) => p.sauvegarde?.date, version: (p) => p.version, recu: (p) => p.recu_le,
  });

  return (
    <div className="mt-4 space-y-2 border-t border-slate-200 pt-3" data-testid="shumaint-postes">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="text-sm font-semibold text-[#0E1F3D]">Suivi Des Postes (formule Entreprise)</h4>
        <button type="button" onClick={() => charger(true)} data-testid="shumaint-postes-actualiser"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50">
          <RefreshCw className="h-4 w-4" aria-hidden="true" /> Actualiser
        </button>
      </div>
      <p className="text-xs text-slate-600">
        Chaque poste sous licence <b>Entreprise</b> transmet la santé de ses disques, la place libre et sa dernière sauvegarde planifiée, à chaque lancement de ShuMaint
        et après chaque sauvegarde planifiée. Quand un disque devient <b>critique</b>, le client est prévenu une fois par WhatsApp (Liluvine).
      </p>
      {lignes.length === 0 ? (
        <p className="text-sm text-slate-500">Aucun poste n'a encore transmis son état.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-slate-600">
                <ThTri cle="client" tri={tri} onTri={basculer}>Client</ThTri>
                <ThTri cle="machine" tri={tri} onTri={basculer}>Poste</ThTri>
                <ThTri cle="verdict" tri={tri} onTri={basculer}>Disques</ThTri>
                <ThTri cle="libre" tri={tri} onTri={basculer} className="text-right">Place libre mini (%)</ThTri>
                <ThTri cle="sauvegarde" tri={tri} onTri={basculer}>Dernière sauvegarde</ThTri>
                <ThTri cle="version" tri={tri} onTri={basculer}>Version</ThTri>
                <ThTri cle="recu" tri={tri} onTri={basculer}>Reçu le</ThTri>
                <th className="px-2 py-1">Détail</th>
              </tr>
            </thead>
            <tbody>
              {lignes.map((p) => (
                <tr key={`${p.licence}-${p.machine}-${p.recu_le}`} className="border-t border-slate-100">
                  <td className="px-2 py-1.5 font-medium text-[#1E90FF]">{p.client || "—"}</td>
                  <td className="px-2 py-1.5">{p.machine || "—"}</td>
                  <td className="px-2 py-1.5"><Verdict v={p.verdict} /></td>
                  <td className={`px-2 py-1.5 text-right tabular-nums ${p.libre_mini !== null && p.libre_mini < 10 ? "font-semibold text-red-700" : ""}`}>{nombre(p.libre_mini)}</td>
                  <td className="px-2 py-1.5">
                    {p.sauvegarde ? <span className={p.sauvegarde.reussie ? "text-emerald-700" : "font-semibold text-red-700"}>{p.sauvegarde.reussie ? "✓ réussie" : "✗ échouée"} · {dateHeure(p.sauvegarde.date)}</span> : <span className="text-slate-500">aucune</span>}
                  </td>
                  <td className="px-2 py-1.5">{p.version || "—"}</td>
                  <td className="px-2 py-1.5">{dateHeure(p.recu_le)}</td>
                  <td className="px-2 py-1.5">
                    <button type="button" onClick={() => setDetail(p)} title="Voir les disques et les volumes de ce poste" aria-label={`Détail du poste ${p.machine}`}
                            className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-[#1E90FF] text-white"><Eye className="h-4 w-4" aria-hidden="true" /></button>{" "}
                    <BoutonHistorique machineId={p.machine_id} nom={p.machine} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Détail d'un poste : fenêtre modale (règle 20), lecture seule */}
      <Dialog open={!!detail} onOpenChange={(o) => !o && setDetail(null)}>
        <DialogContent className="max-h-[85dvh] max-w-xl overflow-y-auto">
          <DialogHeader><DialogTitle>Poste {detail?.machine || "—"} — {detail?.client || "—"}</DialogTitle></DialogHeader>
          {detail && (
            <div className="space-y-3 text-xs">
              {detail.alerte_le && <p className="rounded-lg bg-red-50 px-3 py-2 text-red-800">Alerte du {dateHeure(detail.alerte_le)} : {ALERTES[detail.alerte_envoi] || "—"}</p>}
              <div className="border-l-4 border-[#1E90FF] pl-3">
                <p className="mb-1 font-semibold">Disques</p>
                <table className="w-full">
                  <thead><tr className="text-left text-slate-600"><th className="py-1">Disque</th><th>Verdict</th><th className="text-right">Temp. (°C)</th><th className="text-right">Heures</th><th className="text-right">Usure (%)</th></tr></thead>
                  <tbody>
                    {(detail.disques || []).map((d) => (
                      <tr key={d.numero} className="border-t border-slate-100 align-top">
                        <td className="py-1.5">{d.numero} — {d.modele || "—"} <span className="text-slate-500">({d.type} · {go(d.taille)})</span>{d.raisons && <div className="text-red-700">{d.raisons}</div>}</td>
                        <td><Verdict v={d.verdict} /></td>
                        <td className="text-right tabular-nums">{nombre(d.temperature)}</td><td className="text-right tabular-nums">{nombre(d.heures)}</td><td className="text-right tabular-nums">{nombre(d.usure)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="border-l-4 border-emerald-500 pl-3">
                <p className="mb-1 font-semibold">Volumes</p>
                <table className="w-full">
                  <thead><tr className="text-left text-slate-600"><th className="py-1">Volume</th><th className="text-right">Taille</th><th className="text-right">Libre</th><th className="text-right">Libre (%)</th></tr></thead>
                  <tbody>
                    {(detail.volumes || []).map((v) => {
                      const part = v.libre === null || !v.taille ? null : Math.round((v.libre * 100) / v.taille);
                      return (
                        <tr key={v.lettre} className="border-t border-slate-100">
                          <td className="py-1.5">{v.lettre}: {v.nom}</td><td className="text-right tabular-nums">{go(v.taille)}</td><td className="text-right tabular-nums">{go(v.libre)}</td>
                          <td className={`text-right tabular-nums ${part !== null && part < 10 ? "font-semibold text-red-700" : ""}`}>{nombre(part)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <p className="text-[11px] text-slate-500">Ces valeurs sont déclarées par le logiciel du poste (identifié par sa preuve d'abonnement signée) ; une case « — » = mesure non communiquée par le disque.</p>
              <div className="flex justify-end"><button type="button" onClick={() => setDetail(null)} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"><X className="h-4 w-4" aria-hidden="true" /> Fermer</button></div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
