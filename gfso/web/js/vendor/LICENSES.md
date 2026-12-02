# Third-party files served by the page

Vendored 2026-12-02 so the page draws with no outside host. Each script is byte-identical to the CDN file it replaces:
its sha384 is the `integrity` pinned in `index.html`.

| File | Origin | License |
|---|---|---|
| `cytoscape.min.js` | cytoscape 3.28.1 (`unpkg.com/cytoscape@3.28.1/dist/cytoscape.min.js`) | MIT, © 2016–2023 The Cytoscape Consortium (notice in the file's header) |
| `dagre.min.js` | dagre 0.8.5 (`unpkg.com/dagre@0.8.5/dist/dagre.min.js`) | MIT, © 2012–2014 Chris Pettitt |
| — bundled inside it | graphlib (dagre's graph library) | MIT, © 2012–2014 Chris Pettitt |
| — bundled inside it | lodash (the modules dagre uses) | MIT, © OpenJS Foundation and other contributors <https://openjsf.org/>; based on Underscore.js, © Jeremy Ashkenas, DocumentCloud and Investigative Reporters & Editors |
| `cytoscape-dagre.js` | cytoscape-dagre 2.5.0 (`unpkg.com/cytoscape-dagre@2.5.0/cytoscape-dagre.js`) | MIT, © 2016–2023 The Cytoscape Consortium |
| `fonts/BricolageGrotesque-*.woff2` | Bricolage Grotesque (Google Fonts) | SIL Open Font License 1.1, © The Bricolage Grotesque Project Authors |
| `fonts/HankenGrotesk-*.woff2` | Hanken Grotesk (Google Fonts) | SIL Open Font License 1.1, © The Hanken Grotesk Project Authors |
| `fonts/JetBrainsMono-*.woff2` | JetBrains Mono (Google Fonts) | SIL Open Font License 1.1, © The JetBrains Mono Project Authors |

`fonts.css` is Google Fonts' stylesheet for those three families with its URLs pointed at `fonts/`.

## MIT License (cytoscape, dagre, graphlib, lodash, cytoscape-dagre)

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## SIL Open Font License 1.1 (the three font families)

Each family's copyright notice and the license's full text travel beside its files: `fonts/OFL-BricolageGrotesque.txt`,
`fonts/OFL-HankenGrotesk.txt`, `fonts/OFL-JetBrainsMono.txt` (from github.com/google/fonts, `ofl/<family>/OFL.txt`).
