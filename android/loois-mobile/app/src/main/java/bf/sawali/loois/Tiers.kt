package bf.sawali.loois

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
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

// ================================================================================================================ lot M15 : menu « Tiers » = tables Assurance et PreneurC (SAWALI lot 513)
// Un écran à DEUX onglets (Assurances / Preneurs en charge) : chaque onglet est une liste ; un toucher ouvre la fiche (fenêtre, règle 20), le « + » crée.
// Réservé au superviseur de Biolog ; les écritures passent par SAWALI (Internet) et sont relues par le serveur avant d'afficher « enregistré ». Pas de suppression : on inactive (EstActif).

/** Écran « Tiers » : onglets, recherche, filtre « actifs seulement », ajout (+), actualisation ; ligne de total toujours visible (règle 25). */
@Composable
fun EcranTiers(e: UiEtat, vm: AppViewModel) {
    val type = e.typeTiers
    val liste = e.tiers[type]
    val affichage = remember(liste, e.rechercheTiers, e.tiersActifsSeulement) {
        (liste?.fiches ?: emptyList()).filter { (!e.tiersActifsSeulement || it.actif) && tiersCorrespond(it, e.rechercheTiers) }
            .sortedWith(compareBy<Tiers>({ !it.actif }, { it.nom.lowercase() }))
    }
    val libelleType = if (type == TYPE_ASSURANCE) "assurance" else "preneur en charge"
    Column(Modifier.fillMaxSize()) {
        BarreHaut(titreAvecZone("Tiers", e.statut), { vm.retour() }) {
            IconButton(onClick = { vm.chargerTiers(type) }, enabled = !e.enCours) { Icon(Icons.Filled.Refresh, "Actualiser", tint = Color.White) }
            IconButton(onClick = { vm.ouvrirFicheTiers(null) }, enabled = !e.enCours && liste != null) { Icon(Icons.Filled.AddBusiness, "Ajouter : $libelleType", tint = Color.White) }
        }
        // Les deux listes : un onglet chacune, avec le nombre de fiches déjà lues
        TabRow(selectedTabIndex = if (type == TYPE_ASSURANCE) 0 else 1) {
            Tab(selected = type == TYPE_ASSURANCE, onClick = { vm.choisirTypeTiers(TYPE_ASSURANCE) }, text = { Text("Assurances${e.tiers[TYPE_ASSURANCE]?.let { " (${it.total})" } ?: ""}", fontWeight = FontWeight.SemiBold) })
            Tab(selected = type == TYPE_PRENEUR, onClick = { vm.choisirTypeTiers(TYPE_PRENEUR) }, text = { Text("Preneurs en charge${e.tiers[TYPE_PRENEUR]?.let { " (${it.total})" } ?: ""}", fontWeight = FontWeight.SemiBold) })
        }
        Column(Modifier.padding(horizontal = 12.dp, vertical = 6.dp)) {
            OutlinedTextField(e.rechercheTiers, { vm.changerRechercheTiers(it) }, label = { Text("Rechercher (code, nom, ville)") }, singleLine = true,
                leadingIcon = { Icon(Icons.Filled.Search, null) }, modifier = Modifier.fillMaxWidth())
            Row(verticalAlignment = Alignment.CenterVertically) { Switch(e.tiersActifsSeulement, { vm.filtrerTiersActifs(it) }); Spacer(Modifier.width(8.dp)); Text("Actifs seulement") }
        }
        if (liste == null) Box(Modifier.weight(1f).fillMaxWidth(), Alignment.Center) { Text(if (e.enCours) "Patientez…" else "Touchez Actualiser pour lire la liste.", color = Couleurs.Gris) }
        else LazyColumn(Modifier.weight(1f)) {
            items(affichage, key = { it.id.ifBlank { it.nom } }) { t -> LigneTiers(t, type, liste.assurances, e.ficheTiers?.id == t.id && !e.ficheTiersNouveau) { vm.ouvrirFicheTiers(t) } }
            if (affichage.isEmpty()) item { Text("Aucune fiche ne correspond.", Modifier.padding(16.dp), color = Couleurs.Gris) }
        }
        // Total toujours visible (règle 25) : nombre de fiches affichées (aucune somme : le PPC est un pourcentage et le plafond d'un preneur ne s'additionne pas)
        liste?.let {
            Row(Modifier.fillMaxWidth().background(Color(0xFFE0F2FE)).padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("${affichage.size} fiche(s) · ${affichage.count { f -> f.actif }} active(s)", fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                if (it.tronque) Text("liste limitée", color = Couleurs.OrangeFonce, fontSize = 11.sp)
            }
        }
        PiedVersion()
    }
    e.ficheTiers?.let { FicheTiers(it, e, vm) }
}

/** Une ligne : code en bleu, nom en gras, état écrit (« Actif » vert avec coche / « Inactif » rouge avec croix : jamais la couleur seule), PPC. Sélectionnée = fond orange + texte bleu nuit (règle 3). */
@Composable
fun LigneTiers(t: Tiers, type: String, assurances: List<Specialite>, selectionnee: Boolean, onClick: () -> Unit) {
    val fond = if (selectionnee) Couleurs.Orange else Color.White
    val texte = if (selectionnee) Couleurs.BleuNuit else Color(0xFF0F172A)
    Row(Modifier.fillMaxWidth().background(fond).border(BorderStroke(0.5.dp, Color(0xFFE2E8F0))).clickable(onClick = onClick).padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(t.id.ifBlank { "—" }, color = if (selectionnee) Couleurs.BleuNuit else Couleurs.BleuCiel, fontWeight = FontWeight.Bold)
            Text(t.nom, color = texte, fontWeight = FontWeight.Bold)
            val detail = if (type == TYPE_PRENEUR) listOf(assurances.firstOrNull { it.code == t.codeAssurance }?.libelle ?: t.codeAssurance, t.ville) else listOf(t.telephone, t.email)
            Text(detail.filter { it.isNotBlank() }.joinToString(" · ").ifBlank { "—" }, color = if (selectionnee) Couleurs.BleuNuit else Couleurs.Gris, fontSize = 12.sp)
        }
        Column(horizontalAlignment = Alignment.End) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(if (t.actif) Icons.Filled.CheckCircle else Icons.Filled.Cancel, null, tint = if (selectionnee) Couleurs.BleuNuit else if (t.actif) Couleurs.Vert else Couleurs.Rouge, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(4.dp))
                Text(if (t.actif) "Actif" else "Inactif", color = if (selectionnee) Couleurs.BleuNuit else if (t.actif) Couleurs.Vert else Couleurs.Rouge, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
            }
            Text("PPC ${t.ppc} %", color = texte, fontSize = 11.sp, textAlign = TextAlign.End)
        }
    }
}

/** Fiche d'une assurance ou d'un preneur dans une fenêtre (règle 20). « Enregistrer » n'est actif que si la fiche a changé, avec la mention « modifié, non enregistré » (règle 15). Le code est saisi à la création, jamais modifiable ensuite. */
@Composable
fun FicheTiers(origine: Tiers, e: UiEtat, vm: AppViewModel) {
    val type = e.typeTiers
    val nouveau = e.ficheTiersNouveau
    var t by remember(origine.id, nouveau) { mutableStateOf(origine) }
    val modifie = nouveau || t != origine
    val preneur = type == TYPE_PRENEUR
    val choixAssurances = listOf(Specialite("", "(aucune)")) + (e.tiers[TYPE_ASSURANCE]?.fiches?.map { Specialite(it.id, it.nom.ifBlank { it.id }) } ?: e.tiers[TYPE_PRENEUR]?.assurances ?: emptyList())
    AlertDialog(
        onDismissRequest = { if (!e.enCours) vm.fermerFicheTiers() },
        title = { Text(if (nouveau) (if (preneur) "Nouveau preneur en charge" else "Nouvelle assurance") else (if (preneur) "Fiche preneur en charge" else "Fiche assurance"), fontWeight = FontWeight.Bold) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                // Code : saisi à la création (le serveur suggère le suivant quand les codes existants sont numériques), puis figé
                OutlinedTextField(t.id, { t = t.copy(id = it.trim().take(19)) }, readOnly = !nouveau, enabled = nouveau, label = { Text(if (preneur) "Code preneur *" else "Code assurance *") }, singleLine = true, modifier = Modifier.fillMaxWidth(),
                    supportingText = { if (nouveau) Text("Obligatoire, 19 caractères au plus ; refusé s'il existe déjà.") })
                Row(verticalAlignment = Alignment.CenterVertically) { Switch(t.actif, { t = t.copy(actif = it) }); Spacer(Modifier.width(6.dp)); Text("Actif", fontSize = 13.sp) }
                OutlinedTextField(t.nom, { t = t.copy(nom = it.take(60)) }, label = { Text("Nom *") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                OutlinedTextField(t.adresse, { t = t.copy(adresse = it.take(260)) }, label = { Text("Adresse") }, modifier = Modifier.fillMaxWidth(), minLines = 2)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(t.telephone, { t = t.copy(telephone = it.take(15)) }, label = { Text("Téléphone") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone), modifier = Modifier.weight(1f))
                    OutlinedTextField(t.fax, { t = t.copy(fax = it.take(10)) }, label = { Text("Fax") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone), modifier = Modifier.weight(1f))
                }
                OutlinedTextField(t.email, { t = t.copy(email = it.take(50)) }, label = { Text("E-mail") }, singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email), modifier = Modifier.fillMaxWidth())
                OutlinedTextField(if (t.ppc == 0) "0" else t.ppc.toString(), { s -> t = t.copy(ppc = s.filter { c -> c.isDigit() }.take(3).toIntOrNull() ?: 0) }, label = { Text("PPC % (prise en charge)") }, singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth())
                if (preneur) {
                    // Assurance du preneur : liste FINIE (règle 10) : on voit le nom, on enregistre le code
                    ListeChoix("Assurance", t.codeAssurance, choixAssurances, Modifier.fillMaxWidth()) { t = t.copy(codeAssurance = it.code) }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(t.ville, { t = t.copy(ville = it.take(50)) }, label = { Text("Ville") }, singleLine = true, modifier = Modifier.weight(1f))
                        OutlinedTextField(t.bp, { t = t.copy(bp = it.take(60)) }, label = { Text("B.P.") }, singleLine = true, modifier = Modifier.weight(1f))
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(t.ifu, { t = t.copy(ifu = it.take(15)) }, label = { Text("IFU") }, singleLine = true, modifier = Modifier.weight(1f))
                        OutlinedTextField(t.rccm, { t = t.copy(rccm = it.take(20)) }, label = { Text("RCCM") }, singleLine = true, modifier = Modifier.weight(1f))
                    }
                    OutlinedTextField(formaterNombreSaisi(t.plafond), { s -> t = t.copy(plafond = lireNombreSaisi(s) ?: t.plafond) }, label = { Text("Plafond de consultation") }, singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), modifier = Modifier.fillMaxWidth())
                }
                if (modifie) Text("● modifié, non enregistré", color = Couleurs.OrangeFonce, fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
            }
        },
        confirmButton = { BoutonAction(if (nouveau) "Ajouter" else "Enregistrer", Icons.Filled.Check, !e.enCours && modifie && t.nom.isNotBlank() && t.id.isNotBlank()) { vm.enregistrerTiers(t) } },
        dismissButton = { BoutonAction("Fermer", Icons.Filled.Close, !e.enCours, plein = false) { vm.fermerFicheTiers() } },
    )
}
