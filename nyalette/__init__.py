# SPDX-License-Identifier: GPL-3.0-or-later
"""Nyalette: a drawing partner inside Krita."""

from krita import DockWidgetFactory, DockWidgetFactoryBase, Krita

from .panel import Panel

Krita.instance().addDockWidgetFactory(
    DockWidgetFactory("nyalette", DockWidgetFactoryBase.DockPosition.DockRight, Panel)
)
