# -*- coding: utf-8 -*-


def classFactory(iface):
    from .plugin import QTransmitPlugin
    return QTransmitPlugin(iface)
