#pragma once
#include <cuda_runtime.h>

namespace lfs::denoise::native {
// The canonical composer transfer, shared by standalone and fused execution.
// The physical input has already crossed the TemporalSample32 half boundary.
__device__ __forceinline__ float canonical_physical_transfer(float value, unsigned linear_hdr) {
    if (linear_hdr) return value;
    const float exposed = 1.0f - __expf(-value);
    return exposed <= 0.0031308f ? 12.92f * exposed
        : 1.055f * __powf(exposed, 1.0f / 2.4f) - 0.055f;
}
// This is only the legacy panel's internal conversion, never an HDR export.
// HDR mode keeps the panel/history in physical radiance so highlights survive.
__device__ __forceinline__ float canonical_to_physical(float value, unsigned linear_hdr) {
    if (linear_hdr) return value;
    const float exposed = value <= .04045f ? value / 12.92f
        : __powf((value + .055f) / 1.055f, 2.4f);
    return -log1pf(-fminf(exposed, .99999994f));
}
}
