// The projected cell support depends on the primary geometry and calibration.
// Store it separately from the radiance, which is updated every sample.
namespace {
template<int Width,int Height>
__device__ void cache_aperture_weights(const EncodedAtrousNativeParams &p) {
    if(!*reinterpret_cast<const unsigned*>(p.weights_refresh))return;
    const unsigned i=blockIdx.x*blockDim.x+threadIdx.x;
    if(i>=p.count)return;
    auto *weights=reinterpret_cast<unsigned*>(p.stationary_weights);
    const auto *obs=reinterpret_cast<const AtlasObservation*>(p.packed_observation);
    const auto a=obs[i];
    const bool surface=(a.metadata&3u)==1u;
    const float scaled_depth=a.hit_distance*reinterpret_cast<const float*>(p.static_inverse_ray_length)[i];
    if(!surface || !(scaled_depth>0.f)){
        weights[i]=0u;
        return;
    }
    const float parallax=(1.f-1.f/scaled_depth)*p.atlas_inverse_dx;
    weights[p.count+i]=__float_as_uint(parallax);
    const auto *positions=reinterpret_cast<const float*>(p.static_view_x);
    const int view=reinterpret_cast<const unsigned char*>(p.static_view_id)[i];
    const float origin=positions[view],inv_side=1.f/float(p.atlas_side);
    const unsigned x=i%Width,y=i/Width;
    const int cols=(Width+3*p.atlas_side-1)/(3*p.atlas_side),rows=(Height+p.atlas_side-1)/p.atlas_side;
    const int cy=int(floorf((y+.5f)*inv_side-.5f));
    const unsigned cls=(a.metadata>>2u)&127u;
    constexpr int span=kCellAngularRadius;
    const float rough=float((a.metadata>>9u)&255u)*(1.f/255.f);
    const float sigma=fmaxf(rough*rough*(p.static_view_count-1)*p.atlas_inverse_span,1.f);
    const float inverse_sigma=cls==kSurfaceDiffuse?0.f:.5f/(sigma*sigma);
    const auto normal=unpack_normal(a.packed_geometric_normal_oct16);
    const auto *lookup=reinterpret_cast<const unsigned*>(p.atlas);
    unsigned sum=0;
    for(int dv=-span;dv<=span;++dv){
        const int v=view+dv;unsigned pack4=0u;
        if(v>=0 && v<int(p.static_view_count)) {
            const float px=fmaf(positions[v]-origin,parallax,float(x));
            if(px>=-3.f*p.atlas_side && px<float(Width)+3.f*p.atlas_side) {
                const int cx=int(floorf((px+.5f)*inv_side/3.f-.5f));
                const float angular=__expf(-dv*dv*inverse_sigma);
                #pragma unroll
                for(unsigned k=0;k<4;++k){
                    const int tx=cx+int(k&1u),ty=cy+int(k>>1u);
                    if(unsigned(tx)>=unsigned(cols) || unsigned(ty)>=unsigned(rows))continue;
                    const unsigned j=lookup[(v*rows+ty)*cols+tx];if(j>=p.count)continue;
                    const float geo=atlas_geometry(a,obs[j],normal);
                    const float dx=(float(j%Width)-px)*(inv_side/3.f),dy=(float(j/Width)-float(y))*inv_side;
                    const unsigned q=__float2uint_rn(255.f*angular*geo*__expf(-2.f*(dx*dx+dy*dy)));
                    pack4|=q<<(k*8u);sum+=q;
                }
            }
        }
        weights[size_t(2+span+dv)*p.count+i]=pack4;
    }
    static_assert((2*span+1)*4*255 <= 0xffff);
    weights[i]=sum | (unsigned(cls==kSurfaceNearSpecular)<<16u);
}

__device__ float restore_specular_structure(float mean, float second, float noise,
                                           float center, float inv_mass) {
    const float variance=noise*inv_mass;
    const float structure=fmaxf(0.f,fmaf(-mean,mean,second*inv_mass-variance));
    const float gain=structure/fmaxf(structure+variance,1.e-12f);
    return fmaf(gain,center-mean,mean);
}

template<int Width,int Height>
__device__ void apply_aperture_weights(const EncodedAtrousNativeParams &p){
    const unsigned i=blockIdx.x*blockDim.x+threadIdx.x;if(i>=p.count)return;
    const auto *weights=reinterpret_cast<const unsigned*>(p.stationary_weights);
    const unsigned meta=weights[i], mass=meta&0xffffu;
    if (!mass) return;

    constexpr int span=kCellAngularRadius;
    const float scale=__uint_as_float(weights[p.count+i]);
    const auto *positions=reinterpret_cast<const float*>(p.static_view_x);
    const int view=reinterpret_cast<const unsigned char*>(p.static_view_id)[i];
    const float origin=positions[view], inv_side=1.f/p.atlas_side;
    const int cols=(Width+3*p.atlas_side-1)/(3*p.atlas_side);
    const int rows=(Height+p.atlas_side-1)/p.atlas_side;
    const int cy=int(floorf((i/Width+.5f)*inv_side-.5f));
    const auto *filtered=reinterpret_cast<const Half4*>(p.scratch_b);
    const bool singular=(meta>>16u)!=0u;
    const auto *moments=reinterpret_cast<const Half4*>(p.atlas_moments);
    Vec3 total{}, square{}, noise{};
    float variance=0.f;
    for (int dv=-span; dv<=span; ++dv) {
        const unsigned taps=weights[size_t(2+span+dv)*p.count+i];
        if (!taps) continue;
        const int v=view+dv;
        const float px=fmaf(positions[v]-origin,scale,float(i%Width));
        const int cx=int(floorf((px+.5f)*inv_side/3.f-.5f));
        #pragma unroll
        for (unsigned k=0; k<4; ++k) {
            const unsigned q=(taps>>(k*8u))&255u;
            if (!q) continue;
            const int index=(v*rows+cy+int(k>>1u))*cols+cx+int(k&1u);
            const auto h=unpack(filtered[index]);
            const float w=float(q);
            total=total+Vec3{h.x,h.y,h.z}*w;
            variance=fmaf(w,h.w,variance);
            if (singular) {
                const auto rms=unpack(moments[2ull*index]);
                const auto sigma=unpack(moments[2ull*index+1u]);
                square=square+Vec3{rms.x*rms.x,rms.y*rms.y,rms.z*rms.z}*w;
                noise=noise+Vec3{sigma.x*sigma.x,sigma.y*sigma.y,sigma.z*sigma.z}*w;
            }
        }
    }
    const float inv=1.f/float(mass);
    Vec3 signal=total*inv;
    auto *current=reinterpret_cast<Half4*>(p.scratch_a);
    if (singular) {
        const auto center=unpack(current[i]);
        signal={restore_specular_structure(signal.x,square.x,noise.x,center.x,inv),
                restore_specular_structure(signal.y,square.y,noise.y,center.y,inv),
                restore_specular_structure(signal.z,square.z,noise.z,center.z,inv)};
    }
    // Cells share spatial donors, so do not assume independent variances.
    const auto result=pack({signal.x,signal.y,signal.z,variance*inv});
    const auto check=unpack(result);
    if (!(isfinite(check.x) && isfinite(check.y) && isfinite(check.z) && isfinite(check.w))) {
        fail(p);
        return;
    }
    current[i]=result;
}
}
#define LFS_APERTURE_CACHE(Name,Width,Height) \
extern "C" __global__ void lfs_build_static_weights_##Name(EncodedAtrousNativeParams p){cache_aperture_weights<Width,Height>(p);} \
extern "C" __global__ void lfs_cached_static_color_##Name(EncodedAtrousNativeParams p){apply_aperture_weights<Width,Height>(p);}
LFS_APERTURE_CACHE(2k,4608,2048)
LFS_APERTURE_CACHE(go,4320,2560)
LFS_APERTURE_CACHE(4k,11520,2160)
LFS_APERTURE_CACHE(8k,23040,4320)
#undef LFS_APERTURE_CACHE
