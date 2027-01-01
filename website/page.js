// SPDX-License-Identifier: GPL-3.0-or-later
import { Easel } from "./easel.js";

const $ = (id) => document.getElementById(id);
const calm = matchMedia("(prefers-reduced-motion: reduce)");

const { first, five, rooms, paintings, doodles, pairs } = await (await fetch("paintings/list.json")).json();
const order = [first, ...five, ...rooms.flatMap((r) => r.hang.flat()).filter((n) => n !== first && !five.includes(n))];

function make(tag, about = {}, ...inside) {
  const e = Object.assign(document.createElement(tag), about);
  e.append(...inside);
  return e;
}

// ---- one painting, close up

const second = new Easel($("second")), closer = $("closer");
let shown = null;

/** who painted or drew what she followed */
function source({ after, by }) {
  if (after) return ["After ", make("a", { href: after.where, textContent: after.what })];
  return [`After a picture that ${by} made`];
}

function open(name, begin = !calm.matches) {
  const about = paintings[name];
  shown = name;
  closer.dataset.style = about.style;
  $("title").textContent = about.name;
  $("remark").textContent = about.says;
  $("after").replaceChildren(...source(about));
  $("stages").replaceChildren();
  for (const b of [$("glass"), $("guide")]) b.setAttribute("aria-pressed", "false");
  if (!closer.open) closer.showModal();
  history.replaceState(null, "", `#/${name}`);
  second.open(name, begin).then(() => {
    if (shown !== name || !second.now) return;
    $("stages").replaceChildren(...second.now.about.stages.map(([does, , at]) => {
      const b = make("button", { type: "button", textContent: does });
      b.addEventListener("click", () => second.go(at));
      return make("li", {}, b);
    }));
    second.look();
  });
}

second.changed = (does, t) => {
  for (const li of $("stages").children) li.classList.toggle("now", t < 1 && li.textContent === does);
};
function press(button, does) {
  button.addEventListener("click", () => {
    const on = button.getAttribute("aria-pressed") !== "true";
    button.setAttribute("aria-pressed", on);
    does(on);
  });
}
press($("glass"), (on) => second.closer(on));
press($("guide"), (on) => second.follow(on ? `paintings/${shown}-guide.webp` : null));
const turn = (by) => open(order.at((order.indexOf(shown) + by) % order.length));
$("previous").addEventListener("click", () => turn(-1));
$("next").addEventListener("click", () => turn(1));
$("close").addEventListener("click", () => closer.close());
closer.addEventListener("close", () => {
  second.stop();
  second.asked++;
  shown = null;
  history.replaceState(null, "", location.pathname + location.search);
});

// ---- the rooms

/** the painting comes into being below the mouse: its stages lie side by side in one picture */
function hover(button, name) {
  let film = null, timer = 0;
  button.addEventListener("pointerenter", async (e) => {
    if (e.pointerType !== "mouse" || calm.matches) return;
    film ??= make("span", { className: "film" });
    const image = new Image();
    image.src = `paintings/${name}-film.webp`;
    await image.decode().catch(() => {});
    if (!image.naturalWidth || !button.matches(":hover")) return;
    const steps = Math.round(image.naturalWidth / image.naturalHeight / (paintings[name].w / paintings[name].h));
    film.style.backgroundImage = `url(${image.src})`;
    film.style.backgroundSize = `${100 * steps}% 100%`;
    button.append(film);
    let i = 0;
    const next = () => {
      film.style.backgroundPositionX = `${(100 * i) / (steps - 1)}%`;
      if (++i < steps) timer = setTimeout(next, 190);
      else timer = setTimeout(() => film.remove(), 190);
    };
    clearTimeout(timer);
    next();
  });
  button.addEventListener("pointerleave", () => {
    clearTimeout(timer);
    film?.remove();
  });
}

function piece(name, { peeks = {} }) {
  const { name: title, says, alt, w, h, size = 1, after } = paintings[name];
  const button = make("button", { type: "button" }, Object.assign(new Image(w, h), { src: `paintings/${name}.webp`, alt, loading: "lazy" }));
  button.setAttribute("aria-label", `Watch how “${title}” was painted. ${alt}`);
  button.addEventListener("click", () => open(name));
  hover(button, name);
  const figure = make("figure", { className: "piece" }, button, make("figcaption", {}, make("b", { textContent: title }), make("span", { textContent: says })));
  if (after) figure.lastChild.append(make("small", {}, ...source({ after })));
  if (peeks[name]) figure.prepend(Object.assign(new Image(420, 296), { className: "she", src: `pictures/${peeks[name]}.webp`, alt: "", loading: "lazy" }));
  figure.style.setProperty("--r", w / h);
  figure.style.setProperty("--size", size);
  return figure;
}

for (const room of rooms) {
  const section = make("section", { className: "room", id: room.style });
  section.dataset.style = room.style;
  const words = make("div", { className: "words" }, make("h2", { textContent: room.name }), make("p", { textContent: room.about }));
  const rows = room.hang.map((row) => make("div", { className: "row" }, ...row.map((n) => piece(n, room))));
  section.append(words, make("div", { className: "hang" }, ...rows));
  $("rooms").append(section);
  $("ways-in").append(make("a", { href: `#${room.style}`, textContent: `${room.name} (${room.hang.flat().length})` }));
}

// ---- one manul, five ways

const slices = five.map((name) => {
  const { name: title, alt, w, h, style, face = 50 } = paintings[name];
  const b = make("button", { type: "button" }, Object.assign(new Image(w, h), { src: `paintings/${name}-large.webp`, alt, loading: "lazy" }), make("span", { textContent: rooms.find((r) => r.style === style)?.name ?? title }));
  b.setAttribute("aria-label", `Watch how the manul was painted: ${style}`);
  b.style.setProperty("--face", `${face}%`);
  b.addEventListener("click", () => open(name));
  return b;
});
/** the one that is looked at gets wider */
const spread = (wide) => slices.forEach((b) => b.classList.toggle("wide", b === wide));
for (const b of slices) for (const kind of ["pointerenter", "focus"]) b.addEventListener(kind, () => spread(b));
$("slices").append(...slices);
$("slices").addEventListener("pointerleave", () => spread(null));

// ---- before and after

function pair({ name, typed, before, after, w, h }) {
  const both = make("div", { className: "both" });
  const image = (which, alt) => Object.assign(new Image(w, h), { src: `pictures/${name}-${which}.webp`, alt, className: which, loading: "lazy" });
  const cut = Object.assign(make("input"), { type: "range", min: 0, max: 100, value: 50 });
  cut.setAttribute("aria-label", `Compare before and after: ${typed}`);
  cut.addEventListener("input", () => both.style.setProperty("--cut", `${cut.value}%`));
  both.append(image("before", before), image("after", after), cut);
  return make("figure", { className: "pair" }, both, make("figcaption", { textContent: `“${typed}”` }));
}
$("doodles").append(...doodles.map(pair));
$("pairs").append(...pairs.map(pair));

$("copy").addEventListener("click", async () => {
  await navigator.clipboard.writeText(document.querySelector(".install code").textContent);
  $("copy").textContent = "Copied";
  $("waiting").src = "pictures/pleased.webp";
  setTimeout(() => {
    $("copy").textContent = "Copy the commands";
    $("waiting").src = "pictures/curious.webp";
  }, 2000);
});

// ---- the first one. It begins to play by itself once, when somebody can see it

const all = Object.values(paintings), strokes = all.reduce((n, p) => n + p.strokes, 0);
$("count").textContent = `${all.length} paintings with ${strokes.toLocaleString("en")} brush strokes, all`;
const entrance = new Easel($("first"));
await entrance.open(first, false);
if (location.hash.startsWith("#/") && paintings[location.hash.slice(2)]) open(location.hash.slice(2));
else if (!calm.matches) {
  const seen = new IntersectionObserver(([e]) => {
    if (!e.isIntersecting) return;
    seen.disconnect();
    if (!entrance.playing && entrance.t === 1 && !closer.open) entrance.start();
  }, { threshold: 0.4 });
  seen.observe(entrance.painting);
}
