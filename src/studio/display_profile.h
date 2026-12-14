#pragma once

#include "lightfield_framebuffer.h"
#include "scene_presets.h"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace lfs::studio {

struct DisplayProfile {
    LenticularParams calibration;
    LightFieldGeometryParams geometry;
};

// Shared by interactive rendering and benchmarks. Scene paths remain the
// originals so that relative textures, meshes, cameras and lighting are kept.
inline DisplayProfile load_display_profile(const std::filesystem::path &scene,
                                           const std::filesystem::path &runtime,
                                           uint32_t width, uint32_t height) {
    std::vector<std::string> errors;
    DisplayProfile result{load_lenticular_params_from_scene(scene, errors),
                          load_lightfield_geometry_from_scene(scene, errors)};
    if (!errors.empty()) throw std::runtime_error(errors.front());
    const auto source_views = result.calibration.view_count;
    const bool go = width == 1440u && height == 2560u;
    if (go) {
        result.calibration = load_lenticular_params_from_scene(
            runtime / "assets" / "falcor_go" / "CornellGo.json", errors);
        if (!errors.empty()) throw std::runtime_error(errors.front());
        if (result.calibration.view_count != 66u || !result.calibration.falcor_nominal)
            throw std::runtime_error("The LKG Go profile requires its saved 66-view calibration.");
    } else if (result.calibration.width != width || result.calibration.height != height) {
        const auto mode = std::find_if(display_modes.begin(), display_modes.end(),
            [&](const DisplayMode &m) { return m.width == width && m.height == height; });
        if (mode == display_modes.end()) throw std::runtime_error("Unsupported display profile.");
        result.calibration = load_lenticular_params_from_scene(bundled_path(runtime, 0, *mode), errors);
        if (!errors.empty()) throw std::runtime_error(errors.front());
    }
    const auto &calibration = result.calibration;
    auto &geometry = result.geometry;
    if (calibration.width != width || calibration.height != height)
        throw std::runtime_error("Display profile calibration has the wrong resolution.");
    // Preserve a scene's existing total baseline when its number of views changes.
    // For angular scenes, Go uses uniform origins spanning the same endpoints;
    // Cornell's world-space baseline must not be copied into differently sized scenes.
    if (geometry.view_spacing > 0.0 && source_views != calibration.view_count &&
        source_views > 1u && calibration.view_count > 1u) {
        geometry.view_spacing *= double(source_views - 1u) / double(calibration.view_count - 1u);
    } else if (go && geometry.view_spacing == 0.0) {
        constexpr double pi = 3.14159265358979323846;
        geometry.view_spacing = 2.0 * geometry.focal_distance *
            std::tan(geometry.array_angle_degrees * pi / 360.0) / double(calibration.view_count - 1u);
    }
    if (go && (!std::isfinite(geometry.view_spacing) || geometry.view_spacing <= 0.0))
        throw std::runtime_error("LKG Go needs a positive scene view angle or view spacing.");
    geometry.aspect = double(width) / double(height);
    geometry.focal_width = 2.0 * geometry.focal_distance *
        std::tan(geometry.fov_h_degrees * 3.14159265358979323846 / 360.0);
    geometry.focal_height = geometry.focal_width / geometry.aspect;
    return result;
}

} // namespace lfs::studio
