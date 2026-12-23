// Bundle the sandboxed reader with foliate-js and the frame-free page view.
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { build } from "esbuild";

const folder = "node_modules/foliate-js/";
function swap(source, start, end, text) {
  const from = source.indexOf(start);
  const to = source.indexOf(end, from);
  if (from < 0 || to < 0 || source.indexOf(start, from + 1) >= 0)
    throw Error("foliate-js changed. Review page-view.ts. Missing: " + start);
  return source.slice(0, from) + text + source.slice(to);
}
await build({
  entryPoints: ["reader.ts"],
  outfile: "public/reader.js",
  bundle: true,
  minify: true,
  // The MIT license asks for its notice in every copy.
  banner: {
    js:
      "/*!\nfoliate-js\n" + (await readFile(folder + "LICENSE", "utf8")) + "*/",
  },
  plugins: [
    {
      name: "page-view",
      setup(b) {
        b.onLoad({ filter: /foliate-js[\\/]paginator\.js$/ }, async (args) => {
          let source = await readFile(args.path, "utf8");
          source = swap(
            source,
            "class View {",
            "// NOTE: everything here assumes",
            `import { View } from ${JSON.stringify(resolve("page-view.ts"))}\n`,
          );
          // Rectangles start at the reader's edge instead of a frame's.
          source = swap(
            source,
            ": f => f\n",
            "\n",
            `: (x => ({ left, right }) => ({ left: left - x, right: right - x }))(
              this.#view.document.documentElement.getBoundingClientRect().left)`,
          );
          return { contents: source, loader: "js" };
        });
      },
    },
  ],
});
