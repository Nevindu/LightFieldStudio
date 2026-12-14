#include "lightfield_framebuffer.h"
#include "ssat/phase1/phase_mapping.h"
#include "ssat/phase1/falcor_go_mapping.h"
#include "render_scene_transform.h"
#include "studio/capture.h"
#include <windows.h>
#include <wincodec.h>
#include <wrl/client.h>
#include <cmath>
#include <algorithm>
#include <fstream>
#include <iostream>
#include <set>
#include <stdexcept>

void check(bool condition,const char *message){if(!condition)throw std::runtime_error(message);}
// Separate scalar transcription of Falcor's DiscreteNominal arithmetic.
// Volatile temporaries enforce its explicitly rounded FP32 stages.
unsigned falcor_view(unsigned x,unsigned y) {
    volatile float tilt=float(double(3*y)*double(.150359f));
    volatile float sum=float(double(x)+double(tilt));
    volatile float numerator=float(double(sum)-double(5.4876f));
    volatile float quotient=float(double(numerator)/double(18.449f));
    volatile float fraction=quotient-std::floor(quotient);
    volatile float scaled=float(66.*double(fraction));
    return 65-std::min(unsigned(scaled),65u);
}
int main(int argc,char **argv)try {
    check(argc==3,"Expected scene and evidence paths.");
    const std::filesystem::path scene=argv[1],dir=argv[2];
    std::filesystem::create_directories(dir);
    std::vector<std::string> errors;
    const auto c=lfs::load_lenticular_params_from_scene(scene,errors);
    const auto g=lfs::load_lightfield_geometry_from_scene(scene,errors);
    check(errors.empty()&&c.width==1440&&c.height==2560&&c.view_count==66&&c.falcor_nominal,"Go calibration did not load.");
    const auto cam=lfs::load_scene_camera_state(scene);check(cam.ok,"Camera did not load.");
    auto layout=lfs::lightfield::make_phase_layout(c,g,lfs::lightfield::look_at_phase_transform(
        {cam.position[0],cam.position[1],cam.position[2]}, {cam.target[0],cam.target[1],cam.target[2]}, {cam.up[0],cam.up[1],cam.up[2]}));
    check(layout.valid(),"Invalid Go layout.");
    auto legacy=c;legacy.falcor_nominal=false;
    uint64_t checked=0,different=0;double max_error=0.;std::set<unsigned> seen;
    for(unsigned y=0;y<2560;++y)for(unsigned x=0;x<4320;++x) {
        const auto expected=falcor_view(x,y);
        const auto actual=lfs::view_id_for_subpixel(x/3,y,x%3,c);
        check(actual==expected,"Interlacing view mismatch.");seen.insert(actual);++checked;
        different+=lfs::view_id_for_subpixel(x/3,y,x%3,legacy)!=actual;
        if((x+4320*y)%997==0 || x==0 || x==4319) {
            const auto p=lfs::lightfield::phi(layout,x,y);check(bool(p)&&p->view_id==expected,"Phase mapping view mismatch.");
            const double origin=(double(expected)-32.5)*double(float(g.view_spacing));
            const double fx=((double(x)+.5)/3.-720.)/ (2560.*35./24.)*1.2;
            const double fy=(1280.-(double(y)+.5))/ (2560.*35./24.)*1.2;
            double dx=fx-origin,dy=fy,dz=-1.2;const double len=std::sqrt(dx*dx+dy*dy+dz*dz);dx/=len;dy/=len;dz/=len;
            max_error=std::max({max_error,std::abs(p->world_direction.x-dx),std::abs(p->world_direction.y-dy),std::abs(p->world_direction.z-dz)});
            check(std::abs(p->world_origin.x-origin)<6e-8,"Camera baseline differs.");
            const auto ray=lfs::lightfield_ray_sample_for_subpixel(x/3,y,x%3,c,g);
            check(std::abs(ray.focal_local_x-p->x.x)<1e-12,"Public ray model differs from phase mapping.");
        }
    }
    check(seen.size()==66&&different>0,"Exhaustive test did not cover all views or distinguish legacy phase.");
    check(max_error<1e-7,"Ray direction tolerance exceeded.");
    const auto prepared=lfs::prepare_render_scene(scene,dir/"prepared"/"scene.json",1440,2560,lfs::StudioFramebuffer::Normal,7);
    check(prepared.ok,"Scene preparation failed.");
    std::ifstream input(prepared.output_scene);std::string text((std::istreambuf_iterator<char>(input)),{});
    check(text.find("\"max_depth\": 7")!=std::string::npos,"Preparation did not retain selected depth.");
    check(!lfs::prepare_render_scene(scene,dir/"invalid.json",1440,2560,lfs::StudioFramebuffer::Normal,0).ok,"Zero depth accepted.");
    // Top row red/green, bottom row blue/white. Decode PNG independently with WIC.
    const float rgba[]{1,0,0,1, 0,1,0,1, 0,0,1,1, 1,1,1,1};
    const auto png=dir/("orientation-"+std::to_string(GetCurrentProcessId())+".png");
    lfs::studio::save_display_capture(png,2,2,rgba);
    CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    using Microsoft::WRL::ComPtr;ComPtr<IWICImagingFactory> factory;
    check(SUCCEEDED(CoCreateInstance(CLSID_WICImagingFactory,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&factory))),"WIC unavailable.");
    ComPtr<IWICBitmapDecoder> decoder;check(SUCCEEDED(factory->CreateDecoderFromFilename(png.c_str(),nullptr,GENERIC_READ,WICDecodeMetadataCacheOnLoad,&decoder)),"PNG decode failed.");
    ComPtr<IWICBitmapFrameDecode> frame;decoder->GetFrame(0,&frame);
    ComPtr<IWICFormatConverter> converter;factory->CreateFormatConverter(&converter);
    check(SUCCEEDED(converter->Initialize(frame.Get(),GUID_WICPixelFormat24bppRGB,WICBitmapDitherTypeNone,nullptr,0,WICBitmapPaletteTypeCustom)),"PNG conversion failed.");
    unsigned char pixels[12]{};check(SUCCEEDED(converter->CopyPixels(nullptr,6,12,pixels)),"PNG pixels unavailable.");
    check(pixels[0]==255&&pixels[4]==255&&pixels[8]==255&&pixels[9]==255,"Capture orientation/channel mismatch.");
    bool rejected=false;try{lfs::studio::save_display_capture(png,2,2,rgba);}catch(...){rejected=true;}check(rejected,"Capture overwrite was not rejected.");
    auto pfm=png;pfm.replace_extension(".pfm");std::ifstream floats(pfm,std::ios::binary);std::string line;for(int i=0;i<3;++i)std::getline(floats,line);
    float first[3];floats.read(reinterpret_cast<char *>(first),sizeof(first));check(first[0]==0&&first[1]==0&&first[2]==1,"PFM must start with bottom row.");
    const float hdr[]{85,60,20,1, .003f,.5f,2,1, -0.125f,1000,.25f,1, 0,0,0,1};
    const auto hdr_png=dir/("hdr-"+std::to_string(GetCurrentProcessId())+".png");
    lfs::studio::save_linear_capture(hdr_png,2,2,hdr);
    auto hdr_pfm=hdr_png;hdr_pfm.replace_extension(".pfm");std::ifstream hf(hdr_pfm,std::ios::binary);
    for(int i=0;i<3;++i)std::getline(hf,line);
    hf.read(reinterpret_cast<char *>(first),sizeof(first));
    check(first[0]==-.125f&&first[1]==1000.f&&first[2]==.25f,"Linear PFM clipped, transformed, or reordered HDR values.");
    const auto occupied=dir/("occupied-exr-"+std::to_string(GetCurrentProcessId())+".exr");
    {std::ofstream fixture(occupied);fixture<<"keep";}
    auto destination=occupied;destination.replace_extension(".png");rejected=false;
    try{lfs::studio::save_linear_capture(destination,2,2,hdr);}catch(...){rejected=true;}
    check(rejected&&!std::filesystem::exists(destination),"An existing EXR must reject capture before writing other files.");
    std::cout<<"PASS: "<<checked<<" Go subpixel views, "<<seen.size()<<" cameras; legacy differs at "<<different<<" sites; max sampled direction error="<<max_error<<". Scene/depth preparation and PNG/PFM roundtrip passed.\n";
    return 0;
}catch(const std::exception &e){std::cerr<<e.what()<<'\n';return 1;}
