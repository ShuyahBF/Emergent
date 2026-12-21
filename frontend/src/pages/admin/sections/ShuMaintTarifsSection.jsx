// Lot 591 — Tarifs des formules de ShuMaint et des mises à niveau entre formules (demande du propriétaire, 21/12/2026).
// Les prix réglés ici sont lus par ShuMaint (route publique /api/shumaint/tarifs) et affichés au-dessus de chaque formule, une minute plus tard au plus.
// Enregistrement EXPLICITE (règle 15) : bouton « Enregistrer » actif seulement si une valeur a changé, mention « modifié, non enregistré ».
import React, { useCallback, useEffect, useState } from "react";
import { ArrowUpCircle, RefreshCw, Save, Tag } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";

// Libellés des listes finies (règle 10 : listes déroulantes)
const FORMULES = { basic: "Basic", pro: "Pro", entreprise: "Entreprise" };
const PERIODES = { mois: "par mois", trimestre: "par trimestre", semestre: "par semestre", an: "par an" };
const NIVEAUX = { "basic>pro": "De Basic vers Pro", "basic>entreprise": "De Basic vers Entreprise", "pro>entreprise": "De Pro vers Entreprise" };
const detail = (e, defaut) => e?.response?.data?.detail || defaut;
// Un champ de prix vide = « non renseigné » (null), jamais zéro
const versPrix = (texte) => (texte === "" ? null : Number(String(texte).replace(/\D/g, "")));
const champ = "w-full rounded-md border border-slate-300 px-2 py-1.5 text-sm focus:border-blue-500 focus:outline-none";

export default function ShuMaintTarifsSection() {
  const [tarifs, setTarifs] = useState(null);       // valeurs en cours de saisie
  const [origine, setOrigine] = useState("");       // photographie à la lecture : sert à « modifié, non enregistré »
  const [modifieLe, setModifieLe] = useState(null);
  const [enCours, setEnCours] = useState(false);

  // Lecture ; `annonce` = bouton « Actualiser » (toast « en cours » puis résultat, règle 17)
  const charger = useCallback(async (annonce = false) => {
    const t = annonce ? toast.loading("Actualisation des tarifs ShuMaint en cours…") : null;
    try {
      const r = await apiClient.get("/admin/shumaint-tarifs");
      setTarifs(r.data.tarifs); setOrigine(JSON.stringify(r.data.tarifs)); setModifieLe(r.data.modifie_le || null);
      if (annonce) toast.success("Tarifs relus", { id: t });
    } catch (e) {
      if (annonce) toast.error(detail(e, "Lecture des tarifs impossible"), { id: t });
    }
  }, []);
  useEffect(() => { charger(); }, [charger]);

  if (!tarifs) return <p className="mt-6 text-sm text-slate-500">Lecture des tarifs…</p>;
  const modifie = JSON.stringify(tarifs) !== origine;
  const formule = (cle, nom, valeur) => setTarifs((t) => ({ ...t, formules: { ...t.formules, [cle]: { ...t.formules[cle], [nom]: valeur } } }));
  const niveau = (cle, valeur) => setTarifs((t) => ({ ...t, mises_a_niveau: { ...t.mises_a_niveau, [cle]: valeur } }));

  const enregistrer = async () => {
    setEnCours(true);
    const t = toast.loading("Enregistrement des tarifs en cours…");
    try {
      const r = await apiClient.put("/admin/shumaint-tarifs", { tarifs });
      setTarifs(r.data.tarifs); setOrigine(JSON.stringify(r.data.tarifs)); setModifieLe(new Date().toISOString());
      toast.success("Tarifs enregistrés : visibles dans ShuMaint d'ici une minute", { id: t });
    } catch (e) { toast.error(detail(e, "Enregistrement impossible"), { id: t }); } finally { setEnCours(false); }
  };

  return (
    <div className="mt-8 border-t border-slate-200 pt-6" data-testid="shumaint-tarifs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="flex items-center gap-2 text-sm font-bold text-slate-900"><Tag className="h-4 w-4 text-blue-600" aria-hidden="true" />Tarifs Des Formules Et Mises À Niveau</h4>
        <div className="boutons-distincts flex items-center gap-2">
          <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50">
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />Actualiser
          </button>
          <button type="button" onClick={enregistrer} disabled={!modifie || enCours} className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-300">
            <Save className="h-3.5 w-3.5" aria-hidden="true" />Enregistrer
          </button>
        </div>
      </div>
      <p className="mt-1 text-xs text-slate-500">
        Ces prix s'affichent dans ShuMaint au-dessus de chaque formule (page « Abonnement »). Un prix laissé vide n'est pas affiché.
        {modifie ? <span className="ml-2 font-semibold text-amber-700">Modifié, non enregistré.</span> : modifieLe ? <span className="ml-2">Dernier enregistrement : {new Date(modifieLe).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}.</span> : null}
      </p>

      <div className="mt-3 grid gap-3 sm:grid-cols-[10rem_minmax(0,1fr)]">
        <label className="text-xs font-semibold text-slate-700">Devise
          <select className={`${champ} mt-1`} value={tarifs.devise} onChange={(e) => setTarifs((t) => ({ ...t, devise: e.target.value }))}>
            {["FCFA", "EUR", "USD"].map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
        </label>
        <label className="text-xs font-semibold text-slate-700">Mention affichée sous les prix (facultative)
          <input className={`${champ} mt-1`} maxLength={300} value={tarifs.note} placeholder="Prix toutes taxes comprises, paiement par Orange Money ou Moov Money" onChange={(e) => setTarifs((t) => ({ ...t, note: e.target.value }))} />
        </label>
      </div>

      {/* Prix de chaque formule : nombres alignés à droite (règle 3) */}
      <div className="mt-4 overflow-x-auto rounded-md border border-slate-200">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-600">
            <tr><th className="px-3 py-2">Formule</th><th className="px-3 py-2 text-right">Prix ({tarifs.devise})</th><th className="px-3 py-2">Période</th><th className="px-3 py-2">Phrase affichée sous le prix (facultative)</th></tr>
          </thead>
          <tbody>
            {Object.keys(FORMULES).map((f) => (
              <tr key={f} className="border-t border-slate-100">
                <td className="px-3 py-2 font-semibold text-blue-700">{FORMULES[f]}</td>
                <td className="px-3 py-2"><input inputMode="numeric" aria-label={`Prix de la formule ${FORMULES[f]}`} className={`${champ} text-right tabular-nums`} value={tarifs.formules[f].prix ?? ""} placeholder="15000" onChange={(e) => formule(f, "prix", versPrix(e.target.value))} /></td>
                <td className="px-3 py-2">
                  <select aria-label={`Période de la formule ${FORMULES[f]}`} className={champ} value={tarifs.formules[f].periode} onChange={(e) => formule(f, "periode", e.target.value)}>
                    {Object.keys(PERIODES).map((p) => <option key={p} value={p}>{PERIODES[p]}</option>)}
                  </select>
                </td>
                <td className="px-3 py-2"><input aria-label={`Phrase de la formule ${FORMULES[f]}`} className={champ} maxLength={200} value={tarifs.formules[f].description} onChange={(e) => formule(f, "description", e.target.value)} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Prix du passage d'une formule à une formule supérieure */}
      <h5 className="mt-5 flex items-center gap-2 text-xs font-bold text-slate-800"><ArrowUpCircle className="h-4 w-4 text-emerald-600" aria-hidden="true" />Mises À Niveau Entre Formules</h5>
      <div className="mt-2 grid gap-3 sm:grid-cols-3">
        {Object.keys(NIVEAUX).map((n) => (
          <label key={n} className="text-xs font-semibold text-slate-700">{NIVEAUX[n]} ({tarifs.devise})
            <input inputMode="numeric" className={`${champ} mt-1 text-right tabular-nums`} value={tarifs.mises_a_niveau[n] ?? ""} placeholder="25000" onChange={(e) => niveau(n, versPrix(e.target.value))} />
          </label>
        ))}
      </div>
      <p className="mt-2 text-xs text-slate-500">
        Pour faire passer un client à la formule supérieure : dans le tableau des licences, crayon de sa licence → changer la « Formule » → Enregistrer. Son ShuMaint prend la nouvelle formule à sa prochaine vérification (bouton « Vérifier L'Abonnement »), sans nouveau code.
      </p>
    </div>
  );
}
