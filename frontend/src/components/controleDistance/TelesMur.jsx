// Lot 719 — relier une télé (webOS) au mur d'écrans : on saisit le code affiché sur la télé. Même bloc pour le support et l'abonné.
import React, { useCallback, useEffect, useState } from "react";
import { Trash2, Tv } from "lucide-react";
import { toast } from "sonner";

export default function TelesMur({ client, base, adressePage }) {
  const [teles, setTeles] = useState([]);
  const [code, setCode] = useState("");
  const [nom, setNom] = useState("");

  const lire = useCallback(() => client.get(base).then((r) => setTeles(r.data.teles || [])).catch(() => {}), [client, base]);
  useEffect(() => { lire(); }, [lire]);

  const relier = async (e) => {
    e.preventDefault();
    try { await client.post(base, { code, nom: nom || "Télé" }); setCode(""); setNom(""); toast.success("Télé reliée : elle affiche le mur dans quelques secondes"); lire(); }
    catch (err) { toast.error(typeof err?.response?.data?.detail === "string" ? err.response.data.detail : "Liaison impossible"); }
  };
  const retirer = async (t) => {
    if (!window.confirm(`Détacher la télé « ${t.nom} » ?`)) return;
    try { await client.delete(`${base}/${t.id}`); toast.success("Télé détachée"); lire(); }
    catch { toast.error("Retrait impossible"); }
  };

  return (
    <div className="rounded-xl bg-white p-3 text-[#0A1E3D] ring-1 ring-slate-200" data-testid="teles-mur">
      <h3 className="flex items-center gap-2 text-sm font-bold"><Tv className="h-5 w-5 text-[#1E90FF]" aria-hidden="true" />Relier Une Télé (mur de 4 écrans)</h3>
      <p className="mt-1 text-xs text-slate-600">Sur la télé LG, ouvrez le navigateur à l'adresse <b className="break-all text-blue-800">{adressePage}</b> puis saisissez ici le code affiché.</p>
      <form onSubmit={relier} className="mt-2 flex flex-wrap items-end gap-2">
        <label className="text-xs font-bold">Code *
          <input required inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                 className="mt-1 block w-28 rounded-lg border border-slate-300 px-2 py-2 text-base tracking-widest" />
        </label>
        <label className="text-xs font-bold">Nom
          <input maxLength={60} value={nom} onChange={(e) => setNom(e.target.value)} placeholder="Télé du bureau"
                 className="mt-1 block w-44 rounded-lg border border-slate-300 px-2 py-2 text-sm" />
        </label>
        <button type="submit" disabled={code.length !== 6} className="inline-flex min-h-[44px] items-center gap-1 rounded-full bg-[#1E90FF] px-4 text-sm font-bold text-white disabled:opacity-40">
          <Tv className="h-4 w-4" aria-hidden="true" />Relier
        </button>
      </form>
      <ul className="mt-2 space-y-1">
        {teles.map((t) => (
          <li key={t.id} className="flex items-center gap-2 rounded-lg bg-slate-50 px-2 py-1 text-xs">
            <span className="min-w-0 flex-1"><b>{t.nom}</b>{t.code ? ` · code ${t.code}` : ""} · jusqu'au {new Date(t.expire_le).toLocaleDateString("fr-FR")}</span>
            <button type="button" onClick={() => retirer(t)} title="Détacher cette télé" aria-label={`Détacher la télé ${t.nom}`}
                    className="grid h-11 w-11 place-items-center rounded-full bg-rose-600 text-white"><Trash2 className="h-5 w-5" aria-hidden="true" /></button>
          </li>
        ))}
      </ul>
    </div>
  );
}
