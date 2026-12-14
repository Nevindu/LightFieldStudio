"""Record a built SSAT runtime and its local source revisions; never renders."""
import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def git(repo,*args):
    return subprocess.check_output(['git','-C',str(repo),*args],stderr=subprocess.DEVNULL)

def record(repo,runtime):
    sources={};revisions={}
    for directory,full in [(repo,True),(repo/'backend/Vision',False)]:
        key=str(directory.relative_to(repo))
        revisions[key]={'head':git(directory,'rev-parse','HEAD').decode().strip(),
                        'status':git(directory,'status','--porcelain').decode()}
        paths=git(directory,'ls-files','-z','--cached','--others','--exclude-standard').split(b'\0') if full else (git(directory,'diff','--name-only','-z','HEAD')+git(directory,'ls-files','-z','--others','--exclude-standard')).split(b'\0')
        for raw in paths:
            if not raw:continue
            path=directory/raw.decode('utf-8')
            if path.is_file():sources[path.relative_to(repo).as_posix()]=sha(path)
        patch=git(directory,'diff','--binary','HEAD')
        (runtime/('studio-source.patch' if full else 'vision-source.patch')).write_bytes(patch)
    revisions['submodules']=git(repo,'submodule','status','--recursive').decode()
    # New files are absent from git diff, so preserve them beside the patch.
    snapshot=runtime/'local-source'
    for directory in (repo,repo/'backend/Vision'):
        for raw in git(directory,'ls-files','-z','--others','--exclude-standard').split(b'\0'):
            if not raw:continue
            path=directory/raw.decode('utf-8');rel=path.relative_to(repo)
            if path.is_file():
                target=snapshot/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(path.read_bytes())
    files={p.relative_to(runtime).as_posix():sha(p) for p in sorted(runtime.rglob('*'))
           if p.is_file() and p.name!='build-manifest.json'}
    manifest={'recorded_utc':datetime.now(timezone.utc).isoformat(),'source_root':str(repo),'revisions':revisions,
        'source_sha256':sources,'runtime_sha256':files,'build_configuration':'Release',
        'toolchain':'MSVC 19.51.36257 / CUDA 13.1.80; -allow-unsupported-compiler and _ALLOW_COMPILER_AND_STL_VERSION_MISMATCH enabled',
        'transport_endpoint':'falcor-terminal-emission-v1', 'gpu_render_validation':False}
    (runtime/'build-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(f'Recorded {len(sources)} source hashes and {len(files)} runtime hashes.')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--runtime',type=Path,required=True)
    a=p.parse_args();record(Path(__file__).resolve().parents[1],a.runtime.resolve())
