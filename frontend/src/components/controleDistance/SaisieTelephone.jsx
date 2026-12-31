// Lot 700 — Saisie avec le clavier virtuel du téléphone qui pilote : le texte part vers le champ actif du poste.
// Lot 701 — vers un PC (`direct`), chaque frappe part aussitôt ; un bouton passe au clavier des touches de fonction.
import React, { useRef, useState } from "react";
import { CornerDownLeft, Delete, Keyboard, Send, X } from "lucide-react";
import { differenceDeFrappe } from "@/components/controleDistance/frappe";

const bouton = "grid h-11 w-11 shrink-0 place-items-center rounded-full text-white disabled:opacity-30";

export default function SaisieTelephone({ envoyer, actif, onFermer, direct = false, onTouchesFonction }) {
  const [texte, setTexte] = useState("");
  const envoye = useRef("");   // ce que le poste a déjà reçu (frappe en direct)
  const champ = useRef(null);
  const touche = (code) => { envoyer({ type: "clavier", action: "bas", code }); envoyer({ type: "clavier", action: "haut", code }); };

  // Zone modifiée : en direct, on efface puis on ajoute seulement ce qui a changé
  const changer = (valeur) => {
    setTexte(valeur);
    if (!direct || !actif) return;
    const { effacer, ajouter } = differenceDeFrappe(envoye.current, valeur);
    for (let i = 0; i < effacer; i += 1) touche("Backspace");
    if (ajouter) envoyer({ type: "texte", texte: ajouter });
    envoye.current = valeur;
  };
  const vider = () => { setTexte(""); envoye.current = ""; };

  const partir = (e) => {
    e.preventDefault();
    if (!actif) return;
    if (direct) { touche("Enter"); vider(); return; }   // « Entrée » du clavier du téléphone
    if (!texte) return;
    envoyer({ type: "texte", texte });
    vider();
  };
  // En direct, « Effacer » sur une zone déjà vide efface quand même sur le poste
  const effacerSiVide = (e) => { if (direct && actif && e.key === "Backspace" && !texte) touche("Backspace"); };
  const effacer = () => {
    if (direct && texte) changer([...texte].slice(0, -1).join(""));
    else touche("Backspace");
    champ.current?.focus();
  };

  return (
    <form onSubmit={partir} className="flex items-center gap-1.5 bg-slate-900 p-2" data-testid="saisie-telephone">
      <input ref={champ} autoFocus value={texte} onChange={(e) => changer(e.target.value)} onKeyDown={effacerSiVide}
             placeholder={direct ? "Tapez ici" : "Texte à saisir sur l'appareil"} aria-label="Texte à saisir"
             autoCapitalize={direct ? "off" : undefined} autoCorrect={direct ? "off" : undefined} autoComplete="off" spellCheck={!direct}
             className="min-w-0 flex-1 rounded-lg bg-white/10 px-3 py-2 text-sm text-white outline-none placeholder:text-slate-400" />
      {!direct && <button type="submit" disabled={!actif || !texte} className={`${bouton} bg-sky-600`} title="Envoyer" aria-label="Envoyer le texte"><Send className="h-4 w-4" /></button>}
      {onTouchesFonction && <button type="button" onClick={onTouchesFonction} className={`${bouton} bg-fuchsia-700`} title="Touches de fonction" aria-label="Afficher les touches de fonction"><Keyboard className="h-4 w-4" /></button>}
      <button type="button" disabled={!actif} onClick={effacer} className={`${bouton} bg-slate-700`} title="Effacer" aria-label="Effacer un caractère"><Delete className="h-4 w-4" /></button>
      <button type="submit" disabled={!actif} onClick={direct ? undefined : (e) => { e.preventDefault(); touche("Enter"); }} className={`${bouton} bg-emerald-700`} title="Entrée" aria-label="Entrée"><CornerDownLeft className="h-4 w-4" /></button>
      <button type="button" onClick={onFermer} className={`${bouton} bg-rose-700`} title="Fermer la saisie" aria-label="Fermer la saisie"><X className="h-4 w-4" /></button>
    </form>
  );
}
