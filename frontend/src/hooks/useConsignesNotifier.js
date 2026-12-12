/*
  useConsignesNotifier — lot 554 : notification à l'ARRIVÉE d'un message laissé en réponse à une consigne.
  Relit toutes les 20 s les chiffres de /admin/liluvine-consignes-compteurs (les mêmes que les bulles du menu). Quand le total des messages laissés
  augmente, une notification s'affiche : pastille avec pictogramme (boîte de réception), nom du contact et début du message, bouton « Voir »,
  son discret et notification du navigateur si l'onglet n'est pas au premier plan. Même principe que les nouveaux messages WhatsApp (useWhatsAppNotifier).
  Seuls l'administrateur et le superviseur autorisé la reçoivent (une erreur 403 est ignorée). Au premier passage, on mémorise seulement le total.
*/
import React, { useEffect, useRef } from "react";
import { toast } from "sonner";
import { Inbox } from "lucide-react";
import { apiClient } from "@/lib/api";
import { playSound } from "@/lib/notificationSounds";

const POLL_MS = 20000;

export function useConsignesNotifier(enabled, naviguer, chemin) {
  const dernierTotal = useRef(null);
  const dernierVu = useRef("");            // date du dernier message déjà annoncé
  const nav = useRef(naviguer); nav.current = naviguer;

  useEffect(() => {
    if (!enabled) return undefined;
    let annule = false; let minuteur = null;
    const tour = async () => {
      if (typeof document !== "undefined" && document.hidden && dernierTotal.current !== null) { minuteur = setTimeout(tour, POLL_MS); return; }
      try {
        const r = await apiClient.get("/admin/liluvine-consignes-compteurs");
        const total = (r.data?.messages_traites || 0) + (r.data?.a_traiter || 0);
        if (dernierTotal.current === null) {
          dernierTotal.current = total; dernierVu.current = r.data?.jusqu_a || "";           // premier passage : on mémorise sans notifier
        } else if (total > dernierTotal.current) {
          dernierTotal.current = total;
          window.dispatchEvent(new Event("sawali:consignes-vu"));                              // bulles du menu et cartes relues tout de suite
          // détail des nouveaux messages (contact + début du texte), du plus récent au plus ancien
          let nouveaux = [];
          try {
            const l = await apiClient.get("/admin/liluvine-messages-laisses");
            nouveaux = (l.data?.messages || []).filter((m) => String(m.cree_le || "") > dernierVu.current).slice(0, 3);
            if (l.data?.messages?.length) dernierVu.current = l.data.messages[0].cree_le || dernierVu.current;
          } catch { /* la notification part quand même, sans détail */ }
          const titre = nouveaux.length > 1 ? `${nouveaux.length} nouveaux messages laissés (consigne)` : "Nouveau message laissé (consigne)";
          const detail = nouveaux.length ? nouveaux.map((m) => `${m.nom || "Contact inconnu"} : « ${String(m.message || "").slice(0, 80)} »`).join("\n") : "Un contact a répondu à une consigne.";
          try { if (localStorage.getItem("sawali_wa_notif_sound") !== "off") playSound("bip", null, 0.4); } catch { /* son indisponible */ }
          toast(titre, {
            id: "consigne-message", duration: 12000, icon: React.createElement(Inbox, { className: "h-5 w-5 text-orange-600" }),
            description: detail, action: { label: "Voir", onClick: () => nav.current?.(chemin) },
          });
          if (typeof Notification !== "undefined" && Notification.permission === "granted" && document.visibilityState !== "visible") {
            try {
              const n = new Notification(`SAWALI — ${titre}`, { body: detail, tag: "sawali-consigne", renotify: true, icon: "/favicon.ico" });
              n.onclick = () => { window.focus(); nav.current?.(chemin); n.close(); };
            } catch { /* notification refusée par le navigateur */ }
          }
        } else {
          dernierTotal.current = total;
        }
      } catch { /* droit absent ou réseau : on réessaie au tour suivant */ }
      if (!annule) minuteur = setTimeout(tour, POLL_MS);
    };
    minuteur = setTimeout(tour, 4000);
    return () => { annule = true; if (minuteur) clearTimeout(minuteur); };
  }, [enabled, chemin]);
}
