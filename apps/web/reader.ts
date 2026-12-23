// This opaque-origin frame only receives the server's allowlisted rendition.
import "foliate-js/paginator.js";

type Place = { index: number; fraction: number; size: number };
type Paginator = HTMLElement & {
  open(book: { sections: { load(): Promise<HTMLElement> }[] }): void;
  goTo(target: { index: number }): Promise<void>;
  next(): Promise<void>;
  prev(): Promise<void>;
};
const view = document.createElement("foliate-paginator") as Paginator;
view.setAttribute("max-column-count", "1");
if (!matchMedia("(prefers-reduced-motion: reduce)").matches)
  view.setAttribute("animated", "");

// Book rules load with each title, so layout properties here must win.
const layout = document.createElement("style");
layout.textContent = `
html, body { height: 100%; overflow: hidden; }
body { margin: 0 !important; padding: 0 !important; max-width: none !important; }
foliate-paginator { position: fixed; inset: 0; touch-action: pan-y pinch-zoom; }
.page { box-sizing: border-box; column-fill: auto; }
.page img { max-width: 100% !important; max-height: var(--page) !important; object-fit: contain; }
.page img, .page figure, .page tr { break-inside: avoid; }
.page .picture * { margin: 0 !important; padding: 0 !important; }
.page .picture img { display: block; margin: auto !important; }
`;

async function prepare(source: Element) {
  const content = document.importNode(source, true) as HTMLElement;
  // Pictures need their size before pages can be counted.
  await Promise.all(
    Array.from(content.querySelectorAll("img"), (i) =>
      i.decode().catch(() => undefined),
    ),
  );
  // Covers and fixed pages fill the screen without a text margin.
  const picture =
    !content.textContent?.trim() && !!content.querySelector("img");
  content.classList.toggle("picture", picture);
  for (const [name, value] of [
    ["gap", picture ? "0%" : "11%"],
    ["margin", picture ? "0px" : "40px"],
  ])
    if (view.getAttribute(name) !== value) view.setAttribute(name, value);
  return content;
}
async function openPreview(html: string) {
  const doc = new DOMParser().parseFromString(html, "text/html");
  const sections = Array.from(doc.querySelectorAll("section[data-spine]"));
  const labels = sections.map(
    (s, i) =>
      s.querySelector("h1,h2")?.textContent ||
      s.getAttribute("data-spine") ||
      "Section " + (i + 1),
  );
  parent.postMessage({ labels }, "*");
  const style = document.createElement("style");
  style.textContent = doc.querySelector("style")?.textContent || "";
  document.head.append(style, layout);
  document.documentElement.lang = doc.documentElement.lang;
  document.body.replaceChildren(view);
  view.open({ sections: sections.map((s) => ({ load: () => prepare(s) })) });
  await view.goTo({ index: 0 });
  document.body.dataset.reader = "foliate";
}
view.addEventListener("relocate", (e) => {
  const { index, fraction, size } = (e as CustomEvent<Place>).detail;
  parent.postMessage(
    { index, page: Math.round(fraction / size), pages: Math.round(1 / size) },
    "*",
  );
});

// The paginator ignores requests during a turn, so jumps wait for it.
let queue = Promise.resolve();
let waiting = 0;
function jump(index: number) {
  queue = queue.then(() => view.goTo({ index })).catch(() => undefined);
}
function turn(step: number) {
  // Keep quick repeat presses without letting them pile up.
  if (waiting > 2) return;
  waiting++;
  queue = queue
    .then(() => (step > 0 ? view.next() : view.prev()))
    .catch(() => undefined)
    .finally(() => {
      waiting--;
    });
}
window.addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.altKey || e.metaKey) return;
  const step = ["ArrowRight", "PageDown", " "].includes(e.key)
    ? 1
    : ["ArrowLeft", "PageUp"].includes(e.key)
      ? -1
      : 0;
  if (!step) return;
  e.preventDefault();
  turn(e.key === " " && e.shiftKey ? -1 : step);
});
let startX = 0;
let startY = 0;
view.addEventListener("pointerdown", (e) => {
  startX = e.clientX;
  startY = e.clientY;
});
view.addEventListener("pointerup", (e) => {
  if (e.button || !e.isPrimary) return;
  if (
    Math.hypot(e.clientX - startX, e.clientY - startY) < 8 &&
    getSelection()?.isCollapsed !== false
  )
    turn(e.clientX < innerWidth * 0.3 ? -1 : 1);
});

// The paginator claims every touch. Pass on sideways swipes only, so taps
// reach the handler above and vertical swipes still scroll the web page.
let touch = { x: 0, y: 0 };
let swipe: boolean | undefined;
window.addEventListener(
  "touchstart",
  (e) => {
    touch = { x: e.touches[0].clientX, y: e.touches[0].clientY };
    swipe = undefined;
  },
  { capture: true, passive: true },
);
window.addEventListener(
  "touchmove",
  (e) => {
    const x = Math.abs(e.touches[0].clientX - touch.x),
      y = Math.abs(e.touches[0].clientY - touch.y);
    if (swipe === undefined && Math.hypot(x, y) >= 8) swipe = x > y;
    if (!swipe) e.stopPropagation();
  },
  { capture: true, passive: true },
);
window.addEventListener(
  "touchend",
  (e) => {
    if (!swipe) e.stopPropagation();
  },
  { capture: true },
);
window.onmessage = (e) => {
  if (e.source !== parent || e.origin !== new URL(location.href).origin) return;
  if (e.data.html)
    openPreview(e.data.html).catch(() =>
      parent.postMessage({ failed: true }, "*"),
    );
  else if (Number.isInteger(e.data.index)) jump(e.data.index);
  else if (e.data.turn === 1 || e.data.turn === -1) turn(e.data.turn);
};
