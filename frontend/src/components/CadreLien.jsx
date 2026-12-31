// ============================================================================
// Lot 693 — identité visuelle de SAWALI autour des pages ouvertes par un LIEN (contre l'hameçonnage).
// Règle du propriétaire : « toujours mettre en confiance l'utilisateur » : logo, nom, adresse officielle à vérifier.
// L'adresse officielle est ÉCRITE ici (et non lue dans le navigateur) : un faux site afficherait sinon la sienne.
// ============================================================================
import React from "react";
import { ShieldCheck } from "lucide-react";

export default function CadreLien({ children }) {
  return (
    <div className="flex min-h-screen flex-col bg-[#F8FAFC]">
      <header className="border-b-4 border-[#1E90FF] bg-[#0E1F3D] px-4 py-3 text-white" data-testid="identite-lien">
        <div className="mx-auto flex max-w-4xl items-center gap-3">
          <img src="/logo192.png" alt="Logo SAWALI SMART SYSTEMS" width="56" height="56" className="h-14 w-14 rounded-full bg-white" />
          <div className="min-w-0">
            <p className="text-base font-bold leading-tight">SAWALI SMART SYSTEMS</p>
            <p className="text-xs text-sky-200">Software Engineering</p>
          </div>
        </div>
        <p className="mx-auto mt-2 flex max-w-4xl items-start gap-2 text-xs">
          <ShieldCheck className="h-4 w-4 flex-none text-emerald-300" aria-hidden="true" />
          <span>Adresse officielle : <b>sawalismartsystems.com</b>. Vérifiez-la en haut de votre écran. Nous ne demandons jamais votre mot de passe ni votre code secret Mobile Money.</span>
        </p>
      </header>
      <div className="flex-1">{children}</div>
      <footer className="border-t px-4 py-3 text-center text-xs text-slate-600">© SAWALI SMART SYSTEMS · contact@sawalismartsystems.com · En cas de doute, ne saisissez rien et contactez-nous.</footer>
    </div>
  );
}
