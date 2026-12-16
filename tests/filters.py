# SPDX-License-Identifier: GPL-3.0-or-later
"""Filter and cancellation regressions in a disposable Blender session."""
from pathlib import Path
import runpy
from mathutils import Vector
import bpy
env=runpy.run_path(str(Path(__file__).with_name('drag.py')))
probe,addon=env['probe'],env['addon']
addon.register()
ctx=bpy.context
ts=ctx.tool_settings
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
def cube(x):
    bpy.ops.mesh.primitive_cube_add(size=.1,location=(x,0,0))
    return ctx.object
target=cube(.6)
other=cube(0)
moving=cube(-.6)
target.hide_select=True
ctx.view_layer.update()
failures=[]
def check(label,result):
    print(label, 'OK' if result else 'FAILED')
    if not result: failures.append(label)
def hit(p,x):
    q=Vector((x,525))
    p.prepare_object_targets(ctx,q)
    return p.targets.nearest_point(q,5) is not None
for selectable in (True,False):
    ts.use_snap_selectable=selectable
    p=probe('VERTEX',(225,525))
    p.prepare_objects(ctx)
    check('selectable only '+str(selectable),hit(p,825)==(not selectable))
    check('moving mesh excluded',not hit(p,225))
    check('ordinary target',hit(p,525))
target.hide_select=False
other.select_set(True)
ctx.view_layer.objects.active=moving
bpy.ops.object.mode_set(mode='EDIT')
bpy.ops.mesh.select_all(action='DESELECT')
for ob in (moving,other):
    bm=addon.bmesh.from_edit_mesh(ob.data)
    for v in bm.verts:
        if v.co.x<0: v.select_set(True)
del bm
for own,edit,external in [(False,True,True),(True,False,True),(True,True,False),(False,False,False),(True,True,True)]:
    ts.use_snap_self,ts.use_snap_edit,ts.use_snap_nonedit=own,edit,external
    p=probe('VERTEX',(175,525))
    p.object_mode=False
    p.prepare_edit(ctx)
    check('edit filter '+str((own,edit,external)),tuple(hit(p,x) for x in (225,525,825))==(own,edit,external))
    check('both sources retained',len(p.meshes)==2 and p.sources.nearest_point(Vector((175,525)),5) is not None)
    p.move(Vector((.17,-.28,1)))
    p.move(Vector((0,0,0)))
    check('restored edit coordinates',all(v.co==co for _,_,_,saved in p.meshes for v,co in saved))
bpy.ops.object.mode_set(mode='OBJECT')
addon.unregister()
assert not failures,failures
print('FILTER PASS')
