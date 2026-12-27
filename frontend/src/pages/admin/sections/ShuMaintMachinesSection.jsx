// Lot 610 — Machines ShuMaint : rattacher un poste à un client et consulter ses mesures de maintenance (batterie, disques, opérations).
// Les mesures ne sont gardées qu'à partir du rattachement. Tableau triable, détail en fenêtre, « Enregistrer » explicite par ligne.
import React, { useCallback, useEffect, useState } from "react";
import { BarChart3, Download, FileText, RefreshCw, Save, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { useTri } from "@/lib/tri";
import ThTri from "@/components/ThTri";
import BoutonHistorique from "@/components/ShuMaintHistorique";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const API = "/admin/shumaint-machines";
const quand = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "—");
const nb = (v, suffixe = "") => (v === null || v === undefined ? "—" : `${Number(v).toLocaleString("fr-FR")}${suffixe}`);
const bouton = "inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50 disabled:opacity-40";
const rond = "inline-flex h-9 w-9 items-center justify-center rounded-full text-white disabled:opacity-40";

// Courbe du niveau (mesures successives) et minutes pour perdre 1 % à chaque palier de la dernière mesure.
function Graphiques({ batteries }) {
  const points = [...batteries].reverse();
  const paliers = (batteries[0]?.donnees.paliers || []).slice(-40);
  const max = Math.max(0.1, ...paliers.map((p) => p.min / (p.de - p.a)));
  const x = (i) => 30 + (points.length < 2 ? 0 : (i * 460) / (points.length - 1));
  return (
    <div className="space-y-2">
      <p className="text-xs font-semibold">Niveau de la batterie (%) à chaque envoi</p>
      <svg viewBox="0 0 500 120" className="w-full rounded border border-slate-200" role="img" aria-label="Niveau de la batterie dans le temps">
        {[0, 50, 100].map((v) => <g key={v}><line x1="30" x2="490" y1={110 - v} y2={110 - v} stroke="#E2E8F0" /><text x="4" y={113 - v} fontSize="9" fill="#64748B">{v}</text></g>)}
        <polyline fill="none" stroke="#1E90FF" strokeWidth="2" points={points.map((m, i) => `${x(i)},${110 - m.donnees.niveau}`).join(" ")} />
        {points.map((m, i) => <circle key={m.id} cx={x(i)} cy={110 - m.donnees.niveau} r="2.5" fill="#1E90FF"><title>{`${quand(m.le)} : ${m.donnees.niveau} %`}</title></circle>)}
      </svg>
      <p className="text-xs font-semibold">Minutes pour perdre 1 %, entre deux mesures (dernier test)</p>
      {paliers.length === 0 ? <p className="text-xs text-slate-500">Aucune décharge chronométrée pour l'instant.</p> : (
        <svg viewBox="0 0 500 100" className="w-full rounded border border-slate-200" role="img" aria-label="Minutes pour perdre un pour cent">
          {paliers.map((p, i) => {
            const v = p.min / (p.de - p.a); const h = (v / max) * 75; const l = 480 / Math.max(paliers.length, 12);
            return <g key={i}><rect x={10 + i * l + 1} y={85 - h} width={l - 2} height={h} fill="#F6A35B"><title>{`${p.de} % → ${p.a} % : ${p.min} min`}</title></rect>
              {l >= 28 && <><text x={10 + i * l + l / 2} y={81 - h} fontSize="8" textAnchor="middle">{v.toFixed(1)}</text><text x={10 + i * l + l / 2} y="96" fontSize="8" textAnchor="middle" fill="#64748B">{p.a} %</text></>}</g>;
          })}
        </svg>
      )}
    </div>
  );
}

// Lot 620 — archives des sessions d'une machine : liste, lecture dans la fenêtre, téléchargement.
function Sessions({ machine }) {
  const [liste, setListe] = useState(null);
  const [ouverte, setOuverte] = useState(null);
  useEffect(() => {
    let actif = true;
    apiClient.get(`${API}/${machine.id}/sessions`).then(({ data }) => actif && setListe(data.sessions || [])).catch(() => actif && setListe([]));
    return () => { actif = false; };
  }, [machine.id]);
  const ouvrir = async (s) => {
    const t = toast.loading("Lecture de la session en cours…");
    try { const { data } = await apiClient.get(`${API}/${machine.id}/sessions/${s.session}`); setOuverte(data); toast.success(`${data.lignes} ligne(s)`, { id: t }); }
    catch { toast.error("Session illisible", { id: t }); }
  };
  const telecharger = () => {
    const url = URL.createObjectURL(new Blob([ouverte.texte], { type: "text/plain;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url; a.download = `session-${machine.machine}-${ouverte.session}.log`; a.click();
    URL.revokeObjectURL(url);
  };
  const nom = (s) => `${s.slice(6, 8)}/${s.slice(4, 6)}/${s.slice(0, 4)} ${s.slice(9, 11)}:${s.slice(11, 13)}:${s.slice(13, 15)}`;
  if (!liste) return <p className="text-xs text-slate-500">Lecture des journaux…</p>;
  return (
    <section className="border-l-4 border-violet-500 pl-3" data-testid="shumaint-sessions">
      <p className="font-semibold">Journaux Des Sessions</p>
      {liste.length === 0 ? <p className="text-xs text-slate-500">Aucun journal reçu (ShuMaint 1.26.0 ou plus).</p> : (
        <ul className="max-h-40 overflow-y-auto text-xs">
          {liste.map((s) => (
            <li key={s.session} className="flex items-center gap-2 border-t border-slate-100 py-1">
              <button type="button" className={bouton} onClick={() => ouvrir(s)}><FileText className="h-4 w-4" aria-hidden="true" /> {nom(s.session)}</button>
              <span>{s.lignes} ligne(s){s.terminee ? "" : " · non terminée"}</span>
              {s.cle_changee && <span className="font-semibold text-red-700">clé du poste différente</span>}
            </li>
          ))}
        </ul>
      )}
      {ouverte && (
        <div className="mt-2 space-y-1">
          <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded border border-slate-200 bg-slate-50 p-2 text-[11px]">{ouverte.texte}</pre>
          <button type="button" className={bouton} onClick={telecharger}><Download className="h-4 w-4" aria-hidden="true" /> Télécharger</button>
          <p className="text-[11px] text-slate-500">Signature du poste vérifiée à la réception. Les chemins de dossiers sont masqués.</p>
        </div>
      )}
    </section>
  );
}

export default function ShuMaintMachinesSection() {
  const [donnees, setDonnees] = useState(null);
  const [choix, setChoix] = useState({});       // rattachements modifiés, non enregistrés : { idMachine: idClient }
  const [detail, setDetail] = useState(null);   // { machine, mesures }

  const charger = useCallback(async (annonce = false) => {
    const t = annonce ? toast.loading("Actualisation des machines en cours…") : null;
    try {
      const { data } = await apiClient.get(API);
      setDonnees(data);
      setChoix({});
      if (annonce) toast.success(`Machines relues : ${data.machines.length}`, { id: t });
    } catch {
      setDonnees((d) => d || { machines: [], clients: [] });
      if (annonce) toast.error("Lecture des machines impossible", { id: t });
    }
  }, []);
  useEffect(() => { charger(); }, [charger]);

  const enregistrer = async (m) => {
    const t = toast.loading("Enregistrement en cours…");
    try {
      await apiClient.put(`${API}/${m.id}`, { client_id: choix[m.id] });
      toast.success(choix[m.id] ? `${m.machine} rattachée : ses mesures seront gardées` : `${m.machine} détachée`, { id: t });
      charger();
    } catch { toast.error("Enregistrement impossible", { id: t }); }
  };
  const ouvrir = async (m) => {
    const t = toast.loading("Lecture des mesures en cours…");
    try {
      const { data } = await apiClient.get(`${API}/${m.id}/mesures`);
      setDetail({ machine: m, mesures: data.mesures });
      toast.success(`${data.mesures.length} mesure(s)`, { id: t });
    } catch { toast.error("Mesures illisibles", { id: t }); }
  };
  const supprimer = async (m) => {
    if (!window.confirm(`Supprimer la machine ${m.machine} et ses mesures ? Elle réapparaîtra si ShuMaint y est relancé.`)) return;
    const t = toast.loading("Suppression en cours…");
    try { await apiClient.delete(`${API}/${m.id}`); toast.success("Machine supprimée", { id: t }); charger(); }
    catch { toast.error("Suppression impossible", { id: t }); }
  };

  const machines = donnees?.machines || [];
  const { lignes, tri, basculer } = useTri(machines, { machine: (m) => m.machine, systeme: (m) => m.systeme, version: (m) => m.version, client: (m) => m.client, documents: (m) => m.documents, mesures: (m) => m.mesures, vu: (m) => m.vu_le });
  const batteries = (detail?.mesures || []).filter((m) => m.categorie === "batterie");
  const etat = (detail?.mesures || []).find((m) => m.categorie === "etat");
  const operations = (detail?.mesures || []).filter((m) => m.categorie === "operation");
  const b = batteries[0]?.donnees;

  return (
    <div className="mt-4 space-y-2 border-t border-slate-200 pt-3" data-testid="shumaint-machines">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="text-sm font-semibold text-[#0E1F3D]">Machines Et Mesures De Maintenance</h4>
        <button type="button" onClick={() => charger(true)} className={bouton}><RefreshCw className="h-4 w-4" aria-hidden="true" /> Actualiser</button>
      </div>
      <p className="text-xs text-slate-600">
        Chaque poste où ShuMaint (1.16.0 ou plus) est lancé apparaît ici. Rattachez-le à un client : ses mesures (batterie, disques, opérations) sont alors gardées.
        Ses rapports et diagrammes sont gardés dans tous les cas (30 au plus sans client) ; sans client, les mesures ne le sont pas. Une machine rattachée entre aussi au Parc informatique du client, avec une intervention par jour de maintenance. Le nom du poste est déclaré par le logiciel.
      </p>
      {lignes.length === 0 ? <p className="text-sm text-slate-500">Aucune machine pour l'instant.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-slate-600">
                <ThTri cle="machine" tri={tri} onTri={basculer}>Machine</ThTri>
                <ThTri cle="systeme" tri={tri} onTri={basculer}>Système</ThTri>
                <ThTri cle="version" tri={tri} onTri={basculer}>Version</ThTri>
                <ThTri cle="client" tri={tri} onTri={basculer}>Client</ThTri>
                <ThTri cle="mesures" tri={tri} onTri={basculer} droite>Mesures</ThTri>
                <ThTri cle="documents" tri={tri} onTri={basculer} droite>Documents</ThTri>
                <ThTri cle="vu" tri={tri} onTri={basculer}>Vue le</ThTri>
                <th className="px-2 py-1">Actions</th>
              </tr>
            </thead>
            <tbody>
              {lignes.map((m) => {
                const modifie = choix[m.id] !== undefined && choix[m.id] !== m.client_id;
                return (
                  <tr key={m.id} className="border-t border-slate-100">
                    <td className="px-2 py-1.5 font-semibold text-[#1E90FF]">{m.machine || "—"}</td>
                    <td className="px-2 py-1.5">{m.systeme}</td>
                    <td className="px-2 py-1.5">{m.version}</td>
                    <td className="px-2 py-1.5">
                      <select className="w-56 rounded-lg border border-slate-300 px-2 py-1" aria-label={`Client de ${m.machine}`} value={choix[m.id] ?? m.client_id} onChange={(e) => setChoix((c) => ({ ...c, [m.id]: e.target.value }))}>
                        <option value="">— Aucun client —</option>
                        {(donnees?.clients || []).map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
                      </select>
                      {modifie && <span className="mt-0.5 block text-orange-700">modifié, non enregistré</span>}
                      {m.inventaire && <span className="mt-0.5 block text-emerald-700">Au parc : {m.inventaire}</span>}
                    </td>
                    <td className="px-2 py-1.5 text-right tabular-nums">{m.mesures}</td>
                    <td className="px-2 py-1.5 text-right tabular-nums">{m.documents}</td>
                    <td className="px-2 py-1.5">{quand(m.vu_le)}</td>
                    <td className="whitespace-nowrap px-2 py-1.5">
                      <BoutonHistorique machineId={m.id} nom={m.machine} />{" "}
                      <button type="button" className={`${rond} bg-emerald-600`} disabled={!modifie} title="Enregistrer le rattachement" aria-label="Enregistrer le rattachement" onClick={() => enregistrer(m)}><Save className="h-4 w-4" aria-hidden="true" /></button>{" "}
                      <button type="button" className={`${rond} bg-[#1E90FF]`} disabled={!m.client_id} title="Voir les mesures" aria-label="Voir les mesures" onClick={() => ouvrir(m)}><BarChart3 className="h-4 w-4" aria-hidden="true" /></button>{" "}
                      <button type="button" className={`${rond} bg-red-600`} title="Supprimer la machine et ses mesures" aria-label="Supprimer la machine" onClick={() => supprimer(m)}><Trash2 className="h-4 w-4" aria-hidden="true" /></button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-semibold">
              <tr><td className="px-2 py-1" colSpan={4}>{lignes.length} machine(s)</td><td className="px-2 py-1 text-right tabular-nums">{lignes.reduce((s, m) => s + m.mesures, 0)}</td><td className="px-2 py-1 text-right tabular-nums">{lignes.reduce((s, m) => s + (m.documents || 0), 0)}</td><td colSpan={2} /></tr>
            </tfoot>
          </table>
        </div>
      )}

      <Dialog open={!!detail} onOpenChange={(o) => !o && setDetail(null)}>
        <DialogContent className="max-h-[85dvh] max-w-xl overflow-y-auto">
          <DialogHeader><DialogTitle>{detail?.machine.machine} — {detail?.machine.client}</DialogTitle></DialogHeader>
          {detail && (
            <div className="space-y-3 text-sm">
              {detail.mesures.length === 0 && <p className="text-slate-500">Aucune mesure reçue depuis le rattachement.</p>}
              {b && (
                <section className="space-y-2 border-l-4 border-emerald-500 pl-3">
                  <p className="font-semibold">Batterie — {quand(batteries[0].le)}</p>
                  <p>Niveau {nb(b.niveau, " %")} · capacité restante {nb(b.sante, " %")} · {nb(b.cycles)} cycle(s) · autonomie estimée {nb(b.autonomie_min && Math.round(b.autonomie_min), " min")}</p>
                  {b.sante !== null && b.sante < 75 && <p className="font-semibold text-red-700">{b.sante < 50 ? "Batterie usée : remplacement conseillé." : "Batterie fatiguée : à surveiller."}</p>}
                  <Graphiques batteries={batteries} />
                </section>
              )}
              {etat && (
                <section className="border-l-4 border-[#1E90FF] pl-3">
                  <p className="font-semibold">Disques — {quand(etat.le)}</p>
                  {etat.donnees.disques.map((d) => <p key={d.numero}>{d.numero} — {d.modele} : <b>{d.verdict}</b> {d.raisons}</p>)}
                  {etat.donnees.volumes.map((v) => <p key={v.lettre}>{v.lettre}: {v.nom} — libre {v.libre === null ? "—" : `${Math.round((v.libre * 100) / v.taille)} %`}</p>)}
                </section>
              )}
              {operations.length > 0 && (
                <section className="border-l-4 border-orange-400 pl-3">
                  <p className="font-semibold">Opérations De Maintenance</p>
                  <ul className="max-h-48 overflow-y-auto text-xs">{operations.map((o) => <li key={o.id} className="border-t border-slate-100 py-1">{quand(o.le)} — <b>{o.donnees.nom}</b> : {o.donnees.resultat}</li>)}</ul>
                </section>
              )}
              <Sessions machine={detail.machine} />
              <div className="flex justify-end"><button type="button" onClick={() => setDetail(null)} className={bouton}><X className="h-4 w-4" aria-hidden="true" /> Fermer</button></div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
