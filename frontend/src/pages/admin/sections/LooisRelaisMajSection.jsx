// LooisRelaisMajSection.jsx — Lot 675 : rubrique « 📦 Loois — relais des mises à jour » des Paramètres.
//
// Quand un poste n'arrive pas à joindre GitHub, Loois passe par SAWALI. Ici : la dernière version relayée et l'usage du relais.
import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";

const mo = (octets) => `${(octets / 1048576).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} Mo`;

export default function LooisRelaisMajSection() {
  const [etat, setEtat] = useState(null);
  const [enCours, setEnCours] = useState(false);

  // Lecture de l'état ; avec toast quand l'utilisateur le demande (règle : jamais d'actualisation silencieuse)
  const charger = useCallback(async (annoncer = false) => {
    setEnCours(true);
    const id = annoncer ? toast.loading("Actualisation en cours…") : null;
    try {
      const r = await apiClient.get("/admin/loois-maj/etat");
      setEtat(r.data);
      if (id) toast.success(`Dernière version relayée : ${r.data.derniere_version}`, { id });
    } catch (e) {
      setEtat({ erreur: e?.response?.data?.detail || "État indisponible." });
      if (id) toast.error("Actualisation impossible", { id });
    } finally {
      setEnCours(false);
    }
  }, []);
  useEffect(() => { charger(); }, [charger]);

  return (
    <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4" data-testid="rubrique-loois-relais-maj">
      <p className="text-xs text-slate-600">
        Loois cherche ses mises à jour sur GitHub. S'il n'y arrive pas, il passe <b>automatiquement</b> par SAWALI : rien à régler sur les postes.
      </p>
      {!etat && <p className="text-sm text-slate-500">Patientez…</p>}
      {etat?.erreur && <p className="text-sm text-red-700">{etat.erreur}</p>}
      {etat && !etat.erreur && (
        <ul className="text-sm text-slate-800">
          <li>Dernière version relayée : <b className="text-blue-700">{etat.derniere_version}</b></li>
          <li>Fichiers : {etat.fichiers.map((f) => `${f.nom} (${mo(f.taille)})`).join(", ")}</li>
          <li>
            Depuis le dernier redémarrage du serveur : {etat.depuis_redemarrage.listes} vérification(s), {etat.depuis_redemarrage.fichiers} envoi(s),
            {" "}<b className="text-emerald-700">{mo(etat.depuis_redemarrage.octets)}</b>
          </li>
        </ul>
      )}
      <button type="button" onClick={() => charger(true)} disabled={enCours} title="Actualiser" aria-label="Actualiser"
        data-testid="relais-maj-actualiser" className="inline-flex h-11 w-11 items-center justify-center rounded-full bg-blue-600 text-white disabled:opacity-50">
        <RefreshCw className={`h-5 w-5 ${enCours ? "animate-spin" : ""}`} />
      </button>
    </div>
  );
}
