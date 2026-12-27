// Evaluate the same registries used by the extension, without requiring a browser.
import { build } from "esbuild";
import { fileURLToPath } from "node:url";

const { outputFiles } = await build({
  stdin: {
    contents: `
      import { platforms } from "./src/platforms/index";
      import { pagePlatforms } from "./src/page/platforms/catalog";
      export const sites = platforms.map(({id, hosts, matches}) => ({id, hosts, matches}));
      export const pages = pagePlatforms.map(({id, hosts, actions}) => ({id, hosts, actions: Object.keys(actions)}));
    `,
    resolveDir: fileURLToPath(new URL(".", import.meta.url)),
  },
  bundle: true, platform: "node", format: "esm", write: false,
});
const { sites, pages } = await import("data:text/javascript;base64," + Buffer.from(outputFiles[0].contents).toString("base64"));
process.stdout.write(JSON.stringify({ sites, pages }));
