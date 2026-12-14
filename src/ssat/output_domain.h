#pragma once
#include <cstdlib>
#include <cfloat>

namespace lfs::denoise {
// Selected once by the benchmark CLI before constructing a pipeline. A domain
// change requires fresh histories; interactive rendering keeps the author mode.
inline bool linear_hdr_output() noexcept {
    const char *value = std::getenv("LFS_LINEAR_HDR");
    return value && value[0] == '1' && value[1] == '\0';
}
// Removes only SSAT's fixed radiance ceiling. Nonnegative inputs, adaptive
// firefly/history filters and FP16 representation checks remain unchanged.
inline float ssat_radiance_clamp_max() noexcept {
    const char *value = std::getenv("LFS_DISABLE_SSAT_CLAMP");
    return value && value[0] == '1' && value[1] == '\0' ? FLT_MAX : 500.f;
}
}
