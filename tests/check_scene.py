"""Static scene contract checks, independent of Vision/Falcor execution."""
import argparse,json,math,hashlib
from pathlib import Path

def check(scene):
    data=json.loads(scene.read_text());shapes={s['name']:s for s in data['shapes']}
    mats={m['name']:m for m in data['materials']}
    assert len(shapes)==8 and len(mats)==8
    # Known Falcor preset transforms; column-vector object-to-world matrices.
    expected={
        'Floor':([0,0,0],[.55,1,.56],[0,0,0]),
        'Ceiling':([0,.55,0],[.55,1,.56],[math.pi,0,0]),
        'Back Wall':([0,.275,-.275],[.55,1,.56],[math.pi/2,0,0]),
        'Left Wall':([-.275,.275,0],[.55,1,.56],[0,0,-math.pi/2]),
        'Right Wall':([.275,.275,0],[.55,1,.56],[0,0,math.pi/2]),
        'Large Box':([-.093,.165,-.071],[.165,.33,.165],[0,-1.27,0]),
        'Small Box':([.09,.0825,.111],[.165,.165,.165],[0,-.29,0]),
        'Light':([0,.549,0],[.13,.13,.13],[math.pi,0,0])}
    assert set(shapes)==set(expected),set(shapes)
    bounds={}
    for name,(position,scale,angles) in expected.items():
        s=shapes[name];matrix=s['param']['transform']['param']['matrix4x4']
        assert all(abs(matrix[3][i]-position[i])<1e-8 for i in range(3))
        assert all(abs(sum(v*v for v in matrix[i][:3])**.5-scale[i])<1e-8 for i in range(3))
        # Independent row-major rotation construction for this axis-aligned/single-axis preset.
        x,y,z=angles;cx,sx=math.cos(x),math.sin(x);cy,sy=math.cos(y),math.sin(y);cz,sz=math.cos(z),math.sin(z)
        rotation=[[cy*cz,sx*sy*cz-cx*sz,cx*sy*cz+sx*sz],
                  [cy*sz,sx*sy*sz+cx*cz,cx*sy*sz-sx*cz],[-sy,sx*cy,cx*cy]]
        assert all(abs(matrix[c][r]-rotation[r][c]*scale[c])<1e-8 for c in range(3) for r in range(3))
        verts=[(x,y,z) for x in (-.5,.5) for y in ((-.5,.5) if s['type']=='cube' else (0,)) for z in (-.5,.5)]
        world=[[sum(matrix[c][r]*v[c] for c in range(3))+matrix[3][r] for r in range(3)] for v in verts]
        bounds[name]={'min':[min(v[r] for v in world) for r in range(3)],'max':[max(v[r] for v in world) for r in range(3)]}
    white=[.725,.71,.68]
    for name,m in mats.items():
        assert m['type']=='diffuse' and m['param']['sigma']==0
        expected_color={'Left Wall':[.63,.065,.05],'Right Wall':[.14,.45,.091],'Light':[0,0,0]}.get(name,white)
        assert m['param']['color']==expected_color,(name,m['param']['color'])
    emission=shapes['Light']['param']['emission']['param']
    assert [x*emission['scale'] for x in emission['color']]==[85,60,20] and emission['two_sided'] is False
    assert sum('emission' in s['param'] for s in shapes.values())==1
    lf=data['pipeline']['param']['frame_buffer']['param'];l=lf['lenticular'];g=lf['geometry']
    assert (l['res_w'],l['res_h'],l['num_views'])==(1440,2560,66)
    assert l['falcor_nominal']==1 and l['offset']==-5.4876 and l['pe']==18.449 and l['tan_tilt']==.150359
    assert g['view_spacing']==.018409167 and g['d_f']==1.2
    assert data['light_sampler']['param']['lights']==[]
    provenance=json.loads(scene.with_name('provenance.json').read_text())
    assert hashlib.sha256(scene.read_bytes()).hexdigest()==provenance['converted_scene_sha256']
    return {'status':'static_checks_passed','rendered':False,'shape_bounds':bounds,'emitted_radiance':[85,60,20],
            'reference_reuse_validated':False,'transport_difference':provenance['path_depth_note']}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('scene',type=Path);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();report=check(a.scene);a.output.write_text(json.dumps(report,indent=2)+'\n');print('PASS: geometry transforms, bounds, Lambertian reflectances, light radiance and calibration. No rendering.')

