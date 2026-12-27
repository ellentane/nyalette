// SPDX-License-Identifier: GPL-3.0-or-later
// A mouse for the invisible test desktop that WAYLAND_DISPLAY names. usage: mouse WIDTH HEIGHT
//
// Every line on stdin is one movement: "x y [x y ...]" presses at the first place, drags through the others
// and lets go. With "hold" in front it doesn't let go until the next line. The answer is "ok".
// The mouse stays plugged in: a program that is busy while one appears would miss the first press.

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <wayland-client.h>
#include "virtual-pointer.h"

static struct zwlr_virtual_pointer_manager_v1 *manager;
static struct zwlr_virtual_pointer_v1 *mouse;
static struct wl_display *display;
static int width, height;

static void add(void *data, struct wl_registry *registry, uint32_t name, const char *interface, uint32_t version)
{
    if (!strcmp(interface, "zwlr_virtual_pointer_manager_v1"))
        manager = wl_registry_bind(registry, name, &zwlr_virtual_pointer_manager_v1_interface, 1);
}

static void removed(void *data, struct wl_registry *registry, uint32_t name) {}

static const struct wl_registry_listener listener = {add, removed};

static uint32_t now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static void done(int ms)
{
    struct timespec t = {0, ms * 1000000L};
    zwlr_virtual_pointer_v1_frame(mouse);
    wl_display_roundtrip(display);
    nanosleep(&t, 0);
}

static void move(int x, int y, int ms)
{
    zwlr_virtual_pointer_v1_motion_absolute(mouse, now(), x, y, width, height);
    done(ms);
}

static void button(int down, int ms)
{
    zwlr_virtual_pointer_v1_button(mouse, now(), 272, down);
    done(ms);
}

int main(int count, char **args)
{
    char line[4096];
    int held = 0;
    if (count < 3 || !(display = wl_display_connect(0))) return 1;
    wl_registry_add_listener(wl_display_get_registry(display), &listener, 0);
    wl_display_roundtrip(display);
    if (!manager) return 2;
    width = atoi(args[1]);
    height = atoi(args[2]);
    mouse = zwlr_virtual_pointer_manager_v1_create_virtual_pointer(manager, 0);
    move(width - 9, 9, 50);
    puts("ok");
    fflush(stdout);
    while (fgets(line, sizeof line, stdin)) {
        char *at = line, *end;
        const int hold = !strncmp(line, "hold", 4);
        int x, y;
        if (held) button(0, 15);
        held = 0;
        if (hold) at += 4;
        while (x = strtol(at, &end, 10), end != at) {
            at = end;
            y = strtol(at, &end, 10);
            if (end == at) break;
            at = end;
            if (!held) move(x - 3, y - 3, 15);
            move(x, y, 15);
            if (!held) button(1, 30);
            held = 1;
        }
        if (held && !hold) {
            button(0, 15);
            held = 0;
        }
        puts("ok");
        fflush(stdout);
    }
    return 0;
}
