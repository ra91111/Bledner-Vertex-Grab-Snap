# SPDX-License-Identifier: GPL-3.0-or-later
"""Run only in an isolated graphical Blender on an isolated Xvfb display."""
import bpy
import ctypes
import os
assert os.environ.get('VGS_XVFB')=='1', 'Run only under the isolated Xvfb test job'
x11=ctypes.CDLL('libX11.so.6')
xtest=ctypes.CDLL('libXtst.so.6')
x11.XOpenDisplay.restype=ctypes.c_void_p
display=ctypes.c_void_p(x11.XOpenDisplay(None))
assert display.value
import importlib.util
import sys
import traceback
from pathlib import Path
from bpy_extras.view3d_utils import location_3d_to_region_2d

bpy.context.preferences.view.show_splash=False

def exercise():
    root=Path(sys.argv[sys.argv.index('--')+1]).resolve()
    spec=importlib.util.spec_from_file_location('vertex_grab_snap',root/'__init__.py')
    addon=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=addon
    spec.loader.exec_module(addon)
    invoke_original=addon.VGS_OT_grab.invoke
    def trace(self,context,event):
        print('INVOKE',event.type,event.value,event.mouse_region_x,event.mouse_region_y,event.mouse_prev_press_x,event.mouse_prev_press_y,flush=True)
        result=invoke_original(self,context,event)
        print('RESULT',result,flush=True)
        return result
    addon.VGS_OT_grab.invoke=trace
    modal_original=addon.VGS_OT_grab.modal
    def modal(self,context,event):
        result=modal_original(self,context,event)
        if 'MOUSE' in event.type:
            print('MODAL',event.type,event.value,event.mouse_region_x,event.mouse_region_y,result,flush=True)
        return result
    addon.VGS_OT_grab.modal=modal
    addon.register()
    bpy.context.window_manager.keyconfigs.update()
    window=bpy.context.window_manager.windows[0]
    area=next(a for a in window.screen.areas if a.type=='VIEW_3D')
    region=next(r for r in area.regions if r.type=='WINDOW')
    space=area.spaces.active
    space.show_gizmo=False
    ob=bpy.data.objects['Cube']
    with bpy.context.temp_override(window=window,area=area,region=region):
        bpy.context.tool_settings.use_snap=False
        assert bpy.ops.wm.tool_set_by_id(name='vgs.object_grab')=={'FINISHED'}
        bpy.ops.object.select_all(action='DESELECT')
    yield
    for km in bpy.context.window_manager.keyconfigs.user.keymaps:
        for item in km.keymap_items:
            if item.idname=='vgs.grab':
                print('KEYMAP',km.name,item.type,item.value,item.active,flush=True)
    for _ in range(2):
        for state in (1,0):
            xtest.XTestFakeKeyEvent(display,9,state,0)
        x11.XFlush(display)
        yield
    corners=[location_3d_to_region_2d(region,space.region_3d,v.co) for v in ob.data.vertices]
    point=max(corners,key=lambda v:v.x)
    x,y=region.x+round(point.x)-3,region.y+round(point.y)
    corner=x,y
    x,y=region.x+region.width//2,region.y+region.height//2
    print('TEST REGION',region.width,region.height,x,y,corner,flush=True)
    def send(kind,value,dx=0):
        if kind=='MOUSEMOVE':
            window.cursor_warp(x+dx,y)
        else:
            xtest.XTestFakeButtonEvent(display,1,int(value=='PRESS'),0)
            x11.XFlush(display)
    send('MOUSEMOVE','NOTHING')
    yield
    print('TOOL',bpy.context.workspace.tools.from_space_view3d_mode('OBJECT').idname,flush=True)
    send('LEFTMOUSE','PRESS')
    yield
    assert not addon.ACTIVE
    send('LEFTMOUSE','RELEASE')
    yield
    click_ok=ob.select_get() and not addon.ACTIVE
    print('CLICK',click_ok,flush=True)
    if not click_ok:
        ob.select_set(True)
    x,y=corner
    send('MOUSEMOVE','NOTHING')
    yield
    print('TOOL',bpy.context.workspace.tools.from_space_view3d_mode('OBJECT').idname,flush=True)
    send('LEFTMOUSE','PRESS')
    yield
    assert not addon.ACTIVE
    send('MOUSEMOVE','NOTHING',10)
    yield
    send('MOUSEMOVE','NOTHING',24)
    yield
    send('MOUSEMOVE','NOTHING',32)
    yield
    print('DRAG',bool(addon.ACTIVE),ob.select_get(),flush=True)
    assert addon.ACTIVE, 'toolbar drag did not start'
    tool=addon.ACTIVE[0]
    assert abs(tool.start_mouse.x-(x-region.x))<1,tool.start_mouse
    send('MOUSEMOVE','NOTHING',85)
    yield
    send('LEFTMOUSE','RELEASE',85)
    yield
    assert not addon.ACTIVE and ob.location.length>.01
    assert click_ok, 'plain click did not select cube'
    # A missed grab should select the cube by box, using the original press.
    ob.location=(0,0,0)
    ob.select_set(False)
    yield
    cx,cy=region.x+region.width//2,region.y+region.height//2
    x,y=cx-145,cy-145
    send('MOUSEMOVE','NOTHING')
    yield
    send('LEFTMOUSE','PRESS')
    yield
    x,y=cx+145,cy+145
    send('MOUSEMOVE','NOTHING')
    yield
    assert addon.ACTIVE and addon.ACTIVE[0].box_end is not None
    send('LEFTMOUSE','RELEASE')
    yield
    assert ob.select_get() and not addon.ACTIVE
    print('BOX SELECT PASS',flush=True)
    print('TOOLBAR PASS',bpy.app.version_string,flush=True)

steps=exercise()
def tick():
    try:
        next(steps)
        return .65
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()
    return None

bpy.app.timers.register(tick,first_interval=2)
