# SPDX-License-Identifier: GPL-3.0-or-later
"""A pen for the jobs, with pressure, as Qt describes a real one."""

from PyQt6.QtGui import QInputDevice, QPointingDevice, QPointingDeviceUniqueId

CAN = QInputDevice.Capability
PEN = QPointingDevice(
    "test pen",
    77,
    QInputDevice.DeviceType.Stylus,
    QPointingDevice.PointerType.Pen,
    CAN.Position | CAN.Pressure | CAN.Hover,
    1,
    3,
    "",
    QPointingDeviceUniqueId.fromNumericId(77),
)
