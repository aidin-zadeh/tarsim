// Server-side TeX input and local SVG outlines. No browser or network access.
const {readFileSync} = require("node:fs");
const {mathjax} = require("mathjax-full/js/mathjax.js");
const {TeX} = require("mathjax-full/js/input/tex.js");
const {SVG} = require("mathjax-full/js/output/svg.js");
const {liteAdaptor} = require("mathjax-full/js/adaptors/liteAdaptor.js");
const {RegisterHTMLHandler} = require("mathjax-full/js/handlers/html.js");
require("mathjax-full/js/input/tex/ams/AmsConfiguration.js");

const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);
const document = mathjax.document("", {
  InputJax: new TeX({
    packages: ["base", "ams"],
    maxMacros: 200,
    maxBuffer: 4096,
    formatError: (_jax, error) => { throw error; },
  }),
  OutputJax: new SVG({fontCache: "none"}),
});

try {
  const latex = JSON.parse(readFileSync(0, "utf8"));
  const formula = document.convert(latex, {display: false});
  process.stdout.write(adaptor.outerHTML(adaptor.firstChild(formula)));
} catch (error) {
  process.stderr.write(String(error.message).slice(0, 300));
  process.exitCode = 1;
}
