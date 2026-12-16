# SPDX-License-Identifier: GPL-3.0-or-later
"""Regression checks with Blender data and simulated region events."""
from pathlib import Path
import runpy
from types import SimpleNamespace as NS
import bpy
from mathutils import Matrix, Vector

ctx=bpy.context
space=next(a.spaces.active for a in ctx.screen.areas if a.type=='VIEW_3D')
space.show_gizmo_object_translate=False
env=runpy.run_path(str(Path(__file__).with_name('drag.py')))
addon=env['addon']
addon.register()
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
bpy.ops.object.empty_add()
parent=ctx.object
parent.scale=(2,.3,-1)
parent.rotation_euler=(.3,.4,.7)
bpy.ops.mesh.primitive_cube_add(size=.1)
ob=ctx.object
ob.parent=parent
ob.matrix_parent_inverse=Matrix.Rotation(.6,4,'X')
ob.rotation_euler=(.83,1.73,3.98)
ob.scale=(-.2,.7,.5)
ob.delta_location=(.01,.04,.05)
ob.location=(.03,.04,.02)
ctx.view_layer.update()
def channels():
    return ob.location[:],ob.rotation_euler[:],ob.scale[:],ob.delta_location[:]
before=channels()
start=ob.matrix_world.translation.copy()
p=env['probe']('VERTEX',(500,500))
p.prepare_objects(ctx)
for d in [Vector((.4,.2,.1)),Vector((-.5,.07,.8))]:
    p.move(d)
    ctx.view_layer.update()
    assert (ob.matrix_world.translation-start-d).length<1e-5
p.area=NS(header_text_set=lambda text:None,tag_redraw=lambda:None)
p.cancel(ctx)
ctx.view_layer.update()
assert before==channels(),(before,channels())
assert not space.show_gizmo_object_translate
assert all(k[1]['value']=='PRESS' for k in addon.VGS_ToolBase.bl_keymap)
assert hasattr(ctx.window_manager,'vgs_timings')
class Context:
    area=NS(type='VIEW_3D',header_text_set=lambda text:None,tag_redraw=lambda:None)
    region=NS(width=1000,height=1000,x=34,y=65)
    region_data=NS(perspective_matrix=Matrix.Identity(4))
    window_manager=NS(modal_handler_add=lambda op:None)
    def __getattr__(self,key):
        return getattr(ctx,key)
c=Context()
def drag(x):
    return NS(type='LEFTMOUSE',value='CLICK_DRAG',mouse_prev_press_x=x+34,mouse_prev_press_y=590,
              mouse_x=x+114,mouse_y=590,mouse_region_x=x+80,mouse_region_y=525,ctrl=False)
def tool():
    t=env['Probe']()
    t.release_confirm=True
    t.report=lambda level,message:print(level,message)
    t.build_bounds=lambda ctx: (_ for _ in ()).throw(AssertionError('premature bounds'))
    t.raw_position=lambda mouse: t.base+Vector((.05,0,0))
    return t
bpy.ops.mesh.primitive_cube_add(size=.1)
ob=ctx.object
ctx.view_layer.update()
ctx.window_manager.vgs_settings.face_grab=False
ctx.tool_settings.use_snap=False
ctx.tool_settings.snap_elements={'VERTEX'}
for locked in [True,False]:
    ob.lock_location[0]=locked
    if not locked:
        constraint=ob.constraints.new('LIMIT_LOCATION')
    for x in [525,850]:
        assert tool().invoke(c,drag(x))=={'PASS_THROUGH'}
        assert not addon.ACTIVE
ob.constraints.remove(constraint)
mesh=bpy.data.meshes.new('Concave')
mesh.from_pydata([(.05,.05,0),(.02,0,0),(-.05,.05,0),(-.05,-.05,0),(.05,-.05,0)],[],[(0,1,2,3,4)])
ob.data=mesh
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='DESELECT')
bm=addon.bmesh.from_edit_mesh(mesh)
next(iter(bm.verts)).select_set(True)
real=addon.bmesh
calls=[]
def track(mesh,**kw):
    calls.append(kw['loop_triangles'])
    real.update_edit_mesh(mesh,**kw)
addon.bmesh=NS(from_edit_mesh=real.from_edit_mesh,update_edit_mesh=track)
for confirm in [True,False]:
    calls.clear()
    t=tool()
    e=drag(525)
    assert t.invoke(c,e)=={'RUNNING_MODAL'}
    assert tuple(t.start_mouse)==(525,525)
    e.type,e.value='MOUSEMOVE','NOTHING'
    t.modal(c,e)
    e.type,e.value=('LEFTMOUSE','RELEASE') if confirm else ('ESC','PRESS')
    assert t.modal(c,e)==({'FINISHED'} if confirm else {'CANCELLED'})
    assert calls[-1] and sum(calls)==1 and len(calls)>1,calls
bpy.ops.object.mode_set(mode='OBJECT')
addon.unregister()
assert not hasattr(ctx.window_manager,'vgs_timings')
print('INTERACTION PASS')

addon.bmesh=real
# Foreground and background share mesh data but remain independently movable.
addon.register()
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
bpy.ops.mesh.primitive_cube_add(size=.6,location=(0,0,-.5))
back=ctx.object
front=back.copy()
ctx.collection.objects.link(front)
front.location.z=.5
front.select_set(False)
ctx.view_layer.update()
def direct():
    p=env['probe']('VERTEX',(500,500))
    p.direct=True
    p.prepare_objects(ctx)
    return p
p=direct()
assert len(p.objects)==1 and p.objects[0][0]==front
assert abs(p.pick_object_face(ctx)[1].z-.8)<1e-5
p.move(Vector((.13,0,0)))
ctx.view_layer.update()
assert back.location.x==0 and abs(front.location.x-.13)<1e-5
assert back.select_get() and not front.select_get()
p.move(Vector((0,0,0)))
front.hide_set(True)
ctx.view_layer.update()
assert direct().objects[0][0]==back
front.hide_set(False)
front.hide_select=True
ctx.view_layer.update()
assert not direct().objects
print('OVERLAPPING INSTANCES PASS')

# A selected grandchild must follow its selected ancestor exactly once.
front.hide_select=False
front.select_set(True)
mid=bpy.data.objects.new('Intermediate',None)
ctx.collection.objects.link(mid)
mid.parent=back
front.parent=mid
ctx.view_layer.update()
p=env['probe']('GRID',(500,500))
p.prepare_objects(ctx)
assert len(p.objects)==1 and p.objects[0][0]==back
world=front.matrix_world.translation.copy()
delta=Vector((.1,.2,.3))
p.move(delta)
ctx.view_layer.update()
assert (front.matrix_world.translation-world-delta).length<1e-5
p.move(Vector((0,0,0)))
ctx.view_layer.update()
assert (front.matrix_world.translation-world).length<1e-6
print('NESTED SELECTION PASS')

# One grid, two faces, two UV tiles. Rejoin the shared edge and retest.
bpy.ops.mesh.primitive_grid_add(x_subdivisions=2,y_subdivisions=1,size=2)
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='SELECT')
for sync in [False,True]:
    ctx.tool_settings.use_uv_select_sync=sync
    bm=real.from_edit_mesh(ctx.object.data)
    layer=bm.loops.layers.uv.active
    for gap in [1.,0.,.0001]:
        for face in bm.faces:
            for loop in face.loops:
                x,y,_=loop.vert.co
                loop[layer].uv=((x+1)*.5+(gap if face.calc_center_median().x>0 else 0),(y+1)*.5)
        def snapshot():
            return [l[layer].uv[:] for f in bm.faces for l in f.loops]
        before=snapshot()
        p=env['probe']('VERTEX',(256,256))
        p.object_mode=False
        p.direct=p.uv=True
        p.uv_view_min=Vector((0,0))
        p.uv_view_scale=Vector((1024,512))
        p.screen=NS(areas=[])
        p.sources,p.targets=addon.ScreenIndex(2),addon.ScreenIndex(2)
        p.prepare_uv(ctx)
        p.move(Vector((.125,-.125)))
        assert sum(a!=b for a,b in zip(before,snapshot()))==(4 if gap else 8)
        p.move(Vector((0,0)))
        assert before==snapshot()
bpy.ops.object.mode_set(mode='OBJECT')
addon.unregister()
print('UV SPLIT AND JOIN PASS')
