// PastilleLiluvine.jsx — Lot 664 : la pastille de Liluvine dans les bulles du site.
// L'image est fabriquée par le serveur (lot 663 : logo de SAWALI SMART SYSTEMS + avatar de Liluvine, logo seul sans avatar valable).
// UN seul composant pour toutes les bulles : si l'image ne se charge pas (serveur injoignable), un pictogramme de robot la remplace.
import React, { useState } from "react";
import { Bot } from "lucide-react";
import { API } from "@/lib/api";

// Adresse de la pastille ; « taille » fait partie de la liste servie par le serveur (48, 96, 192, 512)
export const adressePastille = (taille = 96) => `${API}/liluvine/pastille.png?taille=${taille}`;

/** cote = côté affiché en pixels ; badge = petit pictogramme d'état posé dans le coin (facultatif). */
export default function PastilleLiluvine({ cote = 40, badge = null, classeBadge = "" }) {
  const [cassee, setCassee] = useState(false);
  return (
    <div className="relative flex-shrink-0" style={{ width: cote, height: cote }} data-testid="pastille-liluvine">
      {cassee ? (
        <div className="flex h-full w-full items-center justify-center rounded-lg bg-slate-100 ring-1 ring-slate-200">
          <Bot className="h-1/2 w-1/2 text-slate-600" aria-hidden="true" />
        </div>
      ) : (
        // Image demandée deux fois plus grande que son côté affiché : nette sur les écrans à haute densité
        <img src={adressePastille(cote > 48 ? 192 : 96)} alt="Liluvine" width={cote} height={cote}
          className="h-full w-full object-contain" onError={() => setCassee(true)} />
      )}
      {badge != null && (
        <span className={`absolute -left-1 -top-1 flex h-4 w-4 items-center justify-center rounded-full text-[10px] ring-1 ring-white ${classeBadge}`} aria-hidden="true">{badge}</span>
      )}
    </div>
  );
}
