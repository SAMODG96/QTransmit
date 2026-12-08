# -*- coding: utf-8 -*-
"""QTransmit — fenêtre : inventaire du projet, options du paquet, création."""
import os
import subprocess
import sys
import threading
import time

from qgis.core import QgsProject, QgsSettings, QgsApplication, QgsAuthMethodConfig
from qgis.PyQt.QtCore import Qt, QUrl, QMimeData
from qgis.PyQt.QtGui import QColor, QBrush, QDesktopServices
from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGroupBox, QLabel, QPushButton, QTreeWidget, QTreeWidgetItem,
    QRadioButton, QButtonGroup, QComboBox, QCheckBox, QLineEdit, QFileDialog, QProgressBar,
    QMessageBox, QHeaderView, QApplication, QGridLayout, QAbstractItemView,
)

from . import charte_wgs as CW
from . import moteur as M
from . import envoi as E

TITRE = "QTransmit"
CLE = "QTransmit/"
ROLE = Qt.ItemDataRole.UserRole
COCHE = Qt.CheckState.Checked
DECOCHE = Qt.CheckState.Unchecked


def _exec(boite):
    return (boite.exec_ if hasattr(boite, "exec_") else boite.exec)()


def _cle_mail(mail):
    return "".join(c if c.isalnum() else "_" for c in (mail or "").lower())


def _bool(r):
    return bool(r[0] if isinstance(r, tuple) else r)


def ouvrir_dans_finder(chemin):
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-R", chemin] if os.path.isfile(chemin) else ["open", chemin])
        elif os.name == "nt":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(chemin)] if os.path.isfile(chemin)
                             else ["explorer", os.path.normpath(chemin)])
        else:
            subprocess.Popen(["xdg-open", chemin if os.path.isdir(chemin) else os.path.dirname(chemin)])
    except OSError:
        pass


class QTransmitDialog(QDialog):

    def __init__(self, iface, parent=None):
        super().__init__(parent or iface.mainWindow())
        self.iface = iface
        self.analyse = None
        self._annuler = False
        self._en_cours = False
        self.setWindowTitle("QTransmit : transmettre un projet QGIS")
        self.resize(1000, 900)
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
        self.arbre.setMinimumHeight(170)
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
        self.grp_type.addButton(self.rb_dossier); self.grp_type.addButton(self.rb_zip)
        (self.rb_zip if s.value(CLE + "zip", True, type=bool) else self.rb_dossier).setChecked(True)
        ht.setSpacing(28)
        ht.addWidget(self.rb_dossier); ht.addWidget(self.rb_zip); ht.addStretch(1)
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
        b = QPushButton("…"); b.setObjectName("parcourir"); b.clicked.connect(self._choisir_sortie)
        hs.addWidget(self.ed_sortie, 1); hs.addWidget(b)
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
        opts.addWidget(self.cb_polices, 0, 0); opts.addWidget(self.cb_memoire, 0, 1)
        opts.addWidget(self.cb_verifier, 0, 2); opts.addWidget(self.cb_ouvrir, 0, 3)
        grid.addLayout(opts, 4, 0, 1, 2)
        grid.setColumnStretch(1, 1)
        lay.addWidget(g)

        # 03 — envoi
        g = QGroupBox("03 — ENVOI")
        grid = QGridLayout(g)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        self.cb_envoi = QCheckBox("Envoyer le paquet par mail et/ou par WhatsApp")
        self.cb_envoi.setChecked(s.value(CLE + "envoi", False, type=bool))
        grid.addWidget(self.cb_envoi, 0, 0, 1, 4)
        self._champs_envoi = []

        def ligne(r, texte, widget, col=1, span=3):
            lbl = QLabel(texte)
            grid.addWidget(lbl, r, 0)
            grid.addWidget(widget, r, col, 1, span)
            self._champs_envoi += [lbl, widget]
            return lbl

        self.ed_exp = QLineEdit(s.value(CLE + "expediteur", ""))
        self.ed_exp.setPlaceholderText("vous@exemple.com ; +225 07 00 00 00 00")
        self.ed_exp.setToolTip("Votre adresse mail (pour envoyer le mail) et/ou votre numéro WhatsApp "
                               "(ajouté à la signature), séparés par « ; ».")
        ligne(1, "Mail ou numéro d'envoi", self.ed_exp)

        self.lbl_mdp = QLabel("Mot de passe du mail")
        self.ed_mdp = QLineEdit()
        self.ed_mdp.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_mdp.setToolTip("Mot de passe de votre messagerie. Gmail, Yahoo et iCloud exigent un "
                               "« mot de passe d'application » (créé dans les réglages de sécurité du "
                               "compte) : le mot de passe habituel est refusé.")
        self.lbl_srv = QLabel("Serveur")
        self.ed_srv = QLineEdit()
        self.ed_srv.setPlaceholderText("smtp.exemple.com:587")
        self.ed_srv.setToolTip("Serveur d'envoi (SMTP) et port, déduit de votre adresse. "
                               "Port 465 : connexion SSL ; 587 : STARTTLS.")
        self.cb_memo_mdp = QCheckBox("Mémoriser")
        self.cb_memo_mdp.setChecked(s.value(CLE + "memoriser_mdp", True, type=bool))
        self.cb_memo_mdp.setToolTip("Garder le mot de passe chiffré dans le gestionnaire "
                                    "d'authentification de QGIS (mot de passe principal)")
        grid.addWidget(self.lbl_mdp, 2, 0)
        hm = QHBoxLayout()
        hm.setSpacing(10)
        hm.addWidget(self.ed_mdp, 3); hm.addWidget(self.lbl_srv); hm.addWidget(self.ed_srv, 3)
        hm.addWidget(self.cb_memo_mdp)
        grid.addLayout(hm, 2, 1, 1, 3)
        self._champs_mail = [self.lbl_mdp, self.ed_mdp, self.lbl_srv, self.ed_srv, self.cb_memo_mdp]

        self.ed_dest = QLineEdit(s.value(CLE + "destinataires", ""))
        self.ed_dest.setPlaceholderText("destinataire@exemple.com ; +225 05 00 00 00 00")
        self.ed_dest.setToolTip("Un ou plusieurs mails et/ou numéros WhatsApp, séparés par « ; ». "
                                "Les mails reçoivent le paquet en pièce jointe ; WhatsApp s'ouvre "
                                "sur chaque numéro avec le message déjà écrit.")
        lbl = QLabel("Mail ou numéro de réception")
        grid.addWidget(lbl, 3, 0)
        hd = QHBoxLayout()
        hd.setSpacing(10)
        hd.addWidget(self.ed_dest, 1)
        self.lbl_ind = QLabel("Indicatif")
        self.ed_ind = QLineEdit(s.value(CLE + "indicatif", "225"))
        self.ed_ind.setFixedWidth(64)
        self.ed_ind.setToolTip("Indicatif ajouté aux numéros saisis sans « + » ni « 00 » "
                               "(225 : Côte d'Ivoire)")
        hd.addWidget(self.lbl_ind); hd.addWidget(self.ed_ind)
        grid.addLayout(hd, 3, 1, 1, 3)
        self._champs_envoi += [lbl, self.ed_dest, self.lbl_ind, self.ed_ind]

        self.ed_objet = QLineEdit()
        self.ed_objet.setPlaceholderText("Projet QGIS : nom du projet")
        ligne(4, "Objet", self.ed_objet)
        self.ed_note = QLineEdit(s.value(CLE + "note", ""))
        self.ed_note.setPlaceholderText("Mot personnel placé en tête du message (facultatif)")
        self.ed_note.setToolTip("Le message contient déjà le contenu du paquet et la façon de l'ouvrir.")
        ligne(5, "Message", self.ed_note)
        self.lbl_envoi = QLabel("")
        self.lbl_envoi.setObjectName("legende")
        self.lbl_envoi.setWordWrap(True)
        grid.addWidget(self.lbl_envoi, 6, 1, 1, 3)
        self._champs_envoi.append(self.lbl_envoi)
        grid.setColumnStretch(1, 1)
        lay.addWidget(g)

        self.ed_exp.textChanged.connect(self._exp_change)
        self.ed_dest.textChanged.connect(self._maj_envoi)
        self.ed_ind.textChanged.connect(self._maj_envoi)
        self.ed_srv.textEdited.connect(lambda _: self.ed_srv.setProperty("auto", False))
        self.ed_objet.textEdited.connect(lambda _: self.ed_objet.setProperty("auto", False))
        self.cb_envoi.toggled.connect(self._maj_envoi)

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
        self._exp_change(self.ed_exp.text(), initial=True)

    def _changer_theme(self, sombre):
        s = QgsSettings()
        s.setValue(CLE + "sombre", bool(sombre))
        s.sync()
        CW.appliquer_theme(sombre)
        self.setStyleSheet(CW.feuille_de_style())
        self.entete.rafraichir()
        if self.analyse:
            self._remplir()

    # ------------------------------------------------------------------ envoi : saisie
    def _contacts(self):
        ind = self.ed_ind.text()
        return E.lire_contacts(self.ed_exp.text(), ind), E.lire_contacts(self.ed_dest.text(), ind)

    def _exp_change(self, texte, initial=False):
        (mails_exp, _, _), _ = self._contacts()
        mail = mails_exp[0] if mails_exp else ""
        s = QgsSettings()
        if mail and (initial or self.ed_srv.property("auto") is not False or not self.ed_srv.text().strip()):
            memo = s.value(CLE + "serveur/" + _cle_mail(mail), "")
            self.ed_srv.setText(memo or E.serveur_pour(mail))
            self.ed_srv.setProperty("auto", True)
        memorise = bool(mail and s.value(CLE + "auth/" + _cle_mail(mail), ""))
        self.ed_mdp.setPlaceholderText("mot de passe mémorisé" if memorise else
                                       "mot de passe d'application (Gmail)")
        self._maj_envoi()

    def _maj_envoi(self, *_):
        actif = self.cb_envoi.isChecked()
        for w in self._champs_envoi:
            w.setVisible(actif)
        (mails_exp, tels_exp, inv_exp), (mails, tels, inv) = self._contacts()
        for w in self._champs_mail:
            w.setVisible(actif and bool(mails or mails_exp))
        self.btn_creer.setText("Créer et envoyer" if actif else "Créer le paquet")
        if not actif:
            return
        morceaux = []
        if mails:
            morceaux.append("mail à %s" % ", ".join(mails))
        if tels:
            morceaux.append("WhatsApp à %s" % ", ".join(E.numero_lisible(n) for n in tels))
        texte = ("Envoi : " + " · ".join(morceaux) + ".") if morceaux else \
            "Saisissez un ou plusieurs mails et/ou numéros WhatsApp de réception, séparés par « ; »."
        if inv or inv_exp:
            texte += "  Non reconnu : %s." % ", ".join(inv_exp + inv)
        if mails and not mails_exp:
            texte += "  Indiquez votre adresse mail dans « Mail ou numéro d'envoi » pour envoyer le mail."
        self.lbl_envoi.setText(texte)

    def _mdp_memorise(self, mail):
        cid = QgsSettings().value(CLE + "auth/" + _cle_mail(mail), "")
        if not cid:
            return ""
        try:
            am = QgsApplication.authManager()
            cfg = QgsAuthMethodConfig()
            if am.isDisabled() or not _bool(am.loadAuthenticationConfig(cid, cfg, True)):
                return ""
            return cfg.config("password", "")
        except Exception:
            return ""

    def _memoriser_mdp(self, mail, mdp):
        """Mot de passe chiffré dans le gestionnaire d'authentification de QGIS."""
        try:
            am = QgsApplication.authManager()
            if am.isDisabled() or not am.setMasterPassword(True):
                return False
            s = QgsSettings()
            cid = s.value(CLE + "auth/" + _cle_mail(mail), "")
            cfg = QgsAuthMethodConfig("Basic")
            cfg.setName("QTransmit — %s" % mail)
            cfg.setConfig("username", mail)
            cfg.setConfig("password", mdp)
            ok = False
            if cid:
                cfg.setId(cid)
                ok = _bool(am.updateAuthenticationConfig(cfg))
            if not ok:
                cfg.setId("")
                ok = _bool(am.storeAuthenticationConfig(cfg))
            if ok and cfg.id():
                s.setValue(CLE + "auth/" + _cle_mail(mail), cfg.id())
                return True
        except Exception:
            pass
        return False

    def _refus(self, texte):
        QMessageBox.warning(self, TITRE, texte)
        return None

    def _preparer_envoi(self):
        """Contrôle la saisie AVANT de créer le paquet. Renvoie le plan d'envoi, ou None."""
        (mails_exp, tels_exp, inv_exp), (mails, tels, inv) = self._contacts()
        if inv_exp:
            return self._refus("« Mail ou numéro d'envoi » : non reconnu : %s" % ", ".join(inv_exp))
        if inv:
            return self._refus("« Mail ou numéro de réception » : non reconnu : %s\n\n"
                               "Séparez les mails et les numéros par « ; »." % ", ".join(inv))
        if not mails and not tels:
            return self._refus("Indiquez au moins un mail ou un numéro WhatsApp de réception.")
        plan = {"mails": mails, "tels": tels, "exp_mail": mails_exp[0] if mails_exp else "",
                "exp_tel": tels_exp[0] if tels_exp else "", "objet": self.ed_objet.text().strip(),
                "note": self.ed_note.text(), "mdp": "", "mdp_saisi": False}
        if mails:
            if not plan["exp_mail"]:
                return self._refus("Pour envoyer un mail, indiquez votre adresse mail dans "
                                   "« Mail ou numéro d'envoi ».")
            try:
                plan["hote"], plan["port"] = E.lire_serveur(self.ed_srv.text())
            except E.ErreurEnvoi as err:
                return self._refus(str(err))
            plan["mdp"] = self.ed_mdp.text()
            plan["mdp_saisi"] = bool(plan["mdp"])
            if not plan["mdp"]:
                plan["mdp"] = self._mdp_memorise(plan["exp_mail"])
            if not plan["mdp"] and plan["hote"] not in ("localhost", "127.0.0.1", "::1"):
                return self._refus("Saisissez le mot de passe de %s dans « Mot de passe du mail »."
                                   % plan["exp_mail"])
        return plan

    # ------------------------------------------------------------------ envoi : exécution
    def _envoyer(self, bilan, a, plan):
        """Envoie le paquet créé. Renvoie (lignes du bilan, alerte)."""
        lignes, alerte = [], False
        piece = bilan.get("zip")
        if not piece:
            self._rappel("Compression du paquet pour l'envoi…", None)
            try:
                piece = E.archive_du_dossier(bilan["dossier"])
                lignes.append("Archive créée pour l'envoi : %s" % piece)
            except OSError as err:
                return ["Envoi impossible : compression du paquet échouée (%s)." % err], True
        nom_projet = a.nom if a else ""
        objet = plan["objet"] or E.objet_par_defaut(nom_projet)

        if plan["mails"]:
            try:
                E.verifier_taille(piece)
                corps = E.corps_mail(a, bilan, piece, plan["exp_mail"], plan["exp_tel"], plan["note"])
                msg = E.composer_mail(plan["exp_mail"], plan["mails"], objet, corps, piece)
                self._rappel("Envoi du mail à %s…" % ", ".join(plan["mails"]), None)
                refuses = self._en_arriere_plan(E.envoyer_mail, msg, plan["hote"], plan["port"],
                                                plan["exp_mail"], plan["mdp"])
                ok = [m for m in plan["mails"] if m not in refuses]
                if ok:
                    lignes.append("Mail envoyé à %s." % ", ".join(ok))
                if refuses:
                    alerte = True
                    lignes.append("Mail refusé pour : %s." % ", ".join(refuses))
                s = QgsSettings()
                s.setValue(CLE + "serveur/" + _cle_mail(plan["exp_mail"]), self.ed_srv.text().strip())
                if plan["mdp_saisi"] and self.cb_memo_mdp.isChecked():
                    if not self._memoriser_mdp(plan["exp_mail"], plan["mdp"]):
                        lignes.append("Mot de passe non mémorisé (gestionnaire d'authentification "
                                      "de QGIS indisponible ou mot de passe principal refusé).")
                    self.ed_mdp.clear()
                    self._exp_change(self.ed_exp.text())
            except E.ErreurEnvoi as err:
                alerte = True
                lignes.append("Mail NON envoyé : %s" % err)

        if plan["tels"]:
            self._whatsapp(a, bilan, piece, plan, lignes)
        return lignes, alerte

    def _en_arriere_plan(self, fonction, *args):
        """Exécute un envoi bloquant sans figer la fenêtre."""
        res = {}

        def tache():
            try:
                res["ok"] = fonction(*args)
            except BaseException as err:          # transmis au fil principal
                res["err"] = err

        self.barre.setRange(0, 0)
        self.btn_creer.setEnabled(False)
        t = threading.Thread(target=tache, daemon=True)
        t.start()
        try:
            while t.is_alive():
                QApplication.processEvents()
                time.sleep(0.03)
        finally:
            self.barre.setRange(0, 100)
            self.btn_creer.setEnabled(True)
        if "err" in res:
            raise res["err"]
        return res.get("ok")

    def _whatsapp(self, a, bilan, piece, plan, lignes):
        texte = E.texte_whatsapp(a, bilan, piece, plan["note"])
        coller = "⌘V" if sys.platform == "darwin" else "Ctrl+V"
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(piece)])
        QApplication.clipboard().setMimeData(md)
        ouvrir_dans_finder(piece)
        ouverts = []
        for i, n in enumerate(plan["tels"]):
            if not QDesktopServices.openUrl(QUrl(E.lien_whatsapp(n, texte, application=True))):
                QDesktopServices.openUrl(QUrl(E.lien_whatsapp(n, texte, application=False)))
            ouverts.append(E.numero_lisible(n))
            box = QMessageBox(QMessageBox.Icon.Information, TITRE,
                              "WhatsApp s'ouvre sur la conversation avec %s." % E.numero_lisible(n),
                              parent=self)
            box.setStyleSheet(CW.feuille_boite())
            box.setInformativeText(
                "Le message est déjà écrit : envoyez-le.\n"
                "Joignez ensuite l'archive : elle est copiée, collez-la avec %s dans la conversation "
                "(ou glissez %s depuis la fenêtre du Finder qui vient de s'ouvrir), puis envoyez."
                % (coller, os.path.basename(piece)))
            dernier = i == len(plan["tels"]) - 1
            b_suite = box.addButton("Terminé" if dernier else "Numéro suivant",
                                    QMessageBox.ButtonRole.AcceptRole)
            b_stop = None if dernier else box.addButton("Arrêter", QMessageBox.ButtonRole.RejectRole)
            _exec(box)
            if b_stop is not None and box.clickedButton() is b_stop:
                break
        if ouverts:
            lignes.append("WhatsApp ouvert pour %s (message écrit, archive à coller)." % ", ".join(ouverts))
        reste = [E.numero_lisible(n) for n in plan["tels"][len(ouverts):]]
        if reste:
            lignes.append("WhatsApp non ouvert pour %s." % ", ".join(reste))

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
        if not self.ed_objet.text().strip() or self.ed_objet.property("auto") is not False:
            self.ed_objet.setText(E.objet_par_defaut(a.nom))
            self.ed_objet.setProperty("auto", True)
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
            f = racine.font(0); f.setBold(True); racine.setFont(0, f)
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
                    tip += "\n\nFichiers liés copiés avec lui :\n" + "\n".join(os.path.basename(l) for l in e.lies)
                for c in range(4):
                    it.setToolTip(c, tip)
                it.setForeground(3, gris)
            racine.setExpanded(cat != "polices")

        if a.manquants:
            r = QTreeWidgetItem(self.arbre, ["Introuvables (%d)" % len(a.manquants)])
            r.setForeground(0, rouge)
            f = r.font(0); f.setBold(True); r.setFont(0, f)
            for chemin, ctx in a.manquants:
                it = QTreeWidgetItem(r, [os.path.basename(chemin), "—", ctx, os.path.dirname(chemin)])
                it.setForeground(0, rouge)
                it.setToolTip(0, "Référencé par le projet mais absent du disque :\n%s" % chemin)
            r.setExpanded(True)
        if a.distants:
            r = QTreeWidgetItem(self.arbre, ["Non transmissibles : base de données ou service (%d)" % len(a.distants)])
            f = r.font(0); f.setBold(True); r.setFont(0, f)
            for nom, fourn, src in a.distants:
                it = QTreeWidgetItem(r, [nom, "—", fourn, src])
                it.setForeground(3, gris)
                it.setToolTip(3, src)
        if a.temporaires:
            r = QTreeWidgetItem(self.arbre, ["Couches temporaires (%d)" % len(a.temporaires)])
            f = r.font(0); f.setBold(True); r.setFont(0, f)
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
        s.setValue(CLE + "envoi", self.cb_envoi.isChecked())
        s.setValue(CLE + "expediteur", self.ed_exp.text().strip())
        s.setValue(CLE + "destinataires", self.ed_dest.text().strip())
        s.setValue(CLE + "indicatif", self.ed_ind.text().strip())
        s.setValue(CLE + "note", self.ed_note.text())
        s.setValue(CLE + "memoriser_mdp", self.cb_memo_mdp.isChecked())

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
        plan_envoi = None
        if self.cb_envoi.isChecked():
            plan_envoi = self._preparer_envoi()
            if plan_envoi is None:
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
            except Exception:
                pass
        envoi = None
        if plan_envoi:
            try:
                envoi = self._envoyer(bilan, a, plan_envoi)
            except Exception as err:
                import traceback
                from qgis.core import QgsMessageLog, Qgis
                QgsMessageLog.logMessage(traceback.format_exc(), TITRE, Qgis.Critical)
                envoi = (["Envoi interrompu : %s" % err], True)
        self._fin(bilan, envoi)

    def _fin(self, b, envoi=None):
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
        titre = "Paquet créé."
        if envoi:
            lignes_envoi, alerte_envoi = envoi
            lignes += [""] + lignes_envoi
            alerte = alerte or alerte_envoi
            titre = "Paquet créé et envoyé." if not alerte_envoi else "Paquet créé, envoi incomplet."
        self.etat.setText("Paquet créé : %s" % os.path.basename(cible))
        self.barre.setValue(100)
        self.iface.messageBar().pushSuccess(TITRE, "Paquet créé : %s" % cible)
        if self.cb_ouvrir.isChecked():
            ouvrir_dans_finder(cible)
        box = QMessageBox(QMessageBox.Icon.Warning if alerte else QMessageBox.Icon.Information, TITRE,
                          titre if not alerte or envoi else "Paquet créé, avec des points à vérifier.",
                          parent=self)
        box.setStyleSheet(CW.feuille_boite())
        box.setInformativeText("\n".join(lignes))
        box.setDetailedText(b.get("rapport_texte", ""))
        b_ouvrir = box.addButton("Afficher le paquet", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Ok)
        _exec(box)
        if box.clickedButton() is b_ouvrir:
            ouvrir_dans_finder(cible)
