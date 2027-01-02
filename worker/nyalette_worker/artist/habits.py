# SPDX-License-Identifier: GPL-3.0-or-later
"""How a person draws: how long a stroke takes, when they pause, and what they do often or never."""

import math

import numpy as np

from .view import SCREEN


def length(p):
    return float(np.linalg.norm(np.diff(p[:, :2], axis=0), axis=1).sum())


class Person:
    """habits of the hand, chosen once per painting: people differ more from each other than from their
    average"""

    def __init__(self, chance):
        self.pause = float(np.exp(chance.normal(math.log(0.62), 0.25)))
        self.end = float(np.exp(chance.normal(math.log(0.65), 0.4)))  # lands or flicks
        self.rest = float(np.exp(chance.normal(math.log(0.17), 0.25)))
        self.sense = float(chance.uniform(0.86, 0.96))  # draws right and down
        self.stamps = float(chance.uniform(0.0, 0.45))  # how often she makes the page tiny to judge the whole
        self.seeks = float(chance.uniform(0.5, 1.6))  # how long she searches for a shape with light strokes
        # draws one thing to its end before the next one, or lays out all first
        self.by_thing = bool(chance.random() < 0.5)
        # how much better an attempt has to make it, or it goes
        self.strict = float(chance.uniform(-0.04, 0.09))
        self.undoes = float(chance.uniform(0.25, 0.75))  # some take back what misses, some paint over it
        # how often she sees at once that a stroke went wrong, and not some strokes later
        self.sees = float(chance.uniform(0.25, 0.6))
        self.slow = self.hard = 0.0
        self.chance = chance

    def drift(self):
        for k in ("slow", "hard"):
            setattr(self, k, 0.8 * getattr(self, k) + 0.6 * self.chance.normal())

    def timed(self, points, zoom):
        """a stroke with the seconds at which the pen gets to each point, and how long it takes. points:
        x, y, pressure"""
        self.drift()
        long = max(0.004, length(points) * zoom / SCREEN[0])
        took = float(
            np.clip(
                0.3 * (long / 0.15) ** 0.35 * math.exp(0.32 * self.slow + 0.3 * self.chance.normal()),
                0.05,
                2.5,
            )
        )
        way = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points[:, :2], axis=0), axis=1))]
        u, tau = way / max(way[-1], 1e-9), np.linspace(0, 1, 40)
        rest = float(np.clip(self.rest * math.exp(self.chance.normal(0, 0.5)), 0.03, 0.45))
        x = ((tau - 0.5 * rest) / (0.45 + 0.5 * rest)).clip(0, 1)
        v = (0.02 + x * x * (3 - 2 * x)) * np.where(
            tau > 0.6, np.interp(tau, (0.6, 1), (1, self.end * math.exp(0.5 * self.chance.normal()))), 1
        )
        go = np.r_[0, np.cumsum((v[1:] + v[:-1]) / 2)]
        press = (points[:, 2] * math.exp(0.16 * self.hard + 0.10 * self.chance.normal())).clip(0.06, 1)
        return np.column_stack([points[:, :2], press, np.interp(u, go / go[-1], tau) * took]).astype(
            np.float32
        ), took

    def gap(self, jump, last, again=False):
        """seconds in the air. jump: how far the next stroke is, last: how long the last one was, in
        widths of the screen"""
        s = (
            self.pause
            * ((jump + 0.01) / 0.13) ** 0.4
            * ((last + 0.01) / 0.16) ** 0.15
            * (0.6 if again else 1.0)
        )
        return float(np.clip(s * math.exp(self.chance.normal(0, 0.7)), 0.06, 20))
