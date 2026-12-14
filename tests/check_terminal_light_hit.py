"""CPU regression for the production Li loop, with mocked intersections/scattering.

Extracts the loop bound, endpoint guard, and continuation/roulette tail from
Vision rather than duplicating them. It cannot validate GPU code generation or
rendered radiometry. Run from an MSVC developer shell; no CUDA device is used.
"""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

def generate(source):
    text=source.read_text()
    start=text.index('const Uint vertex_count =',text.index('Float3 IlluminationIntegrator::Li('))
    end=text.index('    return ret;',start)
    loop=text[start:end]
    shading_start=loop.index('        Env::instance().set("bounces", bounces);')
    shading_end=loop.index('        eta_scale *=',shading_start)
    # Replace scene-dependent shading with a deterministic fixture. The depth
    # guard and all original invalid-sample/zero-throughput/roulette exits stay.
    loop=loop[:shading_start]+r'''
        ++result.shaded;
        ++result.light_samples;
        ++result.bsdf_samples;
        bsdf_sample.is_valid = !(event == Invalid && bounces == stop);
        if(event == Zero && bounces == stop) throughput.value = 0.f;
        rr_threshold = (bounces == stop && (event == RouletteReject || event == RouletteSurvive)) ? 2.f : 0.f;
        sampler_state.draw = event == RouletteReject ? 1.f : 0.f;
        if(bounces + 1u == max_depth && mode != MISMode::EBSDF)
            result.energy += mode == MISMode::ELight ? 1. : 2./3.;
'''+loop[shading_end:]
    assert loop.count('mis_bsdf(bounces);')==1
    assert 'if (only_direct' not in text
    assert 'rs.direction() == primary_dir' not in text
    assert 'correct_bsdf_weight(weight, bounces)' in text
    loop=loop.replace('$for(&bounces, 0, vertex_count)', 'for (Uint bounces=0; bounces<vertex_count; ++bounces)')
    loop=loop.replace('$if(', 'if(').replace('$break;', 'break;')
    assert '$' not in loop, 'Untranslated DSL in extracted loop'
    return PREFIX+loop+SUFFIX

PREFIX=r'''
#include <cmath>
#include <iostream>
#include <stdexcept>
#include <string>
#include <algorithm>
using Uint=unsigned; using Float=float; using std::min;
enum class MISMode {EBoth, ELight, EBSDF};
enum Event {None, Miss, Light, Invalid, Zero, RouletteReject, RouletteSurvive};
enum Endpoint {Emitter, Environment, Opaque};
struct ExitPath {};
struct Spectrum {
    float value=1.f;
    float max() const {return value;}
    void operator*=(float v){value*=v;}
    void operator/=(float v){value/=v;}
};
struct Eval {float throughput() const{return 1.f;} float pdf() const{return .5f;}};
struct Sample {bool is_valid=true;float eta=1.f;int wi=1;Eval eval;bool valid() const{return is_valid;}};
struct Sampler {float draw=0;unsigned calls=0;float next_1d(){++calls;return draw;}};
struct Interaction {unsigned spawned=0;int spawn_ray_state(int wi){++spawned;return wi;}};
float sqr(float x){return x*x;}
struct Result {unsigned hits=0,primary_reuses=0,terminal=0,shaded=0,light_samples=0,bsdf_samples=0,roulette_draws=0;double energy=0;};
Result evaluate(Uint max_depth, MISMode mode, Event event=None, Uint stop=0, Endpoint endpoint=Emitter) {
    Result result;Spectrum throughput;Sample bsdf_sample;Sampler sampler_state;auto sampler=&sampler_state;
    Interaction it;int rs=1;Float scatter_pdf=0.f,eta_scale=1.f,rr_threshold=0.f;Uint min_depth=0;
    auto rr_threshold_=&rr_threshold;auto min_depth_=&min_depth;auto mis_mode_=mode;
    const auto mis_bsdf=[&](Uint bounces) {
        ++result.hits;if(bounces==0)++result.primary_reuses;
        if(bounces==stop && (event==Miss || event==Light)) throw ExitPath{};
        if(bounces==max_depth) {
            ++result.terminal;
            if(endpoint!=Opaque)result.energy+=(mode==MISMode::EBSDF?1.:1./3.)*throughput.max();
            if(endpoint==Environment)throw ExitPath{};
        }
    };
    try {
'''
SUFFIX=r'''
    }catch(const ExitPath &){}
    result.roulette_draws=sampler_state.calls;return result;
}
void require(bool condition,const std::string &message){if(!condition)throw std::runtime_error(message);}
int main()try {
    unsigned checks=0;
    for(unsigned depth:{1u,2u,7u,16u,64u}) {
        for(auto mode:{MISMode::EBoth,MISMode::EBSDF}) {
            for(auto endpoint:{Emitter,Environment,Opaque}) {
                const auto r=evaluate(depth,mode,None,0,endpoint);
                require(r.hits==depth+1 && r.terminal==1 && r.primary_reuses==1,"Endpoint hit count/primary reuse");
                require(r.shaded==depth && r.light_samples==depth && r.bsdf_samples==depth,"Endpoint sampled another light or BSDF");
                if(endpoint!=Opaque)require(std::abs(r.energy-1.)<1.e-6,"Terminal MIS contribution missing or double counted");
                else require(std::abs(r.energy-(mode==MISMode::EBoth?2./3.:0.))<1.e-6,"Opaque endpoint added emission");
                require(!r.roulette_draws,"Endpoint consumed random numbers");++checks;
            }
            for(auto event:{Miss,Light,Invalid,Zero,RouletteReject}) {
                for(unsigned stop:{0u,depth-1u}) {
                    const auto r=evaluate(depth,mode,event,stop);
                    require(r.terminal==0 && r.hits==stop+1,"Terminated path was revived");
                    const unsigned expected=stop+((event==Miss || event==Light)?0:1);
                    require(r.shaded==expected,"Shading continued after termination");
                    require(r.roulette_draws==(event==RouletteReject?1u:0u),"Unexpected roulette draws");++checks;
                }
            }
            const auto r=evaluate(depth,mode,RouletteSurvive,depth-1);
            require(r.terminal==1 && r.roulette_draws==1,"Surviving roulette path lost its endpoint");++checks;
        }
        const auto light_only=evaluate(depth,MISMode::ELight);
        require(light_only.terminal==0 && light_only.hits==depth && light_only.shaded==depth,"Light-only mode traced an extra endpoint");
        require(light_only.energy==1.,"Light-only estimator changed");++checks;
    }
    std::cout<<"PASS: "<<checks<<" terminal control-flow scenarios at depths 1, 2, 7, 16, 64; emission/environment, opaque endpoints, early exits, roulette and MIS modes. No rendering.\n";
    return 0;
}catch(const std::exception &e){std::cerr<<e.what()<<'\n';return 1;}
'''

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--work',type=Path,required=True);p.add_argument('--cxx',default='cl.exe')
    a=p.parse_args();a.work.mkdir(parents=True,exist_ok=True)
    source=Path(__file__).resolve().parents[1]/'backend/Vision/src/base/integral/integrator.cpp'
    cpp=a.work/'terminal_control_flow.cpp';cpp.write_text(generate(source));exe=a.work/'terminal_control_flow.exe'
    built=subprocess.run([a.cxx,'/nologo','/std:c++20','/EHsc','/O2',str(cpp),'/Fe:'+str(exe),'/Fo:'+str(a.work/'terminal_control_flow.obj')],capture_output=True,text=True)
    (a.work/'compile.log').write_text(built.stdout+built.stderr)
    if built.returncode:raise RuntimeError(built.stdout+built.stderr)
    tested=subprocess.run([str(exe)],capture_output=True,text=True,check=True)
    report={'passed':True,'production_source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
            'scope':'Executed production loop bound/endpoint guard and continuation/roulette exits on CPU; mocked intersections and scattering.',
            'gpu_execution_tested':False,'rendered':False,'output':tested.stdout.strip()}
    (a.work/'terminal-checks.json').write_text(json.dumps(report,indent=2)+'\n');print(tested.stdout.strip())
