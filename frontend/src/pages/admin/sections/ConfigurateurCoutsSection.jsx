// Lot 570 — rubrique « Configurateur de coûts » de la page Paramètres.
// Consigne du propriétaire (15/12/2026) : l'écran s'ouvre depuis la BARRE LATÉRALE, pas dans les Paramètres.
// Cette rubrique ne fait donc que présenter la fonction (qui y a accès, comment elle numérote) et y mener.
import React from "react";
import { Link } from "react-router-dom";
import { Calculator } from "lucide-react";

export default function ConfigurateurCoutsSection() {
  return (
    <div className="space-y-3" data-testid="section-configurateur-couts">
      <p className="text-sm text-slate-600">
        Trois scénarios de devis (A, B, C) par client destinataire, choisi dans la liste des clients. « Nouvel Ensemble » crée 3 scénarios vides ; « Valider Scénarios » les
        enregistre et les numérote (ex. 2026SCNR-SAWALI2S-001A, 001B, 001C) : ils ne sont alors plus modifiables.
      </p>
      <p className="text-sm text-slate-600">
        Accès : administrateur et superviseur, depuis la barre latérale. Le superviseur ne voit que les scénarios émis par son entreprise ; le numéro porte le code de l'entreprise émettrice.
      </p>
      <Link to="/portal/configurateur-couts" className="inline-flex items-center gap-2 rounded-md bg-[#0E1F3D] px-3 py-2 text-sm font-semibold text-white hover:bg-[#16305c]">
        <Calculator className="h-4 w-4" /> Ouvrir le configurateur de coûts
      </Link>
    </div>
  );
}
