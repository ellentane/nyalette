# SPDX-License-Identifier: GPL-3.0-or-later
"""Kriter: a drawing partner inside Krita."""

from krita import DockWidgetFactory, DockWidgetFactoryBase, Krita

from .panel import Panel

Krita.instance().addDockWidgetFactory(
    DockWidgetFactory("kriter", DockWidgetFactoryBase.DockPosition.DockRight, Panel)
)
