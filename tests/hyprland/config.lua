-- Hyprland for the tests, set up like the desktop on which Nyalette has to work: windows stand side by side
hl.config({
    general = { gaps_in = 4, gaps_out = 5, border_size = 1, no_focus_fallback = true, allow_tearing = true },
    decoration = { rounding = 18 },
    animations = { enabled = true },
    dwindle = { preserve_split = true, smart_split = false, smart_resizing = false },
    misc = {
        disable_hyprland_logo = true, disable_watchdog_warning = true, disable_splash_rendering = true,
        vrr = 0, animate_manual_resizes = false, focus_on_activate = true,
    },
    input = { follow_mouse = 1 },
    ecosystem = { no_update_news = true, no_donation_nag = true },
})
hl.monitor({ output = "", mode = "SIZE@60", position = "0x0", scale = 1 })
