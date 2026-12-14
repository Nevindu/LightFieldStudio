#include "benchmark.h"
#include "backend/frame_contract.h"
#include "base/scattering/material.h"
#include "ssat/denoise_pipeline.h"
#include "ssat/phase1/light_field_processor.h"
#include "ssat/resident_adapter.h"
#include "ssat/resident_policy.h"
#include "render_scene_transform.h"
#include "lightfield_framebuffer.h"
#include "display_profile.h"
#include "validation_capture.h"
#include "ext/nlohmann/json.hpp"
#include <cuda.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdlib>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>

namespace lfs::studio {
int run_benchmark(const BenchmarkOptions &options,const std::filesystem::path &scene,
                  const std::filesystem::path &runtime,const std::filesystem::path &user,
                  uint32_t width,uint32_t height,lfs::denoise::Lane lane) {
    using Clock=std::chrono::steady_clock;using Json=nlohmann::json;
    // Keep benchmark controls explicit even if the launching shell has an old
    // diagnostic environment setting. This changes this process only.
    _putenv_s("VISION_STAGE_PROFILE",options.profile_stages?"1":"0");
    _putenv_s("LFS_LINEAR_HDR",options.linear_hdr?"1":"0");
    _putenv_s("LFS_DISABLE_SSAT_CLAMP",options.disable_ssat_clamp?"1":"0");
    constexpr std::array<const char *,12> stage_names{
        "initial_pt_total_ms","primary_ray_generation_ms","primary_visibility_ms","path_integration_ms",
        "reconstruction_total_ms","spatial_prefix_ms","temporal_ms","spatial_suffix_ms","composition_ms",
        "reconstruction_other_ms","other_backend_ms","pipeline_other_ms"};
    std::array<std::vector<double>,stage_names.size()> stage_samples;
    std::filesystem::create_directories(options.output);
    const auto status=options.output/"result.json";
    if(std::filesystem::exists(status)||std::filesystem::exists(options.output/"frames.csv"))
        throw std::runtime_error("Benchmark output already contains a run.");
    Json meta={{"status","started"},{"width",width},{"height",height},{"warmup_frames",options.warmup},
        {"measured_frames",options.frames},{"frame_offset",options.frame_offset},{"max_depth",options.max_depth},
        {"spp",1},{"scene",scene.string()},{"lane",lane==lfs::denoise::Lane::Quality?"Quality":"Performance"},
        {"camera_motion",false},{"presentation",false},{"history_reset","first frame only; warmup history retained"},
        {"transport_endpoint","falcor-terminal-emission-v1: max_depth shaded vertices, then emission-only hit/miss for a surviving MIS/BSDF continuation"},
        {"rng","Vision independent sampler; frame_index = frame_offset + ordinal (starting at 1); no cross-renderer seed equivalence"},
        {"timing","steady_clock CPU wall time around synchronous RendererSession::render; excludes load, capture and presentation; pipeline_wall_ms is backend frame_gpu_ms (not CUDA-event GPU-only time)"},
        {"capture",{{"png","final.png"},{"float_rgb","final.pfm"},{"domain","display-referred, authors' canonical transfer"},
                    {"transfer","sRGB(1-exp(-radiance)); linear/demodulated reconstruction followed by panel composition"},{"png_origin","top-left"}}},
        {"reference_reuse_validated",false}};
    const auto write_status=[&](){std::ofstream out(status);out.exceptions(std::ios::badbit|std::ios::failbit);out<<meta.dump(2)<<'\n';};
    meta["reconstruction"]=options.raw_pt?"off":"SSAT";
    meta["linear_hdr"]=options.linear_hdr;
    meta["ssat_factor_ablation"]={{"glossy_reconstruction",!options.ssat_diffuse_reconstruction},{"reflectance_guidance",!options.ssat_no_reflectance_guidance},{"stratified_primary_sampling",!options.ssat_independent_primary_sampling},{"scope","Post-PT packed guides only: pure glossy class routed to diffuse; RGB albedo set to unit independently. Physical materials and raw radiance untouched. Sampling uses existing Vision continuation policy."}};
    meta["ssat_history_enabled"]=!options.no_history && !options.raw_pt;
    if (!options.raw_pt && lane == lfs::denoise::Lane::Quality) {
        meta["ssat_reconstruction"]={{"prefilter_sites",9},{"atrous_sites",25},{"atrous_step",1},
            {"same_view_sites_per_cell",25},{"angular_view_radius",4},{"angular_cells_per_view",4},
            {"temporal_after_angular",!options.no_history}};
    }
    meta["ssat_energy_compensation"]=options.ssat_energy_compensation.value_or(1.04f);
    meta["ssat_energy_compensation_explicit"]=options.ssat_energy_compensation.has_value();
    if(options.no_history)meta["history_reset"]="first frame only; temporal reconstruction disabled";
    meta["history_variant"]=options.no_history?"current-frame SSAT with temporal reconstruction disabled":"default";
    meta["ssat_radiance_clamp"]={{"enabled",!options.disable_ssat_clamp},
        {"upper_limit",options.disable_ssat_clamp?Json(nullptr):Json(500.f)},
        {"scope","Fixed radiance ceilings in spatial initialization/prefilter, stationary observations and temporal input; nonnegative bounds, adaptive outlier/history filters and FP16 guards retained"}};
    meta["camera_motion"]=options.camera_motion_x!=0.f;
    meta["camera_offset_x"]=options.camera_offset_x;meta["camera_motion_x_per_measured_frame"]=options.camera_motion_x;
    meta["capture_instrumentation"]={{"raw",options.export_raw},{"accumulate_measured_raw",options.accumulate_raw},{"aovs",options.validation_aovs},{"capture_every",options.capture_every}};
    meta["convergence_capture"]={{"enabled",options.convergence_block!=0u},{"block_frames",options.convergence_block},
        {"estimator","Mean of independent 1-spp raw PT and no-history SSAT outputs; observational buffers never fed back into rendering"},
        {"layout","block-N-raw.f32 and block-N-ssat.f32: top-row-first float32 RGBA, width*height*4; GPU online means, reset at each block; no clipping or tone mapping"}};
    if(options.linear_hdr)meta["capture"]={{"png","final.png"},{"float_rgb","final.pfm"},{"exr","final.exr"},{"domain","linear scene radiance; float32, unclipped"},{"preview_transfer","sRGB(1-exp(-radiance))"},{"reconstruction_variant","HDR adaptation: final panel/history operations in linear radiance; native SSAT mode remains the default"}};
    meta["stage_profiling"]={{"enabled",options.profile_stages},
        {"timer","CPU steady_clock, with GPU stream synchronization at each stage; not CUDA-event GPU-only time"},
        {"initial_pt_total","primary ray generation + primary visibility/G-buffer + path integration"},
        {"reconstruction_total","backend external reconstruction scope, including resource/motion work, spatial/temporal filters, composition and history commands"},
        {"reconstruction_children","spatial_prefix + temporal + spatial_suffix + composition + reconstruction_other; do not add children to their parent"},
        {"spatial_prefix","initialization/prefilter and early spatial reconstruction before the temporal handoff"},
        {"temporal","measurement stage; includes required current-frame work even with --no-history, when previous-frame reuse is disabled"},
        {"spatial_suffix","spatial reconstruction after temporal handoff, including any fused final output work"},
        {"composition","remaining composer work; output fused into spatial kernels is charged to spatial_suffix"},
        {"pipeline_other","pipeline wall time minus timed top-level stages; CPU setup/logging and instrumentation overhead"},
        {"caveat","Profiling inserts fences and stage logging; compare a separate profiler-off run for normal frame time."}};
    write_status();
    try {
        const auto profile=load_display_profile(scene,runtime,width,height);
        const auto &calibration=profile.calibration;
        const auto &geometry=profile.geometry;
        meta["display_profile"]=width==1440u&&height==2560u?"lkg-go":"native";
        const auto c=lfs::load_scene_camera_state(scene);
        if(!c.ok)throw std::runtime_error("Invalid scene camera.");
        lfs::backend::CameraState camera{c.position,c.target,c.up,c.vertical_fov_degrees,true};
        camera.position[0]+=options.camera_offset_x;camera.target[0]+=options.camera_offset_x;
        const auto base_camera=camera;
        CUdevice device{};size_t memory{};char name[256]{};int driver{};
        if(cuDeviceGet(&device,0)!=CUDA_SUCCESS||cuDeviceTotalMem(&memory,device)!=CUDA_SUCCESS)throw std::runtime_error("Cannot query CUDA device.");
        cuDeviceGetName(name,sizeof(name),device);cuDriverGetVersion(&driver);
        meta["gpu"]=name;meta["cuda_driver_version"]=driver;
        meta["camera"]={{"position",camera.position},{"target",camera.target},{"up",camera.up},{"vertical_fov_degrees",camera.vertical_fov_degrees}};
        meta["calibration"]={{"views",calibration.view_count},{"pitch",calibration.pitch},{"offset",calibration.offset},
            {"slant",calibration.slant},{"phase_tangent",calibration.phase_tangent},{"falcor_nominal",calibration.falcor_nominal},
            {"view_spacing",geometry.view_spacing},{"convergence",geometry.focal_distance},{"focal_width",geometry.focal_width},{"focal_height",geometry.focal_height},
            {"fov_h_degrees",geometry.fov_h_degrees},{"array_angle_degrees",geometry.array_angle_degrees},{"aspect",geometry.aspect}};
        const bool resident=lfs::denoise::resident::requires_resident_framebuffer(width,height,memory);
        meta["resident_framebuffer"]=resident;
        auto prepared=lfs::prepare_render_scene(scene,options.output/"prepared"/"scene.json",width,height,
            resident?lfs::StudioFramebuffer::Resident:lfs::StudioFramebuffer::Normal,options.max_depth);
        if(!prepared.ok)throw std::runtime_error(prepared.errors.empty()?"Scene preparation failed.":prepared.errors.front());
        std::filesystem::copy_file(scene,options.output/"source-scene.json");
        lfs::backend::SessionConfig config{};config.runtime_directory=runtime;config.shader_cache_directory=user/"shader-cache";config.debug_name="SSAT benchmark";
        auto created=lfs::backend::create_renderer_session(config);
        if(!created.ok())throw std::runtime_error(created.error().message);
        auto adapter=std::move(created).value();
        auto loaded=adapter->load_scene(prepared.output_scene);
        if(!loaded.ok())throw std::runtime_error(loaded.error().message);
        auto pipeline=options.raw_pt?std::unique_ptr<lfs::denoise::DenoisePipeline>{}:lfs::denoise::make_pipeline(lane,calibration,geometry,options.ssat_energy_compensation,!options.no_history);
        std::unique_ptr<lfs::denoise::resident::ResidentAdapter> resident_processor;
        lfs::backend::FrameProcessor *reconstruction=pipeline.get();
        if(resident&&pipeline){resident_processor=std::make_unique<lfs::denoise::resident::ResidentAdapter>(*pipeline,*pipeline);reconstruction=resident_processor.get();}
        std::unique_ptr<ValidationCapture> validation;
        if(options.export_raw||options.validation_aovs||options.ssat_diffuse_reconstruction||options.ssat_no_reflectance_guidance||options.convergence_block){validation=std::make_unique<ValidationCapture>(reconstruction,options.export_raw,options.accumulate_raw,options.validation_aovs,options.ssat_diffuse_reconstruction,options.ssat_no_reflectance_guidance,options.convergence_block!=0u);reconstruction=validation.get();}
        auto processor=std::make_unique<lfs::lightfield::LightFieldProcessor>(calibration,geometry,reconstruction);
        processor->set_camera(camera);
        std::ofstream csv(options.output/"frames.csv");csv.exceptions(std::ios::badbit|std::ios::failbit);
        csv<<"ordinal,frame_index,phase,render_call_wall_ms,pipeline_wall_ms,shader_compile_ms,paths,primary_rays,history_used,peak_device_bytes,stage_profile_enabled";
        for(const char *name:stage_names)csv<<','<<name;
        csv<<'\n'<<std::setprecision(12);
        std::vector<double> times;times.reserve(options.frames);
        uint64_t token{};const uint64_t total=uint64_t(options.warmup)+options.frames;
        for(uint64_t ordinal=1;ordinal<=total;++ordinal) {
            if(validation&&ordinal==uint64_t(options.warmup)+1u)validation->reset_accumulation();
            camera=base_camera;
            const float offset=ordinal>options.warmup?float(ordinal-options.warmup-1u)*options.camera_motion_x:0.f;
            camera.position[0]+=offset;camera.target[0]+=offset;processor->set_camera(camera);
            lfs::backend::FrameRequest request{};request.scene_path=prepared.output_scene;request.camera=camera;
            request.sample_extent={width*3,height};request.output_extent={width,height};request.sample_domain=lfs::backend::SampleDomain::EncodedSubpixelGrid;
            request.trace.spp=1;request.trace.max_depth=options.max_depth;request.trace.geometry_layer_count=1;
            request.trace.require_external_primary_rays=true;request.trace.reuse_primary_hit=true;
            request.trace.geometry_motion_model=lfs::backend::TraceRequest::GeometryMotionModel::StaticOrRigid;
            request.trace.continuation_split_mode=options.ssat_independent_primary_sampling?lfs::backend::TraceRequest::ContinuationSplitMode::Off:lfs::backend::TraceRequest::ContinuationSplitMode::PrimaryResponsiveSpatiallyStratified;
            request.frame_index=options.frame_offset+ordinal;request.scene_generation=1;request.layout_generation=1;request.layout_hash=1;
            // Reset the whole processor chain, not just phase 3: phase 2 also
            // accumulates stationary observations and angular history. The
            // reset invalidates history without recreating cached resources.
            request.reset_reason=(ordinal==1)?lfs::backend::ResetReason::Camera:lfs::backend::ResetReason::None;
            const auto start=Clock::now();auto rendered=adapter->render(request,processor.get());
            const double elapsed=std::chrono::duration<double,std::milli>(Clock::now()-start).count();
            if(!rendered.ok())throw std::runtime_error(rendered.error().message);
            const auto &r=rendered.value();token=r.completion_token;
            if(options.no_history&&r.temporal_history_used)throw std::runtime_error("No-history benchmark unexpectedly reused temporal history.");
            const bool measured=ordinal>options.warmup;
            if(r.stage_profile_enabled!=options.profile_stages)throw std::runtime_error("Backend stage profiling state does not match the benchmark request.");
            const auto filters=pipeline?pipeline->stage_profile():lfs::denoise::ReconstructionStageProfile{};
            if(pipeline&&filters.enabled!=options.profile_stages)throw std::runtime_error("Reconstruction stage profiling state does not match the benchmark request.");
            const double initial=r.stage_primary_ray_generation_ms+r.stage_gbuffer_ms+r.stage_path_tracing_ms;
            const double filter_sum=filters.spatial_prefix_ms+filters.temporal_ms+filters.spatial_suffix_ms+filters.composition_ms;
            const double other=r.stage_combine_ms+r.stage_postprocess_ms+r.stage_render_final_ms;
            const std::array<double,stage_names.size()> stages{
                initial,r.stage_primary_ray_generation_ms,r.stage_gbuffer_ms,r.stage_path_tracing_ms,
                r.stage_denoise_ms,filters.spatial_prefix_ms,filters.temporal_ms,filters.spatial_suffix_ms,filters.composition_ms,
                r.stage_denoise_ms-filter_sum,other,options.profile_stages?r.frame_gpu_ms-initial-r.stage_denoise_ms-other:0.};
            csv<<ordinal<<','<<r.frame_index<<','<<(measured?"measure":"warmup")<<','<<elapsed<<','<<r.frame_gpu_ms<<','<<r.shader_compile_ms<<','<<r.path_integration_count<<','<<r.submitted_primary_ray_count<<','<<r.temporal_history_used<<','<<r.peak_device_bytes<<','<<r.stage_profile_enabled;
            for(size_t i=0;i<stages.size();++i){
                if(options.profile_stages&&(!std::isfinite(stages[i])||stages[i]<-.001))throw std::runtime_error("Invalid nested stage timing.");
                csv<<','<<stages[i];
                if(measured&&options.profile_stages)stage_samples[i].push_back(stages[i]);
            }
            csv<<'\n';
            if(measured)times.push_back(elapsed);
            if(measured&&options.capture_every&&(ordinal-options.warmup)%options.capture_every==0u){
                auto captured=adapter->readback_final_rgba32f(token);if(!captured.ok())throw std::runtime_error(captured.error().message);
                const auto &p=captured.value();const auto path=options.output/("frame-"+std::to_string(ordinal-options.warmup)+".png");
                if(options.linear_hdr)save_linear_capture(path,width,height,{reinterpret_cast<const float *>(p.data()),p.size()*4});
                else save_display_capture(path,width,height,{reinterpret_cast<const float *>(p.data()),p.size()*4});
                if(options.export_raw) {
                    const auto raw=validation->read_raw();std::vector<float> rgb;rgb.reserve(size_t(width)*height*3u);
                    for(uint32_t y=height;y>0u;--y)for(uint32_t x=0;x<width;++x){const auto v=raw[size_t(y-1u)*width+x];rgb.push_back(v.x);rgb.push_back(v.y);rgb.push_back(v.z);}
                    std::ofstream out(options.output/("raw-frame-"+std::to_string(ordinal-options.warmup)+".pfm"),std::ios::binary);
                    out.exceptions(std::ios::badbit|std::ios::failbit);out<<"PF\n"<<width<<' '<<height<<"\n-1.0\n";
                    out.write(reinterpret_cast<const char*>(rgb.data()),std::streamsize(rgb.size()*sizeof(float)));
                }
            }
            if(measured&&options.convergence_block&&(ordinal-options.warmup)%options.convergence_block==0u) {
                const uint64_t block=(ordinal-options.warmup)/options.convergence_block;
                const auto save_mean=[&](const char *kind,const std::vector<ocarina::float4> &pixels){
                    const auto path=options.output/("block-"+std::to_string(block)+"-"+kind+".f32");
                    if(std::filesystem::exists(path))throw std::runtime_error("Convergence block already exists.");
                    std::ofstream file(path,std::ios::binary);file.exceptions(std::ios::badbit|std::ios::failbit);
                    file.write(reinterpret_cast<const char*>(pixels.data()),std::streamsize(pixels.size()*sizeof(ocarina::float4)));
                };
                save_mean("raw",validation->read_raw());save_mean("ssat",validation->read_final_mean());
                meta["convergence_capture"]["completed_blocks"]=block;meta["convergence_capture"]["completed_samples"]=ordinal-options.warmup;write_status();
                if(ordinal<total)validation->reset_accumulation();
            }
            if(ordinal%50==0){csv.flush();std::cout<<ordinal<<'/'<<total<<" frames\n"<<std::flush;}
        }
        csv.close();
        auto capture=adapter->readback_final_rgba32f(token);
        if(!capture.ok())throw std::runtime_error(capture.error().message);
        const auto &pixels=capture.value();
        if(options.linear_hdr)save_linear_capture(options.output/"final.png",width,height,{reinterpret_cast<const float *>(pixels.data()),pixels.size()*4});
        else save_display_capture(options.output/"final.png",width,height,{reinterpret_cast<const float *>(pixels.data()),pixels.size()*4});
        if(options.export_raw){validation->save_ablation_guides(options.output/"guide-final.bin");const auto raw=validation->read_raw();save_linear_capture(options.output/(options.accumulate_raw?"raw-mean-linear.png":"raw-linear.png"),width,height,{reinterpret_cast<const float *>(raw.data()),raw.size()*4});meta["raw_accumulation_samples"]=options.accumulate_raw?options.frames:1u;}
        if(options.validation_aovs)validation->save_aovs(options.output/"aovs");
        std::sort(times.begin(),times.end());
        meta["mean_render_call_wall_ms"]=std::accumulate(times.begin(),times.end(),0.)/times.size();
        meta["median_render_call_wall_ms"]=(times[(times.size()-1)/2]+times[times.size()/2])/2.;
        meta["p95_render_call_wall_ms"]=times[size_t(std::ceil(.95*times.size()))-1];
        if(options.profile_stages)for(size_t i=0;i<stage_names.size();++i){
            auto &values=stage_samples[i];std::sort(values.begin(),values.end());
            meta["stage_summary"][stage_names[i]]={{"mean",std::accumulate(values.begin(),values.end(),0.)/values.size()},
                {"median",(values[(values.size()-1)/2]+values[values.size()/2])/2.},
                {"p95",values[size_t(std::ceil(.95*values.size()))-1]},{"frames",values.size()}};
        }
        meta["completed_frames"]=total;meta["final_frame_index"]=options.frame_offset+total;
        meta["status"]="complete";write_status();
        processor.reset();validation.reset();resident_processor.reset();pipeline.reset();vision::MaterialLut::destroy_instance();adapter.reset();
        std::cout<<"Saved benchmark: "<<options.output.string()<<'\n';return 0;
    }catch(const std::exception &e){meta["status"]="failed";meta["error"]=e.what();write_status();throw;}
}
}
