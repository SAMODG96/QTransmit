# -*- coding: utf-8 -*-
import os

from qgis.core import Qgis, QgsMessageLog
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

NOM = "QTransmit : transmettre le projet"


class QTransmitPlugin:

    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.dlg = None

    def initGui(self):
        self.action = QAction(QIcon(os.path.join(os.path.dirname(__file__), "icon.png")),
                              NOM, self.iface.mainWindow())
        self.action.setToolTip("Rassembler le projet et tous les fichiers dont il dépend "
                               "(données, symboles, images, polices) dans un dossier ou un ZIP")
        self.action.triggered.connect(self.run)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu("&QTransmit", self.action)
        # aussi dans le menu Projet, à côté d'« Enregistrer sous »
        try:
            self.iface.projectMenu().addAction(self.action)
        except (AttributeError, RuntimeError) as err:
            QgsMessageLog.logMessage("Menu Projet indisponible : %s" % err, NOM, Qgis.Info)

    def unload(self):
        try:
            self.iface.projectMenu().removeAction(self.action)
        except (AttributeError, RuntimeError) as err:
            QgsMessageLog.logMessage("Menu Projet indisponible : %s" % err, NOM, Qgis.Info)
        self.iface.removePluginMenu("&QTransmit", self.action)
        self.iface.removeToolBarIcon(self.action)
        self.action = None
        if self.dlg is not None:
            self.dlg.close()
        self.dlg = None

    def run(self):
        try:
            from .dialog import QTransmitDialog
            if self.dlg is None:
                self.dlg = QTransmitDialog(self.iface)
            self.dlg.show()
            self.dlg.raise_()
            self.dlg.activateWindow()
        except Exception:
            import traceback
            QgsMessageLog.logMessage(traceback.format_exc(), "QTransmit", Qgis.Critical)
            self.iface.messageBar().pushCritical("QTransmit", "Ouverture impossible : voir le "
                                                 "journal des messages (onglet QTransmit).")
