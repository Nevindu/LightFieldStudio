#pragma once
#include "backend/frame_contract.h"
#include "ssat/phase1/phase_frame_state.h"
#include <memory>

namespace lfs::studio {
// Optional benchmark instrumentation. Captures the raw renderer measurement
// before SSAT can reuse scratch storage. Captures are not fed back to SSAT.
// Explicit, default-off factor ablations may change only the post-PT packed
// reconstruction guides; physical material evaluation and radiance are untouched.
class ValidationCapture final : public backend::FrameProcessor, public lightfield::PhaseFrameStateConsumer {
    struct Impl;
    std::unique_ptr<Impl> impl_;
public:
    ValidationCapture(backend::FrameProcessor *child,bool raw,bool accumulate,bool aovs,bool diffuse_route=false,bool unit_reflectance=false,bool convergence=false);
    ~ValidationCapture() noexcept override;
    void reset_accumulation() noexcept;
    std::vector<ocarina::float4> read_raw();
    std::vector<ocarina::float4> read_final_mean();
    void save_aovs(const std::filesystem::path &directory);
    void save_ablation_guides(const std::filesystem::path &path);
    bool set_phase_frame_state(const lightfield::PhaseFrameState &) noexcept override;
    void invalidate_phase_frame_state() noexcept override;
    backend::Error reset(backend::ResetReason) noexcept override;
    backend::Error prepare(const backend::FrameContext &) noexcept override;
    backend::Error enqueue_commit(const backend::FrameContext &,ocarina::CommandBatch &) noexcept override;
    backend::Error validate_submission(const backend::FrameContext &) noexcept override;
    void finalize_success(const backend::FrameContext &) noexcept override;
    void abort_submission(const backend::FrameContext &) noexcept override;
    backend::Result<backend::ResourceRequirementSet> resource_requirements(const backend::FrameContext &) noexcept override;
    backend::Result<backend::ProcessOutput> process(const backend::FrameContext &,const backend::FrameResources &,ocarina::CommandBatch &) noexcept override;
    backend::Result<backend::PresentOutput> present(const backend::FrameContext &,const backend::FrameResources &,const backend::ProcessOutput &,ocarina::CommandBatch &) noexcept override;
};
}
