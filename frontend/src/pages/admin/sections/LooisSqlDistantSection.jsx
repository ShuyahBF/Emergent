// LooisSqlDistantSection.jsx — Lot 446 : rubrique « 🧾 Loois — SQL distant (téléphone) » des Paramètres.
//
// Rappelle comment fonctionne la page « Loois → SQL Distant » (utilisable depuis le navigateur du téléphone), l'état de la fonction
// (clé « SQL à distance » de Loois : seulement pour Loois sous Windows ; la page du téléphone utilise le COMPTE administrateur) et ouvre la page.
import React from "react";
import { Link } from "react-router-dom";
import { Activity, Ban, Smartphone, ShieldCheck, ExternalLink } from "lucide-react";

export default function LooisSqlDistantSection() {
  return (
    <div className="space-y-3">
      <h3 className="font-semibold text-slate-900">🧾 Loois — SQL distant (téléphone)</h3>
      <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
        <li><Smartphone className="mr-1 inline h-4 w-4 text-sky-600" aria-hidden="true" />La page <b>Loois SQL distant → Requêtes SQL distantes</b> s'ouvre dans le navigateur du téléphone : choisissez le client, tapez la requête, une seule machine du client l'exécute et vous voyez laquelle.</li>
        <li><ShieldCheck className="mr-1 inline h-4 w-4 text-emerald-600" aria-hidden="true" />Elle utilise votre compte SAWALI (code à usage unique) : <b>aucune clé n'est gardée sur le téléphone</b>. Réservée à l'administrateur.</li>
        <li>Toute <b>modification</b> (INSERT, UPDATE, DELETE) demande une confirmation renforcée : rappel du client et de la requête, puis saisie du mot « MODIFIER ». Aucune modification de structure n'est possible.</li>
        <li><ShieldCheck className="mr-1 inline h-4 w-4 text-amber-600" aria-hidden="true" /><b>Machines favorites</b> : dans « Machines du client », l'étoile désigne les machines à interroger en premier (un serveur répond plus vite qu'un poste éloigné). Une favorite en ligne a la priorité pendant 4 secondes ; si elle ne répond pas, la requête passe à la prochaine machine disponible. L'ordre des favorites est leur priorité.</li>
        <li><ShieldCheck className="mr-1 inline h-4 w-4 text-emerald-600" aria-hidden="true" />« <b>En ligne</b> » : un client est en ligne dès qu'une de ses machines interroge SAWALI (moins de 90 secondes) ou a donné son signal de présence il y a moins de 12 minutes.</li>
        <li><Ban className="mr-1 inline h-4 w-4 text-red-600" aria-hidden="true" /><b>Machines interdites</b> : pour chaque client, le bouton « Machines du client » permet d'interdire des noms de machines. Une machine interdite ne reçoit jamais de requête distante ; les autres machines du client continuent de répondre. Même réglage dans Loois (Requête SQL distante).</li>
        <li><Ban className="mr-1 inline h-4 w-4 text-red-600" aria-hidden="true" /><b>Forcer l'arrêt</b> (lot 507) : une requête qui ne répond pas (« en attente d'une machine » ou « prise par une machine ») s'arrête d'un clic sur « Forcer l'arrêt » / « Arrêter » ; elle n'est plus donnée à aucune machine et son éventuel résultat tardif est refusé. Une modification déjà exécutée par la machine n'est pas annulée : la fenêtre de confirmation le rappelle.</li>
        <li><ShieldCheck className="mr-1 inline h-4 w-4 text-sky-600" aria-hidden="true" /><b>Trace des échanges avec Loois distant</b> (lot 507) : le bloc en bas de la page liste, du plus récent au plus ancien, qui a déposé une requête, quelle machine l'a prise (avec son adresse IP), quand le résultat est arrivé ou a été refusé, les expirations et les arrêts forcés. Jamais le texte de la requête ni son résultat ; 500 lignes gardées.</li>
        <li><Activity className="mr-1 inline h-4 w-4 text-emerald-600" aria-hidden="true" /><b>Diagnostic de Loois distant</b> (lot 508) : sous le formulaire, trois questions répondues d'après ce que SAWALI voit lui-même — le service Windows est-il <b>en marche et à l'écoute</b> de la file (un client « en ligne » = signal de présence ; il peut être allumé sans interroger la file) ? les <b>réponses sont-elles bloquées</b> (requête prise sans réponse, réponse refusée) ? <b>HFSQL a-t-il pu exécuter</b> la requête (résultat ou erreur du moteur) ? Avec, par machine, l'âge du signal de présence et de l'interrogation de la file.</li>
        <li>La clé <code>LOOIS_SQL_DISTANT_CLE</code> (Render) ne sert plus qu'à Loois sous Windows ; elle n'est pas nécessaire pour la page du téléphone.</li>
      </ul>
      <Link to="/admin/loois-sql-distant" className="inline-flex items-center gap-2 rounded bg-sky-700 px-4 py-2 text-sm font-semibold text-white">
        <ExternalLink className="h-4 w-4" aria-hidden="true" />Ouvrir la page SQL Distant
      </Link>
    </div>
  );
}
