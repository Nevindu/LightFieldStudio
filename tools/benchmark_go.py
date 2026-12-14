"""Allocate/freeze a Go benchmark on D:. Rendering requires the explicit --run flag."""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from datetime import datetime,timezone
from pathlib import Path
from record_build import sha

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--runtime',type=Path,required=True,help='Built folder containing LightFieldStudio.exe and build-manifest.json')
    p.add_argument('--warmup',type=int,default=100);p.add_argument('--frames',type=int,default=300)
    p.add_argument('--frame-offset',type=int,default=0);p.add_argument('--max-depth',type=int,default=7)
    p.add_argument('--performance',action='store_true');p.add_argument('--run',action='store_true')
    p.add_argument('--profile-stages',action='store_true',help='Collect fenced wall-time PT/reconstruction diagnostics')
    p.add_argument('--linear-hdr',action='store_true',help='Use the linear-radiance SSAT adaptation and save float32 EXR/PFM')
    p.add_argument('--disable-ssat-clamp',action='store_true',help='Disable SSAT fixed radiance ceilings; adaptive filtering and FP16 storage remain')
    p.add_argument('--no-history',action='store_true',help='Disable temporal reconstruction while retaining current-frame reconstruction and geometry caches')
    p.add_argument('--ssat-energy-compensation',type=float,help='Set SSAT reconstruction gain (0.9..1.1; default 1.04; use 1.0 for unit gain)')
    p.add_argument('--export-raw',action='store_true',help='Also save unfiltered linear radiance; adds capture instrumentation')
    p.add_argument('--raw-pt',action='store_true',help='Disable SSAT reconstruction')
    p.add_argument('--accumulate-raw',action='store_true',help='Average measured raw samples; adds capture instrumentation')
    a=p.parse_args()
    if a.disable_ssat_clamp and a.raw_pt:p.error('--disable-ssat-clamp requires SSAT reconstruction; omit --raw-pt.')
    if a.no_history and a.raw_pt:p.error('--no-history requires SSAT reconstruction; omit --raw-pt.')
    if a.ssat_energy_compensation is not None:
        if a.raw_pt:p.error('--ssat-energy-compensation requires SSAT reconstruction; omit --raw-pt.')
        if not math.isfinite(a.ssat_energy_compensation) or not .9<=a.ssat_energy_compensation<=1.1:
            p.error('SSAT energy compensation must be finite and within [0.9, 1.1].')
    if min(a.warmup,a.frame_offset)<0 or a.frames<1 or not 1<=a.max_depth<=64 or a.frame_offset+a.warmup+a.frames>2**32-1:
        p.error('Invalid frame counts, offset, or path depth.')
    repo=Path(__file__).resolve().parents[1];workspace=repo.parent;runtime=a.runtime.resolve()
    # Consult the catalog before allocating; no output is placed on C:.
    for name in ('INDEX.md','README.md','catalog.json'):
        (workspace/'benchmarks'/name).read_text(encoding='utf-8')
    if not Path('D:/Falcor9-Benchmarks').is_dir():raise RuntimeError('D: benchmark storage is unavailable.')
    build=json.loads((runtime/'build-manifest.json').read_text())
    for rel,digest in build['runtime_sha256'].items():
        if sha(runtime/rel)!=digest:raise RuntimeError('Runtime changed since build manifest: '+rel)
    manager=[sys.executable,str(workspace/'benchmarks/manage.py')]
    subprocess.run(manager+['refresh'],cwd=workspace,check=True)
    allocation=subprocess.check_output(manager+['allocate','ssat-lfrestir-go','--project','falcor9'],cwd=workspace,text=True)
    print(allocation)
    candidates=[Path(line.removeprefix('NEW_BENCHMARK_DIRECTORY ').strip()) for line in allocation.splitlines() if line.startswith('NEW_BENCHMARK_DIRECTORY ')]
    if len(candidates)!=1:raise RuntimeError('Cannot identify allocated run path; no renderer launched.')
    run=candidates[0];private=run/'runtime';shutil.copytree(runtime,private)
    output=run/'render';scratch=run/'scratch';scratch.mkdir()
    command=[str(private/'LightFieldStudio.exe'),'--scene','cornell-go','--resolution','go',
        '--benchmark',str(output),'--warmup',str(a.warmup),'--frames',str(a.frames),
        '--frame-offset',str(a.frame_offset),'--max-depth',str(a.max_depth)]
    if a.performance:command.append('--performance')
    if a.profile_stages:command.append('--profile-stages')
    if a.ssat_energy_compensation is not None:command+=['--ssat-energy-compensation',str(a.ssat_energy_compensation)]
    for flag in ('linear_hdr','disable_ssat_clamp','no_history','export_raw','raw_pt','accumulate_raw'):
        if getattr(a,flag):command.append('--'+flag.replace('_','-'))
    metadata={'status':'prepared','created_utc':datetime.now(timezone.utc).isoformat(),'command':command,
        'source_runtime':str(runtime),'build_manifest_sha256':sha(private/'build-manifest.json'),
        'reference_reuse_validated':False,'metric_definitions':'Timing only; no image-quality metric or reference reuse claimed.',
        'protocol':'Static camera; warmup excluded; continuous history; CPU wall time includes synchronous rendering; no UI/presentation; capture after final measured frame.',
        'seed_policy':'Frame offset selects the Vision sampling-index sequence, not a Falcor-equivalent random seed.',
        'capture_domain':'Authors canonical display-referred RGB, PNG and float PFM'}
    if a.linear_hdr:
        metadata['capture_domain']='Linear scene radiance, float32 EXR/PFM; PNG is a tone-mapped preview'
    metadata['reconstruction_variant']='off' if a.raw_pt else ('SSAT HDR adaptation' if a.linear_hdr else 'SSAT native display')
    metadata['raw_capture_instrumentation']=a.export_raw or a.accumulate_raw
    metadata['ssat_radiance_clamp_enabled']=not a.disable_ssat_clamp
    metadata['ssat_history_enabled']=not a.no_history and not a.raw_pt
    metadata['ssat_energy_compensation']=1.04 if a.ssat_energy_compensation is None else a.ssat_energy_compensation
    if a.no_history:metadata['protocol']='Static camera; warmup excluded; temporal reconstruction disabled; calibrated geometry caches retained. Synchronous render-call CPU wall time; no UI/presentation; final capture excluded.'
    metadata['transport_endpoint']=build.get('transport_endpoint','unspecified')
    metadata['stage_profiling']=a.profile_stages
    manifest=run/'manifest.json'
    def save():manifest.write_text(json.dumps(metadata,indent=2)+'\n')
    save()
    try:
        if not a.run:
            print('Prepared only; no renderer launched. Rerun this tool with --run for a fresh benchmark run.')
            return
        env=os.environ.copy();env.update(TEMP=str(scratch),TMP=str(scratch),LOCALAPPDATA=str(run/'user-data'),LFS_USER_DATA=str(output/'private-runtime'))
        metadata['status']='running';save()
        with (run/'renderer.log').open('w') as log:
            result=subprocess.run(command,cwd=private,env=env,stdout=log,stderr=subprocess.STDOUT,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
        result_file=output/'result.json'
        report=json.loads(result_file.read_text()) if result_file.exists() else {}
        if result.returncode or report.get('status')!='complete' or report.get('completed_frames')!=a.warmup+a.frames:
            raise RuntimeError('Renderer did not complete the requested protocol; inspect renderer.log and result.json.')
        metadata['status']='complete';metadata['artifacts_sha256']={f.name:sha(f) for f in output.iterdir() if f.is_file()};save()
    except Exception as error:
        metadata['status']='failed';metadata['error']=str(error);save();raise
    finally:
        subprocess.run(manager+['refresh'],cwd=workspace,check=True)
    print(run)

if __name__=='__main__':main()
