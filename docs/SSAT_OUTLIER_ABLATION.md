# Explicit isolated-brightness suppression ablation

The build option `LFS_SSAT_ADAPTIVE_OUTLIER_SUPPRESSION` defaults to `ON`.
Configure with `-DLFS_SSAT_ADAPTIVE_OUTLIER_SUPPRESSION=OFF` and rebuild the
three `lfs_encoded_atrous_*` CUDA modules to disable the explicit adaptive
brightness compressor. Deploy the three modules together. This is a build
option, not a LightFieldStudio command-line flag.

The option guards the isolated-brightness/asinh compression in the general
initial prefilter and its plane-exposure implementation. It retains the
prefilter's 24% averaging blend, radiometric and geometry weights, variance
estimation, all spatial/angular reconstruction stages, and FP16 storage.
The default branch uses the original expressions unchanged.

The fixed radiance ceiling is controlled separately by `--disable-ssat-clamp`.
For a single-frame ablation use `--no-history`; this also prevents temporal
history rejection/clipping from confounding the comparison. The new option
does not disable history clipping when history is enabled, nor does it make
SSAT unbiased: nonlinear reconstruction weights and averaging remain.

The 2026-12-08 glossy Cornell comparison uses the previous benchmark's exact
source reconstructed from its archived Git revision, binary patch, untracked
source snapshot and recorded SHA256 hashes. Only the two compressor guards
and their header are added to that frozen source. The same frozen executable
and renderer DLLs are used for both variants; the three CUDA modules are
rebuilt with identical compiler flags except this constant. Current unrelated
source changes are not incorporated into that experiment.

The reproducible preparation, rendering and analysis scripts are in
`benchmarks/audits/20261208-ssat-outlier` in the parent workspace. Each run
records its actual switch in `ablation.json` and runtime hash manifests.
The inherited executable's generic `result.json` wording predates this
build option; `ablation.json` describes the specific compressor setting.

Validation requires all eight suppression-on reconstructed frames to match
the previous benchmark bitwise, plus matching raw PT measurements ON/OFF at
the final sampling index. The reported errors score the individual linear
HDR frames, never an averaged image; previews use `sRGB(1-exp(-L))` at unit
exposure. No scoring clamp is added.
