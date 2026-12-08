"""One continuously rotating stone, projected with pico2d/SDL 2D triangles.

No 3D engine, ray casting or gameplay rules. Geometry/UVs stay attached to the
stone; camera translation and forward/rear views project the same world surface.
"""
from .first_person import submit_mesh
import math


def normalize(x,y,z):
    length=math.sqrt(x*x+y*y+z*z) or 1
    return x/length,y/length,z/length


def stone_mesh(radius,rings=36,segments=80,fractures=()):
    vertices=[];indices=[]
    for row in range(rings+1):
        lat=(row/rings-.5)*math.pi
        for col in range(segments+1):
            angle=col/segments*math.tau
            x,y,z=math.sin(lat),math.cos(lat)*math.cos(angle),math.cos(lat)*math.sin(angle)
            # Broad rounded facets and small stable chips, rather than a perfect
            # billiard sphere or per-frame/random silhouette wobble.
            broad=(abs(x)**2.18+abs(y)**2.18+abs(z)**2.18)**(-1/2.18)
            rough=1+.024*math.sin(3*x+1.2)*math.sin(4*y-.4)*math.sin(3*z+2)+.007*math.cos(9*x-5*y+6*z)
            r=radius*broad*rough
            for nx,ny,nz,depth in fractures:
                dot = nx*x+ny*y+nz*z
                if dot > 0:
                    r = min(r, radius*depth/dot)
            vertices.append([x*r,y*r,z*r,col/segments,row/rings,0.,0.,0.])
    stride=segments+1
    for row in range(rings):
        for col in range(segments):
            a=row*stride+col;b=a+stride
            for triangle in ((a,b,b+1),(a,b+1,a+1)):
                va,vb,vc=(vertices[i] for i in triangle)
                ab=[vb[i]-va[i] for i in range(3)];ac=[vc[i]-va[i] for i in range(3)]
                normal=(ab[1]*ac[2]-ab[2]*ac[1],ab[2]*ac[0]-ab[0]*ac[2],ab[0]*ac[1]-ab[1]*ac[0])
                if sum(n*n for n in normal)<1e-16:continue
                if sum(normal[i]*va[i] for i in range(3))<0:
                    triangle=(triangle[0],triangle[2],triangle[1]);normal=tuple(-n for n in normal)
                indices.append(triangle)
                for index in triangle:
                    for axis in range(3):vertices[index][5+axis]+=normal[axis]
    # The UV wrap duplicates a position. Merge its normals for seamless light.
    for row in range(rings+1):
        a,b=vertices[row*stride],vertices[row*stride+segments]
        normal=normalize(*(a[5+i]+b[5+i] for i in range(3)))
        a[5:]=b[5:]=normal
    for row in (0,rings):
        points=vertices[row*stride:(row+1)*stride]
        normal=normalize(*(sum(vertex[5+i] for vertex in points) for i in range(3)))
        for vertex in points:vertex[5:]=normal
    for vertex in vertices:vertex[5:]=normalize(*vertex[5:])
    return vertices,indices


def sloped_rolled_pose(vertices,radius,distance,centre_x,centre_z,slope,direction):
    """Roll across a sloped x/y plane and keep the lowest mesh point tangent."""
    angle=-direction*distance/radius
    c,s=math.cos(angle),math.sin(angle)
    rotated=[(c*x-s*y,s*x+c*y,z,u,v,c*nx-s*ny,s*nx+c*ny,nz)
             for x,y,z,u,v,nx,ny,nz in vertices]
    lowest=min(rotated,key=lambda vertex:vertex[1]-slope*vertex[0])
    centre_y=slope*centre_x-(lowest[1]-slope*lowest[0])
    world=[(x+centre_x,y+centre_y,z+centre_z,u,v,nx,ny,nz)
           for x,y,z,u,v,nx,ny,nz in rotated]
    contact_x=lowest[0]+centre_x
    return world,centre_y,(contact_x,slope*contact_x,lowest[2]+centre_z)


class Boulder:
    def __init__(self,view,material,radius,*,rings=36,segments=80,fractures=()):
        self.view=view;self.p=view.p
        self.vertices,self.indices=stone_mesh(radius,rings,segments,fractures)
        self.max_radius=max(math.sqrt(x*x+y*y+z*z) for x,y,z,*_ in self.vertices)
        p=self.p
        # Mirrored wrapping makes the source edge continuous without editing the
        # generated original or letting a long UV triangle cross a texture seam.
        old_target=p.SDL_GetRenderTarget(p.renderer)
        self.texture=p.SDL_CreateTexture(p.renderer,p.SDL_PIXELFORMAT_RGBA8888,p.SDL_TEXTUREACCESS_TARGET,material.w*2,material.h)
        assert self.texture,p.SDL_GetError()
        p.SDL_SetTextureScaleMode(self.texture,p.SDL_ScaleModeLinear)
        p.SDL_SetTextureBlendMode(self.texture,p.SDL_BLENDMODE_BLEND)
        p.SDL_SetRenderTarget(p.renderer,self.texture)
        p.SDL_SetRenderDrawColor(p.renderer,0,0,0,0);p.SDL_RenderClear(p.renderer)
        p.SDL_RenderCopy(p.renderer,material.texture,None,p.SDL_Rect(0,0,material.w,material.h))
        p.SDL_RenderCopyEx(p.renderer,material.texture,None,p.SDL_Rect(material.w,0,material.w,material.h),0,None,p.SDL_FLIP_HORIZONTAL)
        p.SDL_SetRenderTarget(p.renderer,old_target)

    def submit(self,g,texture,vertices,indices,cull=False):
        return submit_mesh(self.view,g,texture,vertices,indices,cull)

    def close(self):self.p.SDL_DestroyTexture(self.texture)
