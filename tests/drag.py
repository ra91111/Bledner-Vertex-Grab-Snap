# SPDX-License-Identifier: GPL-3.0-or-later
"""Run in a disposable Blender --background --factory-startup session."""
import sys
import importlib.util
from pathlib import Path
from statistics import median
from time import perf_counter
from types import SimpleNamespace
import bpy
from mathutils import Matrix, Vector

root = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
spec = importlib.util.spec_from_file_location('vertex_grab_snap', root/'__init__.py')
addon = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = addon
spec.loader.exec_module(addon)
addon.register()
assert hasattr(bpy.context.window_manager, 'vgs_settings')
addon.unregister()
addon.register()

class Probe:
    for name,method in vars(addon.VGS_OT_grab).items():
        if callable(method) and not name.startswith('__'):
            locals()[name] = method

def probe(mode, start):
    p = Probe()
    p.uv = False
    p.uvs = []
    p.region = SimpleNamespace(width=1000,height=1000)
    p.projection = Matrix.Identity(4)
    p.start_mouse = Vector(start)
    p.pick_radius = 22
    p.sources = addon.ScreenIndex()
    p.targets = addon.ScreenIndex()
    p.face_centers = addon.ScreenIndex()
    p.need_points = mode == 'VERTEX'
    p.need_edges = mode == 'EDGE'
    p.need_faces = mode == 'FACE'
    p.need_face_centers = False
    p.need_targets = mode != 'GRID'
    p.geometry_count = p.loaded = 0
    p.face_vertices,p.face_polygons,p.objects,p.meshes,p.ray_targets = [],[],[],[],[]
    p.object_mode = True
    p.ray = lambda mouse: (Vector((mouse.x/500-1,mouse.y/500-1,2)),Vector((0,0,-1)))
    return p

ctx = bpy.context
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
def grid(n,x):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=n,y_subdivisions=n,size=.5,location=(x,0,0))
    return ctx.object

target = grid(320,.5)
source = grid(320,-.5)
ctx.view_layer.update()
modern = hasattr(Probe,'screen_bounds')
print('Blender',bpy.app.version_string,'source and target vertices each',len(source.data.vertices))
for mode in ('VERTEX','EDGE','GRID','FACE'):
    runs = []
    for trial in range(3 if mode!='FACE' else 1):
        p = probe(mode,(250,500))
        t = perf_counter()
        p.prepare_objects(ctx)
        hit,kind = addon.pick_source(p.sources,p.start_mouse,p.pick_radius)
        assert kind=='Vertex' and (hit[1]-Vector((-.5,0,0))).length<.002
        if not modern:
            p.prepare_object_targets(ctx)
            if p.face_polygons:
                p.face_tree=addon.BVHTree.FromPolygons(p.face_vertices,p.face_polygons)
        press = perf_counter()
        if modern:
            p.prepare_object_targets(ctx,Vector((260,500)))
            assert p.loaded==0
        p.move(Vector((.02,0,0)))
        first = perf_counter()
        dest = Vector((750,500))
        if modern:
            p.prepare_object_targets(ctx,dest)
            p.prepare_object_targets(ctx,dest)
            assert p.loaded==int(mode!='GRID')
        if mode=='VERTEX':
            pos=p.targets.nearest_point(dest,22)[1]
        elif mode=='EDGE':
            pos=p.targets.nearest_edge(dest,22)[1]
        elif mode=='FACE':
            pos=p.object_face_hit(dest) if modern else p.face_tree.ray_cast(*p.ray(dest))[0]
        else:
            pos=Vector((.5,0,0))
        assert (pos-Vector((.5,0,0))).length<.002, (mode,pos)
        runs.append(((press-t)*1000,(first-t)*1000,(perf_counter()-first)*1000))
        p.move(Vector((0,0,0)))
        ctx.view_layer.update()
    print(mode,'press / through first write / target entry ms',*[round(median(x),3) for x in zip(*runs)])
    if modern and mode in ('VERTEX','EDGE'):
        far = Vector((850,500))
        p.prepare_object_targets(ctx,far)
        nearest = p.targets.nearest_point if mode=='VERTEX' else p.targets.nearest_edge
        assert (nearest(far,22)[1]-Vector((.7,0,0))).length<.002
# Sparse Edit Mode selection and cancel.
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='DESELECT')
bm=addon.bmesh.from_edit_mesh(source.data)
v=min(bm.verts,key=lambda vert:vert.co.length_squared)
v.select_set(True)
original=v.co.copy()
p=probe('GRID',(250,500))
p.object_mode=False
p.prepare_edit(ctx)
assert addon.pick_source(p.sources,p.start_mouse,22)[1]=='Vertex'
p.move(Vector((.1,0,0)))
assert abs((v.co-original).length-.1)<1e-5
p.move(Vector((0,0,0)))
assert (v.co-original).length<1e-6
bpy.ops.object.mode_set(mode='OBJECT')
# UV selection, movement and restoration on one quad.
quad = grid(1,0)
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='SELECT')
ctx.tool_settings.use_uv_select_sync=True
bm=addon.bmesh.from_edit_mesh(quad.data)
layer=bm.loops.layers.uv.verify()
for f in bm.faces:
    for loop in f.loops:
        if hasattr(loop,'uv_select_vert'):
            loop.uv_select_vert=True
p=probe('GRID',(0,0))
p.uv=True
p.object_mode=False
p.screen=SimpleNamespace(areas=[])
p.sources=addon.ScreenIndex(2)
p.uv_view_min=Vector((0,0))
p.uv_view_scale=Vector((500,500))
p.prepare_uv(ctx)
assert len(p.uvs)==1 and len(p.uvs[0][-1])==4
loop,start = p.uvs[0][-1][0]
p.move(Vector((.25,0)))
assert abs(loop[layer].uv.x-start.x-.25)<1e-6
p.move(Vector((0,0)))
assert (loop[layer].uv-start).length<1e-6
bpy.ops.object.mode_set(mode='OBJECT')
addon.unregister()
print('PASS')
