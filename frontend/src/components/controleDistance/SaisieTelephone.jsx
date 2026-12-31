// Lot 700 — Saisie avec le clavier virtuel du téléphone qui pilote : le texte part vers le champ actif du poste.
import React, { useState } from "react";
import { CornerDownLeft, Delete, Send, X } from "lucide-react";

const bouton = "grid h-10 w-10 shrink-0 place-items-center rounded-full text-white disabled:opacity-30";

export default function SaisieTelephone({ envoyer, actif, onFermer }) {
  const [texte, setTexte] = useState("");
  const touche = (code) => { envoyer({ type: "clavier", action: "bas", code }); envoyer({ type: "clavier", action: "haut", code }); };
  const partir = (e) => {
    e.preventDefault();
    if (!actif || !texte) return;
    envoyer({ type: "texte", texte });
    setTexte("");
  };
  return (
    <form onSubmit={partir} className="flex items-center gap-1.5 bg-slate-900 p-2" data-testid="saisie-telephone">
      <input autoFocus value={texte} onChange={(e) => setTexte(e.target.value)} placeholder="Texte à saisir sur l'appareil" aria-label="Texte à saisir"
             className="min-w-0 flex-1 rounded-lg bg-white/10 px-3 py-2 text-sm text-white outline-none placeholder:text-slate-400" />
      <button type="submit" disabled={!actif || !texte} className={`${bouton} bg-sky-600`} title="Envoyer" aria-label="Envoyer le texte"><Send className="h-4 w-4" /></button>
      <button type="button" disabled={!actif} onClick={() => touche("Backspace")} className={`${bouton} bg-slate-700`} title="Effacer" aria-label="Effacer un caractère"><Delete className="h-4 w-4" /></button>
      <button type="button" disabled={!actif} onClick={() => touche("Enter")} className={`${bouton} bg-emerald-700`} title="Entrée" aria-label="Entrée"><CornerDownLeft className="h-4 w-4" /></button>
      <button type="button" onClick={onFermer} className={`${bouton} bg-rose-700`} title="Fermer la saisie" aria-label="Fermer la saisie"><X className="h-4 w-4" /></button>
    </form>
  );
}
