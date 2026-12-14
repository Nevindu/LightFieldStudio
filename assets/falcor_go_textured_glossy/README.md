# Textured glossy Cornell Go

Launch `LightFieldStudio.exe --scene cornell-go-glossy --resolution go --max-depth 7`, or select CornellTexturedGlossy in the scene list.

The dedicated `falcor_opaque` material uses Frostbite diffuse plus correlated Smith GGX and Schlick Fresnel. It covers this opaque dielectric preset (roughness 0.20 rounded to Falcor half storage, IOR 1.5), not the full StandardMaterial feature set. Source geometry, per-face cube UVs, seven textures, emission-only [85,60,20] light and Go camera/calibration are preserved.

Original PNGs are retained. RGBA float32 linear EXRs reproduce their sRGB decode without loss at float32 precision. The opt-in `falcor_srgb_wrap` image path preserves linear floats and emulates wrap filtering with a periodic border. Other scenes retain their original material and image defaults.

Validation report: `D:/Falcor9-Benchmarks/ssat-falcor-textured-glossy-validation/20261207T232914052897Z/REPORT.md`. At 16384 spp per renderer, mean non-emissive radiance differs by 0.07478%; the largest channel mean difference is 0.11696%. Image RMSE is 0.0044438 versus estimated Monte Carlo noise 0.0043483. Emission matches exactly. Installed AOVs and the old diffuse Cornell regression match their respective baselines bitwise.

This supports a practical cross-renderer comparison, not bitwise transport equivalence. Sampled-texture differences remain: mean maximum-channel error 0.0008604, p99 0.0019432, maximum 0.0063395. The old diffuse-scene 0.001 maximum-albedo test is explicitly not passed. Account for this residual when interpreting very small quality differences.

Use the new textured-glossy reference and Falcor's glossy **light-only** emission override. Do not use the diffuse reference or the override that suppresses every StandardMaterial. Label SSAT history/clamp/energy variants explicitly.

`VALIDATION.json` records tested scene/source hashes. `tools/import_textured_cornell.py` reproduces the assets using Pillow, NumPy and the recorded FreeImage codec; regeneration resets readiness pending validation. Changes to textures, materials, camera, transport or sampling require revalidation.
