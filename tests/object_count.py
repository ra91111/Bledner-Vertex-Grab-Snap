# SPDX-License-Identifier: GPL-3.0-or-later
"""Object-count regression with mixed lights, linked and independent meshes."""
from pathlib import Path
import runpy
import bpy
from mathutils import Vector
from time import perf_counter

env = runpy.run_path(str(Path(__file__).with_name('drag.py')))
probe, addon = env['probe'], env['addon']
addon.register()
ctx = bpy.context
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
bpy.ops.mesh.primitive_cube_add(size=.002, location=(-.5,0,0))
source = ctx.object
mesh = source.data
coll = ctx.scene.collection
light = bpy.data.lights.new('Stress light', 'POINT')
previous = 0
for count in (1000, 5000, 8400, 20000):
    for i in range(previous,count):
        data = light if i % 7 == 0 else (mesh.copy() if i % 11 == 0 else mesh)
        ob = bpy.data.objects.new('Stress %d' % i,data)
        coll.objects.link(ob)
        ob.location = (.2+(i%100)*.002, -.1+((i//100)%100)*.002, (i//10000)*.01)
    previous = count
    ctx.view_layer.update()
    for mode in ('VERTEX','EDGE'):
        p = probe(mode,(250,500))
        p.pick_radius = 64
        p.small_mesh_cache = {}
        t = perf_counter()
        p.prepare_objects(ctx)
        press = perf_counter()
        assert addon.pick_source(p.sources,p.start_mouse,64)[0] is not None
        q = Vector((650,500))
        p.prepare_object_targets(ctx,q)
        query = p.targets.nearest_point if mode == 'VERTEX' else p.targets.nearest_edge
        hit = query(q,64)
        end = perf_counter()
        assert hit is not None and abs(hit[1].x-.3)<.01, hit
        assert all(ob.type=='MESH' for ob in p.object_target_candidates)
        loaded = p.loaded
        p.prepare_object_targets(ctx,q)
        assert query(q,64) is not None and p.loaded == loaded
        print('OBJECT COUNT',count,mode,'loaded',loaded,'prepare/lookup/repeat ms',
              *[round(v*1000,3) for v in (press-t,end-press,perf_counter()-end)],flush=True)
addon.unregister()
print('OBJECT COUNT PASS')
