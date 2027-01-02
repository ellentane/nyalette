// SPDX-License-Identifier: GPL-3.0-or-later
// Her screen while she paints: where she looks, every stroke as it grows, and those that she takes back.
//
// About seventy times there is a real picture of the canvas. In between, every stroke uncovers the next of them along
// its way. Where another stroke still comes until then, and for strokes that she takes back, it has its own colour.
import { canvas, unpacked, strokeAt } from "./player.js";

export const SCREEN = [1280, 800]; // hers
const DESK = "#808080"; // what Krita shows around a page
const NEAR = 10; // after so many pictures a whole one is kept, to get anywhere quickly
const KINDS = {
  counts: Uint8Array, x: Int16Array, y: Int16Array, wide: Uint8Array, colour: Uint8Array, plain: Uint8Array, when: Uint16Array,
  took: Uint16Array, gone: Uint32Array, brush: Uint8Array, dense: Uint8Array, moved: Uint16Array, view: Int32Array, mirrored: Uint8Array,
};
const NEVER = 2 ** 31 - 1;
const READ = 0.036; // this part of the playing time a remark of hers can be read at least

function added(steps, Kind = Int32Array) {
  const all = new Kind(steps.length);
  for (let i = 0, now = 0; i < steps.length; i++) all[i] = now += steps[i];
  return all;
}

export function decoded(about, p) {
  const n = p.counts.length, first = new Uint32Array(n + 1), k = Math.max(about.w, about.h) / about.grid;
  for (let i = 0; i < n; i++) first[i + 1] = first[i] + p.counts[i];
  const many = p.x.length, xs = new Float32Array(many), ys = new Float32Array(many), ws = new Float32Array(many), far = new Float32Array(many);
  let begun = [0, 0];
  for (let i = 0; i < n; i++) {
    let [px, py] = begun;
    for (let j = first[i]; j < first[i + 1]; j++) {
      [px, py] = [px + p.x[j], py + p.y[j]];
      if (j === first[i]) begun = [px, py];
      [xs[j], ys[j], ws[j]] = [px * k, py * k, 2 ** (p.wide[j] / 18) * k];
      far[j] = j === first[i] ? 0 : far[j - 1] + Math.hypot(xs[j] - xs[j - 1], ys[j] - ys[j - 1]);
    }
  }
  const starts = added(p.when), gone = new Int32Array(n), views = [], m = p.moved.length, at = added(p.moved);
  for (let i = 0; i < n; i++) gone[i] = p.gone[i] ? starts[i] + p.gone[i] : NEVER;
  const now = [0, 0, 0, 0];
  for (let i = 0; i < m; i++) {
    for (let j = 0; j < 4; j++) now[j] += p.view[j * m + i];
    views.push([now[0] / 4, now[1] / 4, now[2] / 4096, now[3] / 50, p.mirrored[i]]);
  }
  return { n, first, xs, ys, ws, far, starts, gone, took: p.took, plain: p.plain, colour: p.colour, brush: p.brush, dense: p.dense, at, views };
}

export class Session {
  static async load(file, early = () => {}) {
    const about = await (await fetch(`${file}.json`)).json();
    early(about);
    const data = new Uint8Array(await (await fetch(`${file}.bin`)).arrayBuffer()), parts = {};
    await Promise.all(Object.entries(KINDS).map(async ([name, Kind]) => {
      const [at, long] = about.parts[name];
      parts[name] = new Kind((await unpacked(data.subarray(at, at + long))).buffer);
    }));
    return new Session(about, data, decoded(about, parts));
  }

  constructor(about, data, strokes) {
    Object.assign(this, { about, data, strokes, live: true });
    const { w, h } = about;
    for (const name of ["page", "mask", "own", "part", "passing"]) this[name] = canvas(w, h).getContext("2d");
    this.masked = { still: -1, to: 0, gone: 0 };
    this.whole = new Map();
    this.coming = new Map();
    this.wanted = 0;
    // strokes that are taken back after the next picture, or before it, never uncover anything
    this.still = about.pictures.map(([at]) => at);
    this.back = [...strokes.gone].filter((t) => t < NEVER).sort((a, b) => a - b);
    this.pace = added(about.pace, Float64Array);
    // what bothers her stays long enough to be read, one after the other
    this.thinks = [];
    for (const [t, text] of about.thinks) this.thinks.push([Math.max(this.ours(t / about.ticks), (this.thinks.at(-1)?.[0] ?? -1) + READ), text]);
    this.places = about.pictures.map((_, i) => this.place(i));
    this.lies = -1; // the picture that lies on the page
  }

  /** where anything changes between a picture and the next one. Nothing else has to be drawn again */
  place(i) {
    const { pictures, w, h } = this.about, s = this.strokes;
    if (i + 1 >= pictures.length) return [0, 0, 0, 0];
    const [, , x, y, wide, high] = pictures[i + 1], until = pictures[i + 1][0];
    let [x0, y0, x1, y1] = wide ? [x, y, x + wide, y + high] : [w, h, 0, 0];
    for (let k = pictures[i][1]; k < pictures[i + 1][1]; k++) {
      if (s.gone[k] > until) continue;
      for (let j = s.first[k]; j < s.first[k + 1]; j++) {
        const r = s.ws[j] / 2 + 2;
        [x0, y0, x1, y1] = [Math.min(x0, s.xs[j] - r), Math.min(y0, s.ys[j] - r), Math.max(x1, s.xs[j] + r), Math.max(y1, s.ys[j] + r)];
      }
    }
    [x0, y0, x1, y1] = [Math.max(0, Math.floor(x0)), Math.max(0, Math.floor(y0)), Math.min(w, Math.ceil(x1)), Math.min(h, Math.ceil(y1))];
    return x1 > x0 && y1 > y0 ? [x0, y0, x1 - x0, y1 - y0] : [0, 0, 0, 0];
  }

  /** her time, in ticks, at a part of ours from 0 to 1. The pace comes from watch.py: her pauses are cut short, and the
   * sketch plays slower than the paint */
  hers(u) {
    const { pace } = this, i = Math.min(pace.length - 2, Math.floor(u * (pace.length - 1)));
    return pace[i] + (u * (pace.length - 1) - i) * (pace[i + 1] - pace[i]);
  }

  /** and the other way round, from seconds */
  ours(seconds) {
    const { pace } = this, t = seconds * this.about.ticks, i = Math.min(pace.length - 1, Math.max(1, strokeAt(pace, t)));
    return (i - 1 + Math.min(1, Math.max(0, t - pace[i - 1]) / (pace[i] - pace[i - 1] || 1))) / (pace.length - 1);
  }

  /** what can be said about this moment */
  at(u) {
    const t = this.hers(u), s = this.strokes, n = strokeAt(s.starts, t), i = Math.max(0, n - 1), does = this.says(t);
    const colour = s.plain[i] ? this.colour(i) : "#b9b7cc";
    return { strokes: n, back: strokeAt(this.back, t), does: does && does[0].toUpperCase() + does.slice(1), colour, thinks: this.thinks.findLast(([at]) => at <= u && u < at + 1.2 * READ)?.[1] };
  }

  /** shows her screen, or all of the page, on a canvas of any size. Returns false if another moment was wanted since */
  async show(pen, u, whole) {
    const t = this.hers(u), there = await this.go(t);
    if (there) this.draw(pen, t, whole || u >= 1, u < 1);
    return there;
  }

  async change(i) {
    const [, , x, y, w, h, at, long] = this.about.pictures[i];
    if (!long) return null;
    return { x, y, image: await createImageBitmap(new Blob([this.data.subarray(at, at + long)], { type: "image/webp" })) };
  }

  picture(i) {
    if (this.whole.has(i)) return this.whole.get(i);
    if (!this.coming.has(i)) this.coming.set(i, this.compose(i).finally(() => this.coming.delete(i)));
    return this.coming.get(i);
  }

  async compose(i) {
    let from = i;
    while (from > 0 && !this.whole.has(from)) from--;
    const start = this.whole.get(from), numbers = [];
    for (let k = start ? from + 1 : 0; k <= i; k++) numbers.push(k);
    const changes = await Promise.all(numbers.map((k) => this.change(k))), { w, h } = this.about;
    const now = canvas(w, h), pen = now.getContext("2d");
    pen.fillStyle = "#fff";
    pen.fillRect(0, 0, w, h);
    if (start) pen.drawImage(start, 0, 0);
    numbers.forEach((k, j) => {
      if (changes[j]) pen.drawImage(changes[j].image, changes[j].x, changes[j].y);
      changes[j]?.image.close();
      if (k % NEAR === 0 && k !== i && !this.whole.has(k)) {
        const copy = canvas(w, h);
        copy.getContext("2d").drawImage(now, 0, 0);
        this.whole.set(k, copy);
      }
    });
    this.whole.set(i, now);
    return now;
  }

  tidy(i) {
    for (const k of this.whole.keys()) if (k % NEAR && (k < i - 1 || k > i + 3)) this.whole.delete(k);
  }

  /** brings the page to this moment, in ticks. False if another one was wanted since */
  async go(t) {
    const mine = ++this.wanted, { pictures } = this.about, s = this.strokes, i = Math.max(0, strokeAt(this.still, t) - 1);
    const last = i + 1 >= pictures.length;
    let [before, after] = [this.picture(i), last ? null : this.picture(i + 1)];
    if (before instanceof Promise || after instanceof Promise) [before, after] = await Promise.all([before, after]);
    if (mine !== this.wanted) return false;
    if (!last && i + 2 < pictures.length) this.picture(i + 2); // it is needed soon
    this.tidy(i);
    const pen = this.page, place = this.places[i], [x, y, wide, high] = place;
    const lay = (pen, from) => pen.drawImage(from, x, y, wide, high, x, y, wide, high);
    if (this.lies !== i) pen.drawImage(before, 0, 0);
    else if (wide) lay(pen, before);
    this.lies = i;
    if (last || !wide) return true;
    const from = pictures[i][1], to = strokeAt(s.starts, t), end = pictures[i + 1][1], until = pictures[i + 1][0];
    this.cover(i, from, to, until, t);
    const part = this.part;
    part.globalCompositeOperation = "source-over";
    part.clearRect(...place);
    lay(part, this.mask.canvas);
    part.globalCompositeOperation = "destination-out";
    for (let k = to; k < end; k++) if (s.gone[k] > until) this.stroke(part, k, "#000");
    part.globalCompositeOperation = "source-atop";
    lay(part, after);
    lay(pen, this.own.canvas);
    lay(pen, part.canvas);
    if (this.passes) lay(pen, this.passing.canvas);
    return true;
  }

  /** what has been painted since the last picture */
  cover(i, from, to, until, t) {
    const s = this.strokes, m = this.masked, { mask, own, passing } = this;
    if (m.still !== i || m.t > t) {
      for (const pen of [mask, own]) pen.clearRect(0, 0, this.about.w, this.about.h);
      Object.assign(m, { still: i, to: from });
    }
    m.t = t;
    let k = m.to, all = true;
    for (; k < to; k++) {
      const part = Math.min(1, (t - s.starts[k]) / s.took[k]);
      all &&= part >= 1;
      if (s.gone[k] > until) {
        this.stroke(mask, k, "#000", part);
        if (s.plain[k]) this.stroke(own, k, this.colour(k), part);
      }
      if (all) m.to = k + 1;
    }
    // those that she takes back lie on top until they are gone
    this.passes = 0;
    for (let k = from; k < to; k++) {
      if (s.gone[k] > until || s.gone[k] <= t || !s.plain[k]) continue;
      if (!this.passes++) passing.clearRect(0, 0, this.about.w, this.about.h);
      this.stroke(passing, k, this.colour(k), Math.min(1, (t - s.starts[k]) / s.took[k]));
    }
  }

  /** the way of a stroke, as wide as it was. part: how much of it there is already */
  stroke(pen, i, colour, part = 1) {
    const { first, xs, ys, ws, far, dense } = this.strokes, begin = first[i], end = first[i + 1];
    pen.lineCap = pen.lineJoin = "round";
    pen.strokeStyle = colour;
    const reach = far[end - 1] * part;
    let wide = 0;
    if (colour !== "#000") pen.globalAlpha = Math.max(0.25, dense[i] / 255);
    pen.beginPath();
    for (let j = begin; j < end; j++) {
      const k = j + 1 < end ? j + 1 : j, now = Math.max(1.2, (ws[j] + ws[k]) / 2);
      if (j > begin && far[j] > reach) break;
      if (Math.abs(now - wide) > 0.12 * wide) {
        if (wide) pen.stroke();
        pen.beginPath();
        pen.moveTo(xs[j], ys[j]);
        pen.lineWidth = wide = now;
      }
      const u = far[k] > reach && far[k] > far[j] ? (reach - far[j]) / (far[k] - far[j]) : 1;
      if (k !== j || end - begin === 1) pen.lineTo(xs[j] + u * (xs[k] - xs[j]) + (k === j || !u ? 0.01 : 0), ys[j] + u * (ys[k] - ys[j]));
    }
    pen.stroke();
    pen.globalAlpha = 1;
  }

  colour(i) {
    const { colour, n } = this.strokes;
    return `rgb(${colour[i]} ${colour[n + i]} ${colour[2 * n + i]})`;
  }

  /** where she looks: x and y in the middle of her screen, zoom, turned, mirrored */
  view(t) {
    const { at, views } = this.strokes, i = strokeAt(at, t) - 1, { w, h } = this.about;
    return i < 0 ? [w / 2, h / 2, 0.97 * Math.min(SCREEN[0] / w, SCREEN[1] / h), 0, 0] : views[i];
  }

  /** where her pen is on the page, and the stroke that it is making or has made last */
  pen(t) {
    const s = this.strokes, i = strokeAt(s.starts, t) - 1;
    if (i < 0) return null;
    const begin = s.first[i], end = s.first[i + 1], part = Math.min(1, (t - s.starts[i]) / s.took[i]), reach = s.far[end - 1] * part;
    let j = begin;
    while (j + 2 < end && s.far[j + 1] < reach) j++;
    const k = Math.min(j + 1, end - 1), u = s.far[k] > s.far[j] ? Math.min(1, (reach - s.far[j]) / (s.far[k] - s.far[j])) : 0;
    let [x, y] = [s.xs[j] + u * (s.xs[k] - s.xs[j]), s.ys[j] + u * (s.ys[k] - s.ys[j])];
    if (part >= 1 && i + 1 < s.n) { // on the way to the next one
      const free = s.starts[i] + s.took[i], v = Math.min(1, Math.max(0, (t - free) / Math.max(1, s.starts[i + 1] - free))), next = s.first[i + 1];
      const soft = v * v * (3 - 2 * v);
      [x, y] = [x + soft * (s.xs[next] - x), y + soft * (s.ys[next] - y)];
    }
    return { x, y, wide: s.ws[begin + ((end - begin) >> 1)], down: part < 1, stroke: i };
  }

  /** the page as it lies on a screen */
  lie(pen, [x, y, zoom, turned, mirrored], k) {
    pen.setTransform(1, 0, 0, 1, pen.canvas.width / 2, pen.canvas.height / 2);
    if (mirrored) pen.scale(-1, 1);
    pen.rotate((turned * Math.PI) / 180);
    pen.scale(zoom * k, zoom * k);
    pen.translate(-x, -y);
    pen.imageSmoothingQuality = "high";
    pen.drawImage(this.page.canvas, 0, 0);
  }

  /** her screen. A wider one than hers shows more at the sides. whole: all of the page, lying straight. busy: with her pen */
  draw(pen, t, whole = false, busy = true) {
    const { width, height } = pen.canvas, { w, h } = this.about, k = height / SCREEN[1];
    const view = whole ? [w / 2, h / 2, Math.min((0.94 * width) / w, (0.94 * height) / h) / k, 0, 0] : this.view(t);
    pen.setTransform(1, 0, 0, 1, 0, 0);
    pen.fillStyle = DESK;
    pen.fillRect(0, 0, width, height);
    this.lie(pen, view, k);
    const at = busy && this.pen(t), dot = 1 / (view[2] * k); // as wide as a pixel of the screen
    for (const [colour, more] of at ? [["rgb(0 0 0 / 0.6)", 1.2], ["rgb(255 255 255 / 0.85)", 0]] : []) {
      pen.beginPath();
      pen.arc(at.x, at.y, at.wide / 2 + more * dot, 0, 7);
      pen.lineWidth = 1.3 * dot;
      pen.strokeStyle = colour;
      pen.stroke();
    }
    pen.setTransform(1, 0, 0, 1, 0, 0);
  }

  /** the small picture beside it: all of the page, and a frame around what she sees */
  overview(pen, u) {
    const { width, height } = pen.canvas, { w, h } = this.about, k = Math.min(width / w, height / h);
    const [x, y, zoom, turned, mirrored] = this.view(this.hers(u));
    pen.setTransform(k, 0, 0, k, (width - k * w) / 2, (height - k * h) / 2);
    pen.imageSmoothingQuality = "high";
    pen.drawImage(this.page.canvas, 0, 0);
    if (u < 1) {
      const [a, b] = [SCREEN[0] / zoom, SCREEN[1] / zoom];
      pen.translate(x, y);
      pen.rotate((-turned * Math.PI) / 180);
      if (mirrored) pen.scale(-1, 1);
      pen.lineWidth = 2.5 / k;
      pen.strokeStyle = "#db3f78";
      pen.strokeRect(-a / 2, -b / 2, a, b);
    }
    pen.setTransform(1, 0, 0, 1, 0, 0);
  }

  /** what she is up to */
  says(t) {
    const { says } = this.about;
    let [a, b] = [0, says.length];
    while (a < b) {
      const m = (a + b) >> 1;
      if (says[m][0] <= t) a = m + 1;
      else b = m;
    }
    return a ? says[a - 1][1] : "";
  }
}
