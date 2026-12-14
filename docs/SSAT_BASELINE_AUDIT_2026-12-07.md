# LightFieldStudio SSAT baseline audit

Local independent audit dated 2026-12-07. This document is not an upstream author statement.

**Decision:** use the pinned release as an **author implementation baseline**, subject to a reproducible measurement harness and matched rendering targets. Do not describe Quality and Performance as exact reproductions of the paper's dense and sparse configurations. Do not combine its results with the workspace's earlier SSAT adaptation.

The release implements calibrated per-subpixel tracing, geometry-aware spatial/angular reconstruction, and physical light-field temporal reprojection. However, its sampling policy, ray parameterization, reconstruction graph, filtering, temporal statistics, and display presets differ materially from the supplied paper. These differences do not establish that the release is incorrect or inferior; they change what a comparison can claim.

## Scope and provenance

| Item | Audited identity |
|---|---|
| LightFieldStudio | `6ea4e266ef3bdf7affc2719b995c249804950178`, release 0.1.0 |
| Vision renderer | Pinned submodule `f30d9145f03165b2a35e37a0d67345ef8c08899f` |
| Horizon dependency | CMake pins `5802f33c042f6a018c5d5e176d8092e465d795a0`; not fetched or audited |
| Scene archive | Manifest revision `ce55df0caf2cae86440416681c527f9c611524f2`; assets not downloaded or visually validated |
| Paper | Local 12-page *Real-Time Light-Field Path Tracing for 3D Displays via Sparse Spatial-Angular-Temporal Reconstruction* |
| Paper SHA-256 | `0263372f6eaf622c13fa1698f2d56d4c46abbf3e6b1e4077fdae056a6bf91627` |

The [authors' project page](https://coronaengine.github.io/ssat-page/) links this repository as its code. Vision's README calls the implementation evolving. Audit conclusions apply to the revisions above, not to hypothetical earlier experimental code or future releases.

Reviewed the active Studio entry point, phase mapping and ray submission, reconstruction dispatch, principal CUDA spatial/temporal kernels, history ownership, composition, renderer interface, path tracer/sampler, timing, assets/build metadata, and existing local comparison protocols. Read the paper's method and experiments and visually checked its equation pages. The initially absent Vision submodule was initialized at its pinned commit. Both tracked source trees remained unchanged. Assimp/cxxopts submodules and Horizon were not initialized. No application build, CUDA compilation, renderer execution, GPU validation, performance measurement, or quality scoring was performed. This is a static implementation audit, not runtime certification or an exhaustive review of every dependency.

## Paper to implementation comparison

| Paper element | Active release behavior | Assessment |
|---|---|---|
| Independent RGB subpixel rays, Sections 3.1 and 3.2 | Encoded extent is `(3W,H)`; each target traces full RGB and the appropriate carrier is selected for presentation | Core idea present |
| Lens-center nodal mapping, Eqs. 2-5 | Quantized calibrated ViewId and a finite horizontal camera aperture; ray goes from selected aperture to subpixel center on the focal plane | Different parameterization; ray equivalence must be established |
| Disparity-guided probability and blue-noise mask, Eqs. 13-14 | Dense target submission in both Quality and Performance; no active probability/mask/compaction stage | Paper's sparse configuration absent from this application |
| Intra-slice and inter-slice reconstruction, Eqs. 7-9 and 15-18 | Encoded atrous stages, same-view charts, projected aperture/cell reconstruction, material-dependent paths | Geometry-aware spatial/angular reconstruction present; estimator differs |
| Spatial Gaussian and SVGF gates, Section 4.1 | Native hard-coded gates, albedo demodulation, statistical range weights, outlier treatment, half precision, branch-specific support | Not the stated paper kernel/settings |
| Sequential spatial then temporal graph, Figure 3 | Initialization/prefilter/first spatial stage, early RGB temporal update, spatial suffix, canonical composition | Different ordering and recurrent signal |
| Physical temporal transport and gathering, Eqs. 10 and 19-20 | Historical plane intersections, calibrated angular query, geometry/material validation, rigid transforms, deterministic reflection handling | Core mechanism present with extensions/changes |
| Fixed temporal blend setting, Eq. 21 and Section 4.1 | Main history uses age-dependent current weight, normally capped at age 32; some held-ray series are much longer | Different temporal estimator |
| Mobile/Desktop/Wall displays | Release documentation specifies 50/50/96 views; paper specifies 48/60/96 | Published configurations not reproduced by defaults |
| Four scenes and comparison tables | Three bundled scene sets; no Bathroom in manifest; no released one-command paper benchmark | Reproduction package incomplete |

## Findings that affect baseline validity

### 1. Performance is not the paper's one-third-density configuration

Studio sets `sample_extent={render_width*3u,render_height}`, `spp=1`, and maximum depth 16 for either profile. Phase 1 sets submitted rays equal to the full encoded sample count. Performance changes reconstruction settings rather than reducing the primary target population. Its nominal path budget is therefore **3 paths per RGB panel pixel**, or one per physical subpixel, just like Quality. The actual number of secondary and shadow rays remains scene/path dependent.

Paper Eqs. 13-14 define a disparity-dependent sampling probability and a blue-noise selection mask; Section 4.1 uses baseline densities 1/3 and 1. The paper's 1/3 is a minimum fill rate, not necessarily an exact one-third work count. Neither profile in this release implements that adaptive sparse mode. Use labels such as `SSAT authors 0.1.0 Quality dense` and `SSAT authors 0.1.0 Performance dense`.

Evidence: [main.cpp:224](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/studio/main.cpp:224>), [light_field_processor.cpp:359](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase1/light_field_processor.cpp:359>), [denoise_presets.cpp:14](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/denoise_presets.cpp:14>), [renderer_session.h:90](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/backend/Vision/include/vision/source/renderer_session.h:90>).

### 2. The ray target must be matched before sharing a reference

The code maps encoded integer coordinates to a reversed quantized ViewId using pitch, slant and offset. It computes an aperture position `focal_distance*tan(view_angle)`, uses origin `(u,0,0)`, and aims at a subpixel center on the focal plane. The paper instead gives lens indexing, lens-center origins, lens gap, and projection to a viewing plane in Eqs. 2-5. The release has no corresponding lens-gap parameter in its primary-ray mapping. This is not a literal transcription of those equations, although it implements calibrated physical subpixel addressing.

A calibration/name match alone cannot prove that the author's rays match our Perspective, Nodal, Point, Gaussian, or PSF target. Freeze and compare the generated origins/directions, camera transform, focal plane, view ordering, subpixel channel ordering, sampling footprint, and units. Where origins lie on different parameterization planes, compare the actual oriented ray lines and clipping/visibility semantics. A shared ground truth requires equivalent transport targets, not merely similar screenshots.

Evidence: [phase_mapping.cpp:65](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase1/phase_mapping.cpp:65>), [phase_mapping.cpp:189](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase1/phase_mapping.cpp:189>), [light_field_processor.cpp:473](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase1/light_field_processor.cpp:473>). The GPU LUT is the authoritative runtime mapping; the view-chart builder consumes that table rather than independently approximating interlacing.

### 3. Reconstruction is substantially more elaborate than the paper description

The paper specifies a spatial aperture of one pixel, seven angular offsets, Gaussian bandwidths `sigma_x=3`, `sigma_u=0.5`, depth sigma 100, luminance sigma 6 and normal exponent 128. The release's exposed spatial defaults are 32/32/1 for luminance/normal/depth, albedo sigma 4, and energy compensation 1.04. More importantly, native kernels implement their own gates and support: 5x5 atrous filters, same-view nearest-site charts, projected angular cells, roughness-dependent angular weights, and statistically weighted radiometric estimates. The native normal/luminance values 32 are visible in the active kernel. Merely changing the C++ configuration defaults is not a paper-faithful port.

Quality requests three atrous iterations and glossy/angular processing; Performance requests two and different temporal support. This does not mean every frame literally executes three versus two full passes: stationary, motion, held-camera, and resident routes dispatch different fused/specialized kernels. Angular processing is not globally absent in Performance; downstream aperture reconstruction also contributes.

EPI alignment exists: the aperture reconstruction projects a neighbor view with a depth-dependent shift. It should not be dismissed as ordinary 2D denoising. However, the code is not demonstrably the same normalized estimator and kernel as Eqs. 11-18.

Evidence: [encoded_filter_core.h:15](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/encoded_filter_core.h:15>), [encoded_atrous_native.cu:783](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/native/encoded_atrous_native.cu:783>), [encoded_atrous_native.cu:890](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/native/encoded_atrous_native.cu:890>), [stationary_aperture_weights.cuh:25](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/native/stationary_aperture_weights.cuh:25>), [registered_view_reconstruction.cuh:24](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/native/registered_view_reconstruction.cuh:24>).

### 4. Temporal history changes both the algorithm and the comparison budget

Temporal reconstruction runs after the first spatial iteration, before the suffix. Its early RGB estimate is the recurrent history; the final spatially reconstructed display is not simply fed back as Eq. 21's output. For stationary rays the main history advances age up to 32 and uses current weight `1/age`. General history likewise advances a retained age and can adjust the blend by support/reliability. Quality also uses a logarithmic transform for selected glossy histories and deterministic reflection correspondence. The paper's stated alpha is 0.1; Eq. 21 places it on the history side of Lerp, so this should not be silently interpreted as the conventional current-frame-alpha convention.

The active production temporal runtime explicitly sets the sampled secondary path-guide address to zero and rejects a nonzero guide. Some general helper code for sampled secondary guides is therefore not evidence that the active pipeline consumes them. Material/normal/reflection logic is active; claiming sampled-guide or multi-layer transport would overstate this audit.

Evidence: [encoded_filter_core.cpp:1409](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/encoded_filter_core.cpp:1409>), [early_measurement.cu:65](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase3/native/early_measurement.cu:65>), [early_measurement.cu:480](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase3/native/early_measurement.cu:480>), [physical_lf_reprojection_taa.cpp:785](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase3/physical_lf_reprojection_taa.cpp:785>), [early_measurement_runtime.cpp:40](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase3/native/early_measurement_runtime.cpp:40>).

### 5. Static results depend on whether the camera moved earlier

The spatial state latches movement with `motion_current = previous_valid && (motion_committed || !repeated_camera())`. Until reset, a moved-then-stopped camera remains in the motion-session family and can activate held-ray reconstruction. An initially stationary camera takes a different route. For ordinary 2K/4K Quality, supported held-ray paths maintain raw RGB means whose count can reach 65,535; other held paths maintain alternating temporal series. The main history's age-32 cap is therefore not a global bound on temporal information in the output.

This is a confirmed source-level difference, not a measured artifact. It makes an unspecified manual camera placement or warm-up procedure inadequate. Record full camera trajectories, resets, stationary dwell, and frames since reset. Evaluate fresh-static, moving, and moved-then-held sequences separately. Do not compare a warmed author output to a single-frame, history-disabled ReSTIR row as an equal-information experiment.

Evidence: [encoded_filter_core.cpp:302](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/encoded_filter_core.cpp:302>), [encoded_filter_core.cpp:1607](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/encoded_filter_core.cpp:1607>), [encoded_filter_core.cpp:1437](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/encoded_filter_core.cpp:1437>), [held_es_reconstruction.cuh:48](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/native/held_es_reconstruction.cuh:48>), [encoded_atrous_native_runtime.cpp:251](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/native/encoded_atrous_native_runtime.cpp:251>).

### 6. The available canonical output is not linear HDR radiance

The shared transfer computes `E=1-exp(-L)` followed by the sRGB transfer curve. Spatial initialization also clamps demodulated radiance to `[0,500]`; half-precision storage and the default 1.04 compensation affect reconstruction. The scene adapter's ACES declaration is not proof that ACES is the active output transform: external canonical presentation bypasses the backend's ordinary postprocess. Quality explicitly publishes canonical output and clears its unified demodulated-output view.

Our existing protocol scores linear RGB physical subpixels. Scoring the author's canonical buffer directly against those EXRs would be invalid. Preserve the author's display output for an unchanged-system comparison with the same transfer applied to the matching reference. For a linear-HDR comparison, add a verified final linear capture path before the nonlinear transfer, covering all fused and held/resident writers. Do not export the early temporal estimate and label it the final result. Do not globally disable the transfer without auditing consumers: some held paths read previous canonical values and invert that transfer. Inverting a saturated display screenshot is not a reliable recovery method.

The paper specifies full interleaved-panel RMSE but does not establish the exact linear/display transfer in the reviewed experiment text. Record the domain explicitly rather than claiming numerical comparability to Table 1.

Evidence: [canonical_transfer.cuh:7](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/native/canonical_transfer.cuh:7>), [encoded_atrous_native.cu:729](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/native/encoded_atrous_native.cu:729>), [encoded_filter_core.cpp:1475](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/encoded_filter_core.cpp:1475>), [held_es_reconstruction.cuh:15](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/native/held_es_reconstruction.cuh:15>), [pipeline.cpp:201](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/backend/Vision/src/base/mgr/pipeline.cpp:201>).

### 7. Transport settings cannot be matched by editing a scene depth alone

Studio forces depth 16 when preparing scenes, passes 16 on requests, and Vision rejects a different requested depth. The integrator itself fixes maximum depth 16. Roulette minimum depth/threshold remain scene settings, with defaults 5 and 1. Studio also selects spatially stratified primary responsive BSDF sampling. Despite its enum name containing `Split`, the implementation traces exactly one chosen continuation; it should not be reported as multiple full paths per target.

The prior local comparison protocol contains 3- and 6-bounce configurations. Those references are not interchangeable with this unchanged author pipeline. For an unchanged author-system comparison, match our transport to its depth/roulette/material/lighting policy. A modified author baseline with another depth requires coordinated source changes and its own label. Converged raw renders should first agree across engines on matched test scenes; material, environment and light-sampling differences must not be attributed to reconstruction.

Evidence: [main.cpp:226](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/studio/main.cpp:226>), [render_scene_transform.cpp:632](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/render_scene_transform.cpp:632>), [renderer_session.cpp:1053](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/backend/Vision/src/source/renderer_session.cpp:1053>), [integrator.cpp:71](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/backend/Vision/src/base/integral/integrator.cpp:71>), [integrator.cpp:617](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/backend/Vision/src/base/integral/integrator.cpp:617>).

### 8. Benchmark control and timing require additional instrumentation

The Studio CLI controls scene, one of three resolutions, Performance, and fullscreen. It does not expose finite frame counts, warm-up, seed offset, scripted trajectories, history ablation, raw/reference export, or metrics. The README lists reproducible benchmarks as future work. The renderer interface is a useful starting point: frame index drives sampling deterministically and reports stage counts/resources.

The field named `frame_gpu_ms` comes from a host `Clock` surrounding `before_render`, render, a synchronized command commit, and `after_render`. It is a synchronized render-loop duration, not a pure CUDA-event measurement. Display FPS separately includes presentation/UI cadence. Enabling `VISION_STAGE_PROFILE` synchronizes each stage and changes execution overhead. Some report fields, including `peak_device_bytes`, are filled with zero; they are not measured zero resource use.

Keep normal timing free of captures and per-stage profiling; separately record synchronized end-to-end rendering and a consistently defined device-timed scope for both engines. Count primary, secondary and shadow work separately where possible. Do not compare Studio FPS or host-clock render time directly to Falcor GPU pass timings.

Evidence: [main.cpp:68](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/studio/main.cpp:68>), [renderer_session.cpp:1233](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/backend/Vision/src/source/renderer_session.cpp:1233>), [renderer_session.cpp:1326](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/backend/Vision/src/source/renderer_session.cpp:1326>), [pipeline.cpp:213](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/backend/Vision/src/base/mgr/pipeline.cpp:213>), [pt.cpp:378](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/backend/Vision/src/render_core/integrator/pt.cpp:378>).

### 9. Configuration, resolution and hardware routes need to be frozen

The native ES dispatcher supports encoded extents corresponding to 1536x2048, 3840x2160, and 7680x4320 panels. The existing 1440x2560 protocol is not supported by simply passing a new CLI resolution. Custom scene loading can replace calibration with the bundled CBox calibration when the selected dimensions differ. The release documents 50 views at 2K/4K, unlike the paper's 48/60, and omits Bathroom from the bundled manifest. Asset checksums establish package identity, not equivalence to the paper's unpublished experiment configuration or our converted assets.

A physical-VRAM-based policy can select resident framebuffer/storage paths; reconstruction has resident and resolution-specific branches. A change of GPU capacity can therefore change more than speed. Log the selected route, kernel artifacts, resolution, view count and calibration. Native builds include an sm_120 binary and compute_75 PTX; record compiler/driver and warm up any JIT before timing.

Evidence: [encoded_atrous_native_runtime.cpp:43](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/phase2/native/encoded_atrous_native_runtime.cpp:43>), [main.cpp:174](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/studio/main.cpp:174>), [resident_policy.h:4](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/ssat/resident_policy.h:4>), [GETTING_STARTED.md:11](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/docs/GETTING_STARTED.md:11>), [src/CMakeLists.txt:44](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/src/CMakeLists.txt:44>), [assets/scenes.json](<C:/Users/nevi/workspace/Light field rendering/LightFieldStudio/assets/scenes.json>).

## Useful implementation safeguards

The code has explicit signal-domain/resource contracts, layout/frame identity checks, finite-value status paths, and generation-checked history commits. Geometry and material validation guard temporal correspondence. Chart construction consumes the actual calibrated LUT. The backend uses supplied primary rays and can reuse their first hit. These are useful engineering foundations for a controlled harness. They are not substitutes for GPU correctness tests; packed/aliased buffers, fused writers, and specialized branches still need runtime validation.

## Recommended comparison design

Keep two clearly labeled questions separate:

1. **Author-system baseline:** run the unchanged pinned Quality and Performance algorithms, with a minimal external harness for deterministic control and capture. Match our target rays and transport to the author setup. Compare quality versus actual elapsed rendering budget, plus dynamic frame latency and temporal quality. Preserve display-domain scores and separately verified linear-domain scores.
2. **Reconstruction/estimator study:** use a controlled, common ray/transport implementation and explicit temporal policy. A port or altered author pipeline is an adapted baseline. The workspace's existing SSAT implementation can remain a separately labeled controlled adaptation; it is not replaced retroactively by these author results.

Before a publishable run, complete these gates in order:

1. Freeze source/dependency/binary hashes, scene files and assets, camera/ray convention, calibration, output domain, transport depth and roulette. Use a supported panel size initially.
2. Add finite frame/warm-up/seed controls, exact camera and rigid-object trajectories, explicit history resets, and raw/final/canonical capture. Record actual history age/held state, storage route and sample/work counts. Keep captures outside measured frames.
3. Validate all physical subpixel rays against the common target. Use constant environment/emission, textured planes at the focal plane and away from it, and occlusion edges. Check channel selection, view reversal, zero-parallax behavior, clipping, normalization and energy compensation.
4. Compare converged raw PT between engines with matched assets, materials, lighting, depth and sampling footprint. Construct an independently converged reference (the paper used 4096 samples/subpixel), check convergence against a lower-spp checkpoint, and use seeds independent of evaluated outputs. Do not treat a denoised/history-averaged result as raw ground truth.
5. Exercise diffuse, glossy, mirror and transmission surfaces; camera translation/rotation; rigid motion; disocclusion; lighting changes; camera cuts and scene/calibration/quality resets. Include fresh-static and move-then-hold sequences. Compare cold/startup, warm continuous motion and held-camera costs separately.
6. Audit device status, finite outputs, initialization, out-of-bounds behavior and producer/consumer aliasing on the GPU. Check each enabled resolution and resident path before relying on it. No such GPU acceptance result exists from this audit.
7. Report per-frame and aggregate RMSE on the same full interlaced domain, temporal error/lag for dynamic sequences, and quality versus time for static sequences. Supplement with the existing MAPE/relRMSE definitions only within their documented domain and epsilon policy. Report time-times-MSE as a secondary statistic, not proof of equal-time superiority for a biased reconstruction filter.

New renders require separate user authorization. Allocate new benchmark output on D: through `benchmarks/manage.py`, route caches, prepared scenes, captures, references and private runtime there, and refresh the catalog around the campaign. `build.ps1` defaults to LOCALAPPDATA, asset downloads default inside the clone, and runtime caches/prepared scenes default to `%LOCALAPPDATA%\LightFieldStudio`; these defaults must be explicitly redirected for new benchmark work. Preserve old C: and D: evidence and references.

## Relationship to existing workspace results

The existing [SSAT versus saved OFF protocol](<C:/Users/nevi/workspace/Light field rendering/Reservoir-Splatting/docs/area-restir-lf/SSAT_VS_SAVED_OFF_1SPP_PROTOCOL.md>) explicitly describes a local adaptation, linear HDR scoring, temporal history off, a 1440x2560 panel and scene-dependent bounce budgets. The [J6 equal-time protocol](<C:/Users/nevi/workspace/Light field rendering/Reservoir-Splatting/docs/area-restir-lf/J6_REPURPOSING_OFF_VS_SSAT_EQUAL_TIME_PROTOCOL.md>) uses its own matched-ray and stage restrictions. These are useful protocol lessons but not compatible author-release measurements. This audit consulted the benchmark index/catalog and did not alter, rescore, or infer completion of any campaign.

**Baseline status:** suitable source to adopt; not yet validated for quantitative comparisons in this workspace. The first implementation work should be deterministic control, matched rays/transport and correct capture/timing, before changing the authors' reconstruction.
