"""Convert the verified Lambertian Cornell preset without importing/running Falcor."""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
import math
from pathlib import Path

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def number(node):
    if isinstance(node, ast.Constant): return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub): return -number(node.operand)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ('float3','float4'):
        return [number(a) for a in node.args]
    raise ValueError('Unsupported scene expression: '+ast.dump(node))

def rotate(v, angles):
    x,y,z=v; a,b,c=angles
    y,z=math.cos(a)*y-math.sin(a)*z,math.sin(a)*y+math.cos(a)*z
    x,z=math.cos(b)*x+math.sin(b)*z,-math.sin(b)*x+math.cos(b)*z
    return [math.cos(c)*x-math.sin(c)*y,math.sin(c)*x+math.cos(c)*y,z]

def convert(run, destination):
    source=run/'cornell_box.pyscene'
    calibration=json.loads((run/'calibration.json').read_text())
    manifest=json.loads((run/'manifest.json').read_text())
    camera=manifest['camera']; panel=calibration['panel']; optics=calibration['optics']; lf=calibration['camera']
    assert [panel['width'],panel['height'],optics['viewCount']]==[1440,2560,66]
    assert optics['reverseViews'] is True and camera['apertureRadius']==0
    variables={}; shapes=[]
    for stmt in ast.parse(source.read_text()).body:
        if isinstance(stmt,ast.Assign) and len(stmt.targets)==1:
            target=stmt.targets[0]
            if isinstance(target,ast.Name) and isinstance(stmt.value,ast.Call) and isinstance(stmt.value.func,ast.Name):
                if stmt.value.func.id in ('PBRTDiffuseMaterial','StandardMaterial'):
                    variables[target.id]={'name':number(stmt.value.args[0]),'type':stmt.value.func.id}
            elif isinstance(target,ast.Attribute) and isinstance(target.value,ast.Name) and target.value.id in variables:
                variables[target.value.id][target.attr]=number(stmt.value)
        if not (isinstance(stmt,ast.Expr) and isinstance(stmt.value,ast.Call)):continue
        call=stmt.value
        if not isinstance(call.func,ast.Attribute) or call.func.attr!='addMeshInstance':continue
        node,mesh=call.args
        name=number(node.args[0]); transform={k.arg:number(k.value) for k in node.args[1].keywords}
        scale=transform.get('scaling',1.)
        if isinstance(scale,(float,int)):scale=[scale]*3
        angles=transform.get('rotationEuler',[math.radians(v) for v in transform.get('rotationEulerDeg',[0,0,0])])
        columns=[rotate([scale[i] if j==i else 0. for j in range(3)],angles)+[0.] for i in range(3)]
        columns.append(transform.get('translation',[0.,0.,0.])+[1.])
        material=variables[mesh.args[1].id]
        kind={'quadMesh':'quad','cubeMesh':'cube'}[mesh.args[0].id]
        param={'material':material['name'],'transform':{'type':'matrix4x4','param':{'matrix4x4':columns}}}
        param.update({'width':1,'height':1} if kind=='quad' else {'x':1,'y':1,'z':1})
        if material['type']=='StandardMaterial':
            assert material['name']=='Light' and material['baseColor'][:3]==[0,0,0]
            param['emission']={'type':'area','param':{'color':material['emissiveColor'],'scale':material['emissiveFactor'],'two_sided':False}}
        shapes.append({'type':kind,'name':name,'param':param})
    assert len(shapes)==8 and sum('emission' in s['param'] for s in shapes)==1
    materials=[{'type':'diffuse','name':v['name'],'param':{'color':v['baseColor'][:3],'sigma':0.0}} for v in variables.values()]
    assert len(materials)==8
    width,height=panel['width'],panel['height']
    fy=height*camera['focalLength']/camera['frameHeight']
    hfov=math.degrees(2*math.atan(width/(2*fy)))
    vfov=math.degrees(2*math.atan(height/(2*fy)))
    angle=math.degrees(2*math.atan((optics['viewCount']-1)*lf['viewSpacing']/(2*lf['convergenceDistance'])))
    scene={
        'shapes':shapes,'materials':materials,'sampler':{'type':'independent'},
        'camera':{'type':'pinhole','param':{'fov_y':vfov,'name':'FalcorGo','transform':{'type':'look_at','param':{'position':camera['position'],'target_pos':camera['target'],'up':camera['up']}},
            'radiance_collector':{'type':'normal','param':{'accumulation':False,'resolution':[width,height]}},'filter':{'type':'box','param':{'radius':[.5,.5]}}}},
        'warper':{'type':'alias_table'},'integrator':{'type':'pt','param':{'min_depth':0,'max_depth':7,'rr_threshold':1}},
        'spectrum':{'type':'srgb','param':{'dimension':3}},'light_sampler':{'type':'uniform','param':{'lights':[]}},
        'render_setting':{'polymorphic_mode':1},
        'pipeline':{'param':{'obfuscation':False,'valid_check':False,'frame_buffer':{'type':'lightfield','param':{
            'lenticular':{'pe':optics['lineCount'],'angle':math.atan(optics['tanTilt']),'offset':-optics['offset'],'num_views':optics['viewCount'],'res_w':width,'res_h':height,'falcor_nominal':1,'tan_tilt':optics['tanTilt']},
            'geometry':{'d_f':lf['convergenceDistance'],'fov_h_deg':hfov,'aspect':width/height,'array_angle_deg':angle,'view_spacing':lf['viewSpacing']}}}}},
        'output':{'spp':0,'denoise':False,'save_exit':False,'fn':'unused.png'}}
    destination.mkdir(parents=True,exist_ok=True)
    output=destination/'CornellGo.json'
    output.write_text(json.dumps(scene,indent=2)+'\n')
    # Preserve the source's BSD notice alongside the derived scene.
    notice=source.read_text().split('# Requires the verified')[0]
    (destination/'LICENSE-Falcor.txt').write_text(notice)
    provenance={'source_run':str(run),'source_scene_sha256':sha(source),'source_calibration_sha256':sha(run/'calibration.json'),
        'source_manifest_sha256':sha(run/'manifest.json'),'converted_scene_sha256':sha(output),
        'source_camera':camera,'source_optics':optics,'source_lf_camera':lf,
        'mapping':'Falcor DiscreteNominal, Point, reversed view order; uniform linear camera origins',
        'materials':'PBRTDiffuse -> Vision diffuse sigma=0; emission-only black Lambertian light, radiance [85,60,20]',
        'transport_validation':'Pending renderer comparison. No previous Falcor reference is certified for reuse.',
        'path_depth_note':'Vision max_depth=7 shades seven vertices (primary plus six secondary), then evaluates emission/environment for a surviving terminal BSDF ray with the existing MIS weights, matching Falcor maxSurfaceBounces=6 endpoint ordering. No additional light or BSDF sample is taken at the endpoint. Native roulette/sampling still differ; rendered parity remains unvalidated.',
        'transport_endpoint':'falcor-terminal-emission-v1',
        'scene_shape_count':len(shapes),'scene_material_count':len(materials),'rendered':False}
    (destination/'provenance.json').write_text(json.dumps(provenance,indent=2)+'\n')
    print(output)
    print('Converted 8 shapes, 8 Lambertian materials, 1 emission-only area light; no rendering.')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--falcor-run',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=Path(__file__).resolve().parents[1]/'assets/falcor_go')
    args=parser.parse_args();convert(args.falcor_run,args.output)
