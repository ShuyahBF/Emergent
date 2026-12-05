package bf.sawali.loois

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// ================================================================================================================ lot M14 : comptes des médecins (table MédecinT, SAWALI lot 510)
// Écrans calqués sur « Liste/Actes des Médecins » et « FICHE Médecins » d'Aizenta / Biolog : colonnes Appelation (code), Titre, Nom, Prénoms, Cellulaire, Spécialité, En activité, Retenue.
// Réservé au superviseur ; les écritures passent par SAWALI (Internet) et sont relues par le serveur avant d'afficher « enregistré ».

/** Liste des médecins : recherche, filtre « en activité », ajout (+), actualisation ; un toucher sur une ligne ouvre la fiche (fenêtre, règle 20). */
@Composable
fun EcranMedecins(e: UiEtat, vm: AppViewModel) {
    val liste = e.medecins
    val affichage = remember(liste, e.rechercheMedecin, e.medecinsActifsSeulement) {
        (liste?.medecins ?: emptyList()).filter { (!e.medecinsActifsSeulement || it.enActivite) && medecinCorrespond(it, e.rechercheMedecin) }
            .sortedWith(compareBy<Medecin>({ !it.enActivite }, { it.nom.lowercase() }, { it.prenoms.lowercase() }))
    }
    Column(Modifier.fillMaxSize()) {
        BarreHaut(titreAvecZone("Médecins", e.statut), { vm.retour() }) {
            IconButton(onClick = { vm.chargerMedecins() }, enabled = !e.enCours) { Icon(Icons.Filled.Refresh, "Actualiser", tint = Color.White) }
            IconButton(onClick = { vm.ouvrirFicheMedecin(null) }, enabled = !e.enCours) { Icon(Icons.Filled.PersonAdd, "Ajouter un médecin", tint = Color.White) }
        }
        Column(Modifier.padding(horizontal = 12.dp, vertical = 6.dp)) {
            OutlinedTextField(e.rechercheMedecin, { vm.changerRechercheMedecin(it) }, label = { Text("Rechercher (code, nom, prénoms, spécialité)") }, singleLine = true,
                leadingIcon = { Icon(Icons.Filled.Search, null) }, modifier = Modifier.fillMaxWidth())
            Row(verticalAlignment = Alignment.CenterVertically) { Switch(e.medecinsActifsSeulement, { vm.filtrerMedecinsActifs(it) }); Spacer(Modifier.width(8.dp)); Text("En activité seulement") }
        }
        if (liste == null) Box(Modifier.weight(1f).fillMaxWidth(), Alignment.Center) { Text(if (e.enCours) "Patientez…" else "Touchez Actualiser pour lire les médecins.", color = Couleurs.Gris) }
        else LazyColumn(Modifier.weight(1f)) {
            items(affichage, key = { it.id.ifBlank { it.nom + it.prenoms } }) { m -> LigneMedecin(m, e.ficheMedecin?.id == m.id && m.id.isNotBlank()) { vm.ouvrirFicheMedecin(m) } }
            if (affichage.isEmpty()) item { Text("Aucun médecin ne correspond.", Modifier.padding(16.dp), color = Couleurs.Gris) }
        }
        // Ligne de totaux toujours visible (règle 25) : nombre de médecins affichés (aucune colonne de montant à additionner : commission et retenue sont des pourcentages)
        liste?.let {
            Row(Modifier.fillMaxWidth().background(Color(0xFFE0F2FE)).padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("${affichage.size} médecin(s) · ${affichage.count { m -> m.enActivite }} en activité", fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                if (it.tronque) Text("liste limitée", color = Couleurs.OrangeFonce, fontSize = 11.sp)
            }
        }
        PiedVersion()
    }
    e.ficheMedecin?.let { FicheMedecin(it, e, vm) }
}

/** Une ligne : code en bleu, nom en gras, état écrit (« En activité » vert avec coche / « Inactif » rouge avec croix : jamais la couleur seule). Sélectionnée = fond orange + texte bleu nuit (règle 3). */
@Composable
fun LigneMedecin(m: Medecin, selectionnee: Boolean, onClick: () -> Unit) {
    val fond = if (selectionnee) Couleurs.Orange else Color.White
    val texte = if (selectionnee) Couleurs.BleuNuit else Color(0xFF0F172A)
    Row(Modifier.fillMaxWidth().background(fond).border(BorderStroke(0.5.dp, Color(0xFFE2E8F0))).clickable(onClick = onClick).padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(m.id.ifBlank { "—" }, color = if (selectionnee) Couleurs.BleuNuit else Couleurs.BleuCiel, fontWeight = FontWeight.Bold)
                Spacer(Modifier.width(8.dp)); Text(m.titre, color = if (selectionnee) Couleurs.BleuNuit else Couleurs.Rouge, fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
            }
            Text("${m.nom} ${m.prenoms}".trim(), color = texte, fontWeight = FontWeight.Bold)
            Text(listOf(m.domaineLibelle, m.cellulaire).filter { it.isNotBlank() }.joinToString(" · ").ifBlank { "—" }, color = if (selectionnee) Couleurs.BleuNuit else Couleurs.Gris, fontSize = 12.sp)
        }
        Column(horizontalAlignment = Alignment.End) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(if (m.enActivite) Icons.Filled.CheckCircle else Icons.Filled.Cancel, null, tint = if (selectionnee) Couleurs.BleuNuit else if (m.enActivite) Couleurs.Vert else Couleurs.Rouge, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(4.dp))
                Text(if (m.enActivite) "En activité" else "Inactif", color = if (selectionnee) Couleurs.BleuNuit else if (m.enActivite) Couleurs.Vert else Couleurs.Rouge, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
            }
            Text("Retenue ${formaterQuantite(m.retenue)} %", color = texte, fontSize = 11.sp, textAlign = TextAlign.End)
        }
    }
}

/** Liste déroulante à choix fini (règle 10) : on voit l'INTITULÉ, on enregistre le CODE. Une valeur déjà enregistrée mais absente de la liste reste sélectionnable (affichée telle quelle). */
@Composable
fun ListeChoix(etiquette: String, valeur: String, choix: List<Specialite>, modifier: Modifier = Modifier, onChange: (Specialite) -> Unit) {
    var ouvert by remember { mutableStateOf(false) }
    val options = if (valeur.isBlank() || choix.any { it.code == valeur }) choix else choix + Specialite(valeur, valeur)
    val affiche = options.firstOrNull { it.code == valeur }?.libelle ?: valeur
    Box(modifier) {
        OutlinedTextField(affiche, {}, readOnly = true, label = { Text(etiquette) }, maxLines = 2, modifier = Modifier.fillMaxWidth(), trailingIcon = { Icon(Icons.Filled.ArrowDropDown, null) })   // champ assez haut pour un libellé long (2 lignes)
        Box(Modifier.matchParentSize().clickable { ouvert = true })
        DropdownMenu(ouvert, { ouvert = false }, modifier = Modifier.heightIn(max = 420.dp)) {    // menu haut, défilant : tout le contenu s'affiche
            options.forEach { o -> DropdownMenuItem(text = { Text(o.libelle, maxLines = 3) }, onClick = { onChange(o); ouvert = false }) }
        }
    }
}

/** Liste déroulante des titres (liste finie ; « Autre… » pour un titre hors liste). */
@Composable
fun ListeTitre(valeur: String, modifier: Modifier = Modifier, onChange: (String) -> Unit) {
    var ouvert by remember { mutableStateOf(false) }
    var libre by remember { mutableStateOf(false) }
    val options = (TITRES_MEDECIN + valeur).filter { it.isNotBlank() }.distinct()
    Box(modifier) {
        if (libre) OutlinedTextField(valeur, { onChange(it.take(10)) }, label = { Text("Titre") }, singleLine = true, modifier = Modifier.fillMaxWidth(), trailingIcon = { IconButton(onClick = { libre = false }) { Icon(Icons.Filled.Close, "Revenir à la liste") } })
        else {
            OutlinedTextField(valeur, {}, readOnly = true, label = { Text("Titre") }, singleLine = true, modifier = Modifier.fillMaxWidth(), trailingIcon = { Icon(Icons.Filled.ArrowDropDown, null) })
            Box(Modifier.matchParentSize().clickable { ouvert = true })
            DropdownMenu(ouvert, { ouvert = false }) {
                options.forEach { o -> DropdownMenuItem(text = { Text(o) }, onClick = { onChange(o); ouvert = false }) }
                DropdownMenuItem(text = { Text("Autre…") }, onClick = { libre = true; ouvert = false })
            }
        }
    }
}

/** Fiche d'un médecin dans une fenêtre (règle 20). « Enregistrer » n'est actif que si la fiche a changé, avec la mention « modifié, non enregistré » (règle 15). Le code n'est jamais modifiable. */
@Composable
fun FicheMedecin(origine: Medecin, e: UiEtat, vm: AppViewModel) {
    var m by remember(origine.id) { mutableStateOf(origine) }
    var confirmerSuppression by remember { mutableStateOf(false) }
    val nouveau = origine.id.isBlank()
    val modifie = m != origine
    fun nombre(t: String, repli: Double) = lireNombreSaisi(t) ?: repli
    AlertDialog(
        onDismissRequest = { if (!e.enCours) vm.fermerFicheMedecin() },
        title = { Text(if (nouveau) "Nouveau médecin" else "Fiche médecin", fontWeight = FontWeight.Bold) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                OutlinedTextField(if (nouveau) "(attribué à l'enregistrement)" else m.id, {}, readOnly = true, enabled = false, label = { Text("Appelation / Code / Matricule") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    ListeTitre(m.titre, Modifier.weight(1f)) { m = m.copy(titre = it) }
                    Row(Modifier.weight(1.4f), verticalAlignment = Alignment.CenterVertically) { Switch(m.enActivite, { m = m.copy(enActivite = it) }); Spacer(Modifier.width(6.dp)); Text("En activité", fontSize = 13.sp) }
                }
                OutlinedTextField(m.nom, { m = m.copy(nom = it.uppercase().take(30)) }, label = { Text("Nom *") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(m.prenoms, { m = m.copy(prenoms = it.uppercase().take(50)) }, label = { Text("Prénoms") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(m.adresse, { m = m.copy(adresse = it.take(260)) }, label = { Text("Adresse") }, modifier = Modifier.fillMaxWidth(), minLines = 2)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(m.cellulaire, { m = m.copy(cellulaire = it.take(10)) }, label = { Text("Cellulaire") }, singleLine = true, keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = KeyboardType.Phone), modifier = Modifier.weight(1f))
                    OutlinedTextField(m.telephone, { m = m.copy(telephone = it.take(15)) }, label = { Text("Téléphone") }, singleLine = true, keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = KeyboardType.Phone), modifier = Modifier.weight(1f))
                }
                OutlinedTextField(m.email, { m = m.copy(email = it.take(60)) }, label = { Text("E-mail") }, singleLine = true, keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = KeyboardType.Email), modifier = Modifier.fillMaxWidth())
                // Spécialité : liste FINIE (table Prestations) : on voit l'intitulé, on enregistre le code (pas de saisie libre)
                ListeChoix("Spécialité", m.domaine, e.medecins?.domaines ?: emptyList(), Modifier.fillMaxWidth()) { m = m.copy(domaine = it.code, domaineLibelle = it.libelle) }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(formaterNombreSaisi(m.commission), { m = m.copy(commission = nombre(it, m.commission)) }, label = { Text("Commission % ") }, singleLine = true, keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = KeyboardType.Decimal), modifier = Modifier.weight(1f))
                    OutlinedTextField(formaterNombreSaisi(m.retenue), { m = m.copy(retenue = nombre(it, m.retenue)) }, label = { Text("Retenue libératoire %") }, singleLine = true, keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = KeyboardType.Decimal), modifier = Modifier.weight(1f))
                }
                if (modifie) Text("● modifié, non enregistré", color = Couleurs.OrangeFonce, fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
                if (!nouveau) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(top = 4.dp)) {
                        BoutonAction(if (origine.enActivite) "Inactiver" else "Réactiver", if (origine.enActivite) Icons.Filled.PersonOff else Icons.Filled.Person, !e.enCours && !modifie, plein = false) { vm.activiteMedecin(origine, !origine.enActivite) }
                        OutlinedButton(onClick = { confirmerSuppression = true }, enabled = !e.enCours && !modifie, colors = ButtonDefaults.outlinedButtonColors(contentColor = Couleurs.Rouge)) {
                            Icon(Icons.Filled.Delete, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Supprimer")
                        }
                    }
                    if (modifie) Text("Enregistrez d'abord vos modifications pour inactiver ou supprimer.", color = Couleurs.Gris, fontSize = 11.sp)
                }
            }
        },
        confirmButton = { BoutonAction(if (nouveau) "Ajouter" else "Enregistrer", Icons.Filled.Check, !e.enCours && (nouveau || modifie) && m.nom.isNotBlank()) { vm.enregistrerMedecin(m) } },
        dismissButton = { BoutonAction("Fermer", Icons.Filled.Close, !e.enCours, plein = false) { vm.fermerFicheMedecin() } },
    )
    if (confirmerSuppression) AlertDialog(
        onDismissRequest = { confirmerSuppression = false },
        title = { Text("Supprimer ce médecin ?") },
        text = { Text("${origine.titre} ${origine.nom} ${origine.prenoms} (code ${origine.id}) sera supprimé de la base. Impossible s'il est déjà utilisé dans des reçus : inactivez-le alors.") },
        confirmButton = { BoutonAction("Supprimer", Icons.Filled.Delete, !e.enCours) { confirmerSuppression = false; vm.supprimerMedecin(origine) } },
        dismissButton = { BoutonAction("Annuler", Icons.Filled.Close, plein = false) { confirmerSuppression = false } },
    )
}
