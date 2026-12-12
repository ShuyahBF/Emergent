// ListeClientsMulti.jsx — lot 560 : liste déroulante à CHOIX MULTIPLES des clients (tenants), partagée par les numéros autorisés,
// les consignes et le mode Concentration. Aucune case cochée = tous les clients. Les codes sont SANS DOUBLON.
import React, { useEffect, useState } from "react";
import { ChevronDown, Search } from "lucide-react";
import { apiClient } from "@/lib/api";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

/** Clients proposés (comptes « admin » et « superviseur », triés par nom) : [{ id, nom, email }]. `actif=false` = aucune lecture. */
export function useClientsTenants(actif = true) {
  const [clients, setClients] = useState([]);
  useEffect(() => {
    if (!actif) return;
    apiClient.get("/me/access-clients-list")
      .then((r) => setClients((Array.isArray(r.data) ? r.data : []).filter((u) => ["admin", "superviseur"].includes(u.role))
        .map((u) => ({ id: u.id, nom: u.company || u.full_name || u.email, email: u.email })).sort((a, b) => String(a.nom).localeCompare(String(b.nom)))))
      .catch(() => setClients([]));
  }, [actif]);
  return clients;
}

// Lot 462 — LISTE DÉROULANTE à choix multiples des clients (tenants) d'un numéro autorisé.
// Chaque case cochée ajoute le code du client ; la liste des codes est SANS DOUBLON (ensemble). Aucune case cochée = tout SAWALI.
// `clients` = [{ id, nom }] ; `ligne` = { tenants: [codes], tenants_noms: [noms] } ; `onChange(codes, noms)` renvoie les deux listes alignées.
export function ListeClients({ clients, ligne, onChange, sombre = false, largeur = "w-56", libelleTous = "SAWALI (tous les clients)" }) {
  const [ouvert, setOuvert] = useState(false);
  const [q, setQ] = useState("");
  const codes = ligne.tenants || [];
  const noms = ligne.tenants_noms || [];
  const nomDe = (id, i) => clients.find((c) => c.id === id)?.nom || noms[i] || "client inconnu";
  const filtres = clients.filter((c) => `${c.nom} ${c.email || ""}`.toLowerCase().includes(q.trim().toLowerCase()));
  const bascule = (c) => {
    const ensemble = new Set(codes);                         // un ensemble : jamais deux fois le même code
    if (ensemble.has(c.id)) ensemble.delete(c.id); else ensemble.add(c.id);
    const nouveaux = [...ensemble];
    onChange(nouveaux, nouveaux.map((id) => clients.find((x) => x.id === id)?.nom || noms[codes.indexOf(id)] || ""));
  };
  const resume = codes.length === 0 ? libelleTous : codes.length === 1 ? nomDe(codes[0], 0) : `${codes.length} clients`;
  return (
    <Popover open={ouvert} onOpenChange={setOuvert}>
      <PopoverTrigger asChild>
        <button type="button" data-testid="liste-clients" title={codes.map(nomDe).join(", ") || "Tout SAWALI"} className={`inline-flex ${largeur} items-center justify-between gap-1 rounded border p-1 text-left ${sombre ? "border-white/20 bg-slate-800 text-[11px] text-white" : "border-slate-300 bg-white"}`}>
          <span className="truncate">{resume}</span><ChevronDown className="w-4 h-4 shrink-0" />
        </button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-80 space-y-2 p-3">
        <label className="flex items-center gap-1 rounded border border-slate-300 px-2"><Search className="w-4 h-4 text-slate-500" /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Rechercher un client" className="w-full p-1 text-sm outline-none" /></label>
        <ul className="max-h-60 space-y-1 overflow-y-auto text-sm">
          {filtres.map((c) => (
            <li key={c.id}><label className="flex cursor-pointer items-center gap-2 rounded px-1 py-0.5 hover:bg-slate-100"><input type="checkbox" checked={codes.includes(c.id)} onChange={() => bascule(c)} /><span className="truncate">{c.nom}</span></label></li>))}
          {codes.filter((id) => !clients.some((c) => c.id === id)).map((id) => (
            <li key={id}><label className="flex cursor-pointer items-center gap-2 rounded px-1 py-0.5 hover:bg-slate-100"><input type="checkbox" checked onChange={() => bascule({ id })} /><span className="truncate text-amber-700">{nomDe(id, codes.indexOf(id))} (absent de la liste)</span></label></li>))}
          {filtres.length === 0 && <li className="text-slate-500">Aucun client trouvé.</li>}
        </ul>
        <div className="flex items-center justify-between gap-2 boutons-distincts">
          <span className="text-xs text-slate-600">{codes.length === 0 ? "Aucun client coché : tout SAWALI." : `${codes.length} client(s) coché(s)`}</span>
          <button type="button" onClick={() => onChange([], [])} disabled={codes.length === 0} className="rounded-full border border-slate-300 px-3 py-0.5 text-xs disabled:opacity-50">Tout décocher</button>
        </div>
      </PopoverContent>
    </Popover>
  );
}

