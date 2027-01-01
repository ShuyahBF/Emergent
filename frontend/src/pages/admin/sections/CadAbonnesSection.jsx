// Lot 698 — Abonnés au contrôle à distance : un compte par numéro WhatsApp (formule, échéance, nombre d'appareils) et la liste
// des appareils rattachés avec l'application « SAWALI Assistance ». Enregistrement explicite (règle 15).
import React, { useCallback, useEffect, useState } from "react";
import { Ban, CircleCheck, Pencil, Plus, RefreshCw, Save, Smartphone, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { EXEMPLE_NOM } from "@/lib/exemplesIdentite";
import JournalCad from "@/components/controleDistance/JournalCad";

const FORMULES = { basic: "Basic", pro: "Pro", entreprise: "Entreprise" };
const ETATS = { actif: ["Actif", "bg-emerald-100 text-emerald-800"], revoque: ["Révoqué", "bg-rose-100 text-rose-800"], echu: ["Échu", "bg-amber-100 text-amber-800"] };
const detail = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const champ = "mt-1 w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm focus:border-blue-500 focus:outline-none";
const dansUnAn = () => new Date(Date.now() + 365 * 86400000).toISOString().slice(0, 10);
const VIDE = { nom: "", telephone: "", formule: "pro", postes_max: 3, techniciens_max: 1, echeance: dansUnAn(), note: "" };

export default function CadAbonnesSection() {
  const [comptes, setComptes] = useState(null);
  const [saisie, setSaisie] = useState(null);     // null = fermé ; { id? , … } = création ou modification
  const [enCours, setEnCours] = useState(false);

  // `annonce` = bouton « Actualiser » (toast « en cours » puis résultat)
  const charger = useCallback(async (annonce = false) => {
    const t = annonce ? toast.loading("Actualisation des abonnés en cours…") : null;
    try {
      const r = await apiClient.get("/admin/cad/comptes");
      setComptes(r.data.comptes);
      if (annonce) toast.success(`${r.data.comptes.length} abonné(s) relu(s)`, { id: t });
    } catch (e) { toast.error(detail(e, "Lecture impossible"), annonce ? { id: t } : undefined); }
  }, []);
  useEffect(() => { charger(); }, [charger]);

  const enregistrer = async (e) => {
    e.preventDefault();
    setEnCours(true);
    const t = toast.loading("Enregistrement en cours…");
    const { id, telephone, ...reste } = saisie;
    const corps = { ...reste, postes_max: Number(reste.postes_max), techniciens_max: Number(reste.techniciens_max) };
    try {
      if (id) await apiClient.put(`/admin/cad/comptes/${id}`, corps);
      else await apiClient.post("/admin/cad/comptes", { ...corps, telephone });
      toast.success("Abonné enregistré", { id: t });
      setSaisie(null);
      charger();
    } catch (err) { toast.error(detail(err, "Enregistrement impossible"), { id: t }); } finally { setEnCours(false); }
  };

  const basculer = async (c) => {
    const statut = c.statut === "active" ? "revoquee" : "active";
    if (statut === "revoquee" && !window.confirm(`Révoquer l'abonnement de ${c.nom} ? Ses appareils ne pourront plus être assistés.`)) return;
    try { await apiClient.put(`/admin/cad/comptes/${c.id}`, { statut }); toast.success(statut === "active" ? "Abonnement rétabli" : "Abonnement révoqué"); charger(); }
    catch (e) { toast.error(detail(e, "Modification impossible")); }
  };

  const retirer = async (a) => {
    if (!window.confirm(`Retirer l'appareil « ${a.nom} » ? Il devra être rattaché à nouveau.`)) return;
    try { await apiClient.delete(`/admin/cad/appareils/${a.id}`); toast.success("Appareil retiré"); charger(); }
    catch (e) { toast.error(detail(e, "Retrait impossible")); }
  };

  const maj = (cle) => (e) => setSaisie((s) => ({ ...s, [cle]: e.target.value }));

  // Lot 704 : révoque un poste mémorisé (il redemandera un code WhatsApp)
  const oublierPilote = async (p) => {
    if (!window.confirm(`Révoquer le poste « ${p.libelle || "sans nom"} » ?`)) return;
    try { await apiClient.delete(`/admin/cad/pilotes/${p.id}`); toast.success("Poste révoqué"); charger(); }
    catch { toast.error("Révocation impossible"); }
  };

  return (
    <div data-testid="cad-abonnes">
      <p className="text-xs text-slate-500">
        L'abonné installe l'application « SAWALI Assistance » (ShuyahStore), saisit son numéro WhatsApp puis le code reçu. L'appareil apparaît ensuite dans
        « Contrôle à distance » (Plateformes), et la personne accepte ou refuse chaque prise en main.
      </p>
      <div className="boutons-distincts mt-3 flex flex-wrap gap-2">
        <button type="button" onClick={() => setSaisie({ ...VIDE })} className="inline-flex items-center gap-1 rounded-md bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700">
          <Plus className="h-3.5 w-3.5" aria-hidden="true" />Nouvel Abonné
        </button>
        <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50">
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />Actualiser
        </button>
      </div>

      {saisie && (
        <form onSubmit={enregistrer} className="mt-3 grid gap-3 rounded-lg border-l-4 border-blue-500 bg-slate-50 p-3 sm:grid-cols-2">
          <label className="text-xs font-semibold text-slate-700">Nom de l'abonné *
            <input required maxLength={80} className={champ} value={saisie.nom} onChange={maj("nom")} placeholder={EXEMPLE_NOM} />
          </label>
          <label className="text-xs font-semibold text-slate-700">Numéro WhatsApp *
            <input required maxLength={25} inputMode="tel" disabled={Boolean(saisie.id)} className={`${champ} disabled:bg-slate-200`} value={saisie.telephone} onChange={maj("telephone")} placeholder="+226 70 00 00 00" />
          </label>
          <label className="text-xs font-semibold text-slate-700">Formule
            <select className={champ} value={saisie.formule} onChange={maj("formule")}>
              {Object.entries(FORMULES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
          <label className="text-xs font-semibold text-slate-700">Appareils autorisés *
            <input required type="number" min={1} max={500} className={`${champ} text-right`} value={saisie.postes_max} onChange={maj("postes_max")} />
          </label>
          <label className="text-xs font-semibold text-slate-700">Techniciens autorisés
            <select className={champ} value={saisie.techniciens_max || 1} onChange={maj("techniciens_max")}>
              {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
          <label className="text-xs font-semibold text-slate-700">Échéance *
            <input required type="date" className={champ} value={saisie.echeance} onChange={maj("echeance")} />
          </label>
          <label className="text-xs font-semibold text-slate-700">Note
            <input maxLength={300} className={champ} value={saisie.note || ""} onChange={maj("note")} />
          </label>
          <div className="boutons-distincts flex gap-2 sm:col-span-2">
            <button type="submit" disabled={enCours} className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:bg-slate-300">
              <Save className="h-3.5 w-3.5" aria-hidden="true" />Enregistrer
            </button>
            <button type="button" onClick={() => setSaisie(null)} className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700">
              <X className="h-3.5 w-3.5" aria-hidden="true" />Fermer
            </button>
          </div>
        </form>
      )}

      <div className="mt-3 overflow-x-auto">
        <table className="w-full min-w-[40rem] text-xs">
          <thead>
            <tr className="border-b border-slate-200 text-left">
              <th className="px-2 py-1">Abonné</th><th className="px-2 py-1">WhatsApp</th><th className="px-2 py-1">Formule</th>
              <th className="px-2 py-1">Échéance</th><th className="px-2 py-1">État</th><th className="px-2 py-1">Appareils</th><th className="px-2 py-1">Actions</th>
            </tr>
          </thead>
          <tbody>
            {(comptes || []).map((c) => (
              <tr key={c.id} className="border-b border-slate-100 align-top">
                <td className="px-2 py-1 font-semibold text-blue-800">{c.nom}</td>
                <td className="px-2 py-1 whitespace-nowrap">+{c.telephone}</td>
                <td className="px-2 py-1">{FORMULES[c.formule] || c.formule}</td>
                <td className="px-2 py-1 whitespace-nowrap">{new Date(`${c.echeance}T12:00:00`).toLocaleDateString("fr-FR")}</td>
                <td className="px-2 py-1"><span className={`rounded-full px-2 py-0.5 font-semibold ${ETATS[c.etat]?.[1] || ""}`}>{ETATS[c.etat]?.[0] || c.etat}</span></td>
                <td className="px-2 py-1">
                  <div className="font-semibold">{c.appareils.length} / {c.postes_max}</div>
                  <div className="text-[11px] text-slate-500">{(c.techniciens || []).length + 1} / {c.techniciens_max || 1} technicien(s)</div>
                  {c.appareils.map((a) => (
                    <div key={a.id} className="mt-0.5 flex items-center gap-1">
                      <Smartphone className="h-3 w-3 text-sky-600" aria-hidden="true" />{a.nom}
                      <span className="text-slate-400">{a.modele} · Android {a.android}</span>
                      {/* Lot 715 : version de SAWALI Assistance */}
                      {a.version && <span className="rounded-full bg-violet-100 px-1.5 text-[10px] font-semibold text-violet-700">v{a.version}</span>}
                      <button type="button" onClick={() => retirer(a)} title="Retirer cet appareil" aria-label={`Retirer l'appareil ${a.nom}`} className="text-rose-600">
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  ))}
                  {/* Lot 704 : postes qui pilotent sans redemander de code WhatsApp */}
                  {(c.pilotes || []).map((p) => (
                    <div key={p.id || p.cree_le} className="flex items-center gap-1 text-[11px] text-slate-500">
                      🔑 {p.libelle || "Poste"} · jusqu'au {new Date(p.expire_le).toLocaleDateString("fr-FR")}
                      <button type="button" onClick={() => oublierPilote(p)} title="Révoquer ce poste mémorisé" aria-label={`Révoquer le poste ${p.libelle || ""}`} className="text-rose-600">
                        <Trash2 className="h-3 w-3" />
                      </button>
                    </div>
                  ))}
                </td>
                <td className="px-2 py-1">
                  <span className="flex gap-1">
                    <button type="button" title="Modifier" aria-label={`Modifier ${c.nom}`} onClick={() => setSaisie({ id: c.id, nom: c.nom, telephone: `+${c.telephone}`, formule: c.formule, postes_max: c.postes_max, techniciens_max: c.techniciens_max || 1, echeance: c.echeance, note: c.note || "" })}
                            className="grid h-7 w-7 place-items-center rounded-full bg-blue-600 text-white"><Pencil className="h-3.5 w-3.5" /></button>
                    <button type="button" title={c.statut === "active" ? "Révoquer" : "Rétablir"} aria-label={`${c.statut === "active" ? "Révoquer" : "Rétablir"} ${c.nom}`} onClick={() => basculer(c)}
                            className={`grid h-7 w-7 place-items-center rounded-full text-white ${c.statut === "active" ? "bg-rose-600" : "bg-emerald-600"}`}>
                      {c.statut === "active" ? <Ban className="h-3.5 w-3.5" /> : <CircleCheck className="h-3.5 w-3.5" />}
                    </button>
                  </span>
                </td>
              </tr>
            ))}
            {comptes && !comptes.length && <tr><td colSpan={7} className="px-2 py-3 text-center text-slate-400">Aucun abonné pour le moment.</td></tr>}
          </tbody>
        </table>
      </div>
      <a href="/telechargements/SawaliAssistance.exe" download className="mt-2 inline-block rounded-full bg-blue-600 px-3 py-1.5 text-xs font-bold text-white">⬇️ Télécharger SAWALI Assistance Pour Windows</a>
      {/* Lot 702 : qui a pris la main sur quel appareil, quand et combien de temps */}
      <JournalCad client={apiClient} url="/admin/cad/journal" comptes={comptes || []} />
    </div>
  );
}
