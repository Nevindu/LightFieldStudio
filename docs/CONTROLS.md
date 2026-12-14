# Controls and Calibration

| Control | Action |
|---|---|
| Open scene | Load a supported Vision JSON scene |
| Scene | Load bundled Coffee, CBox, SpaceShip or Cornell while keeping the selected display profile |
| Quality | Choose Quality or Performance |
| Display profile | Select 2K (1536 × 2048), 4K (3840 × 2160), 8K (7680 × 4320), or LKG Go (1440 × 2560, 66 views) |
| Reset camera | Restore the scene camera and reset history |
| Pause / Resume | Pause or resume rendering and camera input |
| Save image | Save the current completed frame as PNG and display-referred float PFM; existing files are not overwritten |
| Output display | Choose a connected display |
| Native fullscreen | Present at the selected native pixel resolution |
| F11 in output | Enter or leave fullscreen, including on a single display |
| Light-field calibration | Edit optical and LF geometry parameters; Apply resets history |
| WASD | Move forward, backward, left, and right |
| Q / E | Move down / up |
| Shift | Move faster |
| Mouse drag in output | Look around |
| Mouse wheel | Dolly |
| Escape in output | Exit |

Slant is expressed in **radians**; view angle is in **degrees**. View count, pitch, offset, focal distance, and view angle must match the physical LFD. A scaled window is for navigation; calibrated viewing requires the output resolution and native fullscreen to match the physical display.

Use `--scene cbox`, `--scene coffee` or `--scene spaceship` for bundled scenes, or pass a Vision JSON path. Select a display preset with `--resolution 2k`, `4k`, `8k` or `go`. Studio also accepts `--performance`, `--fullscreen` and `--help`. With no arguments, the application opens bundled CBox in Quality mode at 3840 x 2160.

On `SSAT-LFReSTIR`, `--resolution go` applies our saved LKG Go optical profile to any scene: 1440 × 2560, 66 views, pitch 18.449, exact tangent 0.150359, additive phase offset -5.4876, and reversed DiscreteNominal view IDs. For example, `LightFieldStudio.exe --scene cbox --resolution go` opens the authors' CBox on Go. The UI exposes the same choice under **Display profile**; switching scenes retains that choice.

For CBox, Coffee and SpaceShip, Go uses the bundled 2K portrait scene as its source. It preserves that scene's camera, horizontal field of view, convergence distance, view-angle endpoints, materials and lights. The output aspect becomes 1440/2560, and 66 uniformly spaced camera origins span the original endpoint baseline. Scenes that already specify uniform view spacing retain their total baseline when the view count changes. The optical calibration is loaded from the packaged `assets/falcor_go/CornellGo.json`; source scenes are not rewritten.

`--scene cornell-go` still defaults to Go and keeps its original 18.409167 mm view spacing and 1.2 m convergence. An explicit `--resolution` can select a different display. Its Cornell camera and world-space baseline are not applied to other scenes. The Go calibration panel displays the effective scene convergence and spacing. Reset the camera before collecting a static comparison. Benchmark mode uses the same display-profile loader and keeps the original scene camera fixed.

`--max-depth N` selects 1–64 shaded surface iterations in Vision (default 16 for the authors' scenes and 7 for Cornell Go). Timing in the UI is labelled **Pipeline** because the backend's timer includes CPU work and GPU synchronization.

For independent-output convergence diagnostics, `--convergence-block N` saves separate GPU means of raw PT and final SSAT radiance for each block of N measured frames. It requires `--benchmark DIR --linear-hdr --no-history`, a static camera, reconstruction enabled, and a frame count divisible by N. It is off by default. The statistics are saved independently of reconstruction and are never fed back into rendering. Warmup is excluded and each block starts a new mean.

Files `block-1-raw.f32`, `block-1-ssat.f32`, etc. contain top-row-first float32 RGBA at the native output resolution. Average equally sized blocks in float64 for a combined result. `final.png` still contains the last individual frame. This measures the expected output of repeated 1-spp reconstruction; it does not increase the sample count presented to each invocation of SSAT. Instrumented timings are not comparable to normal benchmark timings.
