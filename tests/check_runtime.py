"""Inspect exported CUDA kernels and exercise pre-CUDA CLI validation; never renders."""
import argparse,json,os,re,subprocess
from pathlib import Path

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--runtime',type=Path,required=True)
    p.add_argument('--cuobjdump',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    report={'rendered':False,'cuda_initialized':False,'kernel_exports':{},'cli_checks':[]}
    for mode in ('native','plain','glossy'):
        path=a.runtime/f'lfs_encoded_atrous_{mode}.fatbin'
        text=subprocess.check_output([str(a.cuobjdump),'--dump-elf-symbols',str(path)],text=True)
        names=set(re.findall(r'STO_ENTRY\s+(\w+)',text))
        old={s for s in names if '_2k' in s};new={s for s in names if '_go' in s}
        required={s.replace('_2k','_go') for s in old}
        assert old and required<=new,(mode,required-new)
        report['kernel_exports'][mode]={'go_entry_count':len(new),'matched_2k_entries':len(old),'names':sorted(new)}
    env=os.environ.copy();env.update(LOCALAPPDATA=str(a.output/'user'),LFS_USER_DATA=str(a.output/'user'),TEMP=str(a.output),TMP=str(a.output))
    cases=[(['--help'],0,'--profile-stages'),(['--resolution','bad'],1,'Expected resolution'),
           (['--profile-stages'],1,'requires --benchmark'),
           (['--linear-hdr'],1,'require --benchmark'),
           (['--disable-ssat-clamp'],1,'require --benchmark'),
           (['--no-history'],1,'require --benchmark'),
           (['--ssat-energy-compensation','1.0'],1,'require --benchmark'),
           (['--benchmark',str(a.output/'invalid-energy-raw'),'--ssat-energy-compensation','1.0','--raw-pt'],1,'requires SSAT reconstruction'),
           (['--benchmark',str(a.output/'invalid-energy-nan'),'--ssat-energy-compensation','nan'],1,'must be finite'),
           (['--benchmark',str(a.output/'invalid-energy-low'),'--ssat-energy-compensation','0.89'],1,'must be finite'),
           (['--benchmark',str(a.output/'invalid-energy-high'),'--ssat-energy-compensation','1.11'],1,'must be finite'),
           (['--ssat-energy-compensation','1.0junk'],1,'Invalid SSAT energy'),
           (['--benchmark',str(a.output/'invalid-history'),'--no-history','--raw-pt'],1,'requires SSAT reconstruction'),
           (['--benchmark',str(a.output/'invalid-clamp'),'--disable-ssat-clamp','--raw-pt'],1,'requires SSAT reconstruction'),
           (['--raw-pt'],1,'require --benchmark'),
           (['--accumulate-raw'],1,'require --benchmark'),
           (['--validation-aovs'],1,'require --benchmark'),
           (['--benchmark',str(a.output/'invalid-motion'),'--accumulate-raw','--camera-motion-x','.001'],1,'accumulation across moving rays'),
           (['--benchmark',str(a.output/'invalid-camera'),'--camera-offset-x','nan'],1,'Invalid camera'),
           (['--frames','0'],1,'Invalid frame'),(['--max-depth','0'],1,'Invalid frame'),
           (['--frame-offset','4294967295'],1,'Invalid frame'),(['--warmup','-1'],1,'unsigned'),
           # Valid scene/profile pairs must reach the frame-count guard, not an old scene restriction.
           (['--resolution','go','--scene','cbox','--frames','0'],1,'Invalid frame'),
           (['--resolution','2k','--scene','cornell-go','--frames','0'],1,'Invalid frame'),
           (['--benchmark',str(a.output)],1,'new or empty')]
    # Make the output nonempty for the overwrite guard case before invoking it.
    (a.output/'occupied.txt').write_text('Test fixture; do not use as a renderer output directory.\n')
    for arguments,code,message in cases:
        result=subprocess.run([str(a.runtime/'LightFieldStudio.exe'),*arguments],env=env,cwd=a.output,
            text=True,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
        assert result.returncode==code,(arguments,result.returncode,result.stdout,result.stderr)
        assert message in result.stdout+result.stderr,(arguments,result.stdout,result.stderr)
        report['cli_checks'].append({'arguments':arguments,'exit_code':code,'passed':True})
    (a.output/'runtime-checks.json').write_text(json.dumps(report,indent=2)+'\n')
    print('PASS:',{k:v['go_entry_count'] for k,v in report['kernel_exports'].items()},'Go kernel exports and',len(cases),'CLI checks; no rendering.')

if __name__=='__main__':main()
