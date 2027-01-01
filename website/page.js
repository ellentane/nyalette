// SPDX-License-Identifier: GPL-3.0-or-later
import { Painting } from "./player.js";

const $ = (id) => document.getElementById(id);
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const LONG = 45; // seconds that a painting plays for

const { styles, scenes, pairs } = await (await fetch("paintings/list.json")).json();
const picture = $("painting"), when = $("when"), pen = picture.getContext("2d");
let painting = null, playing = 0, asked = 0;

function strip({ strip }) {
  const c = $("strip"), p = c.getContext("2d");
  [c.width, c.height] = [strip.length, strip[0].length];
  strip.forEach((column, x) => column.forEach((colour, y) => {
    p.fillStyle = `#${colour}`;
    p.fillRect(x, y, 1, 1);
  }));
}

/** the picture at the place where her tail is */
function look() {
  const t = when.value / when.max;
  $("tail").style.left = `${100 * t}%`;
  if (!painting) return Promise.resolve();
  const { strokes, does, colour } = painting.at(t), all = painting.about.strokes;
  $("says").textContent = `${t >= 1 ? "Finished" : does}, stroke ${strokes.toLocaleString("en")} of ${all.toLocaleString("en")}`;
  when.setAttribute("aria-valuetext", $("says").textContent);
  document.documentElement.style.setProperty("--wet", colour);
  return painting.show(pen, t);
}

function stop() {
  cancelAnimationFrame(playing);
  playing = 0;
  $("play").textContent = "Play";
}

function play() {
  if (when.value === when.max) when.value = 0;
  $("play").textContent = "Pause";
  let before = performance.now(), at = when.value / when.max;
  const next = async (now) => {
    at = Math.min(1, at + Math.min(100, now - before) / (1000 * LONG));
    before = now;
    when.value = at * when.max;
    await look();
    if (!playing) return;
    if (at >= 1) stop();
    else playing = requestAnimationFrame(next);
  };
  playing = requestAnimationFrame(next);
}

/** what was typed for it, or whose picture it follows */
function tell(typed, after) {
  const p = $("typed");
  p.replaceChildren(typed ? `“${typed}”` : after ? "After " : "");
  if (after) p.append(Object.assign(document.createElement("a"), { href: after.where, textContent: after.what }));
}

/** begin: from the blank canvas. Otherwise her tail stays where it is */
async function choose(file, begin) {
  stop();
  const mine = ++asked;
  try {
    const next = await Painting.load(`paintings/${file}`, (about) => {
      if (mine !== asked) return;
      painting = null;
      [picture.width, picture.height] = [about.w, about.h];
      document.querySelector(".easel").style.setProperty("--shape", about.w / about.h);
      picture.setAttribute("aria-label", about.title);
      tell(about.typed, [...scenes, ...styles].find((x) => x.file === file).after);
      $("says").textContent = "Fetching the strokes";
      strip(about);
    });
    if (mine !== asked) return;
    painting = next;
    if (begin) when.value = 0;
    await look();
    if (begin) play();
  } catch (e) {
    if (mine !== asked) return;
    console.error(e);
    document.querySelector(".sorry").hidden = false;
    document.querySelector(".sorry").textContent = "This painting couldn't be loaded. Reload the page to try again.";
  }
}

function options(set, list) {
  for (const { file, name } of list) {
    const label = document.createElement("label"), input = document.createElement("input");
    Object.assign(input, { type: "radio", name: "painting", value: file });
    label.append(input, name);
    set.append(label);
  }
  set.hidden = !list.length;
  set.addEventListener("change", (e) => choose(e.target.value, !calm.matches));
}

options($("scenes"), scenes);
options($("styles"), styles);

for (const { name, typed, before, after, w, h } of pairs) {
  const figure = document.createElement("figure");
  figure.className = "pair";
  const both = Object.assign(document.createElement("div"), { className: "both" });
  const image = (src, alt, kind) => Object.assign(new Image(w, h), { src: `pictures/${src}`, alt, className: kind, loading: "lazy" });
  const cut = Object.assign(document.createElement("input"), { type: "range", min: 0, max: 100, value: 50 });
  cut.setAttribute("aria-label", `Compare before and after: ${typed}`);
  cut.addEventListener("input", () => both.style.setProperty("--cut", `${cut.value}%`));
  both.append(image(name + "-before.webp", before, "before"), image(name + "-after.webp", after, "after"), cut);
  const said = Object.assign(document.createElement("figcaption"), { textContent: `“${typed}”` });
  figure.append(both, said);
  $("pairs").append(figure);
}

when.addEventListener("input", () => { stop(); look(); });
$("play").addEventListener("click", () => (playing ? stop() : painting && play()));
$("copy").addEventListener("click", async () => {
  await navigator.clipboard.writeText(document.querySelector(".install code").textContent);
  $("copy").textContent = "Copied";
  setTimeout(() => ($("copy").textContent = "Copy the commands"), 2000);
});

const first = scenes[0].file;
document.querySelector(`input[value="${first}"]`).checked = true;
await choose(first, false);
// it begins to play by itself once, when somebody can see it
if (!calm.matches) {
  const seen = new IntersectionObserver(([e]) => {
    if (!e.isIntersecting) return;
    seen.disconnect();
    if (!playing && when.value === when.max) play();
  }, { threshold: 0.4 });
  seen.observe(picture);
}
