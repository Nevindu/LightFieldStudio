#pragma once

#include <array>
#include <cctype>
#include <cstdint>
#include <filesystem>
#include <string>
#include <string_view>

namespace lfs::studio {

struct DisplayMode {
    uint32_t width;
    uint32_t height;
    const char *id;
    const char *suffix;
};
inline constexpr std::array<DisplayMode, 4> display_modes{{
    {3840, 2160, "4k", "4K"}, {1536, 2048, "2k", "2K"}, {7680, 4320, "8k", "8K"}, {1440, 2560, "go", "Go"}
}};

struct BundledScene {
    const char *name;
    const char *directory;
};
inline constexpr std::array<BundledScene, 5> scenes{{
    {"CBox", "cbox"}, {"Coffee", "coffee"}, {"SpaceShip", "spaceship"}, {"Cornell", "falcor_go"},
    {"CornellTexturedGlossy", "falcor_go_textured_glossy"}
}};

inline int bundled_index(std::string id) {
    for (char &ch : id) ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
    if (id == "cornell-go") return 3;
    if (id == "cornell-go-glossy") return 4;
    for (size_t i = 0; i < scenes.size(); ++i) {
        if (id == scenes[i].directory) return static_cast<int>(i);
    }
    return -1;
}

inline std::filesystem::path bundled_path(const std::filesystem::path &runtime,
                                          int index, const DisplayMode &mode) {
    const auto &scene = scenes.at(static_cast<size_t>(index));
    // Display selection does not select scene content. The authors' portrait
    // presets provide the cameras/geometry for Go; its calibration is overlaid
    // separately. The converted Cornell scene has one source for all displays.
    const char *suffix = index >= 3 ? "Go" : std::string_view(mode.id) == "go" ? "2K" : mode.suffix;
    return runtime / "assets" / scene.directory / (std::string(scene.name) + suffix + ".json");
}

} // namespace lfs::studio
