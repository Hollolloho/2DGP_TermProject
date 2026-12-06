"""World-space textured corridor and suspended blades."""
import math
import struct
import ctypes
import pico2d.pico2d as p
from .first_person import submit_mesh, view_axes, step_lift
from .maze_model import TRAP_LENGTH, TRAP_HALF_WIDTH, TRAP_HEIGHT, TRAP_LATERAL, BLADE_RADIUS, TRAP_PLANES, BLADE_HALF_THICKNESS, blade_position

WIDTH, HEIGHT, TOP = 1280, 800, 60
FOCAL = 790.0
VERTEX=struct.Struct('<ffBBBBff')
assert VERTEX.size==ctypes.sizeof(p.SDL_Vertex)


def camera(game):
    amount=min(1,math.hypot(game.trap_side_velocity,game.trap_velocity)/1.8)
    eye=1.55+step_lift(game.trap_step_phase)*amount
    hit=max(0,1-(game.time-game.trap_hit_at)/.22)
    cx=WIDTH/2+math.sin(game.time*75)*hit*4
    return game.trap_x*TRAP_LATERAL,game.trap_progress*TRAP_LENGTH,eye,cx,400.0


def project(game, x, y, world_z):
    camera_x,camera_z,eye,cx,horizon=camera(game)
    cosine,sine=view_axes(game.trap_yaw)
    dx,dz=x-camera_x,world_z-camera_z
    depth=sine*dx+cosine*dz
    if depth<=.075:
        return None
    return cx+(cosine*dx-sine*dz)*FOCAL/depth,horizon+(eye-y)*FOCAL/depth


UV = ((0,0),(1,0),(1,1),(0,1))
QUAD = ((0,1,2),(0,2,3))


class CorridorPlanes:
    """The shell and its UVs stay fixed as the camera translates and turns."""
    def __init__(self, view, *, width=WIDTH, height=HEIGHT, top=TOP, focal=FOCAL,
                 length=TRAP_LENGTH+1.1, start=-1.6, half_width=TRAP_HALF_WIDTH, camera=camera):
        self.view=view
        self.w,self.h,self.top=width,height,top
        self.focal,self.length,self.half_width=focal,length,half_width
        self.camera,self.start=camera,start
        self.p,self.vertex=p,VERTEX
        info=p.SDL_RendererInfo()
        p.SDL_GetRendererInfo(p.renderer,info)
        self.software=bool(info.flags & p.SDL_RENDERER_SOFTWARE)
        self.clip_to_view=self.software
        self.view_axes=(1.,0.)
        self.tiles=[]
        for tile in range(math.floor(start/3.2), math.ceil(length/3.2)):
            low=max(start,tile*3.2)
            high=min(length,(tile+1)*3.2)
            if high-low<1e-6:
                continue
            self.tiles.append((low,high,[self.tile_mesh(tile,low,high,n) for n in (2,8)]))

    def tile_mesh(self,tile,low,high,n):
        # Subdivide nearby surfaces for perspective-correct-looking SDL affine UVs.
        sections=[]
        indices=[]
        for row in range(n):
            for col in range(n):
                i=row*(n+1)+col
                indices.extend(((i,i+1,i+n+2),(i,i+n+2,i+n+1)))
        for name,side,base in (('raw_floor',0,(196,187,170)),('raw_ceiling',0,(153,165,163)),
                               ('raw_wall',-1,(161,170,166)),('raw_wall',1,(190,187,175))):
            vertices=[]
            for row in range(n+1):
                z=low+(high-low)*row/n
                repeat=max(0.,min(1.,z/3.2-tile))
                for col in range(n+1):
                    t=col/n
                    if side:
                        vertices.append((side*self.half_width,TRAP_HEIGHT*(1-t),z,repeat,t))
                    else:
                        vertices.append(((2*t-1)*self.half_width,TRAP_HEIGHT if name=='raw_ceiling' else 0.,z,t,repeat))
            sections.append((name,vertices,base))
        return sections,indices

    def quad(self,game,name,points,tint,uv=UV):
        texture=self.view.images[name].texture if name else None
        alpha=tint[3] if len(tint)==4 else 255
        vertices=[(*pos,*tex,*tint[:3],alpha) for pos,tex in zip(points,uv)]
        return submit_mesh(self,game,texture,vertices,QUAD if len(points)==4 else ((0,1,2),))

    def draw_planes(self,game):
        x,z,_,cx,_=self.camera(game)
        cosine,sine=self.view_axes
        for low,high,levels in self.tiles:
            dx,dz=-x,(low+high)*.5-z
            depth=sine*dx+cosine*dz
            lateral=cosine*dx-sine*dz
            radius=math.hypot(self.half_width,(high-low)*.5)
            if depth+radius<=.075 or abs(lateral)>radius+(depth+radius)*max(cx,self.w-cx)/self.focal:
                continue
            far_mesh,near_mesh=levels
            sections,indices=near_mesh if abs(dz)<6. else far_mesh
            for name,mesh,base in sections:
                vertices=[]
                # Cross-sections repeat z for each row. Share their fog calculation.
                previous=None
                for vx,y,vz,u,t in mesh:
                    if vz!=previous:
                        fade=math.exp(-.065*abs(vz-z))
                        color=tuple(round(c*fade) for c in base)
                        previous=vz
                    vertices.append((vx,y,vz,u,t,*color,255))
                submit_mesh(self,game,self.view.images[name].texture,vertices,indices)
        for end in (self.start,self.length):
            wall=self.half_width
            tint=tuple(round(c*math.exp(-.065*abs(end-z))) for c in (160,165,158))
            # Split across the wall to keep its UVs anchored at oblique angles.
            for i in range(12):
                u,v=i/12,(i+1)/12
                left,right=(2*u-1)*wall,(2*v-1)*wall
                self.quad(game,'raw_wall',[(left,TRAP_HEIGHT,end),(right,TRAP_HEIGHT,end),
                          (right,0,end),(left,0,end)],tint,[(u,0),(v,0),(v,1),(u,1)])


class Corridor(CorridorPlanes):
    def __init__(self, view):
        super().__init__(view)
        for name,path in [('raw_wall','sprite/wall/materials/base_a.png'),
                          ('raw_floor','sprite/surfaces/materials/floor_flagstone.png'),
                          ('raw_ceiling','sprite/surfaces/materials/ceiling_damp.png'),
                          ('blade','sprite/traps/iron_blade.png')]:
            view.images[name]=view.load(path)
        self.blade_outline = self.blade_profile()

    def blade_profile(self):
        # Sample the already loaded alpha once. A circular extrusion would leave
        # a detached hoop across the saw's transparent notches.
        image = self.view.images['blade']
        target = p.SDL_GetRenderTarget(p.renderer)
        texture = p.SDL_CreateTexture(p.renderer,p.SDL_PIXELFORMAT_RGBA8888,
                                      p.SDL_TEXTUREACCESS_TARGET,image.w,image.h)
        assert texture,p.SDL_GetError()
        pixels = (ctypes.c_ubyte*(image.w*image.h*4))()
        try:
            p.SDL_SetRenderTarget(p.renderer,texture)
            p.SDL_SetTextureBlendMode(image.texture,p.SDL_BLENDMODE_NONE)
            p.SDL_RenderCopy(p.renderer,image.texture,None,None)
            assert p.SDL_RenderReadPixels(p.renderer,None,p.SDL_PIXELFORMAT_RGBA32,pixels,image.w*4)==0
        finally:
            p.SDL_SetTextureBlendMode(image.texture,p.SDL_BLENDMODE_BLEND)
            p.SDL_SetRenderTarget(p.renderer,target)
            p.SDL_DestroyTexture(texture)
        cx,cy = image.w/2,image.h/2
        outline = []
        for index in range(96):
            angle = index*math.tau/96
            c,s = math.cos(angle),math.sin(angle)
            for radius in range(math.floor(min(cx,cy))-1,0,-1):
                x,y = round(cx+c*radius),round(cy-s*radius)
                if pixels[(y*image.w+x)*4+3]>=192:
                    outline.append((c,s,radius))
                    break
        assert len(outline)==96
        extent = max(r for _,_,r in outline)
        core = min(r for _,_,r in outline)*.70
        return tuple((c*r/extent,s*r/extent,(cx+c*r)/image.w,(cy-s*r)/image.h,
                      (cx+c*core)/image.w,(cy-s*core)/image.h) for c,s,r in outline)

    def blade_geometry(self, game, x, y, z, angle, tint):
        c,s=math.cos(angle),math.sin(angle)
        ring=[(x+BLADE_RADIUS*(c*px+s*py),y+BLADE_RADIUS*(c*py-s*px),u,v,su,sv)
              for px,py,u,v,su,sv in self.blade_outline]
        count=len(ring);vertices=[];fans=[]
        for side in (-1,1):
            center=len(vertices)
            vertices.append((x,y,z+side*BLADE_HALF_THICKNESS,.5,.5,*tint,255))
            vertices.extend((px,py,z+side*BLADE_HALF_THICKNESS,u,v,*tint,255)
                            for px,py,u,v,_,_ in ring)
            fans.append([(center,center+1+j,center+1+(j+1)%count) if side>0 else
                         (center,center+1+(j+1)%count,center+1+j) for j in range(count)])
        base=len(vertices)
        for px,py,_,_,u,v in ring:
            shade=.68+.18*max(0.,(py-y)/BLADE_RADIUS)
            color=tuple(round(channel*shade) for channel in tint)
            vertices.extend((px,py,z+side*BLADE_HALF_THICKNESS,u,v,*color,255) for side in (-1,1))
        sides=[]
        for j in range(count):
            a,b=base+2*j,base+2*((j+1)%count)
            sides.extend(((a,b,b+1),(a,b+1,a+1)))
        near=0 if self.camera(game)[1]<z else 1
        return vertices, fans[1-near]+sides+fans[near]


    def draw_exit(self, game):
        """A recessed stone opening, built at the existing exit plane."""
        end = self.length-.025
        if art := self.view.course_exit_art('blade'):
            image, frame = art
            rx,ry,rw,rh = frame['rect']
            px,py = frame['pivot']
            width,height = 1.72,2.50
            left,bottom = -width*px/rw,-height*(rh-py)/rh
            shade = round(255*math.exp(-.065*abs(end-game.trap_progress*TRAP_LENGTH)))
            self.quad(game,'course-entrances',
                      [(left,bottom+height,end), (left+width,bottom+height,end),
                       (left+width,bottom,end), (left,bottom,end)],(shade,)*3,
                      ((rx/image.w,ry/image.h),((rx+rw)/image.w,ry/image.h),
                       ((rx+rw)/image.w,(ry+rh)/image.h),(rx/image.w,(ry+rh)/image.h)))
            return
        front, back = end-.035, end+.18
        shade = math.exp(-.065*abs(end-game.trap_progress*TRAP_LENGTH))
        def color(rgb):
            return tuple(round(channel*shade) for channel in rgb)
        def face(name,z,left,right,bottom,top,tint,uv=UV):
            self.quad(game,name,[(left,top,z),(right,top,z),
                                (right,bottom,z),(left,bottom,z)],color(tint),uv)

        # The dark interior lies behind the thick jambs and a flat lintel.
        face(None,back,-.86,.86,0,2.50,(17,21,22))
        face(None,back-.006,-.58,.58,0,2.18,(11,14,16))
        for side in (-1,1):
            left,right = sorted((side*.58,side*.85))
            face('raw_wall',front+.014,left,right,0,2.50,(87,88,82))
            for row in range(6):
                bottom,top = row*2.50/6+.007,(row+1)*2.50/6-.007
                tint = (163-row%2*9,161-row%2*8,148-row%2*7)
                face('raw_wall',front,left,right,bottom,top,tint,
                     ((.18,row/6),(.48,row/6),(.48,(row+1)/6),(.18,(row+1)/6)))
            inner = side*.58
            self.quad(game,'raw_wall',[(inner,2.18,front),(inner,2.18,back),
                      (inner,0,back),(inner,0,front)],color((85,89,86)))
        for left,right in ((-.86,-.29),(-.28,.28),(.29,.86)):
            face('raw_wall',front-.004,left,right,2.18,2.50,(171,167,152),
                 ((.1,0),(.75,0),(.75,.26),(.1,.26)))
        self.quad(game,'raw_wall',[(-.58,2.18,front),(.58,2.18,front),
                  (.58,2.18,back),(-.58,2.18,back)],color((69,74,73)))
        self.quad(game,'raw_floor',[(-.58,.012,front),(.58,.012,front),
                  (.58,.012,back),(-.58,.012,back)],color((159,153,137)))
        # A restrained iron sill makes the crossing legible from the entrance.
        face(None,front-.008,-.58,.58,.015,.055,(87,94,92))

    def draw(self,game):
        self.view.clear((12,14,16,255))
        self.view_axes=view_axes(game.trap_yaw)
        self.draw_planes(game)
        def panel(name,z,left,right,bottom,top,tint,uv=UV):
            self.quad(game,name,[(left,top,z),(right,top,z),(right,bottom,z),(left,bottom,z)],tint,uv)
        self.draw_exit(game)
        camera_z=game.trap_progress*TRAP_LENGTH
        objects=[(z,None) for z in (3.2,6.4,9.6)]
        objects.extend((plane*TRAP_LENGTH,i) for i,plane in enumerate(TRAP_PLANES))
        for z,index in sorted(objects,key=lambda item:abs(item[0]-camera_z),reverse=True):
            if index is None:
                tint=tuple(round(c*math.exp(-.07*abs(z-camera_z))) for c in (170,172,161))
                for side in (-1,1):
                    outer=side*TRAP_HALF_WIDTH
                    inner=outer-side*.12
                    panel('raw_wall',z,min(inner,outer),max(inner,outer),0,TRAP_HEIGHT,tint,
                          ((.24,.08),(.34,.08),(.34,.92),(.24,.92)))
                panel('raw_wall',z,-TRAP_HALF_WIDTH,TRAP_HALF_WIDTH,TRAP_HEIGHT-.12,TRAP_HEIGHT,tint,
                      ((0,0),(1,0),(1,.07),(0,.07)))
                continue
            x=blade_position(game.time,index)*TRAP_LATERAL
            r=BLADE_RADIUS
            for side in (-1,1):
                # Vitreous red inlay identifies the sweep plane on the floor.
                edge=side*(TRAP_HALF_WIDTH-.10)
                self.quad(game,None,[(edge,.008,z-.12),(edge-side*.40,.008,z),
                          (edge,.008,z+.12)],(203,88,64))
            panel(None,z,-TRAP_HALF_WIDTH,TRAP_HALF_WIDTH,TRAP_HEIGHT-.13,TRAP_HEIGHT,(66,52,53))
            panel(None,z,x-.10,x+.10,TRAP_HEIGHT-.14,TRAP_HEIGHT-.055,(199,146,82))
            axle_y=1.45
            panel(None,z,x-.009,x+.009,axle_y,TRAP_HEIGHT,(123,118,99))
            pin=r*.055
            panel(None,z,x-pin,x+pin,axle_y-pin,axle_y+pin,(87,59,43))
            panel(None,z,x-.65*pin,x+.65*pin,axle_y-.65*pin,axle_y+.65*pin,(189,143,81))
            self.quad(game,None,[(x-r*.6,.015,z-.04),(x+r*.6,.015,z-.04),
                      (x+r*.6,.015,z+.04),(x-r*.6,.015,z+.04)],(8,10,10,100))
            # The floor rail marks the real sweep plane; its bright marker and
            # short chevron follow the same live centre and travel direction.
            self.quad(game,None,[(-1.2,.012,z-.025),(1.2,.012,z-.025),
                                 (1.2,.012,z+.025),(-1.2,.012,z+.025)],(92,65,49))
            self.quad(game,None,[(x-.10,.016,z-.07),(x+.10,.016,z-.07),
                                 (x+.10,.016,z+.07),(x-.10,.016,z+.07)],(218,175,98))
            direction = 1 if blade_position(game.time+.03,index)>blade_position(game.time,index) else -1
            self.quad(game,None,[(x+direction*.25,.018,z-.08),
                                 (x+direction*.36,.018,z),(x+direction*.25,.018,z+.08)],(181,139,78))

            angle=math.radians(game.time*140+index*45)
            im=self.view.images['blade']
            tint=tuple(round(v*math.exp(-.035*abs(z-camera_z))) for v in (238,234,218))
            vertices,indices=self.blade_geometry(game,x,axle_y,z,angle,tint)
            submit_mesh(self,game,im.texture,vertices,indices,cull=True)
            # Crossed, thin metal faces give the suspension thickness at ±90°.
            self.quad(game,None,[(x,axle_y,z-.018),(x,TRAP_HEIGHT,z-.018),
                                 (x,TRAP_HEIGHT,z+.018),(x,axle_y,z+.018)],(121,128,121))
            self.quad(game,None,[(x-.032,axle_y,z-.10),(x+.032,axle_y,z-.10),
                                 (x+.032,axle_y,z+.10),(x-.032,axle_y,z+.10)],(162,166,156))
