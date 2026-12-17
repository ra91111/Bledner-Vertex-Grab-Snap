# SPDX-License-Identifier: GPL-3.0-or-later
"""Run in a disposable Blender --factory-startup process."""
import bpy
import runpy
from pathlib import Path
from types import SimpleNamespace as NS
from mathutils import Matrix, Vector
ctx=bpy.context
env=runpy.run_path(str(Path(__file__).with_name('drag.py')))
addon=env['addon']
space=next(a.spaces.active for a in ctx.screen.areas if a.type=='VIEW_3D')
for show in (False,True):
    for move in (False,True):
        space.show_gizmo=show
        space.show_gizmo_object_translate=move
        def snapshot():
            return tuple(getattr(space,n) for n in sorted(dir(space)) if n.startswith('show_gizmo'))+(space.overlay.show_overlays,)
        initial=snapshot()
        addon.register()
        assert initial==snapshot()
        addon.unregister()
        assert initial==snapshot()
print('GIZMO LIFECYCLE PASS',flush=True)
addon.register()
ts=ctx.tool_settings
settings=ctx.window_manager.vgs_settings
ts.snap_elements_base={'FACE'}
assert 'FACE' in addon.snap_modes(ts,False,settings)
ts.use_snap=False
print('FACE ENUM PASS',flush=True)
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
bpy.ops.mesh.primitive_cube_add(size=1)
ob=ctx.object
ob.select_set(False)
ctx.view_layer.update()
class Context:
    area=NS(type='VIEW_3D',header_text_set=lambda text:None,tag_redraw=lambda:None)
    region=NS(width=1000,height=1000,x=0,y=0)
    region_data=NS(perspective_matrix=Matrix.Identity(4))
    window_manager=NS(modal_handler_add=lambda op:None)
    def __getattr__(self,key):
        return getattr(ctx,key)
c=Context()
def event(x,y):
    return NS(type='LEFTMOUSE',value='CLICK_DRAG',mouse_prev_press_x=x,mouse_prev_press_y=y,
              mouse_x=x+30,mouse_y=y,mouse_region_x=x+30,mouse_region_y=y,ctrl=False)
for face in (True,False):
    settings.direct_grab=True
    settings.face_grab=face
    for x,y,kind in [(250,250,'Vertex'),(500,500,'Face')]:
        p=env['probe']('VERTEX',(x,y))
        p.release_confirm=True
        p.report=lambda level,message:print(level,message)
        result=p.invoke(c,event(x,y))
        print('Direct',face,kind,result,flush=True)
        assert result=={'RUNNING_MODAL'} and p.source_kind==kind
        p.move(Vector((.2,0,0)))
        assert abs(ob.location.x-.2)<1e-6 and not ob.select_get()
        p.cancel(c)
        assert ob.location.length==0 and not addon.ACTIVE
assert not any(k[1].get('ctrl') for k in addon.VGS_ToolBase.bl_keymap)
addon.unregister()
print('REVIEW PASS')
