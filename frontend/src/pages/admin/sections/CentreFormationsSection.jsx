// CentreFormationsSection.jsx — Lot 504 : rubrique des Paramètres du CENTRE DE FORMATIONS, DÉMONSTRATIONS ET PRÉSENTATIONS.
// Le centre est un portail d'accès direct (/centre), sans entrée dans les menus de SAWALI (comme le portail des officines).
// Cette rubrique donne son adresse à communiquer, son état (salles, tiroirs, contenus) et les boutons pour l'ouvrir ou l'alimenter.
// La création des salles, des tiroirs et des contenus est réservée au super-administrateur (dans le centre → « Administration Du Centre »).
import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Copy, ExternalLink, GraduationCap, RefreshCw, Settings } from "lucide-react";
import { apiClient } from "@/lib/api";

export default function CentreFormationsSection() {
  const [etat, setEtat] = useState(null);                 // { salles, tiroirs, contenus, stockage } ou { refuse: true }
  const adresse = `${window.location.origin}/centre`;

  // Lecture de l'état du centre (réservée au super-administrateur : un autre administrateur voit seulement l'adresse)
  const charger = useCallback(async () => {
    try {
      const r = await apiClient.get("/centre/admin/arbre");
      const e = { salles: r.data.salles.length, tiroirs: r.data.tiroirs.length, contenus: r.data.contenus.length, stockage: r.data.stockage };
      setEtat(e);
      return e;
    } catch (err) {
      setEtat({ refuse: true });
      return null;
    }
  }, []);
  useEffect(() => { charger(); }, [charger]);

  const actualiser = async () => {
    toast("Actualisation du centre de formations en cours…");
    const e = await charger();
    if (e) toast.success(`Centre de formations : ${e.salles} salle(s), ${e.tiroirs} tiroir(s), ${e.contenus} contenu(s) relu(s).`);
    else toast.error("État réservé au super-administrateur SAWALI.");
  };
  const copier = async () => {
    try { await navigator.clipboard.writeText(adresse); toast.success("Adresse du centre copiée."); } catch { toast.error("Copie impossible : sélectionnez l'adresse à la main."); }
  };
  const rond = "inline-flex h-11 w-11 items-center justify-center rounded-full text-white";

  return (
    <div className="space-y-3" data-testid="centre-formations-section">
      <p className="text-sm text-slate-600">
        Portail d'accès direct pour les formations, démonstrations et présentations des logiciels (Aizenta, Biolog, e-Kol…). Les inscrits créent leur compte
        (numéro WhatsApp vérifié par code), parcourent les contenus protégés, reprennent là où ils se sont arrêtés et passent les évaluations.
        L'IA prépare les explications, les points d'attention et les questions ; rien n'est publié sans votre relecture.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <code className="rounded-lg bg-slate-100 px-3 py-2 text-sm font-semibold text-sky-700" data-testid="centre-adresse">{adresse}</code>
        <button type="button" onClick={copier} title="Copier l'adresse du centre" aria-label="Copier l'adresse du centre" className={`${rond} bg-sky-600 hover:bg-sky-700`}><Copy className="h-5 w-5" /></button>
        <a href="/centre" target="_blank" rel="noreferrer" title="Ouvrir le centre de formations" aria-label="Ouvrir le centre de formations" className={`${rond} bg-emerald-600 hover:bg-emerald-700`}><ExternalLink className="h-5 w-5" /></a>
        <a href="/centre/admin" target="_blank" rel="noreferrer" title="Administrer le centre (salles, tiroirs, contenus, évaluations)" aria-label="Administrer le centre" className={`${rond} bg-orange-600 hover:bg-orange-700`}><Settings className="h-5 w-5" /></a>
        <button type="button" onClick={actualiser} title="Actualiser" aria-label="Actualiser" className={`${rond} bg-violet-600 hover:bg-violet-700`}><RefreshCw className="h-5 w-5" /></button>
      </div>
      {etat && !etat.refuse && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[["Salles", etat.salles, "text-sky-700"], ["Tiroirs", etat.tiroirs, "text-emerald-700"], ["Contenus", etat.contenus, "text-orange-700"]].map(([libelle, n, couleur]) => (
            <div key={libelle} className="rounded-lg border border-slate-200 p-3 text-right">
              <div className={`text-2xl font-semibold tabular-nums ${couleur}`}>{n}</div>
              <div className="text-xs uppercase tracking-wide text-slate-500">{libelle}</div>
            </div>
          ))}
          <div className="rounded-lg border border-slate-200 p-3">
            <div className={`flex items-center gap-2 text-sm font-semibold ${etat.stockage ? "text-emerald-700" : "text-red-700"}`}><GraduationCap className="h-4 w-4" />{etat.stockage ? "Stockage des fichiers prêt" : "Stockage R2 non configuré"}</div>
            <div className="text-xs text-slate-500">Vidéos, sons, images et PDF du centre</div>
          </div>
        </div>
      )}
      {etat?.refuse && <p className="text-sm text-amber-700">L'état et l'administration du centre sont réservés au super-administrateur SAWALI.</p>}
    </div>
  );
}
