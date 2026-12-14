# Glossy reconstruction, reflectance guidance and sampling ablations

Three benchmark-only switches are disabled by default:

- `--ssat-diffuse-reconstruction`: after path tracing, relabel pure-glossy
  packed reconstruction guides as diffuse. This selects the diffuse
  reconstruction route without changing the physical BSDF, roughness,
  textures, lighting, camera, or raw radiance. Other guide fields are retained.
- `--ssat-no-reflectance-guidance`: after path tracing, replace surface-guide
  RGB albedo with exactly one. This removes spatial reflectance variation
  from both demodulation/remodulation and reflectance edge weights. The
  physical textures and the guide's separate diffuse-factor component remain.
- `--ssat-independent-primary-sampling`: select the existing Vision ordinary
  continuation policy instead of primary-responsive spatial stratification.
  This does not reproduce Falcor's random sequence or change the BSDF PDFs.

These switches require `--benchmark DIR --no-history` with reconstruction
enabled. They are independent of `--disable-ssat-clamp`. Explicit adaptive
outlier compression is controlled by the separate build option documented
in `SSAT_OUTLIER_ABLATION.md`.

The 2026-12-08 Cornell factorial uses all eight combinations, with history,
fixed ceilings, and explicit adaptive compression OFF, energy compensation
1.0, native Go resolution,66 views, and one initial sample per color target.
It uses the frozen prior source/runtime rather than incorporating unrelated
current source changes. Only the benchmark executable is rebuilt; all CUDA
modules and backend DLLs retain their verified hashes.

With `--export-raw --capture-every N`, each capture also exports the raw input
as `raw-frame-N.pfm`; the final packed guide buffer is `guide-final.bin`.
The latter is a sequence of32-byte `PackedSurfaceObservationV1` records,
matching the frozen ABI. These are diagnostic artifacts, not rendered output.
Quality analysis requires bitwise raw-input agreement across reconstruction
variants within each sampling policy, exact intended guide transformations,
and bitwise control-image parity against the prior benchmark. Capture work
is excluded from rendering timings; timing processes omit capture flags.

One-at-a-time effects are conditional on the other factors being enabled.
The full factorial supports interaction checks and Shapley attribution of
MSE reduction averaged across all six activation orders. These contributions
are scene-specific and are not percentages of a general ReSTIR/SSAT gap.
The diffuse Cornell control has its own reference and is not mixed into
the factorial. Reflectance guidance's demodulation and edge weights are
ablated together; separating those remains a distinct experiment.
