// Draws one section for the foliate-js paginator inside the reader document.
// The original view reads into a nested same-origin frame, which the opaque
// sandbox forbids. build-reader.mjs swaps this one in. Horizontal text only.
type Layout = {
  width: number;
  height: number;
  gap: number;
  columnWidth: number;
};
type Options = { container: HTMLElement; onExpand: () => void };

export class View {
  element = document.createElement("div");
  overlayer = undefined;
  docBackground = "";
  #pane = document.createElement("div");
  #page = document.createElement("div");
  #range = document.createRange();
  #listeners = new AbortController();
  #layout?: Layout;
  #container: HTMLElement;
  #onExpand: () => void;
  // The parts of a frame document that the paginator uses.
  document = {
    documentElement: this.#page,
    body: this.#page,
    defaultView: window,
    hasFocus: () => document.hasFocus(),
    getSelection: () => document.getSelection(),
    createRange: () => document.createRange(),
    createTreeWalker: document.createTreeWalker.bind(document),
    addEventListener: (type: string, listener: EventListener) => {
      // Touches already bubble to the paginator. The reader handles keys.
      if (!type.startsWith("touch") && !type.startsWith("key"))
        document.addEventListener(type, listener, {
          signal: this.#listeners.signal,
        });
    },
  };
  constructor({ container, onExpand }: Options) {
    this.#container = container;
    this.#onExpand = onExpand;
    Object.assign(this.element.style, {
      display: "flex",
      justifyContent: "center",
      overflow: "hidden",
      height: "100%",
    });
    this.#pane.style.height = "100%";
    this.#pane.append(document.createElement("slot"));
    this.element.append(this.#pane);
    this.#page.className = "page";
  }
  async load(
    section: HTMLElement,
    afterLoad: ((doc: object) => void) | undefined,
    beforeRender: (style: object) => Layout,
  ) {
    this.#page.append(section);
    this.#container.append(this.#page);
    // Page breaks only apply in print, so turn them into column breaks.
    for (const node of section.querySelectorAll<HTMLElement>("*"))
      if (getComputedStyle(node).breakBefore === "page")
        node.style.breakBefore = "column";
    this.#range.selectNodeContents(this.#page);
    afterLoad?.(this.document);
    this.render(beforeRender({ vertical: false, rtl: false, background: "" }));
  }
  render(layout?: Layout) {
    if (!layout) return;
    this.#layout = layout;
    const { width, height, gap, columnWidth } = layout;
    Object.assign(this.#page.style, {
      width: width + "px",
      height: height + "px",
      padding: `0 ${gap / 2}px`,
      columnWidth: Math.trunc(columnWidth) + "px",
      columnGap: gap + "px",
    });
    this.#page.style.setProperty("--page", height + "px");
    this.expand();
  }
  expand() {
    if (!this.#layout?.width) return;
    const { width } = this.#layout;
    const end =
      this.#range.getBoundingClientRect().right -
      this.#page.getBoundingClientRect().left;
    const size = Math.max(1, Math.ceil(end / width)) * width;
    this.#pane.style.width = size + "px";
    // A blank page on each side leads to the neighbouring sections.
    this.element.style.width = size + 2 * width + "px";
    this.#onExpand();
  }
  destroy() {
    this.#listeners.abort();
    this.#page.remove();
  }
}
