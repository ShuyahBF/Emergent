package bf.sawali.loois

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// ================================================================================================================ lot M16 : Registre des prestations (SAWALI lot 514)
// Pour la COMPTABILITÉ (superviseur de Biolog) : on liste les lignes des reçus (R-…) d'une période, on filtre (médecin, catégorie, patient, n° de reçu) et on CORRIGE le médecin associé à une prestation
// (la caisse met MA alors que MB a réellement exercé), avant les états d'honoraires. Même fonction que « Registre des Prestations » de Loois Windows (écran calqué sur la capture de Biolog du 05/12/2026).
// Lecture PAR PAGES de 200 reçus (« Charger la suite ») ; la correction écrit Realisé_par ET IdentitéPrestataire, relues par SAWALI avant d'afficher « corrigé ».

private const val AUCUN = "__aucun__"       // choix « aucun prestataire » dans la fenêtre de correction (code vide côté serveur)

/** Écran « Registre des Prestations » : filtres, liste cochable, total toujours visible (règle 25), correction du prestataire en fenêtre (règle 20). */
@Composable
fun EcranRegistre(e: UiEtat, vm: AppViewModel) {
    val r = e.registre ?: RegistreUi()
    val choisies = r.lignes.filter { it.cle in r.selection }
    Column(Modifier.fillMaxSize()) {
        BarreHaut(titreAvecZone("Registre des Prestations", e.statut), { vm.retour() }) {
            IconButton(onClick = { vm.reinitialiserRegistre() }) { Icon(Icons.Filled.RestartAlt, "Réinitialiser les filtres et la fenêtre", tint = Color.White) }
            IconButton(onClick = { vm.chargerRegistre() }, enabled = !e.enCours) { Icon(Icons.Filled.Refresh, "Actualiser le registre", tint = Color.White) }
        }
        // --- critères : bloc qui SE REPLIE dès que la recherche est lancée (plus de place pour les résultats) ---
        val nomMedecin = if (r.medecin.isBlank()) "tous les médecins" else if (r.medecin == SANS_PRESTATAIRE) "sans prestataire" else r.medecins.firstOrNull { it.code == r.medecin }?.identite ?: r.medecin
        val nomClient = if (r.client.isBlank()) "" else " · ${r.souscripteurs.firstOrNull { it.code == r.client }?.libelle ?: r.client}"
        Row(Modifier.fillMaxWidth().background(Color(0xFFEFF6FF)).clickable { vm.basculerCriteresRegistre() }.padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Filled.FilterAlt, null, tint = Couleurs.BleuCiel)
            Spacer(Modifier.width(8.dp))
            Text(if (r.criteresOuverts) "Critères de recherche" else "${r.debut} → ${r.fin} · $nomMedecin$nomClient", Modifier.weight(1f), fontWeight = FontWeight.SemiBold, fontSize = 13.sp, maxLines = 2)
            Icon(if (r.criteresOuverts) Icons.Filled.ExpandLess else Icons.Filled.ExpandMore, if (r.criteresOuverts) "Replier les critères" else "Déplier les critères")
        }
        if (r.criteresOuverts) Column(Modifier.verticalScroll(rememberScrollState()).weight(1f, fill = false).padding(horizontal = 12.dp, vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(r.debut, { vm.filtresRegistre(debut = it.take(10)) }, label = { Text("Du (AAAA-MM-JJ)") }, singleLine = true, modifier = Modifier.weight(1f))
                OutlinedTextField(r.fin, { vm.filtresRegistre(fin = it.take(10)) }, label = { Text("Au (AAAA-MM-JJ)") }, singleLine = true, modifier = Modifier.weight(1f))
            }
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
                PERIODES_REGISTRE.forEach { nom -> AssistChip(onClick = { val (d, f) = periodeRegistre(nom); vm.filtresRegistre(debut = d, fin = f) }, label = { Text(nom, fontSize = 12.sp) }) }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(r.patient, { vm.filtresRegistre(patient = it.take(60).uppercase()) }, label = { Text("Patient") }, singleLine = true, leadingIcon = { Icon(Icons.Filled.Search, null) }, modifier = Modifier.weight(1.4f))
                OutlinedTextField(r.recu, { vm.filtresRegistre(recu = it.take(20)) }, label = { Text("Reçu N°") }, singleLine = true, modifier = Modifier.weight(1f))
            }
            val choixMedecin = listOf(Specialite("", "(Tous les médecins)"), Specialite(SANS_PRESTATAIRE, "(Sans prestataire)")) + r.medecins.map { Specialite(it.code, it.identite) }
            ListeChoix("Médecin / Spécialiste", r.medecin, choixMedecin, Modifier.fillMaxWidth()) { vm.filtresRegistre(medecin = it.code) }
            ListeChoix("Catégorie / Domaine", r.domaine, listOf(Specialite("", "(Toutes les catégories)")) + r.domaines, Modifier.fillMaxWidth()) { vm.filtresRegistre(domaine = it.code) }
            // souscripteur = colonne « Code Client » de VenteClinique (liste PreneurC lue par SAWALI à la première recherche)
            ListeChoix("Souscripteur (Code Client)", r.client, listOf(Specialite("", "(Tous les souscripteurs)")) + r.souscripteurs, Modifier.fillMaxWidth()) { vm.filtresRegistre(client = it.code) }
            BoutonAction("Réinitialiser les filtres et la fenêtre", Icons.Filled.RestartAlt, true, plein = false) { vm.reinitialiserRegistre() }
        }
        // --- liste ---
        if (r.lu) Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = r.vue == "pieces", onClick = { vm.basculerVueRegistre("pieces") }, leadingIcon = { Icon(Icons.Filled.Receipt, null, Modifier.size(16.dp)) }, label = { Text("Reçus et factures", fontSize = 12.sp) })
            FilterChip(selected = r.vue == "lignes", onClick = { vm.basculerVueRegistre("lignes") }, leadingIcon = { Icon(Icons.Filled.ViewList, null, Modifier.size(16.dp)) }, label = { Text("Lignes de prestations", fontSize = 12.sp) })
        }
        if (r.lu && r.vue == "pieces") {
            // Lot M20 : une ligne par reçu ou facture d'hospitalisation ; le détail ne s'ouvre que sur demande (double toucher, appui long ou « Ouvrir »)
            val d = e.documents
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 12.dp, vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (d.critere.isBlank()) Text("Saisissez un patient ou un n° de reçu puis touchez la loupe : la liste des reçus et des factures d'hospitalisation s'affichera ici.", color = Couleurs.Gris)
                if (d.progression.isNotBlank()) Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp, color = Couleurs.Orange); Spacer(Modifier.width(8.dp)); Text(d.progression, fontSize = 13.sp, modifier = Modifier.weight(1f))
                    IconButton(onClick = { vm.annulerDocument() }) { Icon(Icons.Filled.Cancel, "Annuler la recherche", tint = Couleurs.Rouge) }
                }
                if (d.erreur.isNotBlank()) Text("Recherche interrompue : ${d.erreur}", color = Couleurs.Rouge, fontSize = 13.sp)
                if (d.avertissement.isNotBlank()) Text("⚠ ${d.avertissement}", color = Couleurs.Rouge, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                if (d.trouvees.isNotEmpty()) TableauPiecesTrouvees(e, vm)
                else if (d.critere.isNotBlank() && d.progression.isBlank() && d.erreur.isBlank()) Text("Aucun reçu ni aucune facture d'hospitalisation ne répond à « ${d.critere} » sur la période.", color = Couleurs.Gris)
                if (r.medecin.isNotBlank() || r.domaine.isNotBlank() || r.client.isNotBlank()) Text("Les filtres médecin, catégorie et souscripteur ne s'appliquent qu'aux lignes de prestations.", color = Couleurs.Gris, fontSize = 11.sp)
            }
            FenetreApercuRecu(e, vm)
        } else if (!r.lu) Box(Modifier.weight(1f).fillMaxWidth(), Alignment.Center) { Text(if (e.enCours) "Patientez…" else "Choisissez les critères puis touchez la loupe.", color = Couleurs.Gris) }
        else LazyColumn(Modifier.weight(1f)) {
            items(r.lignes, key = { it.cle }) { l -> LigneRegistreUi(l, l.cle in r.selection) { vm.basculerLigneRegistre(l.cle) } }
            if (r.lignes.isEmpty()) item { Text("Aucune ligne ne correspond.", Modifier.padding(16.dp), color = Couleurs.Gris) }
        }
        // --- total toujours visible (règle 25) : lignes, quantités et montant des lignes (parts assuré / assureur : par reçu, jamais additionnées ligne à ligne) ---
        if (r.lu && r.vue == "lignes") Row(Modifier.fillMaxWidth().background(Color(0xFFE0F2FE)).padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text("${r.lignes.size} ligne(s) · Qté ${formaterNombreSaisi(r.lignes.sumOf { it.quantite })} · ${milliers(r.lignes.sumOf { it.montant })} F", fontWeight = FontWeight.Bold, fontSize = 13.sp, modifier = Modifier.weight(1f))
            if (r.aSuite) TextButton(onClick = { vm.chargerRegistre(suite = true) }, enabled = !e.enCours) { Icon(Icons.Filled.ExpandMore, null, Modifier.size(18.dp)); Spacer(Modifier.width(4.dp)); Text("Charger la suite") }
        }
        Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            // pictogramme de recherche : lance la lecture du registre avec les critères choisis (remplace « Tout sélectionner »)
            FilledIconButton(onClick = { vm.chargerRegistre() }, enabled = !e.enCours, modifier = Modifier.size(48.dp), colors = IconButtonDefaults.filledIconButtonColors(containerColor = Couleurs.BleuCiel)) {
                Icon(Icons.Filled.Search, "Lancer la recherche", tint = Color.White)
            }
            Spacer(Modifier.weight(1f))
            BoutonAction("Corriger le prestataire (${choisies.size})", Icons.Filled.EditNote, !e.enCours && choisies.isNotEmpty()) { vm.ouvrirCorrectionRegistre() }
        }
        PiedVersion()
    }
    if (r.correction) FenetreCorrectionRegistre(r, choisies, e, vm)
}

/** Ligne du registre : case, référence (bleu), date, prestataire (rouge s'il manque), produit, quantité × prix, patient, dossier. Sélectionnée = fond orange + texte bleu nuit (règle 3). */
@Composable
fun LigneRegistreUi(l: LigneRegistre, selectionnee: Boolean, onClick: () -> Unit) {
    val texte = if (selectionnee) Couleurs.BleuNuit else Color(0xFF0F172A)
    val gris = if (selectionnee) Couleurs.BleuNuit else Couleurs.Gris
    Row(Modifier.fillMaxWidth().background(if (selectionnee) Couleurs.Orange else Color.White).border(BorderStroke(0.5.dp, Color(0xFFE2E8F0))).clickable(onClick = onClick).padding(horizontal = 8.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Checkbox(selectionnee, { onClick() })
        Column(Modifier.weight(1f)) {
            Text("${l.reference} · ${l.date.takeLast(5).split("-").reversed().joinToString("/")}", color = if (selectionnee) Couleurs.BleuNuit else Couleurs.BleuCiel, fontWeight = FontWeight.Bold, fontSize = 13.sp)
            Text(l.produit, color = texte, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
            Text(if (l.prestataire.isBlank()) "Prestataire : — (aucun)" else "Prestataire : ${l.prestataire}", color = if (l.prestataire.isBlank() && !selectionnee) Couleurs.Rouge else texte, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            Text("${l.patient} · Dossier ${l.dossier.ifBlank { "—" }}", color = gris, fontSize = 12.sp)
        }
        Column(horizontalAlignment = Alignment.End) {
            Text("${formaterNombreSaisi(l.quantite)} × ${milliers(l.prix)}", color = texte, fontSize = 12.sp, textAlign = TextAlign.End)
            Text(milliers(l.montant), color = if (selectionnee) Couleurs.BleuNuit else Couleurs.Vert, fontWeight = FontWeight.Bold, fontSize = 13.sp, textAlign = TextAlign.End)
        }
    }
}

/** Fenêtre « Corriger le prestataire » : liste des médecins actifs (+ « aucun prestataire »), confirmation, « Fermer » toujours présent. Rien n'est écrit avant « Corriger ». */
@Composable
fun FenetreCorrectionRegistre(r: RegistreUi, choisies: List<LigneRegistre>, e: UiEtat, vm: AppViewModel) {
    var code by remember { mutableStateOf<String?>(null) }
    val options = listOf(Specialite(AUCUN, "(aucun prestataire)")) + r.medecins.filter { it.actif }.map { Specialite(it.code, it.identite) }
    val actuels = choisies.map { it.prestataire.ifBlank { "(aucun)" } }.distinct().take(3).joinToString(" ; ")
    val recus = choisies.map { it.reference }.distinct().let { l -> l.take(4).joinToString(" ; ") + if (l.size > 4) " … (+${l.size - 4})" else "" }
    AlertDialog(
        onDismissRequest = { if (!e.enCours) vm.fermerCorrectionRegistre() },
        title = { Text("Corriger le prestataire", fontWeight = FontWeight.Bold) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                // rappel de ce que l'on change, EN BLEU, au-dessus de la liste : prestataire en cours de correction + numéro(s) de reçu
                Column(Modifier.fillMaxWidth().background(Color(0xFFEFF6FF)).padding(8.dp)) {
                    Text("Reçu : $recus", color = Couleurs.BleuCiel, fontWeight = FontWeight.Bold, fontSize = 13.sp)
                    Text("Prestataire actuel : $actuels", color = Couleurs.BleuCiel, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                    Text("${choisies.size} ligne(s) sélectionnée(s)", color = Couleurs.Gris, fontSize = 12.sp)
                }
                ListeChoix("Nouveau prestataire *", code ?: "", options, Modifier.fillMaxWidth()) { code = it.code }
                Text("Écrit « Realisé_par » (code) et « IdentitéPrestataire » (Nom Prénoms (Titre)) dans A_Acheté ; SAWALI relit chaque ligne pour confirmer.", color = Couleurs.Gris, fontSize = 11.sp)
                if (code != null) Text("● à enregistrer", color = Couleurs.OrangeFonce, fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
            }
        },
        confirmButton = { BoutonAction("Corriger", Icons.Filled.Check, !e.enCours && code != null) { val c = code; if (c != null) vm.corrigerRegistre(if (c == AUCUN) "" else c) } },
        dismissButton = { BoutonAction("Fermer", Icons.Filled.Close, !e.enCours, plein = false) { vm.fermerCorrectionRegistre() } },
    )
}
