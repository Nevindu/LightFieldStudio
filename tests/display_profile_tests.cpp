#include "studio/display_profile.h"
#include "render_scene_transform.h"
#include "ssat/phase1/phase_mapping.h"
#include <fstream>
#include <iostream>

void check(bool condition, const char *message) {
    if (!condition) throw std::runtime_error(message);
}
bool near(double a, double b) { return std::abs(a - b) < 1e-9; }

int main(int argc, char **argv) try {
    check(argc == 3, "Expected runtime and evidence directory.");
    const std::filesystem::path runtime=argv[1], evidence=argv[2];
    using namespace lfs::studio;
    std::filesystem::create_directories(evidence);
    std::vector<std::string> errors;
    const auto go_scene=runtime/"assets/falcor_go/CornellGo.json";
    const auto go_calibration=lfs::load_lenticular_params_from_scene(go_scene,errors);
    const auto go_geometry=lfs::load_lightfield_geometry_from_scene(go_scene,errors);
    check(errors.empty(), "Go fixture failed to load.");
    unsigned combinations=0;
    for (int index=0; index<4; ++index) for (const auto &mode:display_modes) {
        const auto scene=bundled_path(runtime,index,mode);
        check(std::filesystem::is_regular_file(scene), "Scene/profile selected a nonexistent asset.");
        const auto source=lfs::load_lightfield_geometry_from_scene(scene,errors);
        const auto original_camera=lfs::load_scene_camera_state(scene);
        const auto profile=load_display_profile(scene,runtime,mode.width,mode.height);
        const auto &c=profile.calibration;
        const auto &g=profile.geometry;
        check(errors.empty() && original_camera.ok, "Scene failed to load.");
        check(c.width==mode.width && c.height==mode.height, "Wrong display dimensions.");
        check(near(g.focal_distance,source.focal_distance) && near(g.fov_h_degrees,source.fov_h_degrees),
              "Display profile changed scene convergence or horizontal field of view.");
        check(near(g.aspect,double(mode.width)/mode.height), "Wrong output aspect.");
        check(lfs::lightfield::make_phase_layout(c,g).valid(), "Invalid reconstruction/ray layout.");
        if (std::string_view(mode.id)=="go") {
            check(c.view_count==66 && c.falcor_nominal, "Go view count or mapping was not applied.");
            check(c.pitch==18.449 && c.phase_tangent==.150359 && c.offset==-5.4876,
                  "Wrong saved Go optical calibration.");
            if(index<3) {
                check(scene.filename()==std::string(scenes[index].name)+"2K.json", "Wrong portrait source scene.");
                const double span=2*source.focal_distance*std::tan(source.array_angle_degrees*3.14159265358979323846/360.);
                check(near(g.view_spacing*65,span), "Scene endpoint camera baseline changed.");
                check(!near(g.view_spacing,go_geometry.view_spacing), "Cornell world-space baseline leaked into scene.");
            } else {
                check(g.view_spacing==go_geometry.view_spacing && g.focal_width==go_geometry.focal_width &&
                      g.focal_height==go_geometry.focal_height, "Existing Cornell Go rays changed.");
            }
            for(unsigned y:{0u,1u,1279u,2559u}) for(unsigned x:{0u,1u,719u,1439u}) for(unsigned channel=0;channel<3;++channel)
                check(lfs::view_id_for_subpixel(x,y,channel,c)==lfs::view_id_for_subpixel(x,y,channel,go_calibration),
                      "Scene selection changed Go interlacing.");
        } else {
            check(!c.falcor_nominal, "Go calibration leaked into another display profile.");
        }
        const auto camera_after=lfs::load_scene_camera_state(scene);
        check(camera_after.position==original_camera.position && camera_after.target==original_camera.target &&
              camera_after.up==original_camera.up && camera_after.vertical_fov_degrees==original_camera.vertical_fov_degrees,
              "Profile loading changed the source camera.");
        ++combinations;
    }
    // Real CBox resources must still resolve when prepared at Go dimensions.
    const auto cbox=bundled_path(runtime,0,display_modes[3]);
    const auto prepared=lfs::prepare_render_scene(cbox,evidence/"cbox-prepared/scene.json",1440,2560,lfs::StudioFramebuffer::Normal,16);
    check(prepared.ok && prepared.copied_relative_resource_count>0, "CBox Go resource preparation failed.");
    const auto original=lfs::load_scene_camera_state(cbox);
    const auto copied=lfs::load_scene_camera_state(prepared.output_scene);
    check(copied.ok && original.position==copied.position && original.target==copied.target && original.up==copied.up,
          "Prepared CBox camera changed.");
    // Round trips through a legacy display must restore the same Go layout.
    const auto before=load_display_profile(cbox,runtime,1440,2560);
    (void)load_display_profile(cbox,runtime,3840,2160);
    const auto after=load_display_profile(cbox,runtime,1440,2560);
    check(before.geometry.view_spacing==after.geometry.view_spacing && before.calibration.pitch==after.calibration.pitch,
          "Switching profiles accumulated state.");
    bool missing_rejected=false;
    try { (void)load_display_profile(cbox,evidence/"missing-runtime",1440,2560); }
    catch(const std::exception &) { missing_rejected=true; }
    check(missing_rejected,"Missing Go calibration silently fell back.");
    std::ofstream(evidence/"result.json") << "{\"status\":\"passed\",\"scene_profile_combinations\":" << combinations
        << ",\"cbox_resources_copied\":" << prepared.copied_relative_resource_count << ",\"rendered\":false}\n";
    std::cout<<"PASS: "<<combinations<<" scene/profile combinations; Go mapping, preserved camera/baseline, profile switching and CBox resources. No rendering.\n";
    return 0;
} catch(const std::exception &e) { std::cerr<<e.what()<<'\n'; return 1; }
