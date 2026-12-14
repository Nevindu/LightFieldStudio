#pragma once

#include <cmath>
#include <cstdint>

// Falcor LightField.slang's DiscreteNominal phase arithmetic. Each intermediate
// rounds to binary32; CUDA fast math must not fuse a phase wrap across views.
#ifdef __CUDACC__
#define LFS_RAY_HD __host__ __device__
#else
#define LFS_RAY_HD
#endif

namespace lfs::lightfield {
LFS_RAY_HD inline float ray_round_float(double value) noexcept {
#ifdef __CUDA_ARCH__
    return __double2float_rn(value);
#else
    return static_cast<float>(value);
#endif
}

LFS_RAY_HD inline std::uint32_t falcor_nominal_view(
    std::uint32_t x, std::uint32_t y, std::uint32_t views,
    float pitch, float tangent, float additive_offset) noexcept {
    const float tilted = ray_round_float(double(3u * y) * double(tangent));
    const float sum = ray_round_float(double(x) + double(tilted));
    const float numerator = ray_round_float(double(sum) + double(additive_offset));
#ifdef __CUDA_ARCH__
    const float quotient = ray_round_float(__ddiv_rn(double(numerator), double(pitch)));
    const float phase = __fsub_rn(quotient, floorf(quotient));
#else
    const float quotient = ray_round_float(double(numerator) / double(pitch));
    const float phase = quotient - std::floor(quotient);
#endif
    const auto raw = static_cast<std::uint32_t>(ray_round_float(double(views) * double(phase)));
    return views - 1u - (raw < views ? raw : views - 1u);
}

LFS_RAY_HD inline float uniform_view_position(std::uint32_t view, std::uint32_t views, float spacing) noexcept {
    return ray_round_float(double(float(view) - 0.5f * float(views - 1u)) * double(spacing));
}
} // namespace lfs::lightfield

#undef LFS_RAY_HD
