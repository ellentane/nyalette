#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# runs inside the invisible KWin: Hyprland, and beside Krita a few other windows
cd /home/test || exit 1
WAYLAND_DISPLAY=outer Hyprland --config /home/test/config.lua > hyprland.log 2>&1 &
for _ in $(seq 100); do
    [ -S "$XDG_RUNTIME_DIR/wayland-1" ] && break
    sleep 0.05
done
sleep 0.5
export WAYLAND_DISPLAY=wayland-1 QT_QPA_PLATFORM=wayland
exec python3 neighbours.py "$NEIGHBOURS" /home/test/ready
