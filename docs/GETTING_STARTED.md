# Getting Started

## Portable Windows application

Download the Windows x64 ZIP from [Releases](https://github.com/CoronaEngine/LightFieldStudio/releases/tag/v0.1.0), verify its SHA-256, and extract the whole directory. Run `LightFieldStudio.exe`. Coffee, CBox, SpaceShip and the required application runtimes are included. The application does not download code or assets at startup.

Use Windows 10/11 x64, an RTX 20-series or newer NVIDIA GPU, and an NVIDIA driver compatible with the bundled CUDA runtime. Shader compilation uses NVRTC included in the package. First launch can take longer while the local shader cache is created.

The application and ZIP are unsigned. Windows may show an unknown-publisher warning. Download only from the project's release page and check the published checksum. No driver files are bundled; install or update the NVIDIA driver using NVIDIA's installer.

Studio opens CBox in Quality mode at 3840 × 2160. Each bundled scene offers 1536 × 2048 at 50 views, 3840 × 2160 at 50 views and 7680 × 4320 at 96 views. Select your physical display, apply its calibration, and use **Native fullscreen** for pixel-exact presentation. A normal monitor displays the interlaced image. The bundled calibration is a starting profile, not a universal calibration.

## Build from source

Install Git, CMake 4.0 or newer, Visual Studio with the Desktop development with C++ workload and Windows SDK, CUDA Toolkit 13.1, and Python 3 for the backend's build-time resource generation. A compatible NVIDIA driver is required to run the result. Python and the CUDA Toolkit are build prerequisites only; portable users do not need them.

```powershell
git clone --recurse-submodules https://github.com/CoronaEngine/LightFieldStudio.git
cd LightFieldStudio
.\tools\build.ps1
```

The build script downloads the pinned scene archive from Hugging Face, verifies its SHA-256 and individual files, builds the application, and places all three scenes beside the executable. It prints the executable location when complete. Dependency versions are pinned by the source checkout.

To choose a build directory:

```powershell
.\tools\build.ps1 -BuildDirectory C:\Build\LightFieldStudio
```

For offline assets, download `LightFieldStudio-scenes-v0.1.0.zip` from the [dataset](https://huggingface.co/datasets/Royalvice/LightFieldStudio-Scenes) once, then pass `-AssetArchive C:\Downloads\LightFieldStudio-scenes-v0.1.0.zip`. A valid existing asset directory is reused without downloading. Building dependencies offline also requires their pinned sources to have been fetched previously.

## Other scenes

Use **Open scene...** to load a Vision JSON scene. Keep referenced geometry and textures with the scene. The scene must contain a supported camera and valid light-field calibration. Camera movement and history reconstruction remain owned by LightFieldStudio; embedded backend denoisers are removed from the runtime scene.

## SSAT-LFReSTIR benchmark preparation

The branch adds `assets/falcor_go/CornellGo.json`, converted from the saved diffuse Cornell setup in `cornell-nominal-proximity-equal-count/20261112T184356927884Z`. `provenance.json` records the source scene, camera and calibration hashes. The eight primitive transforms, Lambertian reflectances, and downward-facing area light with radiance `[85, 60, 20]` are preserved. The Go profile is 1440 × 2560, 66 views, reversed ordering, pitch 18.449, tangent 0.150359, Falcor offset 5.4876, spacing 0.018409167 m and convergence 1.2 m. Endpoint camera separation is 1.196595855 m.

Go kernels cover the encoded 4320 × 2560 lattice. Primary view IDs use Falcor's explicitly rounded DiscreteNominal phase arithmetic, and both primary and temporal/spatial lookup positions use the uniform camera baseline. Existing scene defaults remain available. The CPU checks exercise every Go RGB view assignment and sample world-space camera rays; CUDA kernels are also built, but CPU checks do not certify GPU execution or radiometric parity.

The local branch build is `D:\LightFieldStudio-Build\ssat-lfrestir\bin\Release`; the prior author build remains in `D:\LightFieldStudio-Build\release\bin\Release`. This machine's CUDA 13.1 / VS 2026 combination uses the existing unsupported-host-compiler and STL compatibility overrides. Build manifests record that toolchain caveat.

The LKG Go display profile also works with the authors' scenes:

```powershell
& "D:\LightFieldStudio-Build\ssat-lfrestir\bin\Release\LightFieldStudio.exe" --scene cbox --resolution go
```

Use `coffee` or `spaceship` in place of `cbox`, or select **Display profile → LKG Go - 1440 x 2560, 66 views** in the UI. Scene changes preserve the selected profile. The authors' Go scenes use their 2K portrait source with the saved Go interlacing and 66 uniformly spaced view origins. Scene cameras, lighting, horizontal field of view, convergence and endpoint baseline are preserved; the portrait output aspect is updated. CBox, Coffee and SpaceShip retain the default depth of 16; `--max-depth 7` selects seven shaded vertices if desired. The converted Cornell Go preset and its default depth of 7 remain available. Interactive and benchmark modes resolve the same profile, and benchmark metadata records the effective calibration and view geometry.

For a future authorized run, use the workspace launcher (Python 3):

```powershell
python tools/benchmark_go.py --runtime D:\LightFieldStudio-Build\ssat-lfrestir\bin\Release --warmup 100 --frames 300 --frame-offset 0 --max-depth 7 --run
```

Without `--run`, the launcher only allocates and freezes a runtime. It consults and refreshes the workspace catalog, allocates a fresh `D:\Falcor9-Benchmarks` run, checks the built runtime hashes, and copies its binaries, scene, source patches and metadata into that run. Scratch files, user data and shader caches are redirected there. It fails if D: is unavailable. New runs do not overwrite previous evidence.

The underlying CLI is `LightFieldStudio.exe --scene cornell-go --benchmark <new-output-directory> --warmup 100 --frames 300 --frame-offset 0 --max-depth 7`. It keeps the camera fixed, renders without UI or presentation, retains warmup history, writes per-frame `frames.csv`, saves `final.png` and `final.pfm` after the final measured frame, and exits. `result.json` records settings, GPU, completed frame count and timing summaries. The launcher also records source/binary SHA-256 hashes. The CSV distinguishes warmup from measured frames and records shader compilation separately. `render_call_wall_ms` measures the complete synchronous render call; `pipeline_wall_ms` is the backend's CPU wall timer around rendering and synchronization. Neither is a CUDA-event GPU-only measurement. First-launch loading and final capture are excluded. A frame offset selects Vision's sampling-index sequence, not a random sequence shared with Falcor.

Default captures are the authors' **display-referred** canonical output, with the transfer sRGB encoding of `1 - exp(-radiance)`. Most reconstruction works on linear or demodulated radiance, but final panel/history operations also blend and convert display values. PNG stores quantized RGB with top-left origin. PFM preserves float RGB in the same display domain and uses the format's bottom-row-first order. It is not linear HDR. Do not directly score these against a linear Falcor EXR or assume a single inverse tone map recovers radiance.

For linear HDR evaluation, add `--linear-hdr`:

```powershell
python tools/benchmark_go.py --runtime D:\LightFieldStudio-Build\ssat-lfrestir\bin\Release --linear-hdr --warmup 100 --frames 300 --max-depth 7 --run
```

This saves `final.exr` and `final.pfm` as unclipped float32 scene radiance; `final.png` is a tone-mapped preview. EXR uses top-row-first RGB; PFM uses bottom-row-first RGB. This is explicitly an **SSAT HDR adaptation**: the final panel and its histories remain linear instead of passing through the authors' display transfer. It does not inverse-tone-map an already saturated image. Keep it distinct from the original display-output baseline. Internal SSAT half-precision buffers and the authors' filtering policies still apply; float32 export does not imply a float32 reconstruction pipeline.

Add `--disable-ssat-clamp` to the benchmark CLI or launcher to evaluate the HDR adaptation without SSAT's fixed radiance ceiling of 500. Original clamping remains enabled by default. The flag controls spatial initialization/prefilter, stationary observation, and temporal radiance-input ceilings together. Nonnegative bounds, adaptive firefly/history filters, albedo validation, and FP16 representation guards are unchanged; the option does not make SSAT an unbiased or FP32 reconstruction method. Select the mode before starting a fresh process/history. `result.json` records the clamp policy and enabled limit; disabling reconstruction with `--raw-pt` cannot be combined with this flag.

```powershell
python tools/benchmark_go.py --runtime D:\LightFieldStudio-Build\ssat-lfrestir\bin\Release --linear-hdr --disable-ssat-clamp --warmup 100 --frames 300 --max-depth 7 --run
```

`--export-raw` additionally writes `raw-linear.exr/.pfm`, captured before reconstruction. `--raw-pt` disables reconstruction. `--accumulate-raw` implies raw capture and averages measured frames into `raw-mean-linear.exr/.pfm`, excluding warmup. Raw capture/accumulation and `--validation-aovs` add GPU work; their timings are diagnostic, not clean performance results. AOVs contain full encoded target origins, directions, depth, normal, albedo and validity. The underlying benchmark CLI also accepts `--capture-every N`, `--camera-offset-x X`, and `--camera-motion-x X` for controlled temporal checks. Camera motion starts after warmup; measured frame i translates by `(i-1)*X`. Accumulation across moving camera rays is rejected. All these controls require benchmark mode.

Vision depth 7 now shades the primary vertex plus six secondary vertices and then evaluates emission/environment at the endpoint of a surviving BSDF continuation. This matches Falcor's emission-before-depth-termination ordering for `maxSurfaceBounces=6`. The terminal iteration takes no additional light or BSDF samples. The same rule handles depth 1 without a separate supplementary pass; misses, invalid samples and roulette termination exit the loop before any later endpoint can be visited. Existing MIS weights and contribution/guide accumulation are retained. Light-only mode keeps its original explicit-light estimator without the extra terminal traversal. Manifests identify this policy as `falcor-terminal-emission-v1`.

The 2026-12-07 validation campaign at `D:\Falcor9-Benchmarks\ssat-falcor-hdr-validation\20261207T202040938064Z` supports using a matched Falcor linear reference for this **diffuse Cornell Go, Point/DiscreteNominal, six-secondary-bounce** setup. Across 11,059,200 targets, GPU ray origins/directions agree within 1.8e-7 and hit/miss classifications match. One silhouette tie and 18 nearly grazing depth exceptions are recorded and excluded from the strict common-surface radiance mask. Four independent 4096-spp batches per renderer give a non-emissive mean difference of 0.0072%; the largest channel mean difference is 0.036%, and observed pixel RMSE is within 0.1% of the expected combined Monte Carlo noise RMSE. Primary emission matches exactly. Small systematic material/precision differences remain; this is practical agreement, not bitwise transport identity or certification of other scenes, filters, motion sequences or old reference files. See the campaign report for exact settings, hashes, masks and metrics.

HDR validation also exposes an existing reconstruction bias: demodulated radiance is clamped at 500 internally. For the zero-albedo Cornell emitter, re-modulation limits the reconstructed red/green values to about 50 even though raw emission is `[85, 60, 20]`. The HDR adaptation preserves that policy. Include full-panel error and separately report the non-emissive diagnostic; do not hide the emitter error or describe the export as removing the authors' filtering bias.

CPU-only checks can be built independently with `cmake -S tests -B <D:-check-directory>` and run with CTest. `tests/check_scene.py` checks the converted transforms, bounds, material reflectances, light radiance and calibration without launching either renderer. `tools/import_falcor_cornell.py --falcor-run <saved-run>` regenerates the scene without executing Falcor scene code. `tools/record_build.py --runtime <built-directory>` records a completed build; rerun it after a rebuild before using the benchmark launcher.

### Stage timing

Add `--profile-stages` to benchmark mode, or to `tools/benchmark_go.py --run`, to record the initial PT and SSAT reconstruction breakdown. `frames.csv` includes per-frame stages, and `result.json` includes measured-frame mean, median and p95 values. Initial PT totals ray generation, primary visibility/G-buffer and path integration. Reconstruction includes the spatial prefix (prefilter/early spatial work), temporal history reconstruction, spatial suffix and remaining composition. Fused output kernels stay charged to their enclosing spatial stage.

In Quality mode, SSAT runs the radiance prefilter and first à-trous pass, then gathers 25 same-view sites per cell. It projects each output target into up to four views on each side and gathers four cells per view, including the target view. Temporal reprojection and blending use the resulting spatial-angular signal.

Add `--no-history` in benchmark mode or `tools/benchmark_go.py` to disable temporal reconstruction. The current-frame filters run on every frame, including the first, and can reuse geometry weights on static frames. This option requires SSAT and is incompatible with `--raw-pt`. Check `ssat_history_enabled` and `ssat_reconstruction` in `result.json` and `history_used` in `frames.csv`.

For example, `python tools/benchmark_go.py --runtime D:\LightFieldStudio-Build\ssat-lfrestir\bin\Release --linear-hdr --no-history --warmup 100 --frames 300 --max-depth 7 --run` measures the original clamp with no history. Add `--disable-ssat-clamp` for the separate clamp ablation. Hardware warmup is retained, but its samples never contribute to subsequent reconstructed frames.

Add `--ssat-energy-compensation 1.0` to remove the spatial reconstruction's extra energy gain. Omitting this benchmark option preserves the original **1.04** default. It accepts finite values within the existing [0.9, 1.1] configuration range, rejects `--raw-pt`, and records the selected value and whether it was explicitly supplied in `result.json`. This changes the reconstruction parameter itself, before the output transfer; it does not rescale exported images or fit exposure to a reference. For the single-frame unit-gain ablation, combine `--linear-hdr --no-history --disable-ssat-clamp --ssat-energy-compensation 1.0`. Label this modified SSAT variant explicitly; the existing adaptive filtering and storage precision remain.

These are **CPU wall-clock timings with GPU stream fences**, not CUDA-event GPU-only timings. The existing backend stage logger and new reconstruction boundaries perturb execution. Use a separate run without `--profile-stages` for normal frame time. Reconstruction child times are included in `reconstruction_total_ms`; do not add them to their parent. The two residual fields account for remaining reconstruction commands and other work inside the pipeline timer. Scene loading, shader compilation and image capture remain outside the measured render-call interval. Benchmark mode explicitly sets profiling on or off, overriding an inherited `VISION_STAGE_PROFILE` environment value.

## Troubleshooting

- **No NVIDIA device / incompatible driver:** install a compatible NVIDIA driver and select the high-performance NVIDIA GPU in Windows Graphics settings.
- **Missing DLL, native module, or scene:** extract the complete ZIP. Do not move the executable out of its directory.
- **First launch takes longer:** wait for shader compilation. Cache and settings are stored under `%LOCALAPPDATA%\LightFieldStudio`.
- **Out of device memory:** close other GPU applications or explicitly choose the lower resolution. The application does not silently lower quality or switch renderers.
- **Fullscreen unavailable:** set the chosen monitor to the selected native resolution, then retry.
- **Incorrect 3D image:** verify resolution, view count, pitch, slant in radians, offset, view angle, and focal distance against the physical display's calibration.

Runtime errors are shown in the control window. Closing either window exits the application.
