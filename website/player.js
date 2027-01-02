// SPDX-License-Identifier: GPL-3.0-or-later
// Plays a painting stroke by stroke. About sixty times there is a real picture of the canvas. In between,
// every stroke uncovers the next of them along its way, so each of those moments is exactly what Krita had.

const NEAR = 8; // after so many pictures a whole one is kept, to get anywhere quickly

export async function unpacked(bytes) {
  const plain = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
  return new Uint8Array(await new Response(plain).arrayBuffer());
}

export function canvas(w, h) {
  const c = document.createElement("canvas");
  [c.width, c.height] = [w, h];
  return c;
}

/** where each stroke begins in the list of points, and the points themselves, in pixels of the picture */
export function decoded(about, { counts, x, y, wide, colour, plain, when }) {
  const n = counts.length, first = new Uint32Array(n + 1), k = Math.max(about.w, about.h) / about.grid;
  for (let i = 0; i < n; i++) first[i + 1] = first[i] + counts[i];
  const xs = new Float32Array(x.length), ys = new Float32Array(x.length), ws = new Float32Array(x.length);
  let begun = [0, 0];
  for (let i = 0; i < n; i++) {
    let [px, py] = begun;
    for (let j = first[i]; j < first[i + 1]; j++) {
      [px, py] = [px + x[j], py + y[j]];
      if (j === first[i]) begun = [px, py];
      [xs[j], ys[j], ws[j]] = [px * k, py * k, 2 ** (wide[j] / 18) * k];
    }
  }
  const times = new Float32Array(n);
  for (let i = 0, t = 0; i < n; i++) times[i] = (t += when[i]) / 65535;
  return { first, xs, ys, ws, times, colour, plain, n };
}

/** the first stroke that is made later than this. t: 0 to 1 */
export function strokeAt(times, t) {
  let [a, b] = [0, times.length];
  while (a < b) {
    const m = (a + b) >> 1;
    if (times[m] <= t) a = m + 1;
    else b = m;
  }
  return a;
}

export class Painting {
  /** file: without .json. early: is called with what is known about it before the strokes are there */
  static async load(file, early = () => {}) {
    const about = await (await fetch(`${file}.json`)).json();
    early(about);
    const data = new Uint8Array(await (await fetch(`${file}.bin`)).arrayBuffer());
    const get = async (name, Kind) => {
      const [at, long] = about.parts[name];
      return new Kind((await unpacked(data.subarray(at, at + long))).buffer);
    };
    const [counts, wide, colour, plain, x, y, when] = await Promise.all([
      get("counts", Uint8Array), get("wide", Uint8Array), get("colour", Uint8Array),
      get("plain", Uint8Array),
      get("x", Int16Array), get("y", Int16Array), get("when", Uint16Array),
    ]);
    return new Painting(about, data, decoded(about, { counts, x, y, wide, colour, plain, when }));
  }

  constructor(about, data, strokes) {
    Object.assign(this, { about, data, strokes });
    const { w, h } = about;
    this.mask = canvas(w, h);
    this.own = canvas(w, h);
    this.part = canvas(w, h);
    this.masked = { from: -1, to: -1 }; // which strokes are in the mask
    this.whole = new Map(); // pictures that are kept, by their number
    this.coming = new Map(); // and those that are being unpacked
    this.wanted = 0;
  }

  /** what has changed since the picture before */
  async change(i) {
    const [, x, y, w, h, at, long] = this.about.pictures[i];
    if (!long) return null;
    const file = new Blob([this.data.subarray(at, at + long)], { type: "image/webp" });
    return { x, y, w, h, image: await createImageBitmap(file) };
  }

  /** the whole canvas at one of the pictures */
  picture(i) {
    if (this.whole.has(i)) return Promise.resolve(this.whole.get(i));
    if (!this.coming.has(i)) this.coming.set(i, this.compose(i).finally(() => this.coming.delete(i)));
    return this.coming.get(i);
  }

  async compose(i) {
    let from = i;
    while (from > 0 && !this.whole.has(from)) from--;
    const start = this.whole.get(from), numbers = [];
    for (let k = start ? from + 1 : 0; k <= i; k++) numbers.push(k);
    const changes = await Promise.all(numbers.map((k) => this.change(k)));
    const { w, h } = this.about, now = canvas(w, h), pen = now.getContext("2d");
    pen.fillStyle = "#fff";
    pen.fillRect(0, 0, w, h);
    if (start) pen.drawImage(start, 0, 0);
    numbers.forEach((k, j) => {
      const c = changes[j];
      if (c) pen.drawImage(c.image, c.x, c.y);
      c?.image.close();
      if (k % NEAR === 0 && k !== i && !this.whole.has(k)) {
        const copy = canvas(w, h);
        copy.getContext("2d").drawImage(now, 0, 0);
        this.whole.set(k, copy);
      }
    });
    this.whole.set(i, now);
    return now;
  }

  /** forgets pictures that are far away */
  tidy(i) {
    for (const k of this.whole.keys()) if (k % NEAR && Math.abs(k - i) > 2) this.whole.delete(k);
  }

  /** shows this moment, 0 to 1, on a canvas as large as the picture. False if another one was wanted since */
  async show(pen, t) {
    const mine = ++this.wanted, { pictures } = this.about, now = strokeAt(this.strokes.times, t);
    let i = 0;
    while (i + 1 < pictures.length && pictures[i + 1][0] <= now) i++;
    const there = now > pictures[i][0] && i + 1 < pictures.length;
    const [before, after] = await Promise.all([this.picture(i), there ? this.picture(i + 1) : null]);
    if (mine !== this.wanted) return false;
    this.tidy(i);
    pen.globalCompositeOperation = "copy";
    pen.drawImage(before, 0, 0);
    pen.globalCompositeOperation = "source-over";
    if (after) {
      const from = pictures[i][0], part = this.part.getContext("2d");
      this.between(from, now);
      // the next picture is right wherever nothing more comes until then. Elsewhere a stroke has its own colour
      part.globalCompositeOperation = "copy";
      part.drawImage(this.mask, 0, 0);
      part.globalCompositeOperation = "destination-out";
      for (let k = now; k < pictures[i + 1][0]; k++) this.stroke(part, k, "#000");
      part.globalCompositeOperation = "source-in";
      part.drawImage(after, 0, 0);
      pen.drawImage(this.own, 0, 0);
      pen.drawImage(this.part, 0, 0);
    }
    return true;
  }

  /** these strokes since the last picture: their ways in a mask, and the same in their own colours */
  between(from, to) {
    const mask = this.mask.getContext("2d"), own = this.own.getContext("2d");
    if (this.masked.from !== from || this.masked.to > to) {
      for (const pen of [mask, own]) pen.clearRect(0, 0, this.mask.width, this.mask.height);
      this.masked = { from, to: from };
    }
    for (let i = this.masked.to; i < to; i++) {
      this.stroke(mask, i, "#000");
      if (this.strokes.plain[i]) this.stroke(own, i, this.colour(i));
    }
    this.masked.to = to;
  }

  /** the way of a stroke, as wide as it was */
  stroke(pen, i, colour) {
    const { first, xs, ys, ws } = this.strokes, end = first[i + 1];
    pen.lineCap = pen.lineJoin = "round";
    pen.strokeStyle = colour;
    let wide = 0;
    pen.beginPath();
    for (let j = first[i]; j < end; j++) {
      const k = j + 1 < end ? j + 1 : j, now = Math.max(1.5, (ws[j] + ws[k]) / 2);
      if (Math.abs(now - wide) > 0.12 * wide) {
        if (wide) pen.stroke();
        pen.beginPath();
        pen.moveTo(xs[j], ys[j]);
        pen.lineWidth = wide = now;
      }
      if (k !== j || end - first[i] === 1) pen.lineTo(xs[k] + (k === j ? 0.01 : 0), ys[k]);
    }
    pen.stroke();
  }

  colour(i) {
    const { colour, n } = this.strokes;
    return `rgb(${colour[i]} ${colour[n + i]} ${colour[2 * n + i]})`;
  }

  /** the number of strokes that are made by now, what is being done, and the colour of the last one */
  at(t) {
    const now = strokeAt(this.strokes.times, t);
    const [does] = this.about.stages.findLast(([, , at]) => at <= t) ?? this.about.stages[0];
    return { strokes: now, does, colour: this.colour(Math.max(0, now - 1)) };
  }
}
