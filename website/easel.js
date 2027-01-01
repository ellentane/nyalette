// SPDX-License-Identifier: GPL-3.0-or-later
// A painting on its easel: her tail in the time line, her head over the upper edge, and a magnifying glass.
import { Painting } from "./player.js";

const LONG = 40; // seconds that a painting plays for
const NEARER = 2.6; // how much the glass enlarges
const calm = matchMedia("(prefers-reduced-motion: reduce)");

export class Easel {
  constructor(place) {
    place.append(document.getElementById("easel").content.cloneNode(true));
    for (const part of ["frame", "she", "painting", "followed", "lens", "sorry", "play", "strip", "when", "tail", "says"])
      this[part] = place.querySelector(`.${part}`);
    Object.assign(this, { place, pen: this.painting.getContext("2d"), now: null, playing: 0, asked: 0, changed: () => {} });
    this.play.addEventListener("click", () => (this.playing ? this.stop() : this.now && this.start()));
    this.when.addEventListener("input", () => {
      const back = this.when.value < this.was;
      this.stop();
      this.mood(back ? "offended" : "painting", 900); // nobody undoes her work in front of her
      this.look();
    });
    this.frame.addEventListener("pointermove", (e) => this.hold(e.clientX, e.clientY));
    this.frame.addEventListener("pointerdown", (e) => this.hold(e.clientX, e.clientY));
    this.frame.addEventListener("pointerleave", () => (this.lens.hidden = true));
  }

  get t() {
    return this.when.value / this.when.max;
  }

  /** how she looks. For a moment, if a time is given */
  mood(name, moment) {
    clearTimeout(this.soon);
    if (!this.she.src.endsWith(`/${name}.webp`)) this.she.src = `pictures/${name}.webp`;
    if (moment) this.soon = setTimeout(() => this.mood(this.playing ? "painting" : this.usual()), moment);
  }

  usual() {
    return this.looking ? "curious" : this.now && this.t >= 1 ? "pleased" : "calm";
  }

  /** the picture at the place where her tail is */
  look() {
    const t = this.t;
    this.was = Number(this.when.value);
    this.tail.style.left = `${100 * t}%`;
    if (!this.now) return Promise.resolve();
    const { strokes, does, colour } = this.now.at(t), all = this.now.about.strokes;
    this.says.textContent = `${t >= 1 ? "Finished" : does}, stroke ${strokes.toLocaleString("en")} of ${all.toLocaleString("en")}`;
    this.when.setAttribute("aria-valuetext", this.says.textContent);
    this.place.style.setProperty("--wet", colour);
    this.changed(does, t);
    return this.now.show(this.pen, t);
  }

  go(t) {
    this.stop();
    this.when.value = Math.ceil(t * this.when.max);
    return this.look();
  }

  stop() {
    if (!this.playing) return;
    cancelAnimationFrame(this.playing);
    this.playing = 0;
    this.play.textContent = "Play";
    this.mood(this.usual());
  }

  start() {
    if (this.when.value === this.when.max) this.when.value = 0;
    this.play.textContent = "Pause";
    let before = performance.now(), at = this.t;
    const next = async (now) => {
      at = Math.min(1, at + Math.min(100, now - before) / (1000 * LONG));
      before = now;
      this.when.value = at * this.when.max;
      await this.look();
      if (!this.playing) return;
      if (at >= 1) this.stop();
      else this.playing = requestAnimationFrame(next);
    };
    this.playing = requestAnimationFrame(next);
    this.mood("painting");
  }

  /** begin: from the blank canvas, and then it plays. Otherwise the finished painting is shown */
  async open(name, begin) {
    this.stop();
    this.closer(false);
    this.follow(null);
    this.sorry.hidden = true;
    const mine = ++this.asked;
    try {
      const next = await Painting.load(`paintings/${name}`, (about) => {
        if (mine !== this.asked) return;
        this.now = null;
        [this.painting.width, this.painting.height] = [about.w, about.h];
        this.painting.style.backgroundImage = begin ? "" : `url(paintings/${name}.webp)`;
        this.place.style.setProperty("--shape", about.w / about.h);
        this.painting.setAttribute("aria-label", about.title);
        this.says.textContent = "Fetching the strokes";
        this.colours(about.strip);
      });
      if (mine !== this.asked) return;
      this.now = next;
      this.name = name;
      this.when.value = begin ? 0 : this.when.max;
      await this.look();
      this.mood("caught", 1100);
      if (begin && !calm.matches) this.start();
    } catch (e) {
      if (mine !== this.asked) return;
      console.error(e);
      this.sorry.hidden = false;
      this.sorry.textContent = "This painting couldn't be loaded. Reload the page to try again.";
    }
  }

  /** the paint over time, the lightest above */
  colours(strip) {
    const pen = this.strip.getContext("2d");
    [this.strip.width, this.strip.height] = [strip.length, strip[0].length];
    strip.forEach((column, x) => column.forEach((colour, y) => {
      pen.fillStyle = `#${colour}`;
      pen.fillRect(x, y, 1, 1);
    }));
  }

  /** the picture that she followed, or null to see hers again */
  follow(file) {
    this.followed.hidden = !file;
    if (file) this.followed.src = file;
    if (file) this.mood("offended");
    else if (!this.playing) this.mood(this.usual());
  }

  /** the glass: on or off */
  closer(on) {
    this.looking = on;
    this.lens.hidden = true;
    this.frame.classList.toggle("looking", on);
    if (!on) return;
    this.mood("curious");
    const file = `paintings/${this.name}-large.webp`;
    if (this.large?.file !== file) {
      const image = new Image();
      this.large = { file, image };
      image.src = file;
    }
    const r = this.painting.getBoundingClientRect();
    this.hold(r.left + r.width / 2, r.top + r.height / 2);
  }

  /** holds the glass over this place on the screen */
  hold(x, y) {
    if (!this.looking || !this.now) return;
    const r = this.painting.getBoundingClientRect(), [u, v] = [(x - r.left) / r.width, (y - r.top) / r.height];
    this.lens.hidden = u < 0 || v < 0 || u > 1 || v > 1;
    if (this.lens.hidden) return;
    const size = Math.min(300, r.width * 0.55), dots = Math.round(size * devicePixelRatio);
    Object.assign(this.lens.style, { left: `${100 * u}%`, top: `${100 * v}%`, width: `${size}px` });
    if (this.lens.width !== dots) this.lens.width = this.lens.height = dots;
    const { file, image } = this.large, fine = this.t >= 1 && image.complete && image.naturalWidth && file.includes(`/${this.name}-`);
    const from = fine ? image : this.painting, [w, h] = fine ? [image.naturalWidth, image.naturalHeight] : [from.width, from.height];
    const part = (size / r.width / NEARER) * w, pen = this.lens.getContext("2d");
    pen.imageSmoothingQuality = "high";
    pen.fillStyle = "#fff";
    pen.fillRect(0, 0, dots, dots);
    pen.drawImage(from, u * w - part / 2, v * h - part / 2, part, part, 0, 0, dots, dots);
  }
}
