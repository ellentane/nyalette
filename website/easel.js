// SPDX-License-Identifier: GPL-3.0-or-later
// A painting that is being made: her screen, and below it the time line on which she sits, with her tail in the paint.
import { Painting } from "./player.js";
import { Session, SCREEN } from "./watch.js";

const LONG = 40, LONGER = 100; // seconds that a painting plays for, and one where you look over her shoulder
const SLOWER = 6;
const NEARER = 2.6; // how much the glass enlarges
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const count = (n) => n.toLocaleString("en");

export class Easel {
  /** wide: the screen is as wide as its place, whatever shape that has */
  constructor(place, { wide = false } = {}) {
    place.append(document.getElementById("easel").content.cloneNode(true));
    for (const part of ["frame", "screen", "overview", "followed", "lens", "sorry", "play", "slow", "strip", "when", "her", "turned", "thinks", "says", "done"])
      this[part] = place.querySelector(`.${part}`);
    Object.assign(this, { place, wide, pen: this.screen.getContext("2d"), small: this.overview.firstElementChild.getContext("2d") });
    Object.assign(this, { now: null, playing: 0, asked: 0, whole: false, changed: () => {} });
    this.play.addEventListener("click", () => (this.playing ? this.stop() : this.now && this.start()));
    this.slow.addEventListener("click", () => this.slow.setAttribute("aria-pressed", !this.slowly));
    this.when.addEventListener("input", () => {
      const back = this.when.value < this.was;
      this.stop();
      if (back) this.turn(); // nobody undoes her work behind her back
      this.look();
    });
    this.overview.addEventListener("click", () => this.all(!this.whole));
    for (const kind of ["pointermove", "pointerdown"]) this.frame.addEventListener(kind, (e) => this.hold(e.clientX, e.clientY));
    this.frame.addEventListener("pointerleave", () => (this.lens.hidden = true));
    new ResizeObserver(() => this.fit() && this.look()).observe(this.screen);
  }

  get t() {
    return this.when.value / this.when.max;
  }

  get slowly() {
    return this.slow.getAttribute("aria-pressed") === "true";
  }

  /** she looks round, for a moment */
  turn(mood = "offended", moment = 1100) {
    clearTimeout(this.soon);
    this.turned.src = `pictures/${mood}.webp`;
    this.her.classList.add("caught");
    this.soon = setTimeout(() => this.her.classList.remove("caught"), moment);
  }

  /** as many pixels as the screen has here. True if that is different now */
  fit() {
    if (!this.now?.live) return false;
    const r = this.screen.getBoundingClientRect(), k = Math.min(devicePixelRatio, 2);
    const [w, h] = [Math.round(r.width * k), Math.round(r.height * k)];
    if (!w || (w === this.screen.width && h === this.screen.height)) return false;
    [this.screen.width, this.screen.height] = [w, h];
    return true;
  }

  /** the picture at the place where she sits */
  async look() {
    const t = this.t, now = this.now;
    this.was = Number(this.when.value);
    this.her.style.left = `${100 * t}%`;
    if (!now) return;
    const { strokes, back, does, colour, thinks } = now.at(t), all = now.about.strokes;
    this.says.textContent = t >= 1 ? "Finished" : does;
    this.done.textContent = `stroke ${count(strokes)} of ${count(all)}${back ? `, ${count(back)} taken back` : ""}`;
    this.when.setAttribute("aria-valuetext", `${this.says.textContent}, ${this.done.textContent}`);
    this.place.style.setProperty("--wet", colour);
    if (this.thinks.textContent !== (thinks ?? "")) this.thinks.textContent = thinks ?? "";
    this.thinks.classList.toggle("left", t > 0.55);
    if (back > this.gone && t > this.seen) this.twitch();
    [this.gone, this.seen] = [back, t];
    this.changed(does, t);
    if (!now.live) return now.show(this.pen, t);
    if ((await now.show(this.pen, t, this.whole)) && !this.overview.hidden) now.overview(this.small, t);
  }

  /** her ears, when she takes something back */
  twitch() {
    if (calm.matches || this.twitching) return;
    this.twitching = this.her.querySelector(".back").animate([{ transform: "none" }, { transform: "rotate(-2.5deg)" }, { transform: "rotate(1.5deg)" }, { transform: "none" }], 260);
    this.twitching.onfinish = () => setTimeout(() => (this.twitching = null), 500);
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
  }

  /** plays from here, or from the blank page if it is finished. seconds: for all of it. Backwards if they are negative */
  start(seconds = 0, then = () => {}) {
    if (this.when.value === this.when.max && seconds >= 0) this.when.value = 0;
    this.play.textContent = "Pause";
    let before = performance.now(), at = this.t;
    const next = async (now) => {
      const long = seconds || (this.now.live ? LONGER : LONG) * (this.slowly ? SLOWER : 1);
      const passed = Math.min(seconds < 0 ? 900 : 100, now - before); // what stutters may skip on the way back, but not while she paints
      at = Math.min(1, Math.max(0, at + passed / (1000 * long)));
      before = now;
      this.when.value = at * this.when.max;
      await this.look();
      if (!this.playing) return;
      if (at < (seconds < 0 ? 2 : 1) && at > (seconds < 0 ? 0 : -1)) return (this.playing = requestAnimationFrame(next));
      this.stop();
      then();
    };
    this.playing = requestAnimationFrame(next);
  }

  /** begin: from the blank page, and then it plays. Otherwise the finished painting is shown. live: her screen was recorded */
  async open(name, { begin = false, live = false } = {}) {
    this.stop();
    this.closer(false);
    this.follow(null);
    this.all(false);
    this.sorry.hidden = true;
    const mine = ++this.asked;
    try {
      const next = await (live ? Session : Painting).load(`paintings/${name}`, (about) => {
        if (mine !== this.asked) return;
        this.now = null;
        const shape = live ? SCREEN[0] / SCREEN[1] : about.w / about.h;
        [this.screen.width, this.screen.height] = live ? [960, 960 / shape] : [about.w, about.h];
        this.place.classList.toggle("live", live);
        this.screen.style.backgroundImage = begin ? "" : `url(paintings/${name}.webp)`;
        this.place.style.setProperty("--shape", shape);
        [this.small.canvas.width, this.small.canvas.height] = [480, Math.round((480 * about.h) / about.w)];
        this.screen.setAttribute("aria-label", about.title);
        this.says.textContent = "Fetching the strokes";
        this.done.textContent = "";
        this.overview.hidden = !live;
        this.colours(about.strip);
      });
      if (mine !== this.asked) return;
      [this.now, this.name, this.gone, this.seen] = [next, name, 0, 2];
      this.fit();
      this.when.value = begin ? 0 : this.when.max;
      await this.look();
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

  /** all of the page instead of what she sees */
  all(on) {
    this.whole = on;
    this.overview.setAttribute("aria-pressed", on);
    this.overview.lastElementChild.textContent = on ? "Over her shoulder" : "All of the page";
    if (this.now?.live) this.look();
  }

  /** the picture that she followed, or null to see hers again */
  follow(file) {
    this.followed.hidden = !file;
    if (file) this.followed.src = file;
    if (file) this.turn();
  }

  /** the glass: on or off */
  closer(on) {
    this.looking = on;
    this.lens.hidden = true;
    this.frame.classList.toggle("looking", on);
    if (!on || !this.now) return;
    if (!this.now.live) {
      const file = `paintings/${this.name}-large.webp`;
      if (this.large?.file !== file) this.large = { file, image: Object.assign(new Image(), { src: file }) };
    }
    const r = this.screen.getBoundingClientRect();
    this.hold(r.left + r.width / 2, r.top + r.height / 2);
  }

  /** holds the glass over this place on the screen */
  hold(x, y) {
    if (!this.looking || !this.now) return;
    const r = this.screen.getBoundingClientRect(), [u, v] = [(x - r.left) / r.width, (y - r.top) / r.height];
    this.lens.hidden = u < 0 || v < 0 || u > 1 || v > 1;
    if (this.lens.hidden) return;
    const size = Math.min(300, r.width * 0.55), dots = Math.round(size * devicePixelRatio);
    Object.assign(this.lens.style, { left: `${100 * u}%`, top: `${100 * v}%`, width: `${size}px` });
    if (this.lens.width !== dots) this.lens.width = this.lens.height = dots;
    const fine = this.t >= 1 && !this.now.live && this.large?.image.complete && this.large.image.naturalWidth;
    const from = fine ? this.large.image : this.screen, [w, h] = fine ? [from.naturalWidth, from.naturalHeight] : [from.width, from.height];
    const part = (size / r.width / NEARER) * w, pen = this.lens.getContext("2d");
    pen.imageSmoothingQuality = "high";
    pen.fillStyle = "#fff";
    pen.fillRect(0, 0, dots, dots);
    pen.drawImage(from, u * w - part / 2, v * h - part / 2, part, part, 0, 0, dots, dots);
  }
}
