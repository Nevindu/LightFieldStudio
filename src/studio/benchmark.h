#pragma once
#include "ssat/denoise_presets.h"
#include "capture.h"
#include <filesystem>
#include <cstdint>
#include <span>
namespace lfs::studio {
struct BenchmarkOptions {
    std::filesystem::path output;
    uint32_t warmup{100}, frames{300}, frame_offset{0}, max_depth{16};
    bool profile_stages{};
    bool linear_hdr{},raw_pt{},export_raw{},accumulate_raw{},validation_aovs{};
    bool disable_ssat_clamp{},no_history{};
    bool ssat_diffuse_reconstruction{},ssat_no_reflectance_guidance{},ssat_independent_primary_sampling{};
    std::optional<float> ssat_energy_compensation;
    float camera_offset_x{},camera_motion_x{};
    uint32_t capture_every{};
    uint32_t convergence_block{}; // Observational mean of independent outputs; never fed back.
};
int run_benchmark(const BenchmarkOptions &, const std::filesystem::path &scene,
                  const std::filesystem::path &runtime, const std::filesystem::path &user,
                  uint32_t width, uint32_t height, lfs::denoise::Lane lane);
}
