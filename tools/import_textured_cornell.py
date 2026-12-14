"""Prepare the textured glossy Cornell asset; radiometric parity remains unvalidated."""
import ast
import json
import re
import shutil
from pathlib import Path
from import_falcor_cornell import number, rotate, sha
import math
from linear_texture import convert as linear_texture

root=Path(__file__).resolve().parents[1]
source=root.parent/'Falcor/data/light_field/textured_cornell'
scene_source=source/'cornell_glossy_textured.pyscene'
dest=root/'assets/falcor_go_textured_glossy'
dest.mkdir(exist_ok=True)
scene=json.loads((root/'assets/falcor_go/CornellGo.json').read_text())
materials={};transforms={}
for stmt in ast.parse(scene_source.read_text()).body:
    if isinstance(stmt,ast.Assign) and len(stmt.targets)==1:
        t=stmt.targets[0];v=stmt.value
        if isinstance(t,ast.Name) and isinstance(v,ast.Call) and isinstance(v.func,ast.Name) and v.func.id=='StandardMaterial':
            materials[t.id]={'name':number(v.args[0])}
        elif isinstance(t,ast.Attribute) and isinstance(t.value,ast.Name) and t.value.id in materials:
            materials[t.value.id][t.attr]=number(v)
    if isinstance(stmt,ast.Expr) and isinstance(stmt.value,ast.Call) and isinstance(stmt.value.func,ast.Attribute) and stmt.value.func.attr=='addMeshInstance':
        node=stmt.value.args[0];t={k.arg:number(k.value) for k in node.args[1].keywords}
        scale=t.get('scaling',1)
        if isinstance(scale,(int,float)):scale=[scale]*3
        angles=t.get('rotationEuler',[math.radians(v) for v in t.get('rotationEulerDeg',[0,0,0])])
        transforms[number(node.args[0])]=[rotate([scale[i] if j==i else 0 for j in range(3)],angles)+[0] for i in range(3)]+[t.get('translation',[0,0,0])+[1]]
assert len(materials)==len(transforms)==8
for shape in scene['shapes']:
    assert shape['param']['transform']['param']['matrix4x4']==transforms[shape['name']],shape['name']

# Preserve Falcor's per-face cube UVs: Vision's primitive cube has a different mapping.
mesh_source=root.parent/'Falcor/Source/Falcor/Scene/TriangleMesh.cpp'
text=mesh_source.read_text().split('TriangleMesh::createCube(float3 size)')[1]
def vectors(section,n):
    return [list(map(float,re.findall(r'-?\d+(?:\.\d*)?',v))) for v in re.findall(r'\{([^{}]+)\}',section) if len(re.findall(r'-?\d+(?:\.\d*)?',v))==n]
positions=vectors(text.split('positions[6][4] =')[1].split('const float3 normals')[0].replace('f',''),3)
normals=vectors(text.split('normals[6] =')[1].split('const float2 texCoords')[0].replace('f',''),3)
uvs=vectors(text.split('texCoords[4] =')[1].split(';')[0].replace('f',''),2)
assert (len(positions),len(normals),len(uvs))==(24,6,4)
obj=[]
for p in positions:obj.append('v '+' '.join(map(str,p)))
for i in range(24):obj.append('vt '+' '.join(map(str,uvs[i%4])))
for i in range(24):obj.append('vn '+' '.join(map(str,normals[i//4])))
for face in range(6):
    for triangle in ((0,2,1),(0,3,2)):
        obj.append('f '+' '.join(f'{i}/{i}/{i}' for i in [face*4+j+1 for j in triangle]))
(dest/'falcor_cube.obj').write_text('\n'.join(obj)+'\n')
for shape in scene['shapes']:
    if shape['type']=='cube':
        shape['type']='model'
        for k in ('x','y','z'):shape['param'].pop(k)
        shape['param'].update(fn='falcor_cube.obj',flip_uv=False,smooth=False,swap_handed=False)
scene['materials']=[]
texture_hashes={}
(dest/'textures').mkdir(exist_ok=True)
for key,mat in materials.items():
    if key=='light':
        assert mat['emissiveColor']==[17,12,4] and mat['emissiveFactor']==5
        scene['materials'].append(dict(type='diffuse',name=mat['name'],param=dict(color=[0,0,0],sigma=0)))
        continue
    assert mat['roughness']==.2 and mat['metallic']==0 and mat['indexOfRefraction']==1.5
    texture=source/'textures'/f'{key}.png';shutil.copy2(texture,dest/'textures'/texture.name)
    texture_hashes[texture.name]=sha(texture)
    linear_texture(texture,dest/'textures'/f'{key}.exr')
    # Falcor replaces the uniform baseColor with the texture; do not multiply by the tint.
    scene['materials'].append(dict(type='falcor_opaque',name=mat['name'],param=dict(
        color={'channels':'xyz','node':{'type':'image','param':{'fn':f'textures/{key}.exr','falcor_srgb_wrap':True}}},
        roughness=0.199951171875,ior=1.5)))
output=dest/'CornellTexturedGlossyGo.json'
output.write_text(json.dumps(scene,indent=2)+'\n')
(dest/'LICENSE-Falcor.txt').write_text(scene_source.read_text().split('# Textured glossy Cornell')[0])
(dest/'provenance.json').write_text(json.dumps(dict(source=str(scene_source),sourceSHA256=sha(scene_source),
    meshSourceSHA256=sha(mesh_source),texturesSHA256=texture_hashes,sceneSHA256=sha(output),
    geometry='Eight transforms checked against source; explicit Falcor cube face UVs; unchanged Go camera/calibration.',
    materialMapping='StandardMaterial opaque dielectric -> falcor_opaque: Frostbite diffuse plus correlated GGX and Schlick Fresnel. Roughness uses Falcor half storage, IOR 1.5. Validation pending.',
    comparisonReady=False,remainingValidation=['BRDF equivalence','texture orientation/filtering and linear albedo captures','high-spp transport parity'],
    rendered=False),indent=2)+'\n')
print(output)
