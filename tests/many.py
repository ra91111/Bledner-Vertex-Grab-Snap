# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic viewport, real mesh objects. Use a disposable factory-startup process."""
from pathlib import Path
import runpy
import bpy
from mathutils import Vector
from statistics import median
from time import perf_counter
# Run the basic suite first and reuse its operator harness.
env = runpy.run_path(str(Path(__file__).with_name('drag.py')))
probe, addon = env['probe'], env['addon']
addon.register()
ctx = bpy.context
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
bpy.ops.mesh.primitive_cube_add(size=.02,location=(.5,0,0))
target = ctx.object
bpy.ops.mesh.primitive_cube_add(size=.02,location=(-.5,0,0))
source = ctx.object
coll = ctx.scene.collection
child = bpy.data.objects.new('Moving child',source.data)
coll.objects.link(child)
child.parent = source
child.location = (.5,0,0)
def measure(count, mode):
    runs = []
    for trial in range(5):
        p = probe(mode,(255,505))
        t=perf_counter()
        p.prepare_objects(ctx)
        hit,kind=addon.pick_source(p.sources,p.start_mouse,p.pick_radius)
        assert kind=='Vertex'
        press=perf_counter()
        p.prepare_object_targets(ctx,Vector((270,505)))
        p.move(Vector((.03,0,0)))
        first=perf_counter()
        for x in range(280,680,4):
            q=Vector((x,505))
            p.prepare_object_targets(ctx,q)
            assert p.targets.nearest_point(q,22) is None
        end=perf_counter()
        assert p.loaded==0
        q=Vector((755,505))
        p.prepare_object_targets(ctx,q)
        if mode=='VERTEX':
            pos=p.targets.nearest_point(q,22)[1]
            assert abs(pos.x-.51)<.00001 and p.loaded==1
        else:
            assert p.loaded==0
        runs.append((press-t,first-t,(end-first)/100))
        p.move(Vector((0,0,0)))
        ctx.view_layer.update()
    print('MANY', count,mode,'press / first write / per lookup ms',*[round(median(v)*1e3,4) for v in zip(*runs)],flush=True)
previous=0
for count in (0,500,3000):
    for i in range(previous,count):
        ob = bpy.data.objects.new('Backdrop',target.data)
        coll.objects.link(ob)
        ob.location = ((i%100-50)*.019,.2+(i//100)*.022,0)
    previous=count
    ctx.view_layer.update()
    measure(count,'VERTEX')
    measure(count,'GRID')
# 20 independent dense meshes, not linked instances. Retain all 3,000 cubes.
bpy.ops.mesh.primitive_grid_add(x_subdivisions=320,y_subdivisions=320,size=.12,location=(-.5,-.4,0))
moving = ctx.object
dense=[moving]
for i in range(19):
    ob=bpy.data.objects.new('Dense',moving.data.copy())
    coll.objects.link(ob)
    ob.location=(.5,-.4,0) if not i else (-.9+(i%10)*.18,-.71-(i//10)*.18,0)
    dense.append(ob)
ctx.view_layer.update()
print('DENSE',len(dense),sum(len(ob.data.vertices) for ob in dense),'vertices',flush=True)
def dense_case(mode,overlap):
    runs=[]
    for trial in range(3):
        p=probe(mode,(250,300))
        t=perf_counter()
        p.prepare_objects(ctx)
        hit,kind=addon.pick_source(p.sources,p.start_mouse,p.pick_radius)
        assert kind=='Vertex'
        p.prepare_object_targets(ctx,Vector((270,300)))
        assert p.loaded==0
        p.move(Vector((.04,0,0)))
        first=perf_counter()
        q=Vector((750,300))
        p.prepare_object_targets(ctx,q)
        query=p.targets.nearest_point if mode=='VERTEX' else p.targets.nearest_edge
        hit=query(q,22)
        end=perf_counter()
        assert hit and abs(hit[1].x-.5)<.001 and p.loaded==overlap,(hit,p.loaded)
        if mode=='VERTEX':
            assert abs(hit[1].z-(overlap-1)*-.02)<.0001, hit
        for x in range(750,770):
            q=Vector((x,300))
            p.prepare_object_targets(ctx,q)
            assert query(q,22)
        assert p.loaded==overlap
        runs.append((first-t,end-first,(perf_counter()-end)/20))
        p.move(Vector((0,0,0)))
        ctx.view_layer.update()
    print('DENSE',mode,overlap,'first write / target entry / repeat ms',*[round(median(v)*1e3,3) for v in zip(*runs)],flush=True)
for overlap in (1,4):
    for i,ob in enumerate(dense[1:1+overlap]):
        ob.location=(.5,-.4,-.02*i)
    ctx.view_layer.update()
    for mode in ('VERTEX','EDGE'):
        dense_case(mode,overlap)
if hasattr(env['Probe'],'build_bounds'):
    p=probe('VERTEX',(250,300))
    p.magnet_off=True
    p.prepare_objects(ctx)
    assert p.defer_targets and not p.object_target_candidates
    p.prepare_object_targets(ctx,Vector((750,300)))
    assert p.loaded==4 and not p.defer_targets
# Move the camera along Z. Keep mesh spacing, lens and pixel radius fixed.
from mathutils import Matrix
for i,ob in enumerate(dense[2:5]):
    ob.location=(-.9+.18*i,-.71,0)
ctx.view_layer.update()
for distance in (.65,1.5,4.0):
    # Camera looks down -Z from (0,-.4,distance), focal length 500 px.
    projection=Matrix(((1,0,0,0),(0,1,0,.4),(0,0,-1,distance-.02),(0,0,-1,distance)))
    for mode in ('VERTEX','EDGE'):
        runs=[]
        for _ in range(3):
            p=probe(mode,(500-250/distance,500))
            p.projection=projection
            t=perf_counter()
            p.prepare_objects(ctx)
            hit,kind=addon.pick_source(p.sources,p.start_mouse,p.pick_radius)
            assert kind=='Vertex'
            p.prepare_object_targets(ctx,p.start_mouse+Vector((3,0)))
            p.move(Vector((.01,0,0)))
            first=perf_counter()
            q=Vector((500+250/distance,500))
            p.prepare_object_targets(ctx,q)
            query=p.targets.nearest_point if mode=='VERTEX' else p.targets.nearest_edge
            hit=query(q,22)
            end=perf_counter()
            assert hit and abs(hit[1].x-.5)<.001 and p.loaded==1,(distance,mode,p.loaded,hit)
            # Outside the silhouette, inside the pick radius. Check full-radius fallback.
            q.x+=30/distance+12
            p.prepare_object_targets(ctx,q)
            hit=query(q,22)
            assert hit and abs(hit[1].x-.56)<.001,(distance,mode,hit)
            runs.append((first-t,end-first))
            p.move(Vector((0,0,0)))
            ctx.view_layer.update()
        print('ZOOM',distance,mode,'first write / target entry ms',*[round(median(v)*1e3,3) for v in zip(*runs)],flush=True)
# Move continuously across adjacent dense surfaces at two zoom levels.
for i,ob in enumerate(dense[1:4]):
    ob.location=(.38+i*.12,-.4,0)
ctx.view_layer.update()
for distance in (.9,.18):
    projection=Matrix(((1,0,0,-.5),(0,1,0,.4),(0,0,-1,distance-.02),(0,0,-1,distance)))
    for mode in ('VERTEX','EDGE'):
        p=probe(mode,(500-500/distance,500))
        p.pick_radius=64
        p.projection=projection
        p.prepare_objects(ctx)
        assert addon.pick_source(p.sources,p.start_mouse,p.pick_radius)[1]=='Vertex'
        query=p.targets.nearest_point if mode=='VERTEX' else p.targets.nearest_edge
        calls=[]
        original=p.object_geometry
        def count_geometry_calls(ob,*args,**kwargs):
            calls.append(ob.name)
            return original(ob,*args,**kwargs)
        p.object_geometry=count_geometry_calls
        costs=[]
        for i in range(81):
            wx=.34+.32*i/80
            q=Vector((500+(wx-.5)*500/distance,500))
            stamp=perf_counter()
            p.prepare_object_targets(ctx,q)
            hit=query(q,p.pick_radius)
            costs.append((perf_counter()-stamp)*1000)
            assert hit and abs(hit[1].x-wx)<.0003,(i,mode,hit,wx)
        print('TRAVERSE',distance,mode,'geometry reads',len(calls),'total/p95/max ms',*[round(x,2) for x in (sum(costs),sorted(costs)[76],max(costs))],flush=True)
        if hasattr(p,'dense_cache'):
            assert len(calls)==3, calls
addon.unregister()
print('MULTI PASS')
