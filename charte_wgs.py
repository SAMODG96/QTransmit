# -*- coding: utf-8 -*-
"""
Charte graphique World Geomatic Solution (Figma « Charte graphique », v1.0 · 2026) appliquée à
l'interface Qt de QTransmit.

  Couleurs : Noir #000000 · Marine #132D4E · Blanc · Encre #16181D · Ardoise #6B7280 ·
             Platine #F4F5F7 · Ligne #E3E5E8 · Orange Jalon #F26B1D (UNE seule action par écran)
  Polices  : Inter (ce qui se lit), JetBrains Mono (ce qui se mesure : chemins, EPSG, chiffres),
             si installées ; sinon police d'interface du système
  Principes: plat et net (aplats, filets 1 px, ni ombre ni dégradé) ; cartes 28 px, boutons et
             champs 14 px, pastilles arrondies ; motif des courbes de niveau en filet fin.
"""
import os

from qgis.PyQt.QtCore import Qt, QRectF
from qgis.PyQt.QtGui import QFontDatabase, QPixmap, QPainter, QColor
from qgis.PyQt.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QLabel, QWidget, QSizePolicy

ICI = os.path.dirname(os.path.abspath(__file__))
DOSSIER = os.path.join(ICI, "charte")

NOIR, MARINE, BLANC = "#000000", "#132D4E", "#FFFFFF"
ENCRE, ARDOISE, PLATINE, LIGNE = "#16181D", "#6B7280", "#F4F5F7", "#E3E5E8"
ORANGE = "#F26B1D"
ORANGE_SURVOL, ORANGE_ENFONCE = "#E05E12", "#C9520E"
MARINE_SURVOL = "#1B3A63"

# thèmes : clair (charte WGS) et sombre (fond noir, cartes gris foncé, comme les réglages iOS)
THEMES = {
    "clair": {"fond": PLATINE, "carte": BLANC, "champ": PLATINE, "texte": ENCRE, "secondaire": ARDOISE,
              "ligne": LIGNE, "accent": MARINE, "alterne": "#ECEEF1", "selection": "#E8EDF4",
              "poignee": "#C9CED6", "voile": (255, 255, 255, 200), "logo": "logo_wgs_sombre.svg",
              "courbes": "courbes_gris.svg", "off": "interrupteur_off.svg",
              "off_inactif": "interrupteur_off_inactif.svg", "on_inactif": "interrupteur_on_inactif.svg"},
    "sombre": {"fond": "#000000", "carte": "#1C1C1E", "champ": "#2C2C2E", "texte": "#FFFFFF",
               "secondaire": "#8E8E93", "ligne": "#38383A", "accent": "#FFFFFF", "alterne": "#262628",
               "selection": "#3A3A3C", "poignee": "#48484A", "voile": (0, 0, 0, 170),
               "logo": "logo_wgs_clair.svg", "courbes": "courbes.svg", "off": "interrupteur_off_sombre.svg",
               "off_inactif": "interrupteur_off_inactif_sombre.svg",
               "on_inactif": "interrupteur_on_inactif_sombre.svg"},
}
THEME = dict(THEMES["clair"])


def appliquer_theme(sombre):
    """Choisit le thème clair ou sombre (les feuilles de style et les dessins le relisent)."""
    THEME.clear()
    THEME.update(THEMES["sombre" if sombre else "clair"])


INTER, MONO = "Inter", "JetBrains Mono"
_polices_chargees = False


def _premiere_famille(candidates):
    try:
        dispo = set(QFontDatabase.families())          # Qt 6
    except TypeError:
        dispo = set(QFontDatabase().families())        # Qt 5
    for fam in candidates:
        if fam in dispo:
            return fam
    return candidates[-1]


def charger_polices():
    """Inter et JetBrains Mono si elles sont installées (ou posées dans charte/polices),
    sinon la police d'interface du système (macOS, Windows, Linux)."""
    global _polices_chargees, INTER, MONO
    if _polices_chargees:
        return
    dossier = os.path.join(DOSSIER, "polices")
    if os.path.isdir(dossier):
        for f in sorted(os.listdir(dossier)):
            if f.lower().endswith((".ttf", ".otf")):
                QFontDatabase.addApplicationFont(os.path.join(dossier, f))
    INTER = _premiere_famille(["Inter", "Helvetica Neue", "Segoe UI", "Noto Sans", "DejaVu Sans", "Arial"])
    MONO = _premiere_famille(["JetBrains Mono", "Menlo", "Consolas", "DejaVu Sans Mono", "Courier New"])
    _polices_chargees = True


def _chemin(nom):
    return os.path.join(DOSSIER, nom).replace("\\", "/")


def feuille_de_style():
    """Feuille de style Qt de la fenêtre (thème courant)."""
    T = THEME
    return """
    QDialog#QTransmit { background: %(fond)s; }
    QDialog#QTransmit QWidget { font-family: "%(inter)s"; font-size: 12px; color: %(texte)s; }
    /* boîtes de message ouvertes depuis la fenêtre : fond du thème (sinon fond système clair sous un
       texte blanc en mode sombre) */
    QDialog#QTransmit QMessageBox { background: %(carte)s; }
    QDialog#QTransmit QMessageBox QLabel { font-size: 13px; background: transparent; }

    /* cartes (sections) sur le fond, titre en capitales mono */
    QGroupBox {
        background: %(carte)s; border: none; border-radius: 20px;
        margin-top: 20px; padding: 8px 14px 8px 14px;
    }
    QDialog#QTransmit QGroupBox { font-family: "%(mono)s"; font-size: 11px; font-weight: 500; color: %(secondaire)s; }
    QGroupBox::title {
        subcontrol-origin: margin; subcontrol-position: top left; left: 18px; top: 4px;
        font-family: "%(mono)s"; font-size: 11px; font-weight: 500; color: %(secondaire)s;
        letter-spacing: 1px;
    }

    /* champs : teinte « champ » dans les cartes, filet, coins 14 px */
    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
        background: %(champ)s; color: %(texte)s; border: 1px solid %(ligne)s; border-radius: 14px;
        padding: 3px 10px; min-height: 20px; selection-background-color: %(marine)s;
    }
    QLineEdit { font-family: "%(mono)s"; font-size: 12px; }
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border: 1px solid %(accent)s; }
    QLineEdit:disabled { color: %(secondaire)s; background: %(carte)s; }
    QComboBox::drop-down { border: none; width: 26px; }
    QComboBox QAbstractItemView { background: %(carte)s; color: %(texte)s; selection-background-color: %(selection)s; }
    QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
        border: none; width: 16px; }

    /* boutons secondaires : contour, coins 14 px */
    QPushButton {
        background: %(carte)s; color: %(accent)s; border: 1px solid %(accent)s; border-radius: 13px;
        padding: 5px 14px; font-weight: 600;
    }
    QPushButton:hover { background: %(champ)s; }
    QPushButton:pressed { background: %(ligne)s; }
    QPushButton:disabled { color: %(secondaire)s; border-color: %(ligne)s; background: %(carte)s; }
    QPushButton#parcourir { padding: 4px 0px; min-width: 34px; max-width: 34px; font-weight: 700; }

    /* LA seule action Orange Jalon de l'écran */
    QPushButton#actionPrincipale {
        background: %(orange)s; color: #FFFFFF; border: none; border-radius: 14px;
        padding: 7px 24px; font-size: 13px; font-weight: 700;
    }
    QPushButton#actionPrincipale:hover { background: %(orange_survol)s; }
    QPushButton#actionPrincipale:pressed { background: %(orange_enfonce)s; }
    QPushButton#actionPrincipale:disabled { background: %(ligne)s; color: %(secondaire)s; }

    /* même interrupteur pour les cases à cocher et les boutons radio : vert coché, gris décoché */
    QCheckBox, QRadioButton { spacing: 10px; background: transparent; }
    QCheckBox::indicator, QRadioButton::indicator { width: 38px; height: 23px; border: none;
        background: transparent; image: url("%(off)s"); }
    QCheckBox::indicator:checked, QRadioButton::indicator:checked { image: url("%(on)s"); }
    QCheckBox::indicator:disabled, QRadioButton::indicator:disabled { image: url("%(off_inactif)s"); }
    QCheckBox::indicator:checked:disabled, QRadioButton::indicator:checked:disabled { image: url("%(on_inactif)s"); }

    /* onglets : pastilles, l'onglet actif en carte */
    QTabWidget#onglets::pane { border: none; background: transparent; top: 0px; }
    QTabWidget#onglets QTabBar { background: transparent; border: none; }
    QTabWidget#onglets QTabBar::tab {
        background: transparent; color: %(secondaire)s; border: none; border-radius: 14px;
        padding: 6px 18px; margin: 4px 6px 4px 0; min-height: 16px; font-family: "%(mono)s"; font-size: 11px;
        font-weight: 500; letter-spacing: 1px;
    }
    QTabWidget#onglets QTabBar::tab:selected { background: %(carte)s; color: %(accent)s; }
    QTabWidget#onglets QTabBar::tab:hover:!selected { color: %(texte)s; }

    QLabel { background: transparent; }
    QLabel#legende { color: %(secondaire)s; font-size: 11px; }
    QLabel#etat { color: %(secondaire)s; font-family: "%(mono)s"; font-size: 11px; }

    /* tableau des calques */
    QTableWidget {
        background: %(champ)s; color: %(texte)s; border: 1px solid %(ligne)s; border-radius: 14px;
        gridline-color: %(ligne)s; alternate-background-color: %(alterne)s;
        selection-background-color: %(selection)s; selection-color: %(texte)s;
    }
    QTreeWidget {
        background: %(champ)s; color: %(texte)s; border: 1px solid %(ligne)s; border-radius: 14px;
        alternate-background-color: %(alterne)s; selection-background-color: %(selection)s;
        selection-color: %(texte)s; padding: 4px;
    }
    QTreeWidget::item { min-height: 26px; }
    QTreeWidget::indicator { width: 31px; height: 19px; border: none; background: transparent;
        image: url("%(off)s"); margin-right: 8px; }
    QTreeWidget::indicator:checked { image: url("%(on)s"); }
    QTreeWidget::indicator:indeterminate { image: url("%(on_inactif)s"); }
    QTableWidget QTableCornerButton::section { background: %(carte)s; border: none; }
    /* fond de la barre d'en-têtes au-delà de la dernière colonne (sinon gris clair par défaut) */
    QHeaderView { background: %(carte)s; border: none; }
    QHeaderView::section {
        background: %(carte)s; color: %(secondaire)s; border: none; border-bottom: 1px solid %(ligne)s;
        padding: 6px 6px; font-family: "%(mono)s"; font-size: 10px; font-weight: 500;
    }
    QTableWidget::indicator { width: 31px; height: 19px; border: none; background: transparent;
        image: url("%(off)s"); }
    QTableWidget::indicator:checked { image: url("%(on)s"); }

    /* journal : texte technique, mono */
    QPlainTextEdit {
        background: %(carte)s; border: 1px solid %(ligne)s; border-radius: 14px; padding: 8px 10px;
        font-family: "%(mono)s"; font-size: 11px; color: %(texte)s;
        selection-background-color: %(marine)s;
    }

    /* progression : avancement vert comme les interrupteurs (l'orange est réservé au bouton) */
    QProgressBar { background: %(ligne)s; border: none; border-radius: 3px; max-height: 6px; }
    QProgressBar::chunk { background: #65C466; border-radius: 3px; }

    QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
    QScrollBar::handle:vertical { background: %(poignee)s; border-radius: 4px; min-height: 30px; }
    QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
    QScrollBar::handle:horizontal { background: %(poignee)s; border-radius: 4px; min-width: 30px; }
    QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
    QToolTip { background: %(texte)s; color: %(carte)s; border: none; padding: 6px 8px; }
    """ % dict(T, marine=MARINE, orange=ORANGE, orange_survol=ORANGE_SURVOL, orange_enfonce=ORANGE_ENFONCE,
               inter=INTER, mono=MONO, on=_chemin("interrupteur_on.svg"), off=_chemin(T["off"]),
               on_inactif=_chemin(T["on_inactif"]), off_inactif=_chemin(T["off_inactif"]))


def feuille_boite():
    """Boîtes de message (confirmations) dans la charte."""
    return """
    QMessageBox { background: %(carte)s; }
    QMessageBox QLabel { font-family: "%(inter)s"; font-size: 13px; color: %(texte)s; }
    QPushButton { background: %(carte)s; color: %(accent)s; border: 1px solid %(accent)s; border-radius: 14px;
                  padding: 7px 18px; font-family: "%(inter)s"; font-weight: 600; min-width: 70px; }
    QPushButton:hover { background: %(champ)s; }
    QPushButton:default { background: %(orange)s; color: #FFFFFF; border: none; }
    """ % dict(THEME, orange=ORANGE, inter=INTER)


def _svg_pixmap(chemin, largeur, hauteur=None, opacite=1.0):
    """Rend un SVG en QPixmap (QtSvg si disponible, sinon chargement direct)."""
    hauteur = hauteur or largeur
    try:
        from qgis.PyQt.QtSvg import QSvgRenderer
        r = QSvgRenderer(chemin)
        pm = QPixmap(int(largeur * 2), int(hauteur * 2))
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setOpacity(opacite)
        r.render(p, QRectF(0, 0, largeur * 2, hauteur * 2))
        p.end()
        pm.setDevicePixelRatio(2.0)
        return pm
    except Exception:
        pm = QPixmap(chemin)
        return pm.scaled(int(largeur), int(hauteur), Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation) if not pm.isNull() else pm


class EnTete(QFrame):
    """En-tête : logo WGS, titre, sous-titre, interrupteur « Mode sombre », courbes de niveau en filigrane."""

    def __init__(self, titre, sous_titre, parent=None):
        from qgis.PyQt.QtWidgets import QCheckBox
        super().__init__(parent)
        self.setObjectName("enTete")
        self.setFixedHeight(58)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 8, 20, 8)
        lay.setSpacing(12)
        self.logo = QLabel()
        self.logo.setFixedSize(40, 40)
        lay.addWidget(self.logo)
        txt = QVBoxLayout()
        txt.setSpacing(2)
        self.titre = QLabel(titre)
        self.sous_titre = QLabel(sous_titre)
        txt.addStretch(1)
        txt.addWidget(self.titre)
        txt.addWidget(self.sous_titre)
        txt.addStretch(1)
        lay.addLayout(txt, 1)
        droite = QVBoxLayout()
        droite.setSpacing(2)
        self.cb_sombre = QCheckBox("Mode sombre")
        droite.addWidget(self.cb_sombre, 0, Qt.AlignmentFlag.AlignRight)
        self.marque = QLabel("WORLD GEOMATIC SOLUTION")
        self.marque.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        droite.addWidget(self.marque, 0, Qt.AlignmentFlag.AlignRight)
        lay.addLayout(droite)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.rafraichir()

    def rafraichir(self):
        """Couleurs, logo et motif du thème courant."""
        T = THEME
        self._courbes = _svg_pixmap(os.path.join(DOSSIER, T["courbes"]), 300, 278,
                                    opacite=0.12 if T is THEMES["sombre"] or T["fond"] == "#000000" else 0.35)
        self.logo.setPixmap(_svg_pixmap(os.path.join(DOSSIER, T["logo"]), 38))
        self.titre.setStyleSheet("color:%s; font-family:'%s'; font-size:17px; font-weight:700; letter-spacing:-0.3px;"
                                 % (T["accent"], INTER))
        self.sous_titre.setStyleSheet("color:%s; font-family:'%s'; font-size:11px;" % (T["secondaire"], INTER))
        self.marque.setStyleSheet("color:%s; font-family:'%s'; font-size:10px; letter-spacing:1.5px;"
                                  % (T["secondaire"], MONO))
        self.update()

    def paintEvent(self, ev):
        from qgis.PyQt.QtGui import QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(THEME["ligne"]), 1))
        p.setBrush(QColor(THEME["carte"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 20, 20)
        if not self._courbes.isNull():
            w = self._courbes.width() / self._courbes.devicePixelRatio()
            p.setClipRect(self.rect())
            p.drawPixmap(int(self.width() - w + 40), -70, self._courbes)
        p.end()


class Chargeur(QWidget):
    """Anneau de points lumineux (traînée qui s'estompe, tête Orange Jalon) sur une carte Marine ;
    au centre : le pourcentage, ou « EN COURS » quand l'avancement est inconnu."""

    N = 26

    def __init__(self, cote=88, parent=None):
        super().__init__(parent)
        self.setFixedSize(cote, cote)
        self._angle = 0.0
        self._texte = "EN COURS"
        from qgis.PyQt.QtCore import QTimer
        self._minuteur = QTimer(self)
        self._minuteur.setInterval(33)
        self._minuteur.timeout.connect(self._tourner)

    def demarrer(self):
        if not self._minuteur.isActive():
            self._minuteur.start()
        self.show()

    def arreter(self):
        self._minuteur.stop()
        self.hide()

    def definir(self, valeur, maximum):
        """Avancement : pourcentage si connu, sinon « EN COURS »."""
        self._texte = ("%d %%" % round(100.0 * valeur / maximum)) if maximum > 0 else "EN COURS"

    def _tourner(self):
        self._angle = (self._angle + 360.0 / self.N / 2.4) % 360.0
        self.update()

    def paintEvent(self, ev):
        import math
        from qgis.PyQt.QtGui import QRadialGradient, QBrush, QFont
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        r = self.width() * 0.34
        for i in range(self.N):
            # i = 0 : tête ; la traînée diminue en taille et en intensité sur ~ 300°
            t = i / float(self.N - 1)
            a = math.radians(self._angle - i * (300.0 / (self.N - 1)))
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
            rayon = 3.6 * (1 - t) ** 1.2 + 0.6
            alpha = int(255 * (1 - t) ** 1.6) + 18
            marine = QColor(THEME["accent"])
            marine.setAlpha(min(255, alpha))
            couleur = QColor(ORANGE) if i == 0 else marine
            if i < 7:  # halo des points les plus vifs
                halo = QRadialGradient(x, y, rayon * 3.2)
                c0 = QColor(couleur)
                c0.setAlpha(int((110 if i == 0 else 70) * (1 - t)))
                c1 = QColor(couleur)
                c1.setAlpha(0)
                halo.setColorAt(0, c0)
                halo.setColorAt(1, c1)
                p.setBrush(QBrush(halo))
                p.drawEllipse(QRectF(x - rayon * 3.2, y - rayon * 3.2, rayon * 6.4, rayon * 6.4))
            p.setBrush(couleur)
            p.drawEllipse(QRectF(x - rayon, y - rayon, 2 * rayon, 2 * rayon))
        f = QFont(MONO)
        f.setPixelSize(13 if self._texte.endswith("%") else 9)
        f.setWeight(QFont.Weight.Medium)
        p.setFont(f)
        p.setPen(QColor(THEME["accent"]))
        p.drawText(QRectF(self.rect()), int(Qt.AlignmentFlag.AlignCenter), self._texte)
        p.end()


class Voile(QWidget):
    """Traitement en cours : voile clair sur toute la fenêtre et carte Marine centrée (anneau de
    points, état, bouton Annuler). Suit la taille de la fenêtre parente."""

    def __init__(self, parent):
        super().__init__(parent)
        from qgis.PyQt.QtWidgets import QPushButton
        self.hide()
        self.carte = QFrame(self)
        self.carte.setObjectName("carteChargeur")
        self.rafraichir()
        v = QVBoxLayout(self.carte)
        v.setContentsMargins(24, 22, 24, 20)
        v.setSpacing(10)
        self.anneau = Chargeur(150)
        v.addWidget(self.anneau, 0, Qt.AlignmentFlag.AlignHCenter)
        self.etat = QLabel("")
        self.etat.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.etat.setWordWrap(True)
        self.etat.setFixedWidth(300)
        v.addWidget(self.etat, 0, Qt.AlignmentFlag.AlignHCenter)
        self.bouton = QPushButton("Annuler")
        v.addWidget(self.bouton, 0, Qt.AlignmentFlag.AlignHCenter)
        parent.installEventFilter(self)

    def rafraichir(self):
        T = THEME
        self.carte.setStyleSheet(
            "QFrame#carteChargeur { background: %s; border: 1px solid %s; border-radius: 28px; }"
            "QLabel { color: %s; font-family: '%s'; font-size: 11px; background: transparent; border: none; }"
            "QPushButton { background: %s; color: %s; border: 1px solid %s; border-radius: 13px;"
            " padding: 5px 18px; font-family: '%s'; font-weight: 600; }"
            "QPushButton:hover { background: %s; }"
            "QPushButton:disabled { color: %s; border-color: %s; }"
            % (T["carte"], T["ligne"], T["secondaire"], MONO, T["carte"], T["accent"], T["accent"], INTER,
               T["champ"], T["secondaire"], T["ligne"]))
        self.update()

    def eventFilter(self, obj, ev):
        from qgis.PyQt.QtCore import QEvent
        if obj is self.parent() and ev.type() == QEvent.Type.Resize:
            self._placer()
        return False

    def _placer(self):
        self.setGeometry(self.parent().rect())
        self.carte.adjustSize()
        self.carte.move((self.width() - self.carte.width()) // 2, (self.height() - self.carte.height()) // 2)

    def montrer(self, valeur, maximum, etat, annuler_texte, annuler_actif):
        self.anneau.definir(valeur, maximum)
        self.etat.setText(etat)
        self.etat.setVisible(bool(etat))
        self.bouton.setText(annuler_texte)
        self.bouton.setEnabled(annuler_actif)
        if not self.isVisible():
            self._placer()
            self.show()
            self.raise_()
            self.anneau.demarrer()
        else:
            self.carte.adjustSize()

    def cacher(self):
        self.anneau.arreter()
        self.hide()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(*THEME["voile"]))
        p.end()
