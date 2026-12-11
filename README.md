# cad-viewer

Turn a GitHub repository of SolidWorks parts and assemblies into a website of interactive 3D views you can embed anywhere. You don't need to export anything from SolidWorks, and the build machine doesn't need SolidWorks.

```
 SolidWorks ──save──▶ git push ──▶ GitHub Action ──▶ GitHub Pages ──▶ <iframe> on any site
 .SLDASM/.SLDPRT                   (this repo's       index.html  (gallery + embed codes)
                                    workflow)         embed.html?model=…
                                                      models/*.glb
```

## How it works

Each time SolidWorks saves a file, it stores the triangles it draws on screen inside it: `DisplayLists` in parts, and `FaceTessellations` for every component in assemblies. Assemblies also record each component's placement in an XML component tree. `converter/swcad` reads these three things with the Python standard library and writes glTF (`.glb`), the standard 3D format for the web. A face-boundary edge mesh is added so models keep the CAD look, with dark edges on light faces.

Assemblies use the geometry cached inside the `.SLDASM`, so a component still shows up when its part file isn't in the repository. If a component has no cached geometry, the converter falls back to the part file found anywhere in the repo.

## Set up a CAD repository (once per project)

1. Copy [`templates/cad-web.yml`](templates/cad-web.yml) into the CAD repo as `.github/workflows/cad-web.yml`.
2. In that repo, open **Settings → Pages → Build and deployment → Source**, and choose **GitHub Actions**.
3. Push, or run the workflow from the **Actions** tab.

The site is published at `https://<owner>.github.io/<repo>/`. It rebuilds whenever a `.SLDPRT`, `.SLDASM` or `cad-web.json` changes on `main`. Git LFS files are fetched.

Optionally, add a `cad-web.json` at the root of the CAD repo ([example](templates/cad-web.json)):

| Key | Meaning |
|---|---|
| `title`, `description` | Site heading |
| `featured` | Model shown first (name or path) |
| `exclude` | Glob patterns to skip, e.g. `["old/*", "*Test*"]` |
| `colors` | Per-part colour: `"Bearing": "#c0c4ca"` or `{"color": …, "metallic": 0–1, "roughness": 0–1}` |
| `background` | Viewer background on the gallery page |

SolidWorks appearances aren't read yet. Parts get a muted palette, and parts named like hardware (screw, bearing, shaft, standoff…) get a metal finish. Use `colors` to override either.

## Embedding

Each model page on the generated site has a **Copy code** button. There are two forms.

**iframe** (works in any site builder: Squarespace, Wix, Notion, WordPress…):

```html
<iframe src="https://OWNER.github.io/REPO/embed.html?model=polisher-assembly-master"
  title="Polisher assembly in 3D" loading="lazy" allow="fullscreen"
  style="width:100%;aspect-ratio:16/10;border:0;border-radius:12px"></iframe>
```

`embed.html` parameters:

| Parameter | Values |
|---|---|
| `model` | Model slug (shown on the gallery page) |
| `bg` | `transparent` (default) or a URL-encoded colour, e.g. `%23ffffff` |
| `controls` | `on` (default) / `off` |
| `view` | `iso` (default), `front`, `top`, `right`, `back`, `bottom`, `left` |
| `zoom` | `auto` (default: the wheel zooms once the model has been clicked, so pages still scroll), `on`, `off` |
| `rotate` | `spin` for a slow turntable |
| `edges` | `on` (default) / `off` |
| `panel` | `open` to start with the parts list showing |
| `units` | `mm` (default) / `in` |
| `explode` | `0`–`1`: start exploded |
| `label`, `accent` | Title text; highlight colour |

**Web component** (when you control the page's HTML):

```html
<script type="module" src="https://OWNER.github.io/REPO/cad-viewer.min.js"></script>
<cad-viewer src="https://OWNER.github.io/REPO/models/polisher-assembly-master.glb"></cad-viewer>
```

The attributes match the iframe parameters: `background`, `controls`, `view`, `zoom`, `auto-rotate`, `edges`, `panel`, `units`, `explode` and `label`. GitHub Pages sends the CORS headers, so cross-site loading works.

```js
const v = document.querySelector('cad-viewer');
v.setView('front'); v.explode(0.6); v.section('x', 0.5); v.xray(true);
v.isolate('Motor Clutch'); v.select('Bearing-2'); v.fit(); v.screenshot();
v.addEventListener('select', (e) => console.log(e.detail)); // { name, part, file }
```

Styling hooks: `--cv-accent`, `--cv-bar-bg`, `--cv-bar-fg`, `--cv-panel-bg`, `--cv-panel-fg`, `--cv-edge`, `--cv-cap` (section fill), and the parts `::part(controls)`, `::part(panel)`, `::part(label)`, `::part(hint)`.

### What a viewer can do

- **Orbit and pan:** drag to orbit, right-drag to pan, and scroll to zoom after clicking the model.
- **Inspect parts:** hover for part names, click to select a part, and double-click to isolate it.
- **Parts list:** quantities, plus hide and isolate per part.
- **Explode:** a slider spreads the assembly apart.
- **Section:** a cut plane on X, Y or Z, with filled caps.
- **Display:** X-ray, edges on or off, standard views, and the model's overall size in mm or inches.
- **Keyboard:** `F` fit, `E` explode, `1`–`7` views, `Esc` clear.
- **Performance and accessibility:** nothing loads until the viewer scrolls into view, and nothing renders while it's off-screen. It respects `prefers-reduced-motion`.

## Run it locally

You only need Python 3.9 or newer. The same commands work on Windows.

```sh
python converter/build_site.py path/to/cad-repo _site          # add --compress if Node.js is installed
python -m http.server -d _site 8000                              # open http://localhost:8000
python converter/sw2glb.py "path/to/Assembly.SLDASM" --info     # one file → .glb
```

`--compress` runs [gltfpack](https://github.com/zeux/meshoptimizer) with meshopt compression and quantization. That shrinks models about 4×; the 12-component test assembly goes from 1.08 MB to 0.27 MB.

## Limits

- **Display-quality geometry.** Models use the mesh SolidWorks displays, which is fine for viewing but not exact B-rep. For smoother curves, raise **Tools → Options → Document Properties → Image Quality** and re-save.
- **SolidWorks 2015 or newer.** Older files must be re-saved. Parts need display data saved, which is the default. If a part fails with "no display data", check **Tools → Options → System Options → Performance → Save tessellated data for part documents**.
- **Reverse-engineered format.** So far it's tested on one project, saved by a SolidWorks 2022-era install. A file that fails to convert shows as a card with the reason, and the rest of the site still builds.
- **Not covered yet.**
  - Appearances and colours, cosmetic threads, sketches, mates, and configurations other than the one last saved.
  - Sub-assemblies are handled but haven't been tested against real files.
- **GitHub Pages sites are public.** Even from a private repo, the site is public. Pages for private repos needs a paid GitHub plan.

## Repository layout

```
converter/swcad/        container.py (file sections) · tessellation.py (faces → mesh)
                        document.py (parts, assemblies) · gltf.py (GLB writer) · preview.py (thumbnails)
converter/build_site.py repo → static site;  converter/sw2glb.py: one file → .glb
converter/site/         index.html (gallery + embed codes), embed.html
viewer/src/             <cad-viewer> source;  viewer/dist/ built bundle (committed)
.github/workflows/      publish.yml: the reusable workflow CAD repos call
templates/              cad-web.yml, cad-web.json to copy into a CAD repo
```

To rebuild the viewer: `cd viewer && npm install && npm run build`.
