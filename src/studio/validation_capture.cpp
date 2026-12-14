#include "validation_capture.h"
#include "dsl/dsl.h"
#include "rhi/resources/shader.h"
#include "ext/nlohmann/json.hpp"
#include <fstream>
#include <stdexcept>

namespace lfs::studio {
using namespace ocarina;
struct GuideAblationParam { BufferDesc<uint4> packed; uint32_t diffuse_route{},unit_reflectance{}; };
struct RawCaptureParam {
    BufferDesc<float4> radiance,mean;
    uint32_t samples{};
};
}
OC_PARAM_STRUCT(lfs::studio,GuideAblationParam,packed,diffuse_route,unit_reflectance) {};
OC_PARAM_STRUCT(lfs::studio,RawCaptureParam,radiance,mean,samples) {};
namespace lfs::studio {
using namespace ocarina;
struct ValidationCapture::Impl {
    backend::FrameProcessor *child{};
    bool raw{},accumulate{},aovs{},diffuse_route{},unit_reflectance{},guide_ready{},convergence{};
    Shader<void(GuideAblationParam)> guide_shader;
    backend::FrameContext context{};
    backend::FrameResources resources{};
    Buffer<float4> mean;
    Buffer<float4> final_mean;
    Shader<void(RawCaptureParam)> shader;
    Shader<void(RawCaptureParam)> final_shader;
    uint32_t accepted{},pending{};
};
ValidationCapture::ValidationCapture(backend::FrameProcessor *child,bool raw,bool accumulate,bool aovs,bool diffuse_route,bool unit_reflectance,bool convergence):impl_(std::make_unique<Impl>()) {
    impl_->child=child;impl_->raw=raw||convergence;impl_->accumulate=accumulate||convergence;impl_->aovs=aovs;impl_->diffuse_route=diffuse_route;impl_->unit_reflectance=unit_reflectance;impl_->convergence=convergence;
}
ValidationCapture::~ValidationCapture() noexcept=default;
void ValidationCapture::reset_accumulation() noexcept {impl_->accepted=0;}
bool ValidationCapture::set_phase_frame_state(const lightfield::PhaseFrameState &s) noexcept {
    auto *c=dynamic_cast<lightfield::PhaseFrameStateConsumer *>(impl_->child);return !c||c->set_phase_frame_state(s);
}
void ValidationCapture::invalidate_phase_frame_state() noexcept {if(auto *c=dynamic_cast<lightfield::PhaseFrameStateConsumer *>(impl_->child))c->invalidate_phase_frame_state();}
backend::Error ValidationCapture::reset(backend::ResetReason r) noexcept {
    // Independent-output statistics must survive the per-frame no-history reset.
    // The benchmark explicitly clears them at warmup end and block boundaries.
    if(!impl_->convergence)impl_->accepted=0;
    return impl_->child?impl_->child->reset(r):backend::Error{};
}
backend::Error ValidationCapture::prepare(const backend::FrameContext &c) noexcept {
    try {
        if(impl_->raw&&impl_->mean.size()!=c.output_extent.area()) {
            impl_->mean=c.device->create_buffer<float4>(size_t(c.output_extent.area()),"validation.raw_linear");
            Kernel kernel=[](Var<RawCaptureParam> p){
                const Uint i=dispatch_id(),base=i*3u;
                const Float4 fresh=make_float4(p.radiance.read(base).x,p.radiance.read(base+1u).y,p.radiance.read(base+2u).z,1.f);
                $if(p.samples==1u){p.mean.write(i,fresh);} $else {
                    const Float4 old=p.mean.read(i);p.mean.write(i,old+(fresh-old)/cast<float>(p.samples));
                };
            };
            impl_->shader=c.device->compile(kernel,"validation_capture_raw_linear");
            impl_->accepted=0;
        }
        if((impl_->diffuse_route||impl_->unit_reflectance)&&!impl_->guide_ready) {
            Kernel kernel=[](Var<GuideAblationParam> p){
                const Uint j=dispatch_id()*2u+1u;Uint4 v=p.packed.read(j);
                const Uint cls=(v.y>>2u)&127u;
                $if((v.y&3u)==1u) {
                    $if(p.diffuse_route!=0u && cls==static_cast<uint>(backend::SurfaceFlagGlossy)) {
                        v.y=(v.y&~(127u<<2u))|(static_cast<uint>(backend::SurfaceFlagDiffuse)<<2u);
                    };
                    $if(p.unit_reflectance!=0u) {v.z=0x3c003c00u;v.w=(v.w&0xffff0000u)|0x3c00u;};
                };
                p.packed.write(j,v);
            };
            impl_->guide_shader=c.device->compile(kernel,"ssat_factor_guide_ablation");impl_->guide_ready=true;
        }
        if(impl_->convergence&&impl_->final_mean.size()!=c.output_extent.area()) {
            impl_->final_mean=c.device->create_buffer<float4>(size_t(c.output_extent.area()),"validation.final_mean");
            Kernel kernel=[](Var<RawCaptureParam> p){
                const Uint i=dispatch_id();const Float4 fresh=p.radiance.read(i);
                $if(p.samples==1u){p.mean.write(i,fresh);} $else {
                    const Float4 old=p.mean.read(i);p.mean.write(i,old+(fresh-old)/cast<float>(p.samples));
                };
            };
            impl_->final_shader=c.device->compile(kernel,"validation_capture_final_mean");
        }
        impl_->context=c;
        return impl_->child?impl_->child->prepare(c):backend::Error{};
    }catch(const std::exception &e){return {backend::ErrorCode::BackendFailure,e.what()};}
}
backend::Error ValidationCapture::enqueue_commit(const backend::FrameContext &c,CommandBatch &cmd) noexcept {return impl_->child?impl_->child->enqueue_commit(c,cmd):backend::Error{};}
backend::Error ValidationCapture::validate_submission(const backend::FrameContext &c) noexcept {return impl_->child?impl_->child->validate_submission(c):backend::Error{};}
void ValidationCapture::finalize_success(const backend::FrameContext &c) noexcept {impl_->accepted=impl_->pending;if(impl_->child)impl_->child->finalize_success(c);}
void ValidationCapture::abort_submission(const backend::FrameContext &c) noexcept {impl_->accepted=0;if(impl_->child)impl_->child->abort_submission(c);}
backend::Result<backend::ResourceRequirementSet> ValidationCapture::resource_requirements(const backend::FrameContext &c) noexcept {
    auto result=impl_->child?impl_->child->resource_requirements(c):backend::FrameProcessor::resource_requirements(c);
    if(!result.ok()||!impl_->aovs)return result;
    for(auto semantic:{backend::Semantic::RayOrigin,backend::Semantic::RayDirection,backend::Semantic::Normal,backend::Semantic::Albedo}) {
        auto a=result.value().add({semantic,backend::TemporalSlot::Current,0u,backend::ValueType::Float4});if(!a.ok())return backend::Result<backend::ResourceRequirementSet>::failure(a.error());
    }
    for(auto semantic:{backend::Semantic::Depth,backend::Semantic::Validity}) {
        auto a=result.value().add({semantic,backend::TemporalSlot::Current,0u,semantic==backend::Semantic::Depth?backend::ValueType::Float:backend::ValueType::UInt});if(!a.ok())return backend::Result<backend::ResourceRequirementSet>::failure(a.error());
    }
    return result;
}
backend::Result<backend::ProcessOutput> ValidationCapture::process(const backend::FrameContext &c,const backend::FrameResources &r,CommandBatch &cmd) noexcept {
    const auto *raw=r.view<float4>(backend::Semantic::Radiance);
    if(!raw)return backend::Result<backend::ProcessOutput>::failure({backend::ErrorCode::ResourceMissing,"Missing raw radiance for capture."});
    impl_->context=c;impl_->resources=r;impl_->pending=impl_->accumulate?impl_->accepted+1u:1u;
    if(impl_->raw){RawCaptureParam p{raw->descriptor(),impl_->mean.view().descriptor(),impl_->pending};cmd<<impl_->shader(p).dispatch(uint32_t(c.output_extent.area()));}
    if(impl_->diffuse_route||impl_->unit_reflectance) {
        const auto *packed=r.view<backend::PackedSurfaceObservationV1>(backend::Semantic::PackedSurfaceObservation);
        if(!packed)return backend::Result<backend::ProcessOutput>::failure({backend::ErrorCode::ResourceMissing,"Missing packed reconstruction guides."});
        GuideAblationParam p{packed->view_as<uint4>().descriptor(),uint32_t(impl_->diffuse_route),uint32_t(impl_->unit_reflectance)};
        cmd<<impl_->guide_shader(p).dispatch(uint32_t(c.sample_extent.area()));
    }
    return impl_->child?impl_->child->process(c,r,cmd):backend::Result<backend::ProcessOutput>::success({*raw,false});
}
backend::Result<backend::PresentOutput> ValidationCapture::present(const backend::FrameContext &c,const backend::FrameResources &r,const backend::ProcessOutput &o,CommandBatch &cmd) noexcept {
    auto result=impl_->child?impl_->child->present(c,r,o,cmd):backend::Result<backend::PresentOutput>::success({false,{}});
    if(impl_->convergence&&result.ok()) {
        const auto &p=result.value();
        if(!p.complete||p.canonical_rgba32f.size()!=c.output_extent.area())
            return backend::Result<backend::PresentOutput>::failure({backend::ErrorCode::ResourceMismatch,"Convergence capture requires canonical SSAT output."});
        RawCaptureParam param{p.canonical_rgba32f.descriptor(),impl_->final_mean.view().descriptor(),impl_->pending};
        cmd<<impl_->final_shader(param).dispatch(uint32_t(c.output_extent.area()));
    }
    return result;
}
std::vector<float4> ValidationCapture::read_final_mean(){
    if(!impl_->convergence||!impl_->accepted)throw std::runtime_error("No completed final mean capture.");
    std::vector<float4> result(impl_->final_mean.size());*impl_->context.stream<<impl_->final_mean.view().download(result.data())<<synchronize()<<commit();return result;
}
std::vector<float4> ValidationCapture::read_raw(){
    if(!impl_->raw||!impl_->accepted)throw std::runtime_error("No completed raw capture.");
    std::vector<float4> result(impl_->mean.size());*impl_->context.stream<<impl_->mean.view().download(result.data())<<synchronize()<<commit();return result;
}
void ValidationCapture::save_ablation_guides(const std::filesystem::path &path) {
    const auto *packed=impl_->resources.view<backend::PackedSurfaceObservationV1>(backend::Semantic::PackedSurfaceObservation);
    if(!packed)return;
    const auto view=packed->view_as<uint4>();std::vector<uint4> data(view.size());
    *impl_->context.stream<<view.download(data.data())<<synchronize()<<commit();
    std::ofstream out(path,std::ios::binary);out.exceptions(std::ios::badbit|std::ios::failbit);
    out.write(reinterpret_cast<const char*>(data.data()),std::streamsize(data.size()*sizeof(uint4)));
}
void ValidationCapture::save_aovs(const std::filesystem::path &directory){
    if(!impl_->aovs)throw std::runtime_error("AOV capture was not requested.");
    std::filesystem::create_directories(directory);nlohmann::json metadata;
    const auto save=[&]<class T>(const char *name,backend::Semantic semantic){
        const auto *view=impl_->resources.view<T>(semantic);if(!view)throw std::runtime_error("Missing validation AOV: "+std::string(name));
        std::vector<T> data(view->size());*impl_->context.stream<<view->download(data.data())<<synchronize()<<commit();
        const auto path=directory/(std::string(name)+".bin");if(std::filesystem::exists(path))throw std::runtime_error("AOV destination exists.");
        std::ofstream out(path,std::ios::binary);out.exceptions(std::ios::badbit|std::ios::failbit);out.write(reinterpret_cast<const char *>(data.data()),data.size()*sizeof(T));
        metadata[name]={{"file",path.filename().string()},{"count",data.size()},{"stride",sizeof(T)}};
    };
    save.operator()<float4>("ray_origin",backend::Semantic::RayOrigin);save.operator()<float4>("ray_direction",backend::Semantic::RayDirection);
    save.operator()<float4>("normal",backend::Semantic::Normal);save.operator()<float4>("albedo",backend::Semantic::Albedo);
    save.operator()<float>("depth",backend::Semantic::Depth);save.operator()<uint32_t>("validity",backend::Semantic::Validity);
    metadata["layout"]="Top-row-first encoded target index = (y*width+x)*3+channel; little endian; Float4 xyz for vectors, float32 depth, uint32 validity.";
    metadata["sample_width"]=impl_->context.sample_extent.width;metadata["sample_height"]=impl_->context.sample_extent.height;
    std::ofstream out(directory/"layout.json");out<<metadata.dump(2)<<'\n';
}
}
