#include "capture.h"
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <wincodec.h>
#include <wrl/client.h>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <stdexcept>
#include <vector>
#include <sstream>
#include <string>

namespace lfs::studio {
using Microsoft::WRL::ComPtr;
namespace {
// OpenEXR v2, single-part uncompressed scanlines, B/G/R float32 channels.
// The Windows build is little endian, as required by EXR and the PFM header.
template<class T> void binary(std::ostream &out,const T &value) {
    out.write(reinterpret_cast<const char *>(&value),sizeof(value));
}
void write_exr(const std::filesystem::path &path,uint32_t width,uint32_t height,std::span<const float> rgba) {
    if(std::filesystem::exists(path))throw std::runtime_error("EXR destination already exists.");
    std::ostringstream header(std::ios::binary);
    const auto attr=[&](const char *name,const char *type,const std::string &data){
        header<<name<<'\0'<<type<<'\0';binary(header,int32_t(data.size()));header.write(data.data(),data.size());
    };
    std::ostringstream channels(std::ios::binary);
    for(char c:{'B','G','R'}){channels<<c<<'\0';binary(channels,int32_t(2));binary(channels,uint32_t(0));binary(channels,int32_t(1));binary(channels,int32_t(1));}
    channels<<'\0';attr("channels","chlist",channels.str());attr("compression","compression",std::string(1,'\0'));
    std::ostringstream box(std::ios::binary);for(int32_t x:{0,0,int32_t(width-1),int32_t(height-1)})binary(box,x);
    attr("dataWindow","box2i",box.str());attr("displayWindow","box2i",box.str());attr("lineOrder","lineOrder",std::string(1,'\0'));
    std::ostringstream one(std::ios::binary);binary(one,1.f);
    attr("pixelAspectRatio","float",one.str());attr("screenWindowWidth","float",one.str());
    std::ostringstream center(std::ios::binary);binary(center,0.f);binary(center,0.f);attr("screenWindowCenter","v2f",center.str());
    header<<'\0';const auto bytes=header.str();
    std::ofstream out(path,std::ios::binary);out.exceptions(std::ios::badbit|std::ios::failbit);
    binary(out,uint32_t(20000630));binary(out,uint32_t(2));out.write(bytes.data(),bytes.size());
    const uint64_t scanline_bytes=uint64_t(width)*3u*sizeof(float),first=8u+bytes.size()+uint64_t(height)*8u;
    for(uint32_t y=0;y<height;++y)binary(out,first+y*(scanline_bytes+8u));
    std::vector<float> row(size_t(width)*3u);
    for(uint32_t y=0;y<height;++y){
        for(uint32_t c=0;c<3;++c)for(uint32_t x=0;x<width;++x)row[size_t(c)*width+x]=rgba[(size_t(y)*width+x)*4u+2u-c];
        binary(out,int32_t(y));binary(out,uint32_t(scanline_bytes));out.write(reinterpret_cast<const char *>(row.data()),scanline_bytes);
    }
}
void save_capture(const std::filesystem::path &png, uint32_t width,
                  uint32_t height, std::span<const float> rgba,bool linear) {
    if (!width || !height || rgba.size()!=size_t(width)*height*4)
        throw std::runtime_error("Invalid capture dimensions.");
    auto pfm=png;pfm.replace_extension(".pfm");
    auto exr=png;exr.replace_extension(".exr");
    if(std::filesystem::exists(png)||std::filesystem::exists(pfm)||(linear&&std::filesystem::exists(exr)))
        throw std::runtime_error("Capture destination already exists; choose a new filename.");
    std::vector<unsigned char> rgb(size_t(width)*height*3);
    for(size_t p=0;p<size_t(width)*height;++p)for(size_t c=0;c<3;++c) {
        float v=rgba[p*4+c];
        if(!std::isfinite(v))throw std::runtime_error("Capture contains non-finite RGB values.");
        if(linear){v=-std::expm1(-std::max(v,0.f));v=v<=.0031308f?12.92f*v:1.055f*std::pow(v,1.f/2.4f)-.055f;}
        rgb[p*3+(2-c)]=static_cast<unsigned char>(std::lround(std::clamp(v,0.f,1.f)*255.f));
    }
    if(!png.parent_path().empty())std::filesystem::create_directories(png.parent_path());
    const HRESULT initialized=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    struct Uninit {bool active;~Uninit(){if(active)CoUninitialize();}} uninit{SUCCEEDED(initialized)};
    auto check=[](HRESULT hr){if(FAILED(hr))throw std::runtime_error("WIC image export failed: "+std::to_string(hr));};
    if(FAILED(initialized)&&initialized!=RPC_E_CHANGED_MODE)check(initialized);
    ComPtr<IWICImagingFactory> factory;
    check(CoCreateInstance(CLSID_WICImagingFactory,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&factory)));
    ComPtr<IWICStream> stream;check(factory->CreateStream(&stream));
    check(stream->InitializeFromFilename(png.c_str(),GENERIC_WRITE));
    ComPtr<IWICBitmapEncoder> encoder;check(factory->CreateEncoder(GUID_ContainerFormatPng,nullptr,&encoder));
    check(encoder->Initialize(stream.Get(),WICBitmapEncoderNoCache));
    ComPtr<IWICBitmapFrameEncode> frame;check(encoder->CreateNewFrame(&frame,nullptr));
    check(frame->Initialize(nullptr));check(frame->SetSize(width,height));
    WICPixelFormatGUID format=GUID_WICPixelFormat24bppBGR;check(frame->SetPixelFormat(&format));
    if(format!=GUID_WICPixelFormat24bppBGR)throw std::runtime_error("PNG encoder changed pixel format.");
    check(frame->WritePixels(height,width*3,static_cast<UINT>(rgb.size()),rgb.data()));
    check(frame->Commit());check(encoder->Commit());
    // PFM preserves the supplied domain, without clipping or color conversion.
    std::ofstream out(pfm,std::ios::binary);out.exceptions(std::ios::badbit|std::ios::failbit);
    out<<"PF\n"<<width<<' '<<height<<"\n-1.0\n";
    for(uint32_t row=height;row>0;--row)for(uint32_t x=0;x<width;++x)
        out.write(reinterpret_cast<const char *>(rgba.data()+(size_t(row-1)*width+x)*4),3*sizeof(float));
    if(linear)write_exr(exr,width,height,rgba);
}
}
void save_display_capture(const std::filesystem::path &png,uint32_t w,uint32_t h,std::span<const float> rgba){save_capture(png,w,h,rgba,false);}
void save_linear_capture(const std::filesystem::path &png,uint32_t w,uint32_t h,std::span<const float> rgba){save_capture(png,w,h,rgba,true);}
}
