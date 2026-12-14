# CoffeeMaker Go comparison

Run artifacts and paired scenes:

`E:\Falcor9-Benchmarks\coffeemaker-go-ssat-restir\20261208T145320078968Z`

The benchmark captures are complete, but validation is **provisional**: a localized glass-rim backend radiance mismatch and rare ReSTIR identity/inverse failures remain unresolved. Read `reports/coffeemaker/REPORT.md` before using the scores in a paper.

The paired LFStudio scene is `scenes/coffeemaker/CoffeeMakerGoExactNormals.json`; the Falcor scene is `scenes/coffeemaker/CoffeeMakerMatched.pyscene`. These preserve the existing Falcor CoffeeMaker geometry, camera presentation and radiometric material parameters, with a documented shared repair for one mesh that lacked normals. They use native 1440×2560, 66 uniformly spaced cameras, a 53° viewing cone and the established Go calibration.

Open the paired scene with the frozen build:

```powershell
& 'E:\Falcor9-Benchmarks\coffeemaker-go-ssat-restir\20261208T145320078968Z\runtime-ssat\LightFieldStudio.exe' `
  --scene 'E:\Falcor9-Benchmarks\coffeemaker-go-ssat-restir\20261208T145320078968Z\scenes\coffeemaker\CoffeeMakerGoExactNormals.json' `
  --resolution go --max-depth 7
```

Interactive defaults still use history and the default clamp/energy compensation. To reproduce the temporal-off benchmark, use a fresh output directory with `--benchmark`, `--linear-hdr --no-history --disable-ssat-clamp --ssat-energy-compensation 1.0`. Exact commands and seeds are recorded in the run's `progress.json` and per-case metadata. Do not overwrite completed captures.

Opt-in adapter settings added for this scene:

- `falcor_opaque`: `smooth_dielectric`, `specular_f0`, and `two_sided` reproduce the smooth-plastic mixture, stored reflectance, and two-sided opaque shading.
- `falcor_delta`: `standard_surface` applies StandardMaterial-style front/hemisphere checks while preserving the previous delta adapter default.
- Model import: `fix_infacing_normals: false` preserves authored winding and normals instead of allowing Assimp's bounding-box heuristic to flip the floor. Existing import defaults remain unchanged.
- Material hashes distinguish compile-time smooth/rough and glass/mirror modes, so mixed-material scenes dispatch correctly.

Scene generation, shared normal repair, validation and analysis controllers are under the workspace `benchmarks` directory and copied into the run for provenance. Earlier diagnostics and runtime revisions are retained separately.
