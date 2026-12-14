#pragma once
#include <filesystem>
#include <cstdint>
#include <span>
namespace lfs::studio {
// Canonical top-row-first, display-referred RGBA. Writes PNG and float RGB PFM.
void save_display_capture(const std::filesystem::path &png, uint32_t width,
                          uint32_t height, std::span<const float> rgba);
// Linear scene radiance: unclipped float PFM + float32 OpenEXR, with a separate
// PNG preview using the author's display transfer. No inverse tone mapping.
void save_linear_capture(const std::filesystem::path &png, uint32_t width,
                         uint32_t height, std::span<const float> rgba);
}
