# -*- coding: utf-8 -*-
"""QTransmit — fenêtre : inventaire du projet, options du paquet, création."""
import os

from qgis.core import QgsProject, QgsSettings, QgsMessageLog, Qgis
from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QColor, QBrush, QDesktopServices
from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGroupBox, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem,
    QRadioButton, QButtonGroup, QComboBox, QCheckBox, QLineEdit, QFileDialog, QProgressBar,
    QMessageBox, QHeaderView, QApplication, QGridLayout, QAbstractItemView,
)

from . import charte_wgs as CW
from . import moteur as M

TITRE = "QTransmit"
CLE = "QTransmit/"
ROLE = Qt.ItemDataRole.UserRole
COCHE = Qt.CheckState.Checked
DECOCHE = Qt.CheckState.Unchecked


def _exec(boite):
    return (boite.exec_ if hasattr(boite, "exec_") else boite.exec)()


def ouvrir_dans_finder(chemin):
    """Ouvre le dossier (ou le dossier qui contient le fichier) dans l'explorateur du système."""
    dossier = chemin if os.path.isdir(chemin) else os.path.dirname(chemin)
    if not QDesktopServices.openUrl(QUrl.fromLocalFile(dossier)):
        QgsMessageLog.logMessage("Ouverture impossible : %s" % dossier, TITRE, Qgis.Warning)


class QTransmitDialog(QDialog):

    def __init__(self, iface, parent=None):
        super().__init__(parent or iface.mainWindow())
        self.iface = iface
        self.analyse = None
        self._annuler = False
        self._en_cours = False
        self.setWindowTitle("QTransmit : transmettre un projet QGIS")
        self.resize(980, 760)
        CW.charger_polices()
        CW.appliquer_theme(QgsSettings().value(CLE + "sombre", False, type=bool))
        self.setObjectName("QTransmit")
        self.setStyleSheet(CW.feuille_de_style())
        self._construire()

    # ------------------------------------------------------------------ interface
    def _construire(self):
        s = QgsSettings()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 10)
        lay.setSpacing(2)
        self.entete = CW.EnTete("QTransmit", "Le projet et tout ce dont il dépend, dans un seul paquet")
        self.entete.cb_sombre.setChecked(s.value(CLE + "sombre", False, type=bool))
        self.entete.cb_sombre.toggled.connect(self._changer_theme)
        lay.addWidget(self.entete)

        # 01 — projet et inventaire
        g = QGroupBox("01 — FICHIERS DU PROJET")
        v = QVBoxLayout(g)
        h = QHBoxLayout()
        self.lbl_projet = QLabel()
        self.lbl_projet.setObjectName("etat")
        self.lbl_projet.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        h.addWidget(self.lbl_projet, 1)
        self.btn_analyser = QPushButton("Actualiser")
        self.btn_analyser.setToolTip("Relire le projet enregistré et refaire l'inventaire")
        self.btn_analyser.clicked.connect(self.analyser)
        h.addWidget(self.btn_analyser)
        v.addLayout(h)

        self.arbre = QTreeWidget()
        self.arbre.setColumnCount(4)
        self.arbre.setHeaderLabels(["FICHIER", "TAILLE", "UTILISÉ PAR", "EMPLACEMENT D'ORIGINE"])
        self.arbre.setAlternatingRowColors(True)
        self.arbre.setUniformRowHeights(True)
        self.arbre.setIndentation(22)
        self.arbre.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        hd = self.arbre.header()
        hd.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        hd.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hd.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        hd.setStretchLastSection(True)
        self.arbre.setColumnWidth(0, 300)
        self.arbre.setColumnWidth(2, 220)
        self.arbre.itemChanged.connect(self._coche_changee)
        v.addWidget(self.arbre, 1)

        h = QHBoxLayout()
        self.lbl_resume = QLabel()
        self.lbl_resume.setObjectName("legende")
        h.addWidget(self.lbl_resume, 1)
        self.btn_ajouter = QPushButton("Ajouter des fichiers…")
        self.btn_ajouter.setToolTip("Joindre d'autres fichiers au paquet (modèles .qpt, notes, documents…)")
        self.btn_ajouter.clicked.connect(self._ajouter)
        self.btn_retirer = QPushButton("Retirer")
        self.btn_retirer.setToolTip("Retirer les fichiers ajoutés sélectionnés")
        self.btn_retirer.clicked.connect(self._retirer)
        h.addWidget(self.btn_ajouter)
        h.addWidget(self.btn_retirer)
        v.addLayout(h)
        lay.addWidget(g, 1)

        # 02 — options
        g = QGroupBox("02 — PAQUET")
        grid = QGridLayout(g)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)

        grid.addWidget(QLabel("Type"), 0, 0)
        ht = QHBoxLayout()
        self.rb_dossier = QRadioButton("Dossier")
        self.rb_zip = QRadioButton("Archive ZIP")
        self.grp_type = QButtonGroup(self)
        self.grp_type.addButton(self.rb_dossier)
        self.grp_type.addButton(self.rb_zip)
        (self.rb_zip if s.value(CLE + "zip", True, type=bool) else self.rb_dossier).setChecked(True)
        ht.setSpacing(28)
        ht.addWidget(self.rb_dossier)
        ht.addWidget(self.rb_zip)
        ht.addStretch(1)
        grid.addLayout(ht, 0, 1)

        grid.addWidget(QLabel("Rangement"), 1, 0)
        self.cb_structure = QComboBox()
        for code, lib in M.STRUCTURES:
            self.cb_structure.addItem(lib, code)
        i = self.cb_structure.findData(s.value(CLE + "structure", "organisee"))
        self.cb_structure.setCurrentIndex(max(0, i))
        grid.addWidget(self.cb_structure, 1, 1)

        grid.addWidget(QLabel("Dossier de sortie"), 2, 0)
        hs = QHBoxLayout()
        self.ed_sortie = QLineEdit(s.value(CLE + "sortie", ""))
        self.ed_sortie.setPlaceholderText("dossier du projet")
        b = QPushButton("…")
        b.setObjectName("parcourir")
        b.clicked.connect(self._choisir_sortie)
        hs.addWidget(self.ed_sortie, 1)
        hs.addWidget(b)
        grid.addLayout(hs, 2, 1)

        grid.addWidget(QLabel("Nom du paquet"), 3, 0)
        self.ed_nom = QLineEdit()
        grid.addWidget(self.ed_nom, 3, 1)

        opts = QGridLayout()
        opts.setHorizontalSpacing(24)
        self.cb_polices = QCheckBox("Inclure les polices")
        self.cb_polices.setChecked(s.value(CLE + "polices", True, type=bool))
        self.cb_polices.setToolTip("Copier les fichiers des polices utilisées (étiquettes, mises en page)")
        self.cb_polices.toggled.connect(self._polices_basculees)
        self.cb_memoire = QCheckBox("Enregistrer les couches temporaires")
        self.cb_memoire.setChecked(s.value(CLE + "memoire", True, type=bool))
        self.cb_memoire.setToolTip("Les couches « temporaires » sont écrites dans donnees/couches_temporaires.gpkg")
        self.cb_verifier = QCheckBox("Vérifier le paquet")
        self.cb_verifier.setChecked(s.value(CLE + "verifier", True, type=bool))
        self.cb_verifier.setToolTip("Rouvrir le projet du paquet à part et contrôler chaque couche")
        self.cb_ouvrir = QCheckBox("Ouvrir le dossier à la fin")
        self.cb_ouvrir.setChecked(s.value(CLE + "ouvrir", True, type=bool))
        opts.addWidget(self.cb_polices, 0, 0)
        opts.addWidget(self.cb_memoire, 0, 1)
        opts.addWidget(self.cb_verifier, 1, 0)
        opts.addWidget(self.cb_ouvrir, 1, 1)
        grid.addLayout(opts, 4, 0, 1, 2)
        grid.setColumnStretch(1, 1)
        lay.addWidget(g)

        # pied : progression + action
        self.barre = QProgressBar()
        self.barre.setTextVisible(False)
        self.barre.setRange(0, 100)
        self.barre.setValue(0)
        lay.addSpacing(6)
        lay.addWidget(self.barre)
        h = QHBoxLayout()
        self.etat = QLabel("")
        self.etat.setObjectName("etat")
        h.addWidget(self.etat, 1)
        self.btn_annuler = QPushButton("Fermer")
        self.btn_annuler.clicked.connect(self._annuler_ou_fermer)
        self.btn_creer = QPushButton("Créer le paquet")
        self.btn_creer.setObjectName("actionPrincipale")
        self.btn_creer.clicked.connect(self.creer)
        h.addWidget(self.btn_annuler)
        h.addWidget(self.btn_creer)
        lay.addSpacing(4)
        lay.addLayout(h)

    def _changer_theme(self, sombre):
        s = QgsSettings()
        s.setValue(CLE + "sombre", bool(sombre))
        s.sync()
        CW.appliquer_theme(sombre)
        self.setStyleSheet(CW.feuille_de_style())
        self.entete.rafraichir()
        if self.analyse:
            self._remplir()

    # ------------------------------------------------------------------ analyse
    def showEvent(self, ev):
        super().showEvent(ev)
        if not self._en_cours:
            self.analyser()

    def _projet_pret(self):
        """Le projet doit être enregistré : on lit le fichier sur le disque."""
        pj = QgsProject.instance()
        if not pj.fileName():
            r = QMessageBox.question(self, TITRE, "Le projet n'a jamais été enregistré.\n"
                                     "Enregistrer le projet maintenant ?")
            if r != QMessageBox.StandardButton.Yes:
                return False
            self.iface.actionSaveProject().trigger()
            return bool(pj.fileName())
        if pj.isDirty():
            box = QMessageBox(QMessageBox.Icon.Question, TITRE,
                              "Le projet contient des modifications non enregistrées.", parent=self)
            box.setInformativeText("Le paquet est fait à partir du projet enregistré sur le disque.")
            box.setStyleSheet(CW.feuille_boite())
            b_save = box.addButton("Enregistrer", QMessageBox.ButtonRole.AcceptRole)
            b_sans = box.addButton("Continuer sans enregistrer", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton("Annuler", QMessageBox.ButtonRole.RejectRole)
            _exec(box)
            if box.clickedButton() is b_save:
                pj.write()
                return True
            return box.clickedButton() is b_sans
        return True

    def analyser(self):
        if self._en_cours:
            return
        pj = QgsProject.instance()
        chemin = pj.fileName()
        if not chemin or not os.path.isfile(chemin):
            self.analyse = None
            self.lbl_projet.setText("Aucun projet enregistré : enregistrez le projet puis cliquez sur Actualiser.")
            self.arbre.clear()
            self.lbl_resume.setText("")
            self.btn_creer.setEnabled(False)
            return
        self.lbl_projet.setText(chemin)
        self.etat.setText("Inventaire du projet…")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        anciens = list(self.analyse.supplementaires) if self.analyse else []
        exclus = {k for k, e in self.analyse.elements.items() if not e.inclus} if self.analyse else set()
        try:
            QApplication.processEvents()
            a = M.analyser(chemin, inclure_polices=True)
            for p in anciens:
                if os.path.exists(p):
                    M.ajouter_supplementaire(a, p)
                    a.supplementaires.append(p)
            for k in exclus:
                if k in a.elements:
                    a.elements[k].inclus = False
            if not self.cb_polices.isChecked():
                for e in a.elements.values():
                    if e.categorie == "polices":
                        e.inclus = False
            self.analyse = a
        except M.ErreurTransmission as err:
            self.analyse = None
            self.etat.setText(str(err))
            return
        except Exception as err:
            self.analyse = None
            self.etat.setText("Lecture du projet impossible : %s" % err)
            return
        finally:
            QApplication.restoreOverrideCursor()
        if not self.ed_nom.text().strip() or self.ed_nom.property("auto"):
            self.ed_nom.setText("%s_transmission" % a.nom)
            self.ed_nom.setProperty("auto", True)
        self.ed_sortie.setPlaceholderText(a.dossier_projet)
        self._remplir()
        self.btn_creer.setEnabled(True)
        self.etat.setText("Prêt.")

    def _remplir(self):
        a = self.analyse
        T = CW.THEME
        gris = QBrush(QColor(T["secondaire"]))
        rouge = QBrush(QColor("#D64545"))
        self.arbre.blockSignals(True)
        self.arbre.clear()
        par = a.elements_par_categorie()
        for cat, lib in M.CATEGORIES:
            liste = par.get(cat) or []
            if not liste:
                continue
            racine = QTreeWidgetItem(self.arbre, ["%s (%d)" % (lib, len(liste))])
            racine.setFlags(racine.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate)
            racine.setCheckState(0, DECOCHE)   # état recalculé d'après les fichiers (tri-état)
            racine.setData(0, ROLE, ("categorie", cat))
            f = racine.font(0)
            f.setBold(True)
            racine.setFont(0, f)
            for e in liste:
                nom = os.path.basename(e.chemin.rstrip("/\\"))
                if e.lies:
                    nom += "  +%d" % len(e.lies)
                it = QTreeWidgetItem(racine, [nom, M.taille_lisible(e.taille_totale()),
                                              "; ".join(sorted(e.contextes)), os.path.dirname(e.chemin)])
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, COCHE if e.inclus else DECOCHE)
                it.setData(0, ROLE, ("element", M._cle(e.chemin)))
                tip = e.chemin
                if e.lies:
                    tip += "\n\nFichiers liés copiés avec lui :\n" + "\n".join(os.path.basename(lie) for lie in e.lies)
                for c in range(4):
                    it.setToolTip(c, tip)
                it.setForeground(3, gris)
            racine.setExpanded(cat != "polices")

        if a.manquants:
            r = QTreeWidgetItem(self.arbre, ["Introuvables (%d)" % len(a.manquants)])
            r.setForeground(0, rouge)
            f = r.font(0)
            f.setBold(True)
            r.setFont(0, f)
            for chemin, ctx in a.manquants:
                it = QTreeWidgetItem(r, [os.path.basename(chemin), "—", ctx, os.path.dirname(chemin)])
                it.setForeground(0, rouge)
                it.setToolTip(0, "Référencé par le projet mais absent du disque :\n%s" % chemin)
            r.setExpanded(True)
        if a.distants:
            r = QTreeWidgetItem(self.arbre, ["Non transmissibles : base de données ou service (%d)" % len(a.distants)])
            f = r.font(0)
            f.setBold(True)
            r.setFont(0, f)
            for nom, fourn, src in a.distants:
                it = QTreeWidgetItem(r, [nom, "—", fourn, src])
                it.setForeground(3, gris)
                it.setToolTip(3, src)
        if a.temporaires:
            r = QTreeWidgetItem(self.arbre, ["Couches temporaires (%d)" % len(a.temporaires)])
            f = r.font(0)
            f.setBold(True)
            r.setFont(0, f)
            for _, nom in a.temporaires:
                QTreeWidgetItem(r, [nom, "—", "enregistrée dans donnees/couches_temporaires.gpkg"
                                    if self.cb_memoire.isChecked() else "non transmise", ""])
        polices_absentes = [f for f, p in a.polices.items() if not p]
        if polices_absentes:
            r = QTreeWidgetItem(self.arbre, ["Polices introuvables sur ce poste (%d)" % len(polices_absentes)])
            for fam in polices_absentes:
                QTreeWidgetItem(r, [fam, "—", "", ""])
        self.arbre.blockSignals(False)
        self._resume()

    def _resume(self):
        a = self.analyse
        if not a:
            return
        n = sum(1 for e in a.elements.values() if e.inclus)
        morceaux = ["%d fichier%s" % (n, "s" if n > 1 else ""), M.taille_lisible(a.taille_incluse())]
        if a.manquants:
            morceaux.append("%d introuvable%s" % (len(a.manquants), "s" if len(a.manquants) > 1 else ""))
        if a.distants:
            morceaux.append("%d couche%s non transmissible%s" % (len(a.distants), "s" if len(a.distants) > 1 else "",
                                                                 "s" if len(a.distants) > 1 else ""))
        self.lbl_resume.setText(" · ".join(morceaux))

    def _coche_changee(self, item, col):
        if col != 0 or not self.analyse:
            return
        d = item.data(0, ROLE)
        if not d:
            return
        if d[0] == "element":
            e = self.analyse.elements.get(d[1])
            if e:
                e.inclus = item.checkState(0) == COCHE
        elif d[0] == "categorie":
            # la case de catégorie (tri-état) propage aux enfants : on relit chacun
            for i in range(item.childCount()):
                c = item.child(i)
                dd = c.data(0, ROLE)
                if dd and dd[0] == "element" and dd[1] in self.analyse.elements:
                    self.analyse.elements[dd[1]].inclus = c.checkState(0) == COCHE
        self._resume()

    def _polices_basculees(self, actif):
        if not self.analyse:
            return
        for e in self.analyse.elements.values():
            if e.categorie == "polices":
                e.inclus = actif
        self._remplir()

    def _ajouter(self):
        if not self.analyse:
            return
        fichiers, _ = QFileDialog.getOpenFileNames(self, "Fichiers à joindre au paquet",
                                                   self.analyse.dossier_projet)
        for f in fichiers:
            M.ajouter_supplementaire(self.analyse, f)
            if f not in self.analyse.supplementaires:
                self.analyse.supplementaires.append(f)
        if fichiers:
            self._remplir()

    def _retirer(self):
        if not self.analyse:
            return
        retires = 0
        for it in self.arbre.selectedItems():
            d = it.data(0, ROLE)
            if d and d[0] == "element":
                e = self.analyse.elements.get(d[1])
                if e and e.categorie == "supplementaires":
                    del self.analyse.elements[d[1]]
                    self.analyse.supplementaires = [p for p in self.analyse.supplementaires
                                                    if M._cle(p) != d[1]]
                    retires += 1
        if retires:
            self._remplir()
        else:
            self.etat.setText("Seuls les fichiers ajoutés à la main peuvent être retirés ; "
                              "décochez les autres pour les exclure.")

    def _choisir_sortie(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier de sortie du paquet",
                                             self.ed_sortie.text() or (self.analyse.dossier_projet
                                                                       if self.analyse else ""))
        if d:
            self.ed_sortie.setText(d)

    # ------------------------------------------------------------------ création
    def _memoriser(self):
        s = QgsSettings()
        s.setValue(CLE + "zip", self.rb_zip.isChecked())
        s.setValue(CLE + "structure", self.cb_structure.currentData())
        s.setValue(CLE + "sortie", self.ed_sortie.text().strip())
        s.setValue(CLE + "polices", self.cb_polices.isChecked())
        s.setValue(CLE + "memoire", self.cb_memoire.isChecked())
        s.setValue(CLE + "verifier", self.cb_verifier.isChecked())
        s.setValue(CLE + "ouvrir", self.cb_ouvrir.isChecked())

    def _annuler_ou_fermer(self):
        if self._en_cours:
            self._annuler = True
            self.etat.setText("Annulation…")
        else:
            self.close()

    def _rappel(self, message, pourcent):
        if message:
            self.etat.setText(message)
        if pourcent is not None:
            self.barre.setValue(pourcent)
        QApplication.processEvents()

    def creer(self):
        if self._en_cours:
            return
        if not self._projet_pret():
            return
        self.analyser()          # repart du projet tel qu'il est enregistré
        a = self.analyse
        if not a:
            return
        if not any(e.inclus for e in a.elements.values()) and not a.temporaires:
            QMessageBox.information(self, TITRE, "Aucun fichier à transmettre.")
            return
        sortie = self.ed_sortie.text().strip() or a.dossier_projet
        nom = self.ed_nom.text().strip() or ("%s_transmission" % a.nom)
        nom = "".join(c for c in nom if c not in '<>:"/\\|?*').strip() or "transmission"
        en_zip = self.rb_zip.isChecked()
        if not en_zip and os.path.isdir(os.path.join(sortie, nom)) and os.listdir(os.path.join(sortie, nom)):
            QMessageBox.warning(self, TITRE, "Le dossier « %s » existe déjà dans le dossier de sortie.\n"
                                "Choisissez un autre nom de paquet." % nom)
            return
        self._memoriser()
        self._en_cours = True
        self._annuler = False
        self.btn_creer.setEnabled(False)
        self.btn_analyser.setEnabled(False)
        self.btn_annuler.setText("Annuler")
        self.barre.setValue(0)
        try:
            bilan = M.creer_paquet(
                a, sortie, nom_paquet=nom, structure=self.cb_structure.currentData(), en_zip=en_zip,
                projet_qgis=QgsProject.instance(), enregistrer_memoire=self.cb_memoire.isChecked(),
                verifier=self.cb_verifier.isChecked(), rappel=self._rappel, annule=lambda: self._annuler)
        except M.Annule:
            self.etat.setText("Création annulée.")
            self.barre.setValue(0)
            if not en_zip:
                self.etat.setText("Création annulée : le dossier partiel reste dans %s" % os.path.join(sortie, nom))
            return
        except Exception as err:
            import traceback
            from qgis.core import QgsMessageLog, Qgis
            QgsMessageLog.logMessage(traceback.format_exc(), TITRE, Qgis.Critical)
            QMessageBox.critical(self, TITRE, "La création du paquet a échoué :\n%s" % err)
            self.etat.setText("Échec.")
            return
        finally:
            self._en_cours = False
            self.btn_creer.setEnabled(True)
            self.btn_analyser.setEnabled(True)
            self.btn_annuler.setText("Fermer")
            # l'analyse a été modifiée (XML réécrit) : on la refait pour un prochain paquet
            try:
                self.analyser()
            except Exception as err:  # l'inventaire suivant n'empêche pas d'afficher le bilan
                QgsMessageLog.logMessage("Nouvel inventaire impossible : %s" % err, TITRE, Qgis.Warning)
        self._fin(bilan)

    def _fin(self, b):
        cible = b.get("zip") or b["dossier"]
        v = b.get("verification") or {}
        lignes = ["Paquet : %s" % cible]
        alerte = False
        if v.get("couches_ok") is not None:
            lignes.append("%d couche%s valide%s à l'ouverture du paquet." % (
                v["couches_ok"], "s" if v["couches_ok"] > 1 else "", "s" if v["couches_ok"] > 1 else ""))
        if v.get("couches_ko"):
            alerte = True
            lignes.append("%d couche(s) invalide(s) : %s" % (len(v["couches_ko"]),
                                                             ", ".join(n for n, _ in v["couches_ko"][:5])))
        if v.get("chemins_exterieurs"):
            alerte = True
            lignes.append("%d chemin(s) pointent encore hors du paquet." % len(v["chemins_exterieurs"]))
        if b.get("erreurs"):
            alerte = True
            lignes.append("%d fichier(s) n'ont pas pu être copiés." % len(b["erreurs"]))
        if self.analyse and self.analyse.manquants:
            alerte = True
            lignes.append("%d fichier(s) introuvable(s) sur ce poste." % len(self.analyse.manquants))
        if self.analyse and self.analyse.distants:
            lignes.append("%d couche(s) restent liées à un serveur." % len(self.analyse.distants))
        lignes.append("Détail dans rapport_transmission.txt (dans le paquet).")
        self.etat.setText("Paquet créé : %s" % os.path.basename(cible))
        self.barre.setValue(100)
        self.iface.messageBar().pushSuccess(TITRE, "Paquet créé : %s" % cible)
        if self.cb_ouvrir.isChecked():
            ouvrir_dans_finder(cible)
        box = QMessageBox(QMessageBox.Icon.Warning if alerte else QMessageBox.Icon.Information, TITRE,
                          "Paquet créé." if not alerte else "Paquet créé, avec des points à vérifier.",
                          parent=self)
        box.setStyleSheet(CW.feuille_boite())
        box.setInformativeText("\n".join(lignes))
        box.setDetailedText(b.get("rapport_texte", ""))
        b_ouvrir = box.addButton("Afficher le paquet", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Ok)
        _exec(box)
        if box.clickedButton() is b_ouvrir:
            ouvrir_dans_finder(cible)
