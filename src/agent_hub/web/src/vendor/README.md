# Vendored libraries

Served by the engine itself, so the interface never loads anything from another host.

| Folder  | Library                    | Version  | Licence    | Source                                   |
|---------|----------------------------|----------|------------|------------------------------------------|
| pdfjs   | PDF.js (legacy build)      | 6.2.108  | Apache-2.0 | npm package `pdfjs-dist`, `legacy/build` |
| replicad | replicad (CAD modelling)  | 1.2.2    | MIT        | npm package `replicad`, `dist/replicad.js` and its chunk |
| occt    | OpenCascade, replicad build | 1.2.1  | LGPL-2.1   | npm package `replicad-opencascadejs`, `dist/replicad_single.*` |
| three   | three.js                   | 0.187.0  | MIT        | npm package `three`, `build/three.module.js` and `three.core.js` |
| manifold | Manifold (solid modelling) | 4.0.0  | Apache-2.0 | npm package `manifold-3d`, `manifold.js`, `manifold.wasm`, `package.json` |
| opentype | opentype.js (letter outlines) | 2.0.2 | MIT     | npm package `opentype.js`, `dist/opentype.min.mjs` |
| xterm   | xterm.js and its fit add-on | 6.0.0, 0.11.0 | MIT | npm packages `@xterm/xterm` (`lib/xterm.mjs`, `css/xterm.css`) and `@xterm/addon-fit` (`lib/addon-fit.mjs`) |
| polyclip | polygon-clipping (union, difference, intersection, exclusion of shapes) | 0.15.7 | MIT | npm package `polygon-clipping`, `dist/polygon-clipping.umd.min.js` (its splaytree and robust-predicates included) |

`pdfjs/` holds `pdf.min.js` and `pdf.worker.min.js` (renamed from `.mjs`), the character maps (`cmaps/`), the
standard fonts (`standard_fonts/`), the image decoders (`wasm/`, with their own licence files) and colour profiles
(`iccs/`). The PDF scripting engine (QuickJS) is left out: Mona never runs scripts inside PDFs.

`SHA256SUMS` lists every vendored file with its checksum (`sha256sum`). `tools/build_web.py` refuses a file that is
not the published one, and `tools/privacy_scan.py` skips only files that match it.

`replicad/`, `occt/` and `three/` (0.25) are the CAD page's geometry kernel and 3D view. They run only on the CAD
page, in a worker of the browser, and are kept by the service worker once opened (about 23 MB). The OpenCascade build
is LGPL-2.1: it is shipped unchanged as its own files (`replicad_single.js` and `.wasm`), so it can be replaced by
another build of the same version.
