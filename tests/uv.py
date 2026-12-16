# SPDX-License-Identifier: GPL-3.0-or-later
"""Benchmark a half-selected UV grid with real edit loops in background Blender."""
import bpy, sys, runpy
from pathlib import Path
from statistics import median
from time import perf_counter
from mathutils import Vector
from types import SimpleNamespace
env=runpy.run_path(str(Path(__file__).with_name('drag.py')))
addon=env['addon']
addon.register()
ctx=bpy.context
print('DEFAULT RADIUS',ctx.scene.vgs_settings.radius)
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
bpy.ops.mesh.primitive_grid_add(x_subdivisions=160,y_subdivisions=160,size=2)
ob=ctx.object
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='SELECT')
ts=ctx.tool_settings
ts.use_uv_select_sync=False
ts.uv_select_mode='VERTEX'
bm=addon.bmesh.from_edit_mesh(ob.data)
layer=bm.loops.layers.uv.verify()
for f in bm.faces:
    for l in f.loops:
        selected=l[layer].uv.x<.499
        if hasattr(l,'uv_select_vert'):
            l.uv_select_vert=selected
        else:
            l[layer].select=selected
def make(mode,mouse=(256,512)):
    p=env['probe'](mode,mouse)
    p.uv=True
    p.object_mode=False
    p.pick_radius=64
    p.region=SimpleNamespace(width=1024,height=1024)
    p.screen=SimpleNamespace(areas=[])
    p.sources=addon.ScreenIndex(2)
    p.targets=addon.ScreenIndex(2)
    p.uv_view_min=Vector((0,0))
    p.uv_view_scale=Vector((1024,1024))
    return p
for mode in ('GRID','VERTEX','EDGE'):
    times=[]
    for trial in range(3):
        p=make(mode)
        t=perf_counter()
        p.prepare_uv(ctx)
        hit,kind=addon.pick_source(p.sources,p.start_mouse,p.pick_radius)
        assert kind=='Vertex' and len(p.uvs[0][-1])==50880, (kind, len(p.uvs[0][-1]))
        p.targets.points.flush()
        p.targets.edges.flush()
        prepared=perf_counter()
        p.move(Vector((.125,-.25)))
        moved=perf_counter()
        loop,orig=p.uvs[0][-1][0]
        assert (loop[layer].uv-orig-Vector((.125,-.25))).length<1e-6
        p.move(Vector((0,0)))
        assert (loop[layer].uv-orig).length<1e-6
        q=Vector((768,512))
        if mode=='VERTEX':
            assert p.targets.nearest_point(q,64)[0]<.001
            assert p.targets.nearest_point(Vector((256,512)),64) is None
            assert p.targets.nearest_point(Vector((1080,512)),64)
            assert not p.targets.nearest_point(Vector((1090,512)),64)
        if mode=='EDGE':
            assert p.targets.nearest_edge(q,64)[0]<.001
            assert p.targets.nearest_edge(Vector((771.2,512)),64,True)[0]<.001
        times.append(((prepared-t)*1000,(moved-prepared)*1000))
    print('UV',mode,'prep / write ms',*[round(median(v),2) for v in zip(*times)],flush=True)
bpy.ops.object.mode_set(mode='OBJECT')
addon.unregister()
print('UV PASS')
addon.register()
assert ctx.scene.vgs_settings.radius==64
# Ray-pick an unselected mesh, leave the original selection unchanged.
bpy.ops.object.select_all(action='DESELECT')
bpy.ops.mesh.primitive_cube_add(size=.25,location=(.6,0,0))
kept=ctx.object
ctx.view_layer.update()
p=env['probe']('GRID',(500,500))
p.direct=True
p.prepare_objects(ctx)
assert len(p.objects)==1 and p.objects[0][0]==ob and kept.select_get() and not ob.select_get()
p.move(Vector((.25,0,0)))
assert abs(ob.location.x-.25)<1e-6 and abs(kept.location.x-.6)<1e-6
p.move(Vector((0,0,0)))
# Two connected UV faces and a third face with a UV split.
bpy.ops.mesh.primitive_grid_add(x_subdivisions=3,y_subdivisions=1,size=2)
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='SELECT')
ts.use_uv_select_sync=False
bm=addon.bmesh.from_edit_mesh(ctx.object.data)
layer=bm.loops.layers.uv.verify()
for face in bm.faces:
    for l in face.loops:
        l[layer].uv=((l.vert.co.x+1)*.5+(1 if face.calc_center_median().x>0.3 else 0),(l.vert.co.y+1)*.5)
        if hasattr(l,'uv_select_vert'):
            l.uv_select_vert=False
        else:
            l[layer].select=False
p=make('EDGE',(160,500))
p.direct=True
p.prepare_uv(ctx)
assert p.direct_inside and len(p.uvs[0][-1])==8
p.move(Vector((.25,0)))
p.move(Vector((0,0)))
for l,origin in p.uvs[0][-1]:
    assert (l[layer].uv-origin).length<1e-6
p=make('GRID',(980,500))
p.direct=True
p.prepare_uv(ctx)
assert not p.uvs
bpy.ops.object.mode_set(mode='OBJECT')
addon.unregister()
print('DIRECT PASS')

# Regression: do not call from_edit_mesh in this test. Keeping a BMesh wrapper
# in the test itself masked dangling faces during the 1.0.16 island query.
addon.register()
bpy.ops.object.select_all(action='DESELECT')
bpy.ops.mesh.primitive_cube_add()
ctx.scene.vgs_settings.direct_grab=True
for sync in (False,True,False):
    bpy.ops.object.editmode_toggle()
    bpy.ops.mesh.select_all(action='SELECT')
    ctx.tool_settings.use_uv_select_sync=sync
    for xy in ((400,400),(402,402)):
        p=make('VERTEX',xy)
        p.direct=True
        p.prepare_uv(ctx)
        assert p.uvs and p.uvs[0][1].is_valid
        p.move(Vector((.1,.1)))
        p.move(Vector((0,0)))
        assert all((l[uv_layer].uv-pos).length<1e-6 for _,_,uv_layer,items in p.uvs for l,pos in items)
        del p
    bpy.ops.object.editmode_toggle()
addon.unregister()
print('UV MODE SWITCH PASS')
# Exercise the real invoke/modal methods with synthetic pixel coordinates.
addon.register()
ctx.scene.vgs_settings.direct_grab=True
bpy.ops.object.editmode_toggle()
bpy.ops.mesh.select_all(action='SELECT')
class UVContext:
    area=SimpleNamespace(type='IMAGE_EDITOR',ui_type='UV',header_text_set=lambda text:None,tag_redraw=lambda:None)
    region=SimpleNamespace(type='WINDOW',width=1024,height=1024,x=0,y=0,
                           view2d=SimpleNamespace(region_to_view=lambda x,y:(x/1024,y/1024)))
    window_manager=SimpleNamespace(modal_handler_add=lambda op:None)
    space_data=SimpleNamespace(image=None)
    def __getattr__(self,key):
        return getattr(ctx,key)
def event(kind,value,x):
    return SimpleNamespace(type=kind,value=value,mouse_x=x,mouse_y=400,
                           mouse_region_x=x,mouse_region_y=400,ctrl=False)
test_context=UVContext()
ctx.tool_settings.use_snap_uv=False
for cancel in (True,False):
    tool=env['Probe']()
    tool.release_confirm=True
    tool.report=lambda level,message:print(level,message)
    assert tool.invoke(test_context,event('LEFTMOUSE','PRESS',400))=={'RUNNING_MODAL'}
    assert tool.modal(test_context,event('MOUSEMOVE','NOTHING',464))=={'RUNNING_MODAL'}
    assert abs(tool.current.x-tool.base.x-.0625)<1.e-6
    if cancel:
        assert tool.modal(test_context,event('ESC','PRESS',464))=={'CANCELLED'}
    else:
        assert tool.modal(test_context,event('LEFTMOUSE','RELEASE',464))=={'FINISHED'}
    assert not addon.ACTIVE
bpy.ops.object.editmode_toggle()
addon.unregister()
print('UV EVENTS PASS')
