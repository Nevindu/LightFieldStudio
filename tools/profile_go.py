"""Run a paired SSAT stage diagnostic in an already allocated D: benchmark directory."""
import argparse
import array
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
from datetime import datetime, timezone


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--run-dir',type=Path,required=True,help='Fresh path returned by benchmarks/manage.py allocate')
    args=parser.parse_args()
    run=args.run_dir.resolve(); runtime=args.runtime.resolve()
    if run.drive.lower()!='d:' or not (run/'benchmark-registration.json').is_file():
        raise RuntimeError('Use a registered D: run; no C: fallback.')
    if (run/'runtime').exists() or (run/'manifest.json').exists():
        raise RuntimeError('Campaign already started; allocate a fresh run.')
    source=Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable,str(source/'tools/record_build.py'),'--runtime',str(runtime)],check=True)
    build=json.loads((runtime/'build-manifest.json').read_text())
    for rel,digest in build['runtime_sha256'].items():
        if sha(runtime/rel)!=digest: raise RuntimeError('Build hash mismatch: '+rel)
    private=run/'runtime';shutil.copytree(runtime,private)
    for rel,digest in build['runtime_sha256'].items():
        if sha(private/rel)!=digest: raise RuntimeError('Frozen runtime hash mismatch: '+rel)
    shutil.copy2(__file__,run/'profile_go.py')
    scratch=run/'scratch';scratch.mkdir()
    env=os.environ.copy()
    env.update(TEMP=str(scratch),TMP=str(scratch),LOCALAPPDATA=str(run/'user-data'),
               LFS_USER_DATA=str(run/'user-data'),CUDA_CACHE_PATH=str(run/'cuda-cache'))
    for key in ('VISION_STAGE_PROFILE','VISION_DISABLE_DENOISER'):
        env.pop(key,None)
    metadata={'status':'prepared','created_utc':datetime.now(timezone.utc).isoformat(),
        'runtime':str(private),'source_runtime':str(runtime),'build_manifest_sha256':sha(private/'build-manifest.json'),
        'renderer_launched':False,'gpu_execution_tested':False,'reference_reuse_validated':False,
        'scene':'cornell-go','profile':'LKG Go','resolution':[1440,2560],'view_count':66,
        'lane':'Quality','spp_per_encoded_target':1,'paths_per_frame':11059200,'max_depth':7,
        'transport_endpoint':build['transport_endpoint'],
        'protocol':'Sequential control-before, profile, control-after; each fresh process, static camera, warmup100 then measured300, frame_offset0; no presentation; final image after frame400.',
        'seed_policy':'Identical Vision sampling indices 1..400; not Falcor-equivalent seeds.',
        'metric_definitions':'Fenced CPU wall-clock stage timings. Stage children included in their parent. No image-quality comparison to a reference.',
        'runs':[]}
    def save(): (run/'manifest.json').write_text(json.dumps(metadata,indent=2)+'\n')
    save()
    try:
        for name,profile in [('control-before',False),('profile',True),('control-after',False)]:
            output=run/name
            command=[str(private/'LightFieldStudio.exe'),'--scene','cornell-go','--resolution','go',
                '--benchmark',str(output),'--warmup','100','--frames','300','--frame-offset','0','--max-depth','7']
            if profile: command.append('--profile-stages')
            record={'name':name,'profile_stages':profile,'command':command,'status':'running'}
            metadata['runs'].append(record);metadata['status']='running';metadata['renderer_launched']=True;save()
            print('Starting '+name,flush=True)
            with (run/(name+'.log')).open('w') as log:
                completed=subprocess.run(command,cwd=private,env=env,stdout=log,stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW)
            record['exit_code']=completed.returncode
            result_path=output/'result.json'
            result=json.loads(result_path.read_text()) if result_path.exists() else {}
            if completed.returncode or result.get('status')!='complete' or result.get('completed_frames')!=400:
                raise RuntimeError(name+' failed; inspect its result.json and log.')
            with (output/'frames.csv').open(newline='') as stream: rows=list(csv.DictReader(stream))
            measured=[row for row in rows if row['phase']=='measure']
            if len(rows)!=400 or len(measured)!=300: raise RuntimeError('Incomplete frame evidence: '+name)
            if any(int(row['paths'])!=11059200 or int(row['primary_rays'])!=11059200 for row in rows):
                raise RuntimeError('Unexpected sampling workload: '+name)
            if any(int(row['stage_profile_enabled'])!=int(profile) for row in rows):
                raise RuntimeError('Wrong profiler state: '+name)
            if any(float(row['shader_compile_ms'])!=0 for row in measured):
                raise RuntimeError('Shader compilation leaked into measured frames: '+name)
            record.update(status='complete',mean_wall_ms=result['mean_render_call_wall_ms'],
                median_wall_ms=result['median_render_call_wall_ms'],p95_wall_ms=result['p95_render_call_wall_ms'],
                mean_pipeline_ms=statistics.mean(float(row['pipeline_wall_ms']) for row in measured),
                measured_history_frames=sum(int(row['history_used']) for row in measured),
                artifacts_sha256={p.name:sha(p) for p in output.iterdir() if p.is_file()})
            save();print(name+': median render call %.4f ms'%record['median_wall_ms'],flush=True)
        hashes=[sha(run/name/'final.pfm') for name in ('control-before','profile','control-after')]
        if len(set(hashes))!=1: raise RuntimeError('Profile/control final images differ; do not claim timing-only equivalence.')
        with (run/'profile/final.pfm').open('rb') as stream:
            magic=stream.readline(); dimensions=stream.readline(); scale=stream.readline()
            pixels=array.array('f');pixels.frombytes(stream.read())
        if magic!=b'PF\n' or dimensions.strip()!=b'1440 2560' or scale.strip()!=b'-1.0':
            raise RuntimeError('Unexpected PFM header.')
        if len(pixels)!=11059200 or not all(math.isfinite(x) for x in pixels) or max(pixels)<=0:
            raise RuntimeError('Capture is empty or invalid.')
        summary=json.loads((run/'profile/result.json').read_text())['stage_summary']
        controls=[metadata['runs'][i]['median_wall_ms'] for i in (0,2)]
        metadata.update(status='complete',gpu_execution_tested=True,
            completed_utc=datetime.now(timezone.utc).isoformat(),final_pfm_bitwise_equal=True,
            final_pfm_sha256=hashes[0],stage_summary=summary,
            controls_median_wall_ms=statistics.median(controls),
            instrumentation_wall_overhead_percent=100*(metadata['runs'][1]['median_wall_ms']/statistics.median(controls)-1),
            capture_stats={'min':min(pixels),'max':max(pixels),'mean':statistics.fmean(pixels)},
            completion_evidence='All three processes exit0; 400 frames each; 300 measured frames each; expected dense path counts; no measured shader compilation; identical final float images.')
        save()
        print(json.dumps({'status':'complete','controls_median_wall_ms':metadata['controls_median_wall_ms'],
            'profile_stage_means_ms':{key:value['mean'] for key,value in summary.items()},
            'instrumentation_wall_overhead_percent':metadata['instrumentation_wall_overhead_percent'],
            'bitwise_equal':True},indent=2),flush=True)
    except Exception as error:
        metadata.update(status='failed',error=str(error));save();raise


if __name__=='__main__':main()
