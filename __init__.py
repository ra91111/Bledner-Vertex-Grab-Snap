# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 Peter Gatchev
import math
from time import perf_counter
from pathlib import Path
from array import array
import numpy as np
import bpy
import bmesh
import gpu
import blf
from gpu_extras.batch import batch_for_shader
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from bpy_extras import view3d_utils
from bpy.props import BoolProperty, IntProperty, PointerProperty
from bpy.types import Operator, PropertyGroup, WorkSpaceTool

POINT_CHUNK = 65_536
EDGE_CHUNK = 32_768
EDGE_BLOCK = 2_048
PROJECTION_CHUNK = 200_000
HEAVY_SELECTION = 10_000
DRAG_INTERVAL = 1.0 / 60.0
REGISTERED_TOOLS = []
ACTIVE = []


def quantize(v, step):
    return math.floor(v / step + 0.5) * step


class PointBlocks:
    """Compact screen-X sorted blocks; exact radius/depth queries, no sampling."""
    def __init__(self):
        self.blocks = []
        self.pending = array('d')
        self.row_batches = []
        self.row_count = 0

    def add(self, screen, world, depth):
        # The sixth column is depth. 2D world coordinates get a zero Z.
        self.pending.extend((screen[0], screen[1], world[0], world[1],
                             world[2] if len(world)==3 else 0.0, depth))
        if len(self.pending) >= POINT_CHUNK*6:
            self.flush()

    def flush(self):
        if self.pending:
            rows = np.frombuffer(self.pending, dtype=np.float64).reshape(-1,6).copy()
            self.pending = array('d')
            self.add_rows(rows)
        self.flush_batches()

    def flush_batches(self):
        if self.row_batches:
            rows = np.concatenate(self.row_batches, axis=0)
            self.row_batches = []
            self.row_count = 0
            self.store_rows(rows)

    def add_rows(self, rows):
        if not len(rows):
            return
        if len(rows) < POINT_CHUNK:
            self.row_batches.append(rows)
            self.row_count += len(rows)
            if self.row_count >= POINT_CHUNK:
                self.flush_batches()
            return
        self.flush_batches()
        self.store_rows(rows)

    def store_rows(self, rows):
        for start in range(0,len(rows),POINT_CHUNK):
            part = rows[start:start+POINT_CHUNK]
            if not len(part):
                continue
            order = np.argsort(part[:,0], kind='stable')
            sorted_rows = np.ascontiguousarray(part[order])
            self.blocks.append((np.ascontiguousarray(sorted_rows[:,0]),sorted_rows))

    def nearest(self, p, radius, dimensions):
        self.flush()
        px,py = p
        best = None
        best_d = radius*radius
        best_depth = math.inf
        for xs,rows in self.blocks:
            lo = np.searchsorted(xs,px-radius,side='left')
            hi = np.searchsorted(xs,px+radius,side='right')
            if hi<=lo:
                continue
            part = rows[lo:hi]
            dy = part[:,1]-py
            dx = part[:,0]-px
            ds = dx*dx+dy*dy
            d = float(ds.min())
            if d>best_d:
                continue
            ties = np.flatnonzero(ds==d)
            i = int(ties[np.argmin(part[ties,5])])
            depth = float(part[i,5])
            if d<best_d or (d==best_d and depth<best_depth):
                best_d,best_depth,best = d,depth,part[i,2:2+dimensions]
        return None if best is None else (math.sqrt(best_d),Vector(tuple(best)),best_depth)


class EdgeBlocks:
    """Compact exact screen-space segment queries; no edge sampling or hash duplication."""
    def __init__(self):
        self.blocks = []
        self.pending = array('d')
        self.row_batches = []
        self.row_count = 0

    def add(self, sa, sb, a, b, wa, wb):
        self.pending.extend((sa[0],sa[1],sb[0],sb[1],a[0],a[1],a[2] if len(a)==3 else 0.,
                             b[0],b[1],b[2] if len(b)==3 else 0.,wa,wb))
        if len(self.pending)>=EDGE_CHUNK*12:
            self.flush()

    def flush(self):
        if self.pending:
            rows=np.frombuffer(self.pending,dtype=np.float64).reshape(-1,12).copy()
            self.pending=array('d')
            self.add_rows(rows)
        self.flush_batches()

    def flush_batches(self):
        if self.row_batches:
            rows = np.concatenate(self.row_batches, axis=0)
            self.row_batches = []
            self.row_count = 0
            self.store_rows(rows)

    def add_rows(self, rows):
        if not len(rows):
            return
        if len(rows) < EDGE_CHUNK:
            self.row_batches.append(rows)
            self.row_count += len(rows)
            if self.row_count >= EDGE_CHUNK:
                self.flush_batches()
            return
        self.flush_batches()
        self.store_rows(rows)

    def store_rows(self, rows):
        for start in range(0,len(rows),EDGE_CHUNK):
            part=rows[start:start+EDGE_CHUNK]
            # Spatial grouping makes most blocks cheap to reject. No segments are discarded.
            order=np.argsort(part[:,0]+part[:,2],kind='stable')
            for i in range(0,len(order),EDGE_BLOCK):
                r=np.ascontiguousarray(part[order[i:i+EDGE_BLOCK]])
                bounds=(min(r[:,0].min(),r[:,2].min()),max(r[:,0].max(),r[:,2].max()),
                        min(r[:,1].min(),r[:,3].min()),max(r[:,1].max(),r[:,3].max()))
                self.blocks.append((bounds,r))

    def nearest(self,p,radius,dimensions,midpoint=False):
        self.flush()
        px,py=p
        best=None
        best_d=radius*radius
        for (xmin,xmax,ymin,ymax),r in self.blocks:
            rr=math.sqrt(best_d)
            if xmax<px-rr or xmin>px+rr or ymax<py-rr or ymin>py+rr:
                continue
            # Bounding-box pruning before exact distance calculations.
            mask=((np.maximum(r[:,0],r[:,2])>=px-rr)&(np.minimum(r[:,0],r[:,2])<=px+rr)&
                  (np.maximum(r[:,1],r[:,3])>=py-rr)&(np.minimum(r[:,1],r[:,3])<=py+rr))
            if not mask.any():
                continue
            q=r[mask]
            ax,ay,bx,by=q[:,:4].T
            dx,dy=bx-ax,by-ay
            wa,wb=q[:,10],q[:,11]
            if midpoint:
                den=wa+wb
                t=np.divide(wb,den,out=np.full_like(wb,.5),where=den>1e-12)
                u=None
            else:
                t=np.clip(((px-ax)*dx+(py-ay)*dy)/np.maximum(dx*dx+dy*dy,1e-12),0.,1.)
                den=(1-t)*wb+t*wa
                u=np.divide(t*wa,den,out=t.copy(),where=np.abs(den)>1e-12)
            ds=(ax+dx*t-px)**2+(ay+dy*t-py)**2
            i=int(np.argmin(ds)); d=float(ds[i])
            if d<best_d or (d==best_d and best is None):
                f=.5 if midpoint else float(u[i])
                a=q[i,4:4+dimensions]; b=q[i,7:7+dimensions]
                best_d,best=d,a+(b-a)*f
        return None if best is None else (math.sqrt(best_d),Vector(tuple(best)))


class LocalProjection:
    """Per-drag screen coordinates and conservative block bounds for one mesh."""
    block = 256

    def __init__(self,local,mat,combined,u,v,w,sx,sy,mesh,points,edges):
        self.local,self.mat,self.z = local,mat,combined[2]
        self.w = w
        divisor=np.where(w>1.e-8,w,1.)
        self.x=(u/divisor+1)*sx
        self.y=(v/divisor+1)*sy
        self.valid=w>1.e-8
        self.bounds=(self.x.min(),self.x.max(),self.y.min(),self.y.max()) if len(w) else (0,0,0,0)
        self.point_boxes=self.boxes(self.x,self.y) if points else None
        self.pairs=None
        self.anchor=None
        self.size=local.nbytes+len(w)*25
        if edges and len(mesh.edges):
            pairs=np.empty((len(mesh.edges),2),dtype=np.int32)
            mesh.edges.foreach_get('vertices',pairs.ravel())
            if not self.valid.all():
                pairs=pairs[self.valid[pairs[:,0]]&self.valid[pairs[:,1]]]
            if len(pairs):
                self.pairs=pairs
                self.size+=pairs.nbytes
                # Both endpoints contribute, so long edges crossing the pick
                # square survive even when neither endpoint is close.
                self.edge_boxes=self.boxes(self.x[pairs.ravel()],self.y[pairs.ravel()],2)

    def boxes(self,x,y,stride=1):
        starts=np.arange(0,len(x),self.block*stride)
        return (np.minimum.reduceat(x,starts),np.maximum.reduceat(x,starts),
                np.minimum.reduceat(y,starts),np.maximum.reduceat(y,starts))

    def indices(self,boxes,p,radius,count):
        left,right,bottom,top=boxes
        mask=(left<=p.x+radius)&(right>=p.x-radius)&(bottom<=p.y+radius)&(top>=p.y-radius)
        if mask.all():
            return slice(None)
        ids=(np.flatnonzero(mask)[:,None]*self.block+np.arange(self.block)).ravel()
        return ids[ids<count]

    def nearest_point(self,p,radius):
        if self.point_boxes is None:
            return None
        ids=self.indices(self.point_boxes,p,radius+.001,len(self.x))
        ds=(self.x[ids]-p.x)**2+(self.y[ids]-p.y)**2
        if not len(ds):
            return None
        ds[~self.valid[ids]]=np.inf
        d=ds.min()
        if d>radius*radius:
            return None
        ties=np.flatnonzero(ds==d)
        if not isinstance(ids,slice):
            ties=ids[ties]
        depths=(self.local[ties] @ self.z[:3]+self.z[3])/self.w[ties]
        k=int(depths.argmin())
        world=self.mat[:3,:3] @ self.local[ties[k]]+self.mat[:3,3]
        return math.sqrt(d),Vector(tuple(world)),float(depths[k])

    def segments(self,p,radius):
        ids=self.indices(self.edge_boxes,p,radius,len(self.pairs))
        pairs=self.pairs[ids]
        if len(pairs)<2048:
            return pairs
        x,y=p
        code=(self.x<x-radius).astype(np.uint8)
        code|=(self.x>x+radius).astype(np.uint8)<<1
        code|=(self.y<y-radius).astype(np.uint8)<<2
        code|=(self.y>y+radius).astype(np.uint8)<<3
        a,b=pairs.T
        return pairs[(code[a]&code[b])==0]

    def distance_squared(self,p):
        x0,x1,y0,y1=self.bounds
        return max(x0-p.x,0.,p.x-x1)**2+max(y0-p.y,0.,p.y-y1)**2

    def nearest_edge(self,p,radius,midpoint):
        if self.pairs is None:
            return None
        if self.anchor is None or (p-self.anchor).length_squared>16:
            self.anchor=p.copy()
            self.narrow=self.segments(p,6.001)
        hit=self.closest(self.narrow,p,min(2.,radius),midpoint)
        if hit is not None or radius<=2:
            return hit
        return self.closest(self.segments(p,radius+.001),p,radius,midpoint)

    def closest(self,pairs,p,radius,midpoint):
        if not len(pairs):
            return None
        a,b=pairs.T
        ax,ay=self.x[a],self.y[a]
        dx,dy=self.x[b]-ax,self.y[b]-ay
        if midpoint:
            t=self.w[b]/(self.w[a]+self.w[b])
        else:
            t=np.clip(((p.x-ax)*dx+(p.y-ay)*dy)/np.maximum(dx*dx+dy*dy,1.e-12),0.,1.)
        ds=(ax+dx*t-p.x)**2+(ay+dy*t-p.y)**2
        i=int(ds.argmin())
        if ds[i]>radius*radius:
            return None
        ia,ib=a[i],b[i]
        f=.5 if midpoint else t[i]*self.w[ia]/((1-t[i])*self.w[ib]+t[i]*self.w[ia])
        point=self.local[ia].astype(float)*(1-f)+self.local[ib].astype(float)*f
        world=self.mat[:3,:3] @ point+self.mat[:3,3]
        return math.sqrt(ds[i]),Vector(tuple(world))


class ScreenIndex:
    def __init__(self, dimensions=3):
        self.projections = []
        self.points = PointBlocks()
        self.dimensions = dimensions
        self.edges = EdgeBlocks()

    def point(self, screen, world, depth=0.0):
        if screen is not None:
            self.points.add(screen,world,depth)

    def edge(self, sa, sb, a, b, wa=1.0, wb=1.0):
        if sa is not None and sb is not None:
            self.edges.add(sa,sb,a,b,wa,wb)

    def nearest_point(self,p,radius):
        hit = self.points.nearest(p,radius,self.dimensions)
        for projection in self.projections:
            candidate=projection.nearest_point(p,radius if hit is None else hit[0]+1.e-8)
            if candidate and (hit is None or (candidate[0],candidate[2])<(hit[0],hit[2])):
                hit=candidate
        return hit

    def nearest_edge(self,p,radius,midpoint=False):
        hit = self.edges.nearest(p,radius,self.dimensions,midpoint)
        # Query the closest bounds first and retain the original tie order.
        rank=-1
        limit=radius if hit is None else hit[0]
        for lower,i in sorted((proj.distance_squared(p),i) for i,proj in enumerate(self.projections)):
            if lower>(limit+.001)**2:
                break
            candidate=self.projections[i].nearest_edge(p,limit,midpoint)
            if candidate and (hit is None or (candidate[0],i)<(limit,rank)):
                hit,rank,limit=candidate,i,candidate[0]
        return hit


def source_pick_radii(radius):
    # Vertex and midpoint are deliberate point targets, not arbitrary segments.
    # Keep a generous corner zone, with a smaller midpoint zone so the rest
    # of the edge remains easy to grab. Scale both with the user's pick radius.
    return min(radius, max(4.0, radius * 7.0 / 10.0)), min(radius, max(3.0, radius * 48.0 / 100.0))


def pick_source(index, mouse, radius):
    vertex_radius, midpoint_radius = source_pick_radii(radius)
    hit = index.nearest_point(mouse, vertex_radius)
    if hit is not None:
        return hit, 'Vertex'
    hit = index.nearest_edge(mouse, midpoint_radius, True)
    if hit is not None:
        return hit, 'Midpoint'
    hit = index.nearest_edge(mouse, radius)
    if hit is not None:
        return hit, 'Edge'
    hit = index.nearest_point(mouse, radius)
    return (hit, 'Vertex') if hit is not None else (None, 'Free')


class VGS_Settings(PropertyGroup):
    direct_grab: BoolProperty(name='Direct Grab',description='Drag the visible mesh surface or UV island under the pointer without changing selection',default=False)

    radius: IntProperty(name='Pick Radius', description='Screen-space radius for grabbing vertices, edge midpoints and edges, and for snap targets', default=64, min=4, max=128, subtype='PIXEL')
    face_grab: BoolProperty(name='Face Grab', description='In Object Mode, drag the exact surface point under the mouse when no nearby vertex or edge is picked', default=True)
    uv_edges: BoolProperty(name='UV Edges',description='Include visible UV edges as snap targets alongside the native UV settings',default=False)
    uv_midpoint: BoolProperty(name='UV Midpoints',description='Include visible UV edge centers as snap targets alongside the native UV settings',default=False)
    floor_grid: BoolProperty(name='Floor Grid', description='In perspective, absolute Grid snaps the grabbed point to the XY floor; turn off to preserve the view plane', default=True)


def as_set(value):
    return {value} if isinstance(value, str) else set(value)


def snap_modes(ts, uv, settings):
    if uv:
        modes=set(as_set(ts.snap_uv_element))
        if settings.uv_edges:
            modes.add('EDGE')
        if settings.uv_midpoint:
            modes.add('EDGE_MIDPOINT')
        return modes
    return as_set(ts.snap_elements_base if hasattr(ts, "snap_elements_base") else ts.snap_elements)


def snapping_enabled(ts, uv, ctrl):
    enabled = bool(ts.use_snap_uv if uv else ts.use_snap)
    return (enabled != bool(ctrl)) and (uv or getattr(ts, 'use_snap_translate', True))


def edit_objects(context):
    return [ob for ob in context.objects_in_mode_unique_data if ob.type == 'MESH']


def legacy_uv_selection(loop, layer, mode):
    uv = loop[layer]
    if mode == 'EDGE':
        return bool(uv.select or uv.select_edge or loop.link_loop_prev[layer].select_edge)
    return bool(uv.select)


class VGS_OT_grab(Operator):
    bl_idname = 'vgs.grab'
    bl_label = 'Vertex Grab Snap'
    bl_description = 'Grab a selected vertex, edge or object face and snap the selection from that point'
    bl_options = {'UNDO', 'BLOCKING'}
    release_confirm: BoolProperty(default=False, options={'SKIP_SAVE', 'HIDDEN'})

    @classmethod
    def poll(cls, context):
        if not context.area or not context.region or context.region.type != 'WINDOW':
            return False
        if context.area.type == 'VIEW_3D':
            return context.mode in {'OBJECT', 'EDIT_MESH'}
        return (context.area.type == 'IMAGE_EDITOR' and context.mode == 'EDIT_MESH'
                and context.area.ui_type == 'UV')

    def project(self, w):
        if self.uv:
            p = Vector(((w.x-self.uv_view_min.x)*self.uv_view_scale.x, (w.y-self.uv_view_min.y)*self.uv_view_scale.y))
            return p, 1.0, 0.0
        clip = self.projection @ w.to_4d()
        if clip.w <= 1e-8:
            return None, 1.0, 0.0
        p = Vector(((clip.x/clip.w+1)*self.region.width*0.5,
                    (clip.y/clip.w+1)*self.region.height*0.5))
        return p, clip.w, clip.z/clip.w

    def add_point(self, index, w, projected=None):
        p, _, depth = projected if projected is not None else self.project(w)
        if p is None:
            return
        if index is self.sources:
            if abs(p.x-self.start_mouse.x)>self.pick_radius or abs(p.y-self.start_mouse.y)>self.pick_radius:
                return
        elif not (-128 <= p.x <= self.region.width+128 and -128 <= p.y <= self.region.height+128):
            return
        index.point(p, w, depth)

    def add_edge(self, a, b, pa=None, pb=None, index=None):
        pa = pa if pa is not None else self.project(a)
        pb = pb if pb is not None else self.project(b)
        sa, wa, _ = pa
        sb, wb, _ = pb
        if sa is None or sb is None:
            return
        if (max(sa.x,sb.x)<-128 or min(sa.x,sb.x)>self.region.width+128 or
                max(sa.y,sb.y)<-128 or min(sa.y,sb.y)>self.region.height+128):
            return
        index = self.targets if index is None else index
        if index is self.sources:
            x,y = self.start_mouse
            r = self.pick_radius
            if max(sa.x,sb.x)<x-r or min(sa.x,sb.x)>x+r or max(sa.y,sb.y)<y-r or min(sa.y,sb.y)>y+r:
                return
        index.edge(sa, sb, a, b, wa, wb)

    def add_face(self, points):
        if len(points) < 3:
            return
        if self.need_face_centers:
            self.add_point(self.face_centers, sum(points, Vector((0,0,0))) / len(points))
        if self.need_faces and not self.object_mode:
            start = len(self.face_vertices)
            self.face_vertices.extend(points)
            self.face_polygons.append(tuple(range(start, start+len(points))))

    def object_geometry(self, ob, depsgraph, index, edges, points=True, dense=False):
        ev = ob.evaluated_get(depsgraph)
        mesh = ev.data
        if not isinstance(mesh, bpy.types.Mesh):
            return
        n = len(mesh.vertices)
        self.count_geometry(n)
        if not n:
            return
        source = index is self.sources
        need_p = points and (source or self.need_points)
        need_e = edges and (source or self.need_edges)
        need_f = not source and self.need_face_centers
        mat = np.asarray(ev.matrix_world,dtype=np.float64)
        proj = np.asarray(self.projection,dtype=np.float64)
        combined = proj @ mat
        # Blender's foreach_get transfers mesh data in C rather than calling
        # the Python RNA accessor for every vertex.
        # Reuse local coordinates for linked small meshes within this drag.
        # Evaluated mesh identity separates distinct modifier results.
        cache = getattr(self, 'small_mesh_cache', None)
        key=mesh.as_pointer() if cache is not None and n<=1024 else None
        local=cache.get(key) if key is not None else None
        if local is None:
            local = np.empty((n,3),dtype=np.float32)
            mesh.vertices.foreach_get('co',local.ravel())
            if cache is not None and n <= 1024 and len(cache) < 512:
                cache[key] = local
        if (source and n >= 1024) or dense:
            # Reject points outside the pick square before allocating world/screen rows.
            x,y = self.start_mouse
            r = self.pick_radius
            sx,sy = self.region.width*.5,self.region.height*.5
            def component(i):
                return np.einsum('ij,j->i',local,combined[i,:3]) + combined[i,3]
            w = component(3)
            u = component(0)
            v = component(1)
            if dense:
                return LocalProjection(local,mat,combined,u,v,w,sx,sy,mesh,need_p,need_e)
            code = (u < ((x-r-.001)/sx-1)*w).astype(np.uint8)
            code |= (u > ((x+r+.001)/sx-1)*w).astype(np.uint8) << 1
            code |= (v < ((y-r-.001)/sy-1)*w).astype(np.uint8) << 2
            code |= (v > ((y+r+.001)/sy-1)*w).astype(np.uint8) << 3
            if need_p:
                ids = np.flatnonzero((code == 0) & (w > 1e-8))
                if len(ids):
                    if source and len(ids)>128:
                        ds=((u[ids]/w[ids]+1)*sx-x)**2+((v[ids]/w[ids]+1)*sy-y)**2
                        ids=ids[ds==ds.min()]
                    pts = local[ids]
                    screen = np.column_stack(((u[ids]/w[ids]+1)*sx,(v[ids]/w[ids]+1)*sy))
                    index.points.add_rows(np.column_stack((screen,pts @ mat[:3,:3].T+mat[:3,3],
                        (pts @ combined[2,:3]+combined[2,3])/w[ids])))
            if need_e and len(mesh.edges):
                pairs = np.empty((len(mesh.edges),2),dtype=np.int32)
                mesh.edges.foreach_get('vertices',pairs.ravel())
                # Long edges crossing the square survive even with both endpoints outside.
                for start in range(0,len(pairs),PROJECTION_CHUNK):
                    a,b = pairs[start:start+PROJECTION_CHUNK].T
                    keep = (code[a] & code[b]) == 0
                    a,b = a[keep],b[keep]
                    front = (w[a]>1e-8) & (w[b]>1e-8)
                    a,b = a[front],b[front]
                    if len(a):
                        index.edges.add_rows(np.column_stack(((u[a]/w[a]+1)*sx,(v[a]/w[a]+1)*sy,
                            (u[b]/w[b]+1)*sx,(v[b]/w[b]+1)*sy,local[a] @ mat[:3,:3].T+mat[:3,3],
                            local[b] @ mat[:3,:3].T+mat[:3,3],w[a],w[b])))
            return
        world_all = np.empty((n,3),dtype=np.float64) if need_e or need_f else None
        screen_all = np.empty((n,2),dtype=np.float64) if need_e else None
        weight_all = np.empty(n,dtype=np.float64) if need_e else None
        if source:
            x,y = self.start_mouse
            r = self.pick_radius
            xmin,xmax,ymin,ymax = x-r,x+r,y-r,y+r
        else:
            xmin,xmax,ymin,ymax = -128,self.region.width+128,-128,self.region.height+128
        for start in range(0,n,PROJECTION_CHUNK):
            stop = min(n,start+PROJECTION_CHUNK)
            chunk = local[start:stop]
            world = chunk @ mat[:3,:3].T + mat[:3,3] if world_all is not None else None
            if world_all is not None:
                world_all[start:stop] = world
            if not (need_p or need_e):
                continue
            clip = chunk @ combined[:,:3].T + combined[:,3]
            weights = clip[:,3]
            valid = weights>1e-8
            divisor = np.where(valid,weights,1.0)
            screen = (clip[:,:2]/divisor[:,None]+1.0)*np.array((self.region.width*.5,self.region.height*.5))
            if need_e:
                screen_all[start:stop] = screen
                weight_all[start:stop] = weights
            if need_p:
                mask = valid & (screen[:,0]>=xmin) & (screen[:,0]<=xmax) & (screen[:,1]>=ymin) & (screen[:,1]<=ymax)
                if mask.any():
                    selected_world = world[mask] if world is not None else chunk[mask] @ mat[:3,:3].T + mat[:3,3]
                    rows = np.column_stack((screen[mask],selected_world,clip[mask,2]/weights[mask]))
                    index.points.add_rows(rows)
        del local
        if need_e and len(mesh.edges):
            endpoints = np.empty((len(mesh.edges),2),dtype=np.int32)
            mesh.edges.foreach_get('vertices',endpoints.ravel())
            for start in range(0,len(endpoints),PROJECTION_CHUNK):
                pairs = endpoints[start:start+PROJECTION_CHUNK]
                a,b = pairs[:,0],pairs[:,1]
                sa,sb = screen_all[a],screen_all[b]
                mask = ((weight_all[a]>1e-8)&(weight_all[b]>1e-8)&
                        (np.maximum(sa[:,0],sb[:,0])>=xmin)&(np.minimum(sa[:,0],sb[:,0])<=xmax)&
                        (np.maximum(sa[:,1],sb[:,1])>=ymin)&(np.minimum(sa[:,1],sb[:,1])<=ymax))
                if mask.any():
                    ai,bi=a[mask],b[mask]
                    rows=np.column_stack((screen_all[ai],screen_all[bi],world_all[ai],world_all[bi],weight_all[ai],weight_all[bi]))
                    index.edges.add_rows(rows)
        if need_f and len(mesh.polygons):
            # Batch n-gon centers without using a Python loop per polygon.
            starts=np.empty(len(mesh.polygons),dtype=np.int32)
            loops=np.empty(len(mesh.loops),dtype=np.int32)
            mesh.polygons.foreach_get('loop_start',starts)
            mesh.loops.foreach_get('vertex_index',loops)
            sizes=np.diff(np.append(starts,len(loops)))
            centers=np.add.reduceat(world_all[loops],starts,axis=0)/sizes[:,None]
            clip=centers @ proj[:,:3].T+proj[:,3]
            valid=clip[:,3]>1.e-8
            xyz=clip[valid,:3]/clip[valid,3,None]
            xy=(xyz[:,:2]+1.)*(self.region.width*.5,self.region.height*.5)
            self.face_centers.points.add_rows(np.column_stack((xy,centers[valid],xyz[:,2])))

    def count_geometry(self, amount):
        # Count only for performance heuristics, never reject a mesh by count.
        self.geometry_count += amount

    def prepare_objects(self, context):
        if getattr(self,'direct',False):
            origin,direction=self.ray(self.start_mouse)
            hit,location,_,_,obj,matrix=context.scene.ray_cast(context.evaluated_depsgraph_get(),origin,direction)
            if not hit or obj is None:
                return
            obj=getattr(obj,'original',obj)
            if (obj.type!='MESH' or obj not in context.visible_objects or obj.hide_select
                    or obj not in context.selectable_objects or
                    not np.allclose(matrix,obj.matrix_world,atol=1.e-5,rtol=1.e-6)):
                return
            selected={obj}
            self.direct_location=location.copy()
        else:
            selected = set(context.selected_objects)
        if not selected:
            return
        self.blocked = any(not ob.is_editable or any(ob.lock_location) or ob.constraints for ob in selected)
        # Selected descendants already move with a selected ancestor.
        for ob in selected:
            parent = ob.parent
            while parent and parent not in selected:
                parent = parent.parent
            if parent is None and not ob.hide_get() and ob.is_editable:
                # Translate only location channels. Preserve signed scale, rotation and deltas.
                inverse = None
                if ob.parent:
                    try:
                        if ob.parent_type == 'OBJECT':
                            inverse = (ob.parent.matrix_world @ ob.matrix_parent_inverse).to_3x3().inverted()
                        else:
                            # Bone and vertex parents have an additional attachment transform.
                            inverse = ob.matrix_basis.to_3x3() @ ob.matrix_world.to_3x3().inverted()
                    except ValueError:
                        self.blocked = True
                self.objects.append((ob, ob.location.copy(), inverse))
        dg = context.evaluated_depsgraph_get()
        sources = [ob for ob in selected if ob.type=='MESH' and
                   self.in_bounds(self.screen_bounds(ob.evaluated_get(dg)),self.start_mouse)]
        # Vertex is the first-priority source. Only inspect edges if no close vertex won.
        for ob in sources:
            self.object_geometry(ob,dg,self.sources,False)
        if self.sources.nearest_point(self.start_mouse,source_pick_radii(self.pick_radius)[0]) is None:
            for ob in sources:
                self.object_geometry(ob,dg,self.sources,True,points=False)
        self.begin_targets(context,selected)

    def begin_targets(self,context,excluded):
        self.object_target_candidates = []
        self.dense_targets = []
        self.search_center = None
        self.dense_cache = {}
        self.cache_bytes = 0
        self.dense_reads = 0
        self.nearby = []
        self.bounds_table = None
        self.excluded = excluded
        self.defer_targets = False
        if not self.need_targets or (not self.object_mode and not context.tool_settings.use_snap_nonedit):
            return
        # A miss or blocked drag must never scan the scene for targets.
        self.defer_targets = True

    def build_bounds(self,context):
        self.defer_targets = False
        dg=context.evaluated_depsgraph_get()
        meshes = []
        boxes = {}
        local = []
        rows = []
        selectable=set(context.selectable_objects) if context.tool_settings.use_snap_selectable else None
        for ob in context.visible_objects:
            if selectable is not None and ob not in selectable:
                continue
            if ob.type!='MESH' or ob in self.excluded:
                continue
            if self.object_mode:
                parent = ob.parent
                while parent and parent not in self.excluded:
                    parent=parent.parent
                if parent is not None:
                    continue
            ev=ob.evaluated_get(dg)
            # Evaluated mesh identity distinguishes different modifier results.
            data=ev.data
            box=boxes.get(data)
            if box is None:
                corners=ev.bound_box
                box=tuple(corners[0])+tuple(corners[6])
                boxes[data]=box
            local.append(box)
            m=ev.matrix_world
            rows.append(m[0][:]+m[1][:]+m[2][:])
            meshes.append(ob)
        if not meshes:
            return
        # Apply the camera matrix in batches. Bound x,y,w separately, including
        # each transformed half axis. A box crossing the eye plane stays eligible.
        box=np.asarray(local,dtype=np.float64)
        mid=(box[:,:3]+box[:,3:])*.5
        half=np.abs(box[:,:3]-box[:,3:])*.5
        view=np.asarray(self.projection,dtype=np.float64)[[0,1,3]]
        matrices=np.asarray(rows,dtype=np.float64).reshape(-1,3,4)
        clip=view[:,:3] @ matrices
        center=np.einsum('ijk,ik->ij',clip[:,:,:3],mid)+clip[:,:,3]+view[:,3]
        extent=np.einsum('ijk,ik->ij',np.abs(clip[:,:,:3]),half)
        lo,hi=center-extent,center+extent
        unknown=(box==-1).all(axis=1)|~np.isfinite(center+extent).all(axis=1)
        near=np.maximum(lo[:,2:3],1.e-8)
        far=np.maximum(hi[:,2:3],1.e-8)
        scale=np.array([self.region.width*.5,self.region.height*.5])
        lower=(lo[:,:2]/np.where(lo[:,:2]<0,near,far)+1)*scale
        upper=(hi[:,:2]/np.where(hi[:,:2]>0,near,far)+1)*scale
        uncertain=unknown|(lo[:,2]<=1.e-7)
        lower[uncertain]=-np.inf
        upper[uncertain]=np.inf
        keep=unknown|(hi[:,2]>1.e-8)
        ids=np.flatnonzero(keep)
        self.object_target_candidates=[meshes[i] for i in ids]
        self.bounds_table=np.ascontiguousarray(np.column_stack((lower[ids],upper[ids])).T)
        self.remaining=np.ones(len(ids),dtype=bool)

    def query_targets(self,mouse):
        if self.bounds_table is None:
            return []
        # Reuse a conservative shortlist, never the last exact hit. A large
        # cursor jump or release refreshes the shortlist before snapping.
        x,y=mouse
        if self.search_center is None or (mouse-self.search_center).length_squared>48**2:
            self.search_center=mouse.copy()
            left,bottom,right,top=self.bounds_table
            r=self.pick_radius+50
            ids=np.flatnonzero(self.remaining & (left<=x+r) & (right>=x-r) &
                               (bottom<=y+r) & (top>=y-r))
            self.nearby=[(i,(left[i],right[i],bottom[i],top[i])) for i in ids]
        hits=[]
        pending=[]
        for i,bounds in self.nearby:
            if self.in_bounds(bounds,mouse):
                hits.append((bounds,self.object_target_candidates[i]))
                self.remaining[i]=False
            else:
                pending.append((i,bounds))
        self.nearby=pending
        return hits

    def pick_object_face(self, context):
        if getattr(self,'direct',False):
            return (0.,self.direct_location.copy(),0.)
        # The scene ray cast uses Blender's evaluated geometry acceleration.
        # No Python polygon traversal, additional BVH, or vertex count cutoff.
        # Only the foremost visible selected mesh is accepted as a face source.
        origin, direction = self.ray(self.start_mouse)
        dg = context.evaluated_depsgraph_get()
        hit, location, _normal, _face_index, ob, _matrix = context.scene.ray_cast(dg, origin, direction)
        if not hit or ob is None:
            return None
        original = getattr(ob, 'original', ob)
        if (original.type != 'MESH' or original not in context.selected_objects
                or original not in context.visible_objects):
            return None
        projected, _, depth = self.project(location)
        if projected is None:
            return None
        return (0.0, location.copy(), depth)

    def screen_bounds(self, ev):
        corners = ev.bound_box
        if not corners or all(tuple(c)==(-1,-1,-1) for c in corners):
            return None
        transform = self.projection @ ev.matrix_world
        clips = [transform @ Vector(c).to_4d() for c in corners]
        if any(c.w <= 1e-7 for c in clips):
            return None
        xs = [(c.x/c.w+1)*self.region.width*.5 for c in clips]
        ys = [(c.y/c.w+1)*self.region.height*.5 for c in clips]
        return min(xs),max(xs),min(ys),max(ys)

    def in_bounds(self, bounds, mouse):
        if bounds is None:
            return True
        x,y = mouse
        r = self.pick_radius+2
        return bounds[0]-r <= x <= bounds[1]+r and bounds[2]-r <= y <= bounds[3]+r

    def prepare_object_targets(self,context,mouse):
        # Only index a target once per drag, on first proximity (including release).
        if self.defer_targets:
            self.build_bounds(context)
        dg = None
        # No evaluated mesh references or pointer lookups across dependency graph updates.
        self.small_mesh_cache={}
        for bounds,ob in self.query_targets(mouse):
            if dg is None:
                dg=context.evaluated_depsgraph_get()
            if self.need_faces:
                self.ray_targets.append((bounds,ob))
            if self.need_points or self.need_edges or self.need_face_centers:
                if not self.need_face_centers and len(ob.evaluated_get(dg).data.vertices)>=32768:
                    self.dense_targets.append((bounds,ob))
                else:
                    self.object_geometry(ob,dg,self.targets,True)
            self.loaded += 1
        self.small_mesh_cache.clear()
        # Keep projected arrays through the drag. Moving the pointer changes
        # only which blocks are queried, even across a fully zoomed viewport.
        if self.dense_targets:
            active=[]
            for bounds,ob in self.dense_targets:
                if not self.in_bounds(bounds,mouse):
                    continue
                projection=self.dense_cache.pop(ob,None)
                if projection is None:
                    if dg is None:
                        dg=context.evaluated_depsgraph_get()
                    projection=self.object_geometry(ob,dg,self.targets,True,dense=True)
                    if projection is None:
                        continue
                    self.dense_reads+=1
                    self.cache_bytes+=projection.size
                self.dense_cache[ob]=projection
                active.append(projection)
            self.targets.projections=active
            # Retain roughly 192 MiB for revisits. Never drop an active target.
            while self.cache_bytes>192*1024**2 and len(self.dense_cache)>len(active):
                oldest=next(iter(self.dense_cache))
                self.cache_bytes-=self.dense_cache.pop(oldest).size

    def object_face_hit(self,mouse):
        origin,direction = self.ray(mouse)
        result = None
        best = math.inf
        dg = bpy.context.evaluated_depsgraph_get()
        for bounds,ob in self.ray_targets:
            if not self.in_bounds(bounds,mouse):
                continue
            ev = ob.evaluated_get(dg)
            mat = ev.matrix_world.copy()
            inv = mat.inverted_safe()
            ok,loc,_,_ = ev.ray_cast(inv @ origin,inv.to_3x3() @ direction)
            if ok:
                pos = mat @ loc
                dist = (pos-origin).length_squared
                if dist < best:
                    best,result = dist,pos
        return result

    def prepare_edit(self, context):
        ts=context.tool_settings
        in_edit = set(context.objects_in_mode)
        for ob in edit_objects(context):
            # Target filters must not remove any selected source geometry.
            allowed = ts.use_snap_self if ob==context.active_object else ts.use_snap_edit
            targets = self.need_targets and allowed
            bm = bmesh.from_edit_mesh(ob.data)
            if targets:
                self.count_geometry(len(bm.verts))
            mat = ob.matrix_world.copy()
            inv = mat.to_3x3().inverted_safe()
            saved = []
            points = {}
            screens = {}
            for v in bm.verts:
                if v.hide or (not v.select and not targets):
                    continue
                if not targets:
                    self.count_geometry(1)
                w = mat @ v.co
                s = self.project(w)
                if v.select or self.need_edges or self.need_faces or self.need_face_centers:
                    points[v] = w
                    if v.select or self.need_edges:
                        screens[v] = s
                if v.select:
                    saved.append((v, v.co.copy()))
                    self.add_point(self.sources, w, s)
                elif self.need_points:
                    self.add_point(self.targets, w, s)
            if saved:
                self.meshes.append((ob.data, bm, inv, saved))
            check_source_edges = len(saved)>1 and self.sources.nearest_point(
                self.start_mouse,source_pick_radii(self.pick_radius)[0]) is None
            if targets and self.need_edges:
                edges = bm.edges
            elif not check_source_edges:
                edges = ()
            elif len(saved)*8 < len(bm.verts):
                edges = (e for vert,_ in saved for e in vert.link_edges if e.verts[0]==vert)
            else:
                edges = bm.edges
            for e in edges:
                a,b = e.verts
                if not e.hide and a in points and b in points:
                    if check_source_edges and a.select and b.select:
                        self.add_edge(points[a], points[b], screens[a], screens[b], index=self.sources)
                    elif self.need_edges and not a.select and not b.select:
                        self.add_edge(points[a], points[b], screens[a], screens[b])
            if targets and (self.need_faces or self.need_face_centers):
                for f in bm.faces:
                    if not f.hide and all(v in points and not v.select for v in f.verts):
                        self.add_face([points[v] for v in f.verts])
        self.begin_targets(context,in_edit)

    def uv_batch(self,coordinates,selected,starts):
        # Keep face boundaries intact, including n-gons and UV seams.
        n=len(selected)
        if not n:
            return
        self.count_geometry(n)
        uv=np.asarray(coordinates,dtype=np.float64)
        screen=(uv-np.asarray(self.uv_view_min))*np.asarray(self.uv_view_scale)
        flags=np.frombuffer(selected,dtype=np.uint8).view(np.bool_)
        x,y=screen.T
        mx,my=self.start_mouse
        r=self.pick_radius
        def add_points(index,ids):
            if len(ids):
                rows=np.zeros((len(ids),6))
                rows[:,:2]=screen[ids]
                rows[:,2:4]=uv[ids]
                index.points.add_rows(rows)
        ids=np.flatnonzero(flags & (np.abs(x-mx)<=r) & (np.abs(y-my)<=r))
        if len(ids):
            ds=(x[ids]-mx)**2+(y[ids]-my)**2
            k=int(ds.argmin())
            add_points(self.sources,ids[k:k+1])
        if self.need_points:
            ids=np.flatnonzero(~flags & (x>=-128)&(y>=-128)&
                               (x<=self.region.width+128)&(y<=self.region.height+128))
            add_points(self.targets,ids)
        edges_needed=self.sources.nearest_point(self.start_mouse,source_pick_radii(r)[0]) is None
        if not edges_needed and not self.need_edges:
            return
        nxt=np.arange(1,n+1)
        nxt[np.asarray(starts[1:]+[n])-1]=starts
        x2,y2=x[nxt],y[nxt]
        def add_edges(index,mask):
            a=np.flatnonzero(mask)
            if not len(a):
                return
            b=nxt[a]
            rows=np.zeros((len(a),12))
            rows[:,:2]=screen[a]
            rows[:,2:4]=screen[b]
            rows[:,4:6]=uv[a]
            rows[:,7:9]=uv[b]
            rows[:,10:]=1.
            index.edges.add_rows(rows)
        if edges_needed:
            add_edges(self.sources,flags & flags[nxt] & (np.maximum(x,x2)>=mx-r) &
                      (np.minimum(x,x2)<=mx+r) & (np.maximum(y,y2)>=my-r) &
                      (np.minimum(y,y2)<=my+r))
        if self.need_edges:
            add_edges(self.targets,~flags & ~flags[nxt] & (np.maximum(x,x2)>=-128) &
                      (np.minimum(x,x2)<=self.region.width+128) & (np.maximum(y,y2)>=-128) &
                      (np.minimum(y,y2)<=self.region.height+128))

    def uv_seed(self,context,sync):
        # Even-odd polygon containment, then nearest visible edge within pick radius.
        # Test in screen units so non-square textures keep the same pixel tolerance.
        x,y=self.start_mouse
        ox,oy=self.uv_view_min
        sx,sy=self.uv_view_scale
        best=self.pick_radius**2
        seed=None
        for ob in edit_objects(context):
            bm=bmesh.from_edit_mesh(ob.data)
            layer=bm.loops.layers.uv.active
            if layer is None:
                continue
            faces,points,starts=[],[],[]
            def check():
                nonlocal best,seed
                if not faces:
                    return False
                xy=np.asarray(points)
                ax=(xy[:,0]-ox)*sx-x
                ay=(xy[:,1]-oy)*sy-y
                nxt=np.arange(1,len(ax)+1)
                nxt[np.asarray(starts[1:]+[len(ax)])-1]=starts
                dx,dy=ax[nxt]-ax,ay[nxt]-ay
                cross=((ay>0)!=(ay[nxt]>0)) & (ax-ay*dx/np.where(dy!=0,dy,1)>0)
                inside=np.flatnonzero(np.bitwise_xor.reduceat(cross,starts))
                if len(inside):
                    seed=(ob,bm,layer,faces[inside[0]])
                    self.direct_inside=True
                    return True
                t=np.clip(-(ax*dx+ay*dy)/np.maximum(dx*dx+dy*dy,1.e-20),0,1)
                ds=(ax+t*dx)**2+(ay+t*dy)**2
                i=int(ds.argmin())
                if ds[i]<=best:
                    best=ds[i]
                    seed=(ob,bm,layer,faces[np.searchsorted(starts,i,side='right')-1])
                return False
            for face in bm.faces:
                if face.hide or (not sync and not face.select):
                    continue
                faces.append(face)
                starts.append(len(points))
                points.extend(l[layer].uv[:] for l in face.loops)
                if len(points)>=32768:
                    if check():
                        return seed
                    faces.clear()
                    points.clear()
                    starts.clear()
            if check():
                return seed
        return seed

    def uv_island(self,layer,face,sync):
        island={face}
        todo=[face]
        while todo:
            current=todo.pop()
            for l in current.loops:
                for other in l.edge.link_loops:
                    adjacent=other.face
                    if adjacent in island or adjacent.hide or (not sync and not adjacent.select):
                        continue
                    a,b=other,other.link_loop_next
                    if a.vert!=l.vert:
                        a,b=b,a
                    if ((a[layer].uv-l[layer].uv).length_squared<=1.e-12 and
                            (b[layer].uv-l.link_loop_next[layer].uv).length_squared<=1.e-12):
                        island.add(adjacent)
                        todo.append(adjacent)
        return island

    def prepare_uv(self, context):
        ts=context.tool_settings
        sync,mode=ts.use_uv_select_sync,ts.uv_select_mode
        direct=getattr(self,'direct',False)
        self.direct_inside=False
        if direct:
            seed=self.uv_seed(context,sync)
            if seed is None:
                return
            # A BMFace alone does not keep its Python BMesh wrapper alive.
            # Reuse the seed owner until saved loops are retained by self.uvs.
            owner,owner_bm,owner_layer,first=seed
            island=self.uv_island(owner_layer,first,sync)
        for ob in edit_objects(context):
            if direct and ob==owner:
                bm,layer=owner_bm,owner_layer
            else:
                bm=bmesh.from_edit_mesh(ob.data)
                layer=bm.loops.layers.uv.active
            if layer is None:
                continue
            saved=[]
            coords,flags,starts=[],bytearray(),[]
            modern=hasattr(bmesh.types.BMLoop,'uv_select_vert')
            mesh_selection=sync and (not modern or not getattr(bm,'uv_select_sync_valid',True))
            for face in bm.faces:
                if face.hide or (not sync and not face.select):
                    continue
                if direct:
                    moving=ob==owner and face in island
                    if not moving and not self.need_targets:
                        continue
                start=len(flags)
                starts.append(start)
                for loop in face.loops:
                    if direct:
                        selected=moving
                    elif mesh_selection:
                        selected=loop.vert.select
                    elif modern:
                        selected=(loop.uv_select_vert or
                                  (mode=='EDGE' and (loop.uv_select_edge or loop.link_loop_prev.uv_select_edge)) or
                                  (mode=='FACE' and getattr(face,'uv_select',False)))
                    else:
                        selected=legacy_uv_selection(loop,layer,mode)
                    flags.append(selected)
                    if selected:
                        point=loop[layer].uv.copy()
                        saved.append((loop,point))
                        coords.append(point[:])
                    elif self.need_targets:
                        coords.append(loop[layer].uv[:])
                    else:
                        coords.append((0.,0.))
                if not self.need_targets and not any(flags[start:]):
                    del flags[start:]
                    del coords[start:]
                    starts.pop()
                if len(flags)>=65536:
                    self.uv_batch(coords,flags,starts)
                    coords,flags,starts=[],bytearray(),[]
            self.uv_batch(coords,flags,starts)
            if saved:
                self.uvs.append((ob.data,bm,layer,saved))

    def raw_position(self, mouse):
        return view3d_utils.region_2d_to_location_3d(self.region, self.rv3d, mouse, self.base)

    def grid_steps(self):
        if self.uv:
            uv = self.space.uv_editor
            source = getattr(uv, 'grid_shape_source', 'DYNAMIC')
            if source == 'PIXEL' and self.image_size and min(self.image_size)>0:
                return (1/self.image_size[0],1/self.image_size[1])
            if source == 'FIXED':
                subdiv = getattr(uv, 'custom_grid_subdivisions', (8,8))
                return tuple(1/max(1,n) for n in subdiv)
            # Estimate visible dynamic grid spacing using the region scale.
            v = self.region.view2d
            a = Vector(v.region_to_view(0,0))
            b = Vector(v.region_to_view(64,64))
            return tuple(2**math.ceil(math.log2(max(abs(x),1e-8))) for x in b-a)
        overlay = self.space.overlay
        step = max(1e-8, float(getattr(overlay, 'grid_scale_unit', getattr(overlay,'grid_scale',1.0))))
        return (step,)*3

    def ray(self, mouse):
        return (view3d_utils.region_2d_to_origin_3d(self.region,self.rv3d,mouse,clamp=10000.0),
                view3d_utils.region_2d_to_vector_3d(self.region,self.rv3d,mouse))

    def grid_position(self, p, mouse, absolute):
        steps = self.grid_steps()
        if not absolute:
            return self.base + Vector([quantize(v,step) for v,step in zip(p-self.base,steps)])
        if not self.uv and self.settings.floor_grid and self.axis is None and self.rv3d.is_perspective:
            origin,direction = self.ray(mouse)
            if abs(direction.z)>1e-8:
                t=-origin.z/direction.z
                if t>=0:
                    p=origin+direction*t
                    return Vector((quantize(p.x,steps[0]),quantize(p.y,steps[1]),0.0))
        return Vector([quantize(v, step) for v,step in zip(p,steps)])

    def finish_edit(self):
        for mesh, bm, _, _ in self.meshes:
            if bm.is_valid:
                bm.normal_update()
                bmesh.update_edit_mesh(mesh, loop_triangles=True, destructive=False)

    def move(self, delta):
        for ob, original, inverse in self.objects:
            ob.location = original + (inverse @ delta if inverse is not None else delta)
        for mesh, bm, inv, saved in self.meshes:
            d = inv @ delta
            if getattr(self,'preview_edit',False) and len(saved)>=4096:
                # Use Blender's native loop for preview. Confirm always writes exact
                # coordinates from the snapshot, so incremental rounding cannot persist.
                step=inv @ (self.current-self.last_applied)
                bmesh.ops.translate(bm,vec=step,verts=self.preview_verts[mesh])
            else:
                for v, original in saved:
                    if v.is_valid:
                        v.co = original + d
            if not getattr(self,'preview_edit',False):
                bm.normal_update()
            bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
        for mesh, bm, layer, saved in self.uvs:
            if not bm.is_valid:
                raise RuntimeError('UV mesh changed during the drag')
            for loop, original in saved:
                if loop.is_valid:
                    loop[layer].uv = original + delta
            # UV translation never changes mesh topology or tessellation.
            bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
            mesh.update_tag()
        if self.uv:
            for area in self.screen.areas:
                if area.type in {'IMAGE_EDITOR','VIEW_3D'}:
                    area.tag_redraw()

    def update(self, event, force=False):
        stamp = perf_counter()
        if not force and self.heavy_drag and stamp-self.last_update_time < self.update_interval:
            return
        self.last_update_time = stamp
        mouse = Vector((event.mouse_x-self.region.x, event.mouse_y-self.region.y)) + self.offset
        if self.uv:
            raw=Vector(self.region.view2d.region_to_view(event.mouse_x-self.region.x,event.mouse_y-self.region.y))+self.uv_offset
        else:
            raw = self.raw_position(mouse)
        p = raw
        kind = 'Free'
        radius = self.settings.radius
        elements = snap_modes(self.ts,self.uv,self.settings)
        if snapping_enabled(self.ts,self.uv,event.ctrl):
            if self.defer_targets or self.object_target_candidates or self.dense_targets:
                self.prepare_object_targets(bpy.context,mouse)
            candidates = []
            if 'VERTEX' in elements:
                hit = self.targets.nearest_point(mouse,radius)
                if hit:
                    candidates.append((hit[0],0,hit[1],'Vertex'))
            midpoint_enabled = 'EDGE_MIDPOINT' in elements
            if midpoint_enabled and not candidates:
                hit = self.targets.nearest_edge(mouse, radius if 'EDGE' not in elements else min(radius, 12), True)
                if hit:
                    candidates.append((hit[0],1,hit[1],'Midpoint'))
            if 'EDGE' in elements and not candidates:
                hit = self.targets.nearest_edge(mouse,radius)
                if hit:
                    candidates.append((hit[0],2,hit[1],'Edge'))
            if 'FACE_MIDPOINT' in elements and (not candidates or candidates[0][1]==2):
                hit = self.face_centers.nearest_point(mouse,radius)
                if hit:
                    candidates.append((hit[0],2,hit[1],'Face Center'))
            if candidates:
                # A midpoint or vertex near the pointer wins over its containing edge.
                _,_,p,kind=min(candidates,key=lambda x:(x[1],x[0]))
            elif 'FACE' in elements:
                face_hit = self.object_face_hit(mouse) if self.ray_targets else None
                if self.face_tree is not None:
                    origin,direction=self.ray(mouse)
                    local_hit=self.face_tree.ray_cast(origin,direction)[0]
                    if local_hit is not None and (face_hit is None or
                            (local_hit-origin).length_squared < (face_hit-origin).length_squared):
                        face_hit=local_hit
                if face_hit is not None:
                    p,kind=face_hit,'Face'
            if kind=='Free' and ('GRID' in elements or 'INCREMENT' in elements):
                absolute = 'GRID' in elements or bool(getattr(self.ts,'use_snap_uv_grid_absolute' if self.uv else 'use_snap_grid_absolute',False))
                p=self.grid_position(raw,mouse,absolute)
                kind='Grid' if absolute else 'Increment'
        delta = p-self.base
        if self.axis is not None:
            delta = Vector([v if i==self.axis else 0.0 for i,v in enumerate(delta)])
        self.current = self.base+delta
        self.kind = kind
        if (self.current-self.last_applied).length_squared > 1e-18:
            before_move = perf_counter()
            self.preview_edit=bool(self.meshes)
            try:
                self.move(delta)
            finally:
                self.preview_edit=False
            elapsed = perf_counter()-stamp
            if bpy.context.window_manager.vgs_timings and (self.first_move or elapsed>.016):
                print(f'[VGS] first={self.first_move} target={(before_move-stamp)*1000:.2f} ms apply={(elapsed+stamp-before_move)*1000:.2f} ms loaded={self.loaded} dense_reads={self.dense_reads} active={len(self.targets.projections)} mouse=({mouse.x:.0f},{mouse.y:.0f})')
            self.first_move = False
            self.last_applied = self.current.copy()
            if self.heavy_drag:
                # Leave room for Blender redraw and input processing on dense selections.
                cost = perf_counter()-stamp
                self.update_interval = max(DRAG_INTERVAL,min(0.20,cost*1.35))
        self.area.header_text_set('Grab & Snap | '+self.source_kind+' → '+kind+' | '+('XYZ'[self.axis] if self.axis is not None else 'Free axes')+' | Ctrl: invert snapping | Esc: cancel'+self.warning)
        self.area.tag_redraw()

    def _draw_snap_overlay(self):
        if bpy.context.area != self.area or bpy.context.region != self.region:
            return
        s,_,_ = self.project(self.current)
        base,_,_ = self.project(self.base)
        if s is None:
            return
        shader = gpu.shader.from_builtin('UNIFORM_COLOR')
        gpu.state.blend_set('ALPHA')
        try:
            def lines(vertices, color):
                shader.bind()
                shader.uniform_float('color',color)
                batch_for_shader(shader,'LINES',{'pos':[(p[0],p[1],0.0) for p in vertices]}).draw(shader)
            if base is not None:
                lines([base,s],(.7,.8,.9,.45))
            x,y = s
            color = (.25,1.0,.62,1.0) if self.kind!='Free' else (1.0,.72,.15,1.0)
            n = 4 if self.kind=='Midpoint' else 24
            scale=bpy.context.preferences.system.ui_scale
            r=9*scale
            h=5*scale
            ring = [Vector((x+math.cos(i*math.tau/n)*r,y+math.sin(i*math.tau/n)*r)) for i in range(n)]
            lines([p for i in range(n) for p in (ring[i],ring[(i+1)%n])],color)
            lines([(x-h,y),(x+h,y),(x,y-h),(x,y+h)],color)
            blf.size(0,round(13*scale))
            blf.color(0,*color)
            blf.position(0,x+14*scale,y+13*scale,0)
            blf.draw(0,self.kind)
        finally:
            gpu.state.blend_set('NONE')

    def cleanup(self):
        if getattr(self,'handler',None) is not None:
            try:
                self.space_class.draw_handler_remove(self.handler,'WINDOW')
            except (ValueError, ReferenceError):
                pass
            self.handler = None
        try:
            self.area.header_text_set(None)
            self.area.tag_redraw()
        except ReferenceError:
            pass
        self.sources = self.targets = self.face_centers = self.face_tree = None
        self.face_vertices = []
        self.face_polygons = []
        self.objects = []
        self.dense_targets = []
        self.ray_targets = []
        self.object_target_candidates = []
        self.dense_cache = {}
        self.small_mesh_cache = {}
        self.excluded = self.bounds_table = self.remaining = self.nearby = None
        self.meshes = []
        self.preview_verts = {}
        self.uvs = []
        for i, op in enumerate(ACTIVE):
            if op is self:
                del ACTIVE[i]
                break

    def invoke(self, context, event):
        if ACTIVE:
            return {'CANCELLED'}
        self.box_end=None
        self.pending=False
        if self.release_confirm and event.type=='LEFTMOUSE' and event.value=='PRESS':
            # Defer all mesh access. Some keymaps consume CLICK_DRAG before
            # the workspace tool gets it, so track Blender's threshold here.
            self.pending=True
            self.region=context.region
            self.press=(event.mouse_region_x,event.mouse_region_y)
            inputs=bpy.context.preferences.inputs
            self.threshold=max(1,inputs.drag_threshold_tablet if getattr(event,'is_tablet',False)
                               else inputs.drag_threshold_mouse)
            context.window_manager.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        return self.begin_drag(context,event)

    def begin_drag(self,context,event,press=None):
        started = perf_counter()
        self.object_mode = context.mode=='OBJECT' and context.area.type=='VIEW_3D'
        self.dense_targets = []
        self.ray_targets = []
        self.object_target_candidates = []
        self.defer_targets = False
        self.dense_reads = 0
        self.loaded = 0
        self.first_move = True
        self.area,self.region = context.area,context.region
        self.uv = self.area.type=='IMAGE_EDITOR'
        self.settings = bpy.context.window_manager.vgs_settings
        self.direct = self.settings.direct_grab and (self.object_mode or self.uv)
        self.ts = context.tool_settings
        self.space = context.space_data
        self.screen = context.screen
        self.elements = snap_modes(self.ts,self.uv,self.settings)
        self.need_faces = not self.uv and 'FACE' in self.elements
        self.need_face_centers = not self.uv and 'FACE_MIDPOINT' in self.elements
        self.need_points = 'VERTEX' in self.elements
        self.need_edges = bool(self.elements & {'EDGE','EDGE_MIDPOINT'})
        self.need_targets = self.need_points or self.need_edges or self.need_faces or self.need_face_centers
        self.face_vertices,self.face_polygons = [],[]
        self.face_centers = ScreenIndex()
        self.face_tree = None
        self.rv3d = None if self.uv else context.region_data
        if not self.uv and self.rv3d is None:
            return {'CANCELLED'}
        self.projection = None if self.uv else self.rv3d.perspective_matrix.copy()
        if self.uv:
            self.uv_view_min = Vector(self.region.view2d.region_to_view(0,0))
            top = Vector(self.region.view2d.region_to_view(self.region.width,self.region.height))
            ext = top-self.uv_view_min
            if min(abs(ext.x),abs(ext.y)) < 1e-12:
                return {'CANCELLED'}
            self.uv_view_scale = Vector((self.region.width/ext.x,self.region.height/ext.y))
        image = context.space_data.image if self.uv else None
        self.image_size = tuple(image.size) if image else None
        self.sources,self.targets = ScreenIndex(2 if self.uv else 3),ScreenIndex(2 if self.uv else 3)
        self.geometry_count = 0
        self.small_mesh_cache = {}
        self.objects,self.meshes,self.uvs = [],[],[]
        self.axis = None
        self.handler = None
        self.kind = 'Free'
        self.moved = False
        # Use the actual press position, not a previous drag event's coordinates.
        if press is not None:
            self.start_mouse=Vector(press)
        elif event.value == 'CLICK_DRAG':
            self.start_mouse = Vector((event.mouse_prev_press_x-self.region.x,
                                       event.mouse_prev_press_y-self.region.y))
        else:
            self.start_mouse = Vector((event.mouse_region_x, event.mouse_region_y))
        self.blocked = False
        self.pick_radius = self.settings.radius
        self.last_update_time = -math.inf
        self.update_interval = DRAG_INTERVAL
        self.heavy_drag = False
        try:
            if self.uv:
                self.prepare_uv(context)
            elif context.mode=='OBJECT':
                self.prepare_objects(context)
            else:
                self.prepare_edit(context)
            hit, source_kind = pick_source(self.sources, self.start_mouse, self.pick_radius)
            if hit is None and not self.uv and context.mode == 'OBJECT' and (self.direct or self.settings.face_grab) and self.objects:
                hit = self.pick_object_face(context)
                if hit is not None:
                    source_kind = 'Face'
            if hit is None and self.uv and self.direct and self.direct_inside:
                point=self.uv_view_min+Vector((self.start_mouse.x/self.uv_view_scale.x,
                                               self.start_mouse.y/self.uv_view_scale.y))
                hit,source_kind=(0.,point,0.),'Island'
            self.source_kind = source_kind
            if not hit or not (self.objects or self.meshes or self.uvs):
                if not self.release_confirm:
                    self.report({'INFO'},'Select geometry and hover a selected vertex, edge or object face before invoking Vertex Grab Snap')
                self.cleanup()
                return {'PASS_THROUGH'} if self.release_confirm else {'CANCELLED'}
            if self.blocked:
                self.cleanup()
                if self.release_confirm:
                    return {'PASS_THROUGH'}
                self.report({'WARNING'},'Check object editability, locks, constraints and parent scale')
                return {'CANCELLED'}
            picked = perf_counter()
            if self.face_polygons:
                self.face_tree=BVHTree.FromPolygons(self.face_vertices,self.face_polygons)
                self.face_vertices.clear()
                self.face_polygons.clear()
            moving_count = sum(len(item[-1]) for item in self.meshes) + sum(len(item[-1]) for item in self.uvs)
            self.preview_verts={mesh:[v for v,_ in saved] for mesh,_,_,saved in self.meshes if len(saved)>=4096}
            self.heavy_drag = moving_count >= HEAVY_SELECTION or self.geometry_count >= 100_000
            # Source index is no longer needed once the grab point is known.
            self.sources = None
            self.targets.points.flush()
            self.targets.edges.flush()
            self.face_centers.points.flush()
            self.base = hit[1].copy()
            self.current = self.base.copy()
            self.last_applied = self.current.copy()
            self.offset = self.project(self.base)[0]-self.start_mouse
            # Use a floating UV mouse offset, avoiding integer projection errors.
            if self.uv:
                self.uv_offset=self.base-Vector(self.region.view2d.region_to_view(round(self.start_mouse.x), round(self.start_mouse.y)))
            self.space_class = bpy.types.SpaceImageEditor if self.uv else bpy.types.SpaceView3D
            self.handler = self.space_class.draw_handler_add(self._draw_snap_overlay,(), 'WINDOW','POST_PIXEL')
            ACTIVE.append(self)
            if press is None:
                context.window_manager.modal_handler_add(self)
            ignored = []
            if getattr(self.ts,'use_proportional_edit_objects' if self.object_mode else 'use_proportional_edit',False):
                ignored.append('proportional editing')
            if self.meshes:
                if self.ts.use_mesh_automerge:
                    ignored.append('auto merge')
                if any(mesh.use_mirror_x or mesh.use_mirror_y or mesh.use_mirror_z for mesh,*_ in self.meshes):
                    ignored.append('mirror')
            if self.object_mode and self.ts.use_keyframe_insert_auto:
                ignored.append('auto key')
            if not self.uv and getattr(self.ts,'snap_elements_individual',set()):
                ignored.append('individual face snapping')
            if not self.uv and getattr(self.ts,'use_snap_backface_culling',False):
                ignored.append('backface culling')
            if not self.uv and context.scene.transform_orientation_slots[0].type != 'GLOBAL':
                ignored.append('custom orientation (world axes used)')
            self.warning = ' | Ignored: '+', '.join(ignored) if ignored else ''
            self.area.header_text_set(f'Vertex Grab Snap | Drag from {source_kind} | Esc: cancel'+self.warning)
            self.area.tag_redraw()
            if bpy.context.window_manager.vgs_timings:
                print(f'[VGS] direct={self.direct} {context.mode} {self.area.type} prepare+pick={(picked-started)*1000:.2f} ms total press={(perf_counter()-started)*1000:.2f} ms bounds={len(self.object_target_candidates)} deferred={self.defer_targets}')
            return {'RUNNING_MODAL'}
        except Exception as exc:
            self.cleanup()
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}

    def cancel(self, context):
        if getattr(self,'box_end',None) is not None:
            self.cleanup()
            return
        if getattr(self,'pending',False):
            self.pending=False
            return
        try:
            self.move(Vector((0,0) if self.uv else (0,0,0)))
            self.finish_edit()
        finally:
            self.cleanup()

    def _draw_box(self):
        if bpy.context.area!=self.area or bpy.context.region!=self.region or self.box_end is None:
            return
        x,y=self.press
        u,v=self.box_end
        shader=gpu.shader.from_builtin('UNIFORM_COLOR')
        shader.bind()
        shader.uniform_float('color',(.75,.9,1.,1.))
        batch_for_shader(shader,'LINE_STRIP',{'pos':[(x,y,0),(x,v,0),(u,v,0),(u,y,0),(x,y,0)]}).draw(shader)

    def box_select(self,context,event):
        if event.type in {'ESC','RIGHTMOUSE','WINDOW_DEACTIVATE'} or context.region!=self.region:
            self.cleanup()
            return {'CANCELLED'}
        x,y=self.press
        u,v=event.mouse_x-self.region.x,event.mouse_y-self.region.y
        self.box_end=(u,v)
        if event.type=='LEFTMOUSE' and event.value=='RELEASE':
            self.cleanup()
            select=bpy.ops.uv.select_box if self.uv else bpy.ops.view3d.select_box
            result=select('EXEC_DEFAULT',xmin=min(x,u),xmax=max(x,u),ymin=min(y,v),ymax=max(y,v),mode='SET')
            return {'FINISHED'} if 'FINISHED' in result else {'CANCELLED'}
        self.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if self.box_end is not None:
            return self.box_select(context,event)
        if self.pending:
            if event.type in {'ESC','RIGHTMOUSE','WINDOW_DEACTIVATE'} or context.region!=self.region:
                return {'CANCELLED'}
            released=event.type=='LEFTMOUSE' and event.value=='RELEASE'
            if not released and event.type not in {'MOUSEMOVE','INBETWEEN_MOUSEMOVE'}:
                return {'RUNNING_MODAL'}
            dx=event.mouse_x-self.region.x-self.press[0]
            dy=event.mouse_y-self.region.y-self.press[1]
            if max(abs(dx),abs(dy))<self.threshold:
                if not released:
                    return {'RUNNING_MODAL'}
                if context.area.type=='IMAGE_EDITOR':
                    pos=self.region.view2d.region_to_view(*self.press)
                    bpy.ops.uv.select(location=pos,deselect_all=True)
                else:
                    bpy.ops.view3d.select(location=self.press,deselect_all=True)
                return {'CANCELLED'}
            self.pending=False
            result=self.begin_drag(context,event,self.press)
            if 'PASS_THROUGH' in result and not self.blocked:
                # The press was already consumed. Use its original region coordinates.
                self.space_class=bpy.types.SpaceImageEditor if self.uv else bpy.types.SpaceView3D
                self.handler=self.space_class.draw_handler_add(self._draw_box,(), 'WINDOW','POST_PIXEL')
                ACTIVE.append(self)
                return self.box_select(context,event)
            if 'RUNNING_MODAL' not in result:
                return {'CANCELLED','PASS_THROUGH'} if 'PASS_THROUGH' in result else result
        try:
            if event.type == 'WINDOW_DEACTIVATE':
                self.cancel(context)
                return {'CANCELLED'}
            if event.type in {'ESC','RIGHTMOUSE'} and event.value=='PRESS':
                self.cancel(context)
                return {'CANCELLED'}
            if ((event.type=='LEFTMOUSE' and event.value==('RELEASE' if self.release_confirm else 'PRESS')) or
                    (event.type in {'RET','NUMPAD_ENTER'} and event.value=='PRESS')):
                if self.moved or (Vector((event.mouse_x-self.region.x,event.mouse_y-self.region.y))-self.start_mouse).length>=2:
                    self.moved = True
                    self.update(event, force=True)
                    if self.preview_verts:
                        self.move(self.current-self.base)
                    self.finish_edit()
                self.cleanup()
                return {'FINISHED'} if self.moved else {'CANCELLED'}
            if event.value=='PRESS' and event.type in {'X','Y','Z'} and not getattr(event,'is_repeat',False):
                axis = 'XYZ'.index(event.type)
                if not self.uv or axis<2:
                    self.axis = None if self.axis==axis else axis
                    self.moved = True
                    self.update(event, force=True)
            elif event.type in {'MOUSEMOVE','INBETWEEN_MOUSEMOVE','LEFT_CTRL','RIGHT_CTRL'}:
                if self.moved or (Vector((event.mouse_x-self.region.x,event.mouse_y-self.region.y))-self.start_mouse).length>=2:
                    self.moved = True
                    self.update(event, force=event.type in {'LEFT_CTRL','RIGHT_CTRL'})
            return {'RUNNING_MODAL'}
        except Exception as exc:
            try:
                self.cancel(context)
            except Exception:
                self.cleanup()
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}


def draw_settings(context, layout, tool):
    s = context.window_manager.vgs_settings
    if context.mode=='OBJECT' or context.area.type=='IMAGE_EDITOR':
        layout.prop(s,'direct_grab',toggle=True)
    if context.area.type=='VIEW_3D':
        layout.prop(s,'floor_grid',text='Floor Grid')
        if context.mode == 'OBJECT':
            layout.prop(s,'face_grab',text='Face Grab', toggle=True)
        layout.prop(context.space_data, 'show_gizmo_object_translate', text='Move Gizmo', toggle=True)
        if not context.space_data.show_gizmo:
            layout.prop(context.space_data, 'show_gizmo', text='Show Gizmos', toggle=True)
    else:
        layout.prop(s,'uv_edges',text='UV Edges',toggle=True)
        layout.prop(s,'uv_midpoint',text='UV Midpoints',toggle=True)
    layout.prop(s,'radius',text='Pick Radius')
    layout.prop(context.window_manager,'vgs_timings')


class VGS_ToolBase:
    # New keymap label prevents a saved v1.0.4 drag binding from being reused.
    bl_label = 'Grab & Snap'
    bl_description = 'Drag a selected vertex, edge, midpoint or object face; use the native Move gizmo for pivot movement'
    bl_icon = str(Path(__file__).resolve().parent / 'icons' / 'grab_snap_108')
    bl_widget = 'VIEW3D_GGT_xform_gizmo'
    bl_operator = 'vgs.grab'
    # Leave Ctrl+click to the active keymap. Ctrl still inverts snapping mid-drag.
    bl_keymap = (('vgs.grab', {'type':'LEFTMOUSE','value':'PRESS'}, {'properties':[('release_confirm',True)]}),)
    draw_settings = staticmethod(draw_settings)


class VGS_WST_object(VGS_ToolBase, WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = 'vgs.object_grab'


class VGS_WST_edit(VGS_ToolBase, WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'EDIT_MESH'
    bl_idname = 'vgs.edit_grab'


class VGS_WST_uv(VGS_ToolBase, WorkSpaceTool):
    bl_space_type = 'IMAGE_EDITOR'
    bl_context_mode = 'UV'
    bl_idname = 'vgs.uv_grab'
    bl_widget = 'IMAGE_GGT_gizmo2d_translate'


def register():
    classes = []
    settings_registered = False
    try:
        for cls in (VGS_Settings, VGS_OT_grab):
            bpy.utils.register_class(cls)
            classes.append(cls)
        bpy.types.WindowManager.vgs_settings = PointerProperty(type=VGS_Settings,options={'SKIP_SAVE'})
        settings_registered = True
        bpy.types.WindowManager.vgs_timings = BoolProperty(name='Timings', default=False,
            options={'SKIP_SAVE'}, description='Print drag timings in milliseconds to the system console')
        for tool in (VGS_WST_object, VGS_WST_edit, VGS_WST_uv):
            # Standalone tool: no tool group/separator or global keymap changes.
            bpy.utils.register_tool(tool, after={'builtin.move'}, separator=False, group=False)
            REGISTERED_TOOLS.append(tool)
    except Exception:
        for tool in reversed(REGISTERED_TOOLS):
            try:
                bpy.utils.unregister_tool(tool)
            except Exception:
                pass
        REGISTERED_TOOLS.clear()
        if hasattr(bpy.types.WindowManager, 'vgs_timings'):
            del bpy.types.WindowManager.vgs_timings
        if settings_registered and hasattr(bpy.types.WindowManager, 'vgs_settings'):
            del bpy.types.WindowManager.vgs_settings
        for cls in reversed(classes):
            try:
                bpy.utils.unregister_class(cls)
            except Exception:
                pass
        raise


def unregister():
    for op in list(ACTIVE):
        try:
            op.cancel(bpy.context)
        except Exception:
            op.cleanup()
    for tool in reversed(REGISTERED_TOOLS):
        try:
            bpy.utils.unregister_tool(tool)
        except (RuntimeError, ValueError, ReferenceError, KeyError):
            pass
    REGISTERED_TOOLS.clear()
    if hasattr(bpy.types.WindowManager, 'vgs_timings'):
        del bpy.types.WindowManager.vgs_timings
    if hasattr(bpy.types.WindowManager, 'vgs_settings'):
        del bpy.types.WindowManager.vgs_settings
    for cls in (VGS_OT_grab, VGS_Settings):
        if getattr(cls, 'is_registered', False):
            bpy.utils.unregister_class(cls)


if __name__ == '__main__':
    register()
