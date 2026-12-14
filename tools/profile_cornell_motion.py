"""Private pose-replay harness for a short, matched SSAT motion profile."""
import argparse
import array
import csv
import difflib
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import time

REPO=Path(__file__).resolve().parents[1]
WORKSPACE=REPO.parent
BUILD=Path('D:/LightFieldStudio-Build/ssat-lfrestir')
SOURCE_RUNTIME=BUILD/'bin/Release'
FALCOR=Path('E:/Falcor9-Benchmarks/cornell-fast-sa-view-cache/20261208T234838599736Z')
NINJA=WORKSPACE/'Falcor/tools/.packman/ninja/ninja.exe'
WARMUP=128

def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,v):Path(p).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def replace(s,a,b):
    assert s.count(a)==1,a[:100]
    return s.replace(a,b)


def prepare(out):
    assert out.drive.lower()=='e:' and (out/'benchmark-registration.json').exists()
    assert not (out/'manifest.json').exists()
    source=read(SOURCE_RUNTIME/'build-manifest.json')
    for p,h in source['runtime_sha256'].items():assert sha(SOURCE_RUNTIME/p)==h,p
    for d in ('runtime','runtime-original','source','scratch','jobs','user-data','cuda-cache'):(out/d).mkdir()
    for p,h in source['runtime_sha256'].items():
        for r in ('runtime','runtime-original'):
            dest=out/r/p;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(SOURCE_RUNTIME/p,dest)
    shutil.copy2(SOURCE_RUNTIME/'build-manifest.json',out/'original-build-manifest.json')
    # Use the recorded app headers, not later unbuilt workspace experiments.
    for name in ('benchmark.cpp','benchmark.h','capture.h','validation_capture.h','display_profile.h'):
        p=SOURCE_RUNTIME/'local-source/src/studio'/name
        if not p.exists():p=REPO/'src/studio'/name
        assert sha(p)==source['source_sha256']['src/studio/'+name],name
        shutil.copy2(p,out/'source'/name)
    shutil.copy2(out/'source/benchmark.cpp',out/'source/benchmark-before.cpp')
    source_mismatches=[]
    for p,h in source['source_sha256'].items():
        if p.startswith('src/') and Path(p).suffix in ('.h','.cpp','.cu','.cuh') and sha(REPO/p)!=h:source_mismatches.append(p)
    expected={'src/studio/benchmark.cpp','src/studio/benchmark.h','src/studio/main.cpp','src/studio/validation_capture.cpp',
              'src/studio/validation_capture.h','src/ssat/phase2/native/encoded_atrous_native.cu','src/ssat/phase2/native/measured_radiometric_plane.cuh'}
    assert set(source_mismatches)<=expected,source_mismatches
    poses=read(FALCOR/'config.json')['poses'];assert len(poses)==64
    write(out/'poses.json',poses)
    # Confirm replay's starting coordinate system matches the frozen scene.
    scene=read(out/'runtime/assets/falcor_go/CornellGo.json')
    camera=scene['camera']['param']['transform']['param']
    assert camera['position']==poses[0]['position'] and camera['target_pos']==poses[0]['target'] and camera['up']==poses[0]['up']
    original=(out/'source/benchmark.cpp').read_text()
    modified=replace(original,'        const auto base_camera=camera;', '''        const auto base_camera=camera;
        Json replay=Json::array(), applied=Json::array();
        if (const char *path=std::getenv("LFS_BENCHMARK_POSES"); path && *path) {
            std::ifstream stream(path); if(!stream)throw std::runtime_error("Cannot open camera replay.");
            stream>>replay;
            if(!replay.is_array() || replay.size()!=options.frames || options.no_history || options.raw_pt)
                throw std::runtime_error("Replay requires one pose per measured frame and enabled SSAT history.");
            for(const auto &pose:replay)for(const char *key:{"position","target","up"}) {
                const auto value=pose.at(key).get<std::array<float,3>>();
                for(float x:value)if(!std::isfinite(x))throw std::runtime_error("Nonfinite camera replay.");
            }
            meta["camera_motion"]=true;
            meta["camera_replay_file"]=path;
            meta["camera_replay"]=replay;
            meta["history_reset"]="first warmup frame and first measured trajectory frame; no resets during motion";
            meta["camera_replay_warmup"]="Replay complete trajectory cyclically, then restart with a fresh history; measured frames0..15 stationary,16..55 moving,56..63 held";
        }''')
    modified=replace(modified,'            camera.position[0]+=offset;camera.target[0]+=offset;processor->set_camera(camera);', '''            camera.position[0]+=offset;camera.target[0]+=offset;
            if(!replay.empty()) {
                const auto index=ordinal>options.warmup ? ordinal-options.warmup-1u : (ordinal-1u)%replay.size();
                const auto &pose=replay.at(index);
                camera.position=pose.at("position").get<std::array<float,3>>();
                camera.target=pose.at("target").get<std::array<float,3>>();
                camera.up=pose.at("up").get<std::array<float,3>>();
                if(ordinal>options.warmup)applied.push_back({{"frame",index},{"position",camera.position},{"target",camera.target},{"up",camera.up}});
            }
            processor->set_camera(camera);''')
    modified=replace(modified,'(ordinal==1||options.no_history)?lfs::backend::ResetReason::Camera',
        '(ordinal==1||options.no_history||(!replay.empty()&&ordinal==uint64_t(options.warmup)+1u))?lfs::backend::ResetReason::Camera')
    # Persist actual float32 camera values and the motion-aware metadata after the loop.
    needle='        meta["status"]="complete";'
    assert needle in modified
    modified=replace(modified,needle,'''        if(!replay.empty()) {
            std::ofstream poses_file(options.output/"applied-poses.json");poses_file<<applied.dump(2)<<'\\n';
        }
'''+needle)
    (out/'source/benchmark.cpp').write_text(modified)
    (out/'source/benchmark.patch').write_text(''.join(difflib.unified_diff(original.splitlines(True),modified.splitlines(True),fromfile='frozen-original',tofile='private-pose-replay')))
    shutil.copy2(__file__,out/Path(__file__).name)
    write(out/'manifest.json',dict(originalRuntime=str(SOURCE_RUNTIME),originalRuntimeHashes=source['runtime_sha256'],
        originalBuildManifestSHA256=sha(out/'original-build-manifest.json'),sourceWorkspaceDrift=source_mismatches,
        driftPolicy='Use frozen benchmark source/headers, unchanged built core libraries and native kernels. Later workspace experiments are not rebuilt.',
        modifiedSourceSHA256=sha(out/'source/benchmark.cpp'),poseFileSHA256=sha(out/'poses.json'),
        falcorConfig=str(FALCOR/'config.json'),falcorConfigSHA256=sha(FALCOR/'config.json'),
        sceneSHA256=sha(out/'runtime/assets/falcor_go/CornellGo.json'),
        storageAuthorization='User-approved E: continuation',rendererLaunched=False))
    write(out/'protocol.json',dict(scene='Frozen diffuse CornellGo, native1440x2560,66 uniformly spaced cameras,Quality,1spp per physical subpixel,11,059,200 paths/frame,max_depth7',
        controls='original-static-profile, replay-harness-static-profile, moving-profile, moving-profiler-off. No SSAT-history ablation; no-history flag absent.',
        motion='Exact64 Falcor camera poses; XYZ30/20/-25mm and yaw/pitch/roll1.2/-.8/1.5degrees. 128 warmup frames exercise the replay twice. Restart measured trajectory with history reset once;16 stationary history frames precede40moving frames,then8held.',
        timing='Report measured trajectory frames16..55 only. SSAT stage timers use CPU steady_clock with GPU stream fences, not GPU timestamps. Compare profiler-OFF render-call wall time separately. No presentation. Quick diagnostic: one process per case.',
        seeds='Vision sampling indices1..192; identical indices across paired profile/off motion cases, not Falcor-equivalent RNG seeds.',
        validation='Original versus private static final.pfm bitwise equality; moving profile versus profiler-off final.pfm bitwise equality; finite outputs;192frames/process;all expected path counts;history_used=1 and shader_compile_ms=0 on every measured moving frame;actual float32 poses match Falcor.',
        comparison='Compare with cached Falcor TS3A3 saved profile. SSAT is radiance reconstruction with different estimator/history/integrator and CUDA backend; no image-quality equivalence claimed. Use current frozen static control rather than merging old SSAT revisions.'))
    print('PREPARED',out,flush=True)


def build(out):
    m=read(out/'manifest.json');temp=out/'scratch'/('build-'+str(time.time_ns()));temp.mkdir()
    object_name='src\\studio\\CMakeFiles\\LightFieldStudio.dir\\Release\\benchmark.cpp.obj'
    cc=subprocess.check_output([str(NINJA),'-C',str(BUILD),'-f','build-Release.ninja','-t','commands',object_name],text=True).splitlines()[-1]
    cc=cc.replace('/Fo'+object_name,'/Fo"'+str(temp/'benchmark.cpp.obj')+'"')
    cc=cc.replace('/Fdsrc\\studio\\CMakeFiles\\LightFieldStudio.dir\\Release\\','/Fd"'+str(temp/'compile.pdb')+'"')
    cc=replace(cc,'-c "'+str(REPO/'src/studio/benchmark.cpp')+'"','-I"'+str(REPO/'src/studio')+'" -c "'+str(out/'source/benchmark.cpp')+'"')
    # Form the link command from CMake's exact object/library lists. Do not run its POST_BUILD copies.
    ninja=(BUILD/'CMakeFiles/impl-Release.ninja').read_text();line=next(x for x in ninja.splitlines() if x.startswith('build bin\\Release\\LightFieldStudio.exe:'))
    objects=line.split(' CXX_EXECUTABLE_LINKER__LightFieldStudio_Release ')[1].split(' | ')[0].split()
    start=ninja.index(line);section=ninja[start:ninja.index('\nbuild ',start+1)]
    libraries=re.search(r'^  LINK_LIBRARIES = (.+)$',section,re.M)[1].split()
    inputs=[BUILD/x for x in objects]+[Path(x) if ':' in x else BUILD/x for x in libraries if ':' in x or '\\' in x]
    hashes={str(p):sha(p) for p in inputs}
    args=[str(temp/'benchmark.cpp.obj') if x==object_name else str(BUILD/x) for x in objects]
    args += [str(Path(x) if ':' in x else BUILD/x) if ':' in x or '\\' in x else x for x in libraries]
    rsp=temp/'link.rsp';rsp.write_text('\n'.join('"'+x+'"' for x in args)+'\n/nologo /machine:x64 /INCREMENTAL:NO /subsystem:windows /ENTRY:mainCRTStartup\n/out:"'+str(out/'runtime/LightFieldStudio.exe')+'"\n/pdb:"'+str(temp/'LightFieldStudio.pdb')+'"\n')
    script=temp/'build.cmd';script.write_text('@echo off\ncall "C:\\Program Files\\Microsoft Visual Studio\\18\\Community\\VC\\Auxiliary\\Build\\vcvars64.bat"\nif errorlevel 1 exit /b %errorlevel%\ncd /d "'+str(BUILD)+'"\n'+cc+'\nif errorlevel 1 exit /b %errorlevel%\nlink.exe @"'+str(rsp)+'"\n')
    env=os.environ.copy();env.update(TEMP=str(out/'scratch'),TMP=str(out/'scratch'))
    with (out/'build.log').open('w') as log:p=subprocess.run(['cmd','/d','/c',str(script)],cwd=BUILD,env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    assert p.returncode==0,'Inspect build.log'
    for p,h in hashes.items():assert sha(p)==h,p
    runtime={name:sha(out/'runtime'/name) for name in m['originalRuntimeHashes']}
    assert [name for name,h in runtime.items() if h!=m['originalRuntimeHashes'][name]]==['LightFieldStudio.exe']
    write(out/'build-manifest.json',dict(runtimeHashes=runtime,inputHashes=hashes,sourceSHA256=sha(out/'source/benchmark.cpp'),
        compileCommand=cc,linkResponseSHA256=sha(rsp),reconstructionKernelsUnchanged=True,sharedBuildUnchanged=True))
    print('BUILT_POSE_REPLAY',flush=True)


def run(out):
    jobs=[('original-static',True,False,'runtime-original'),('static',True,False,'runtime'),('moving-profile',True,True,'runtime'),('moving-off',False,True,'runtime')]
    for name,profile,moving,runtime in jobs:
        job=out/'jobs'/name
        if (job/'completion.json').exists():continue
        assert not job.exists(),job
        proc=subprocess.check_output(['powershell','-NoProfile','-Command','@(Get-Process Mogwai,FalcorTest,LightFieldStudio -ErrorAction SilentlyContinue).Id'],text=True)
        assert not proc.strip(),'Another renderer is active; leave it alone'
        gpu=subprocess.check_output(['nvidia-smi','--query-gpu=name,driver_version,utilization.gpu,memory.used,temperature.gpu','--format=csv,noheader,nounits'],text=True)
        assert float(gpu.strip().split(',')[-3])<=10,gpu
        job.mkdir();(job/'gpu-before.txt').write_text(gpu)
        env={k:v for k,v in os.environ.items() if not k.startswith(('LFS_','VISION_','LF_','FALCOR_'))}
        env.update(TEMP=str(out/'scratch'),TMP=str(out/'scratch'),LOCALAPPDATA=str(out/'user-data'),LFS_USER_DATA=str(out/'user-data'),CUDA_CACHE_PATH=str(out/'cuda-cache'))
        if moving:env['LFS_BENCHMARK_POSES']=str(out/'poses.json')
        output=job/'render'
        cmd=[str(out/runtime/'LightFieldStudio.exe'),'--scene','cornell-go','--resolution','go','--benchmark',str(output),'--warmup',str(WARMUP),'--frames','64','--frame-offset','0','--max-depth','7']
        if profile:cmd.append('--profile-stages')
        write(job/'launch.json',dict(command=cmd,cwd=str(out/runtime),environment={k:v for k,v in env.items() if k.startswith(('LFS_','VISION_')) or k in ('TEMP','TMP','LOCALAPPDATA','CUDA_CACHE_PATH')}))
        write(out/'progress.json',dict(active=name,complete=False));print('RUNNING',name,flush=True)
        start=time.perf_counter()
        with (job/'process.log').open('w') as log:p=subprocess.run(cmd,cwd=out/runtime,env=env,stdout=log,stderr=subprocess.STDOUT,timeout=1200,creationflags=subprocess.CREATE_NO_WINDOW)
        write(job/'process-result.json',dict(code=p.returncode,seconds=time.perf_counter()-start))
        assert p.returncode==0,(name,p.returncode)
        r=read(output/'result.json');assert r['status']=='complete' and r['completed_frames']==WARMUP+64,(name,r)
        with (output/'frames.csv').open(newline='') as f:rows=list(csv.DictReader(f))
        assert len(rows)==WARMUP+64
        moving_rows=rows[WARMUP+16:WARMUP+56]
        assert len(moving_rows)==40 and all(int(x['history_used'])==1 and float(x['shader_compile_ms'])==0 for x in moving_rows)
        assert all(int(x['paths'])==11059200 and int(x['primary_rays'])==11059200 for x in rows)
        if moving:
            import struct
            fp32=lambda x:struct.unpack('f',struct.pack('f',x))[0]
            actual=read(output/'applied-poses.json');expected=read(out/'poses.json');assert len(actual)==64
            for a,e in zip(actual,expected):
                for key in ('position','target','up'):assert a[key]==[fp32(v) for v in e[key]],(a,e)
        write(job/'completion.json',dict(complete=True,historyEnabled=r['ssat_history_enabled'],movingFramesWithHistory=40,measuredShaderCompilationMs=0))
        print('FINISHED',name,round(time.perf_counter()-start,2),flush=True)
    write(out/'runs-complete.json',dict(complete=True))


def report(out):
    assert read(out/'runs-complete.json')['complete']
    names=('original-static','static','moving-profile','moving-off')
    cases={}
    evidence={}
    for name in names:
        job=out/'jobs'/name
        assert read(job/'completion.json')['complete']
        assert read(job/'process-result.json')['code']==0
        render=job/'render';meta=read(render/'result.json')
        assert meta['status']=='complete' and meta['completed_frames']==192 and meta['ssat_history_enabled']
        with (render/'frames.csv').open(newline='') as f:allrows=list(csv.DictReader(f))
        assert len(allrows)==192
        rows=allrows[WARMUP+16:WARMUP+56]
        assert len(rows)==40 and all(int(x['history_used'])==1 and float(x['shader_compile_ms'])==0 for x in rows)
        assert [int(x['ordinal']) for x in rows]==list(range(145,185))
        stats={}
        for key in rows[0]:
            if key.endswith('_ms'):
                values=sorted(float(x[key]) for x in rows)
                assert all(math.isfinite(v) and v>=0 for v in values)
                stats[key]=dict(mean=statistics.mean(values),median=statistics.median(values),
                    p95=values[math.ceil(.95*len(values))-1],minimum=values[0],maximum=values[-1])
        cases[name]=dict(frames=40,trajectoryFrames=[16,55],csvOrdinals=[145,184],statisticsMs=stats,
            historyUsedEveryFrame=True,shaderCompilationMs=0,finalPFMSHA256=sha(render/'final.pfm'))
        evidence[name]={p:sha(job/p) for p in ('completion.json','launch.json','process-result.json','render/result.json','render/frames.csv')}
    assert cases['original-static']['finalPFMSHA256']==cases['static']['finalPFMSHA256']
    assert cases['moving-profile']['finalPFMSHA256']==cases['moving-off']['finalPFMSHA256']
    image_stats={}
    for name in ('static','moving-off'):
        with (out/'jobs'/name/'render/final.pfm').open('rb') as f:
            assert f.readline().strip()==b'PF'
            assert f.readline().strip()==b'1440 2560'
            assert float(f.readline())==-1.0
            pixels=array.array('f');pixels.frombytes(f.read())
        assert len(pixels)==11059200 and all(math.isfinite(x) for x in pixels)
        low,high=min(pixels),max(pixels);assert high>0
        image_stats[name]=dict(width=1440,height=2560,channels=3,finiteValues=len(pixels),minimum=low,maximum=high)
    build=read(out/'build-manifest.json');manifest=read(out/'manifest.json')
    for p,h in build['runtimeHashes'].items():assert sha(out/'runtime'/p)==h,p
    for p,h in manifest['originalRuntimeHashes'].items():
        assert sha(out/'runtime-original'/p)==h,p
        assert sha(SOURCE_RUNTIME/p)==h,p
    for p,h in build['inputHashes'].items():assert sha(p)==h,p
    assert sha(out/'poses.json')==manifest['poseFileSHA256']
    assert sha(FALCOR/'config.json')==manifest['falcorConfigSHA256']
    falcor=read(FALCOR/'results.json')['arms']['on']
    f=falcor['productionGpuMs'];s=cases['static']['statisticsMs'];m=cases['moving-profile']['statisticsMs']
    total=f['LF temporal reuse'];temporal=m['temporal_ms']['mean']
    result=dict(cases=cases,imageValidation=image_stats,staticHarnessBitwiseIdentical=True,
        movingProfilerOnOffBitwiseIdentical=True,reconstructionRuntimeUnchangedExceptPrivateAppExecutable=True,
        falcorComparison=dict(source=str(FALCOR/'results.json'),sourceSHA256=sha(FALCOR/'results.json'),
            productionGpuMs=f,profilerOffFrameMs=falcor['frameMs'],
            temporalResidualMs=total-sum(f[k] for k in ('LF temporal collect history','LF temporal path shifts','LF temporal reservoir merge')),
            temporalRatio=total/temporal,temporalDifferenceMs=total-temporal),
        temporalMotionRatio=temporal/s['temporal_ms']['mean'],
        profilerWallDifferenceMs=m['render_call_wall_ms']['mean']-cases['moving-off']['statisticsMs']['render_call_wall_ms']['mean'],
        metricDefinitions=dict(stage='Arithmetic mean of 40 moving frames, CPU steady_clock with stream fences; not GPU-only CUDA event times.',
            totalFrame='Median synchronous render-call wall time over 40 moving frames in separate profiler-off process.',
            percentile='Nearest-rank p95.',imageParity='SHA256 equality of complete final float32 RGB PFM, not image equivalence between SSAT and Falcor.'),
        evidenceHashes=evidence)
    write(out/'results.json',result)
    rows=[('Primary rays / path tracing','initial_pt_total_ms'),('Spatial prefix','spatial_prefix_ms'),
          ('Temporal reconstruction','temporal_ms'),('Spatial suffix','spatial_suffix_ms'),
          ('Composition','composition_ms'),('Reconstruction bookkeeping','reconstruction_other_ms'),
          ('Reconstruction subtotal (includes rows above except tracing)','reconstruction_total_ms'),
          ('Backend pipeline total','pipeline_wall_ms'),('Profiled render-call total','render_call_wall_ms')]
    table='\n'.join(f"| {label} | {s[key]['mean']:.4f} | {m[key]['mean']:.4f} |" for label,key in rows)
    off=cases['moving-off']['statisticsMs']['render_call_wall_ms']
    text=f'''# SSAT Cornell general-motion profile

Temporal reconstruction averages **{temporal:.4f} ms with motion**, compared with **{s['temporal_ms']['mean']:.4f} ms stationary** ({result['temporalMotionRatio']:.2f}x). The moving profiler-off render call is **{off['median']:.4f} ms median**, {off['mean']:.4f} ms mean, {off['p95']:.4f} ms p95.

## Configuration and timing

Current frozen local LightFieldStudio SSAT CUDA build, diffuse CornellGo, Quality, 1440x2560, 66 uniformly spaced views, 11,059,200 primary rays and paths per frame, one sample per physical subpixel, max_depth=7, default history enabled. RTX PRO 6000 Blackwell Workstation Edition. Native SSAT energy compensation remains 1.04; no linear-HDR or filter ablations. This measures the existing local build, not an unmodified upstream release or paper implementation.

Exact saved Falcor TS3A3 trajectory: 30/20/-25 mm XYZ translation and 1.2/-0.8/1.5 degree yaw/pitch/roll. Pose values actually applied by SSAT are checked against float32 conversions of all 64 Falcor poses. Frames 0..15 are stationary, 16..55 move, 56..63 hold the final pose. Two complete trajectory warmups (128 frames); reset history once at measured frame 0, build history for 16 frames, then **measure only the 40 moving frames**. No resets during motion. Vision independent sample indices 1..192; paired cases use identical indices, without claiming cross-renderer RNG equivalence.

Four sequential cases: original frozen executable static; private replay executable static; private replay executable moving/profiled; private replay executable moving/profiler off. One process per case: a quick diagnostic, not a multi-process confidence interval. Each measured frame has history_used=1 and shader_compile_ms=0. Scene loading, initial compilation, warmup, presentation and final capture are excluded. SSAT stages use CPU steady_clock with GPU stream fences; these include host submission/fence costs and are **not pure GPU timestamps**.

## Stage means

| Stage | Stationary ms | Moving ms |
|---|---:|---:|
{table}

Subtotals include their child rows and must not be added again. Moving temporal median={m['temporal_ms']['median']:.4f} ms, p95={m['temporal_ms']['p95']:.4f} ms. Moving backend pipeline overhead outside tracing/reconstruction={m['pipeline_other_ms']['mean']:.4f} ms; render-call time outside the timed backend={m['render_call_wall_ms']['mean']-m['pipeline_wall_ms']['mean']:.4f} ms. The separate profiler-off run measures total render time; its zero-valued stage columns mean profiling is disabled, not that those stages do no work. Mean profiled minus unprofiled render time={result['profilerWallDifferenceMs']:.4f} ms, a paired single-run difference rather than an isolated fence-overhead estimate.

The local SSAT implementation has a stationary direct-index history kernel. Camera motion selects the reprojection/query reconstruction path; it also increases both spatial stages. Thus the prior approximately 1 ms stationary measurement is not a moving-temporal cost. These timings do not separately isolate temporal address calculation, history reads and blending.

## Comparison with cached Fast SpatialAngular TS3A3

Saved Falcor moving profile: `{FALCOR}`. Same Cornell trajectory, output resolution, nominal camera calibration and GPU, different estimator, reconstruction, sample handling and CUDA versus D3D12 implementation. SSAT stage means are fenced CPU times; Falcor stage means are GPU timestamps. These are measured pipeline costs, not a controlled same-kernel or image-quality comparison.

| Falcor temporal production scope | GPU mean ms |
|---|---:|
| Collect history | {f['LF temporal collect history']:.4f} |
| Forward/reverse path shifts together | {f['LF temporal path shifts']:.4f} |
| Reservoir merge | {f['LF temporal reservoir merge']:.4f} |
| Remaining parent-scope time | {result['falcorComparison']['temporalResidualMs']:.4f} |
| Temporal total | {total:.4f} |

SSAT moving temporal reconstruction is {temporal:.4f} ms versus Falcor {total:.4f} ms, a measured {total-temporal:.4f} ms difference ({total/temporal:.2f}x ratio, subject to timer/algorithm differences). SSAT reconstructs radiance/statistics; it does not execute ReSTIR path shifts or reservoir merging. Falcor profiler-off total is {falcor['frameMs']:.4f} ms (median of three independently warmed process medians); SSAT is {off['median']:.4f} ms (one warmed process). This run does not compare image quality or prove equivalent estimators.

## Validation and provenance

- All four cases completed 192 frames with expected primary-ray/path counts; all 40 timed frames per case had valid history and no shader compilation.
- Original versus private static final float32 PFM: bitwise identical. Moving profiled versus profiler-off final PFM: bitwise identical. Both unique outputs contain 11,059,200 finite values and are nonblack. This verifies final outputs, not every intermediate image.
- Exact float32 applied poses for all 64 frames were checked in each moving case and saved in applied-poses.json.
- Only private benchmark.cpp/app executable changed. Reconstruction libraries, native fatbins, assets and original executable are frozen and hashed. All runtime and linker-input hashes were rechecked after measurement. No shared renderer executable or kernels were modified.
- Later workspace experiments were excluded by using the recorded frozen source/headers and already-built core libraries. See manifest.json, original-build-manifest.json and build-manifest.json for revisions, drift and SHA256 provenance.
- Raw per-frame timings, launch arguments, environment and logs are retained under jobs/*; poses.json, protocol.json, source/benchmark.patch, results.json and this controller reproduce the analysis. Initial unsuccessful build/empty-output preflight attempts remain in scratch/ and attempts/ and contribute no timings.
- New files are in this allocated E: run under the user's existing storage authorization. No new reference renders were needed; existing Falcor results are read-only inputs.
'''
    (out/'REPORT.md').write_text(text,encoding='utf-8')
    shutil.copy2(__file__,out/Path(__file__).name)
    write(out/'progress.json',dict(active=None,complete=True))
    write(out/'completion.json',dict(complete=True,allRequiredCases=list(names),
        verifiedFramesPerCase=192,timedMovingFramesPerCase=40,staticHarnessParity=True,movingProfilerParity=True,
        controllerSHA256=sha(__file__),resultsSHA256=sha(out/'results.json'),reportSHA256=sha(out/'REPORT.md')))
    print(json.dumps(dict(temporalMovingMs=temporal,temporalStaticMs=s['temporal_ms']['mean'],
        movingFrameMs=off,report=str(out/'REPORT.md')),indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['prepare','build','run','report']);p.add_argument('--out',type=Path,required=True);a=p.parse_args();globals()[a.action](a.out.resolve())
