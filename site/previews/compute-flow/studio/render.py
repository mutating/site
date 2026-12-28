"""Original, transparent product dioramas for the local Compute design review.
blender -b -t 7 -P studio/render.py -- switchboard agent notebook ...
"""
import bpy, sys, math, os, random
from math import sin,cos,pi,radians as deg,atan2,sqrt
from mathutils import Vector, Euler, Matrix
from pathlib import Path
out=Path(os.environ.get('OUT','/tmp/mcflow-3d'))
out.mkdir(exist_ok=True,parents=True)
scale=float(os.environ.get('SIZE','1.0'))
samples=int(os.environ.get('SAMPLES','10'))
b=bpy.ops
def rgb(h):
    return tuple((int(h[i:i+2],16)/255)**2.2 for i in (0,2,4))
def mat(name,h,r=.32,metal=0,coat=.26,glow=0,glass=0):
    m=bpy.data.materials.new(name)
    m.use_nodes=True
    p=m.node_tree.nodes.get('Principled BSDF').inputs
    col=(*rgb(h),1)
    p['Base Color'].default_value=col
    p['Metallic'].default_value=metal
    p['Roughness'].default_value=r
    p['Coat Weight'].default_value=coat
    p['Coat Roughness'].default_value=r*.58
    p['Transmission Weight'].default_value=glass
    if glow:
        p['Emission Color'].default_value=col
        p['Emission Strength'].default_value=glow
    return m
def reset():
    global scene,ivory,milk,tan,dark,black,screen,rose,pink,fuchsia,hot,led,apple,chrome,pearl,violet,lilac,peach,red,wine,glass,ruby,white,smoke,steel,yellow,trans,night
    b.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.render.engine='CYCLES'
    scene.cycles.samples=samples
    scene.cycles.use_denoising=True
    scene.cycles.max_bounces=6
    scene.cycles.transmission_bounces=4
    scene.cycles.diffuse_bounces=2
    scene.cycles.glossy_bounces=4
    scene.cycles.sample_clamp_indirect=4
    scene.render.film_transparent=True
    scene.render.image_settings.file_format='PNG'
    scene.render.image_settings.color_mode='RGBA'
    scene.render.resolution_percentage=100
    scene.view_settings.view_transform='AgX'
    scene.view_settings.look='AgX - Medium High Contrast'
    scene.view_settings.exposure=-.38
    scene.world=bpy.data.worlds.new('Pinkbox')
    scene.world.color=(.48,.33,.42)
    ivory=mat('Biscuit','ffddb6',.39)
    milk=mat('Porcelain','fff2e2',.31)
    tan=mat('Seam','ab7062',.36)
    wine=mat('Aubergine','522036',.32)
    dark=mat('Plum','321428',.3)
    black=mat('Near black','150e19',.27)
    screen=mat('Smoked violet','2c1125',.14,.26,.58)
    rose=mat('Rose','ffa39e',.38)
    pink=mat('Candy','ff5b9e',.32,.07)
    fuchsia=mat('Raspberry','f90e63',.23,.17,.52)
    hot=mat('Pulse','ff046a',.29,0,.25,1.28)
    led=mat('Light','ff2279',.26,0,.2,3.2)
    apple=mat('Active','94ffda',.24,0,.25,1.7)
    white=mat('Vanilla light','fff1cd',.25,0,.25,.75)
    chrome=mat('Palladium','f8d4dc',.2,.89)
    steel=mat('Machined pink aluminum','e3a8b4',.34,.72)
    pearl=mat('Shrimp','f67a77',.32,.03)
    violet=mat('Grape','763569',.32)
    lilac=mat('Wisteria','bb9dff',.26,.03)
    peach=mat('Apricot','ffad73',.32)
    red=mat('Cherry','ba0f4b',.23)
    glass=mat('Rose crystal','ff8db2',.12,.05,.42,0,.72)
    ruby=mat('Magenta glass','fc287d',.16,.08,.4,0,.42)
    trans=mat('Crystal','ffe5f7',.1,0,.56,0,.91)
    smoke=mat('Plum crystal','712447',.19,.18,.32,0,.34)
    yellow=mat('Custard','ffd486',.32)
    night=mat('Blueberry','372753',.43)
    random.seed(11)
def group(loc=(0,0,0),angle=0,s=1,parent=None,rot=None):
    o=bpy.data.objects.new('group',None);scene.collection.objects.link(o)
    o.parent=parent;o.location=loc;o.rotation_euler=rot or (0,0,deg(angle));o.scale=(s,s,s)
    return o
def finish(o,m,parent,rot=None):
    o.parent=parent
    if rot:o.rotation_euler=rot
    o.data.materials.append(m)
    return o
def bevel(o,r,n=5):
    if r:
        mod=o.modifiers.new('Soft bevel','BEVEL'); mod.width=r;mod.segments=n;mod.harden_normals=True
        mod=o.modifiers.new('Normals','WEIGHTED_NORMAL'); mod.keep_sharp=True
    return o
def cube(pos,dims,r,m,parent=None,rot=None,n=6):
    b.mesh.primitive_cube_add(size=1,location=pos)
    o=bpy.context.object
    o.data.transform(Matrix.Diagonal((*dims,1)))
    return finish(bevel(o,min(r,min(dims)*.495),n),m,parent,rot)
def sphere(pos,r,m,parent=None,rot=None,n=40):
    b.mesh.primitive_uv_sphere_add(segments=n,ring_count=int(n/2),radius=1,location=pos)
    o=bpy.context.object;o.scale=(r,r,r) if type(r) in (float,int) else r
    for p in o.data.polygons:p.use_smooth=True
    return finish(o,m,parent,rot)
def cyl(pos,r,h,m,parent=None,rot=None,bev=.02,n=56):
    b.mesh.primitive_cylinder_add(vertices=n,radius=r,depth=h,location=pos)
    o=bpy.context.object
    for p in o.data.polygons:p.use_smooth=len(p.vertices)==4
    return finish(bevel(o,min(bev,h*.45,r*.45),4),m,parent,rot)
def ring(pos,r,d,m,parent=None,rot=None):
    b.mesh.primitive_torus_add(major_segments=80,minor_segments=12,major_radius=r,minor_radius=d,location=pos)
    o=bpy.context.object
    for p in o.data.polygons:p.use_smooth=True
    return finish(o,m,parent,rot)
def pipe(points,r,m,parent=None,cyclic=False,taper=None,sharp=False):
    v=bpy.data.curves.new('track','CURVE');v.dimensions='3D';v.resolution_u=12;v.bevel_resolution=4;v.bevel_depth=r;v.use_fill_caps=True
    s=v.splines.new('BEZIER');s.bezier_points.add(len(points)-1);s.use_cyclic_u=cyclic
    for i,p in enumerate(points):
        point=s.bezier_points[i];point.co=p
        point.handle_left_type=point.handle_right_type='VECTOR' if sharp else 'AUTO'
        if taper:point.radius=taper[i]
    o=bpy.data.objects.new('cable',v);scene.collection.objects.link(o)
    return finish(o,m,parent)
def slab(pos,dims,r,m,parent=None,rot=None,edge=.035):
    w,h,z=dims
    r=min(r,w/2*.999,h/2*.999)
    verts=[(i*(w/2-r)+r*cos(a+j*pi/24), k*(h/2-r)+r*sin(a+j*pi/24),z*t) for t in (-.5,.5) for i,k,a in [(1,1,0),(-1,1,pi/2),(-1,-1,pi),(1,-1,pi*1.5)] for j in range(13)]
    N=len(verts)//2
    faces=[list(range(N))[::-1],list(range(N,N*2))]+[(i,(i+1)%N,(i+1)%N+N,i+N) for i in range(N)]
    me=bpy.data.meshes.new('squircle');me.from_pydata(verts,[],faces)
    o=bpy.data.objects.new('pad',me);scene.collection.objects.link(o);o.location=pos
    for p in me.polygons:p.use_smooth=len(p.vertices)==4
    return finish(bevel(o,min(edge,z*.48),4),m,parent,rot)
face=(pi/2,0,0)
def star(pos,r,m,parent=None,rot=None,th=.14):
    c=bpy.data.curves.new('Spark','CURVE');c.dimensions='2D';c.resolution_u=10;c.fill_mode='BOTH';c.extrude=th*r/2;c.bevel_depth=.041*r;c.bevel_resolution=4
    spline=c.splines.new('BEZIER');spline.bezier_points.add(7);spline.use_cyclic_u=True
    for i,p in enumerate(spline.bezier_points):
        a=i*pi/4;dist=(.37 if i%2 else .94)*r
        p.co=(cos(a)*dist,sin(a)*dist,0)
        v=Vector((-sin(a),cos(a),0))*r*(.16 if i%2 else .095)
        p.handle_left=p.co-v;p.handle_right=p.co+v
    o=bpy.data.objects.new('spark',c);scene.collection.objects.link(o);o.location=pos
    return finish(o,m,parent,rot)
def label(txt,pos,size,m,parent,rot=face,depth=.004):
    c=bpy.data.curves.new('type','FONT');c.body=txt;c.size=size;c.extrude=depth;c.align_x='CENTER';c.align_y='CENTER';c.bevel_depth=.001
    c.font=bpy.data.fonts.load('/System/Library/Fonts/Supplemental/Arial Bold.ttf',check_existing=True)
    o=bpy.data.objects.new('type',c);scene.collection.objects.link(o);o.location=pos
    return finish(o,m,parent,rot)
def lamp(pos,aim,power,size,color=(1,.83,.76),parent=None):
    light=bpy.data.lights.new('strip','AREA');light.energy=power;light.color=color;light.shape='DISK';light.size=size
    o=bpy.data.objects.new('strip',light);scene.collection.objects.link(o);o.location=pos;o.parent=parent
    o.rotation_euler=(Vector(aim)-Vector(pos)).to_track_quat('-Z','Y').to_euler()
def point(pos,power,color=(1,.01,.15),parent=None,r=.22):
    l=bpy.data.lights.new('glow','POINT');l.energy=power;l.color=color;l.shadow_soft_size=r
    o=bpy.data.objects.new('glow',l);scene.collection.objects.link(o);o.location=pos;o.parent=parent
def render(name,w=1200,h=1000,az=18,alt=24,pad=1.045,level=1):
    scene.render.resolution_x=int(w*scale);scene.render.resolution_y=int(h*scale)
    a,e=deg(az),deg(alt)
    eye=Vector((sin(a)*cos(e),-cos(a)*cos(e),sin(e)))
    b.object.camera_add()
    cam=bpy.context.object;scene.camera=cam;cam.data.type='ORTHO';q=eye.to_track_quat('Z','Y');cam.rotation_euler=q.to_euler()
    bpy.context.view_layer.update()
    deps=bpy.context.evaluated_depsgraph_get()
    coords=[]
    for o in scene.objects:
        if o.type not in ('MESH','CURVE','FONT'):continue
        obj=o.evaluated_get(deps)
        m=q.inverted().to_matrix().to_4x4() @ obj.matrix_world
        if obj.type=='MESH':
            coords.extend(m@v.co for v in obj.data.vertices)
        else: coords.extend(m@Vector(v) for v in obj.bound_box)
    left,bottom,zmin=[min(p[i] for p in coords) for i in range(3)]
    right,top,zmax=[max(p[i] for p in coords) for i in range(3)]
    c=q@Vector(((left+right)/2,(bottom+top)/2,(zmin+zmax)/2))
    size=max(right-left,(top-bottom)*w/h)
    cam.data.ortho_scale=size*pad*max(1,h/w)
    cam.location=c+eye*30
    def key(loc,p,r,col):
        lamp(c+Vector(loc)*size,c,p*size**2*level,r*size,col)
    key((-.5,-.6,1),26,.8,(1,.84,.73))
    key((.8,.45,.85),34,.59,(1,.47,.69))
    key((-.6,.5,.37),21,.53,(1,.19,.35))
    key((.55,-.7,.35),7,.77,(.85,.8,1))
    scene.render.filepath=str(out/(name+'.png'))
    print('RENDER',name,w,h,flush=True);b.render.render(write_still=True)


def symbols(parent,x,y,z,r,mode):
    if mode=='sleep':return
    if mode=='star':star((x,y,z),r,led,parent,face)
    elif mode=='check':pipe([(x+r*a,y,z+r*b) for a,b in ((-.78,-.01),(-.19,-.55),(.81,.61))],r*.13,apple,parent,sharp=True)
    elif mode=='code':
        for i in [-1,1]:
            pipe([(x+r*a*i,y,z+r*b) for a,b in ((.48,.49),(.98,0),(.48,-.49))],r*.09,led,parent,sharp=True)
        cube((x,y,z),(.075,.065,r*1.63),.03,led,parent,(0,.25,0))
    else:
        pipe([(x+r*a,y,z+r*b) for a,b in ((-.8,.53),(-.22,0),(-.8,-.53))],r*.105,led,parent,sharp=True)
        cube((x+r*.4,y,z-r*.48),(r*.83,.07,.08),.03,led,parent)
def keyboard(parent,x=0,y=-1.37,s=1):
    k=group((x,y,.084*s),s=s,parent=parent,rot=(deg(5),0,0))
    slab((0,0,0),(1.78,.64,.16),.105,ivory,k,edge=.064)
    slab((0,0,.076),(1.64,.52,.03),.068,tan,k)
    for j in range(3):
        for i in range(10):
            if j==0 and 2<i<8:continue
            big=j==0 and i==2
            cube((0 if big else (i-4.5)*.156,.162*(j-1),.135),(.87 if big else .142,.135,.122),.035,(fuchsia if (i==9 and j==1) else rose if (j==2 and i==0) else milk),k,n=3)
def computer(pos=(0,0,0),angle=0,s=1,parent=None,mode='star',keys=True,color=None):
    g=group(pos,angle,s,parent);body=color or ivory
    slab((0,.05,.13),(1.98,1.41,.25),.19,tan,g,edge=.09)
    cube((0,.025,.42),(2.21,1.64,.49),.16,body,g)
    cube((0,.04,.652),(2,1.42,.04),.015,tan,g)
    cube((0,.078,1.55),(2.24,1.67,1.84),.33,body,g,n=11)
    slab((0,-.756,1.57),(1.94,1.51,.17),.32,milk,g,face,.075)
    slab((0,-.836,1.57),(1.745,1.331,.11),.29,tan,g,face,.048)
    slab((0,-.901,1.57),(1.621,1.225,.22),.256,screen,g,face,.108)
    symbols(g,0,-1.03,1.57,.405,mode)
    if mode not in ('check','sleep'):point((0,-1.18,1.56),2.6,parent=g)
    cube((.47,-.799,.434),(.76,.058,.06),.024,dark,g)
    cyl((-.77,-.807,.429),.092,.075,fuchsia,g,face)
    cyl((-.54,-.801,.43),.043,.038,apple,g,face)
    for sign in [-1,1]:
        for i in range(7):
            cube((sign*1.113,-.23+i*.116,1.31),(.018,.048,.51),.008,tan,g,n=2)
        for i in range(4):
            cube((sign*1.10,-.25+i*.14,.45),(.016,.052,.19),.006,tan,g,n=2)
    if keys:keyboard(g,y=-1.47)
    return g
def bigkey(pos=(0,0,0),angle=0,s=1,parent=None,mode='star'):
    g=group(pos,angle,s,parent)
    for z,w,h,m in ((.13,2.51,.24,red),(.27,2.55,.13,chrome),(.46,2.6,.43,rose),(.66,2.36,.08,wine),(.8,2.10,.61,fuchsia),(.953,1.97,.5,pink)):
        slab((0,0,z),(w,w,h),w*.19,m,g,edge=min(.18,h*.47))
    slab((0,0,1.18),(1.757,1.757,.082),.308,fuchsia,g)
    if mode=='star':
        star((0,0,1.221),.606,white,g)
    else: label(mode,(0,0,1.23),.43,white,g,(0,0,0))
    return g
def switchboard(name):
    root=group(angle=0)
    slab((0,.02,.03),(7.66,5.29,.39),1.27,steel,root,edge=.18)
    slab((0,.02,.23),(7.68,5.33,.21),1.29,light:=pink,root,edge=.1)
    slab((0,.02,.39),(7.72,5.38,.45),1.29,milk,root,edge=.2)
    slab((0,.02,.612),(7.23,4.9,.035),1.11,rose,root)
    slab((0,.02,.628),(7.16,4.83,.038),1.09,ivory,root)
    for i,(x,y,az,size,mode) in enumerate([(-2.43,.24,-28,.91,'terminal'),(0,1.19,0,1.14,'star'),(2.42,.24,28,.91,'check')]):
        computer((x,y,.65),az,size,root,mode,False)
        if not i==1:
            sign=1 if i else -1
            path=[(x,-.33,.75),(2.63*sign,-1.06,.743),(2.48*sign,-1.53,.744),(1.82*sign,-1.68,.747),(.92*sign,-1.53,.774)]
            pipe(path,.083,fuchsia,root)
            pipe([(a,b,c+.065) for a,b,c in path],.032,led,root)
            point((sign*1.82,-1.63,.88),6,parent=root)
            cyl((sign*1.103,-1.55,.771),.137,.31,chrome,root,(0,pi/2,0))
            for j in range(4):cube((sign*(2.47+j*.163),-.625,.659),(.082,.31,.032),.015,tan,root)
        else:
            pipe([(0,.68,.72),(0,-1.16,.72)],.072,led,root)
    bigkey((0,-1.13,.661),0,.885,root)
    for i in range(4):
        cyl((-1.98+.19*i,-2.06,.659),.054,.06,apple if i==0 else red,root)
    label("M C   /   0 1",(1.69,-2.05,.653),.169,tan,root,(0,0,0))
    render(name,1440,1120,az=19,alt=31,pad=1.03)
def mac(name):
    computer(mode='star',keys=True)
    render(name,850,850,az=26,alt=20)
def enter(name):
    bigkey(angle=0)
    render(name,640,630,az=-22,alt=40)


def book(pos=(0,0,0),angle=0,s=1,parent=None,mode='terminal'):
    g=group(pos,angle,s,parent)
    slab((0,0,.107),(3,2,.2),.196,steel,g,edge=.071)
    slab((0,0,.2),(2.997,2,.046),.19,rose,g)
    slab((0,-.995,.16),(.73,.045,.062),.02,tan,g)
    slab((0,-.56,.226),(.99,.575,.02),.09,tan,g)
    slab((0,-.56,.232),(.96,.55,.021),.08,rose,g)
    k=group((0,.253,.21),parent=g)
    slab((0,0,0),(2.556,.9,.05),.088,wine,k)
    for row in range(4):
        for i in range(12):
            if row==0 and 3<i<9:continue
            big=row==0 and i==3
            cube((0 if big else (i-5.5)*.207,(row-1.5)*.208,.052),(1.219 if big else .186,.187,.073),.029,fuchsia if (i==11 and row==1) else milk,k,n=3)
    panel=group((0,.905,.195),parent=g,rot=(-.23,0,0))
    slab((0,0,.955),(2.994,1.99,.147),.174,steel,panel,face,.067)
    slab((0,-.068,.966),(2.93,1.93,.06),.152,dark,panel,face)
    slab((0,-.095,.984),(2.718,1.676,.03),.108,screen,panel,face)
    symbols(panel,0,-.13,.981,.54,mode)
    sphere((0,-.114,1.887),.032,apple,panel)
    return g
def notebook(name):
    book()
    render(name,760,690,-27,25)
def node(pos=(0,0,0),angle=0,s=1,parent=None):
    g=group(pos,angle,s,parent)
    cyl((0,0,.087),.89,.16,black,g)
    for i in range(2):
        z=.45+i*.72
        slab((0,0,z),(2.36,2.36,.697),.46,milk,g,edge=.072)
        slab((0,0,z-.309),(2.34,2.34,.075),.45,steel,g)
        for j in range(2):slab((-.53+j*.367,-1.181,z),(.245,.09,.014),.044,black,g,face)
        cyl((.63,-1.18,z),.058,.023,apple,g,face)
        for j in range(14):cube((1.179,.095*(j-6.5),z),(.017,.038,.24),.008,tan,g,n=2)
    star((0,0,1.537),.466,fuchsia,g)
    return g
def mini(name):
    node()
    render(name,740,650,33,28)
def appIcon(parent=None,pos=(0,0,0),rot=face,s=1):
    g=group(pos,s=s,parent=parent,rot=rot)
    slab((0,0,0),(2.54,2.54,.518),.612,ruby,g,edge=.177)
    slab((0,0,.209),(2.37,2.37,.211),.548,fuchsia,g,edge=.098)
    star((0,0,.333),.829,milk,g)
def agent(name):
    appIcon(rot=(deg(73),deg(8),deg(2)))
    render(name,610,610,-20,12)
def box(name):
    g=group(angle=0)
    slab((0,0,.07),(3.3,2.91,.14),.2,pearl,g)
    for s in [-1,1]:
        cube((1.606*s,0,1),( .162,2.984,2.03),.078,pearl,g)
        cube((0,1.408*s,1),(3.286,.185,2.03),.091,rose if s==-1 else pearl,g)
        flap=group((1.61*s,0,1.948),parent=g,rot=(0,s*deg(71),0))
        cube((0,0,.659),(.131,2.817,1.41),.064,rose,flap)
        flap=group((0,1.401*s,1.977),parent=g,rot=(-s*deg(81 if s==-1 else 54),0,0))
        cube((0,0,.673),(3.121,.131,1.375),.064,rose,flap)
    cube((0,-1.518,.98),(.638,.044,1.898),.018,fuchsia,g)
    slab((-.967,-1.543,.77),(.763,.671,.033),.06,milk,g,face)
    for i in range(15):
        wid=.012+random.random()*.02
        cube((-1.28+i*.045,-1.57,.72),(wid,.018,.333),.004,wine,g)
    label('MC  /  01',(-.961,-1.569,.997),.117,wine,g)
    star((.963,-1.537,.825),.42,ruby,g,face)
    appIcon(g,(0,-.555,3.58),(deg(72),-.18,-.04),1.058)
    for s in [-1,1]:
        pipe([(s*.73,.13,.47),(s*1.27,-.29,2.48),(s*1.638,-.256,3.02),(s*1.96,.195,3.538),(s*1.85,.478,4.014)],.098,hot if s<0 else fuchsia,g)
        cyl((s*1.86,.47,4.02),.138,.218,milk,g,(-.28,-.35*s,0))
        cube((s*1.81,.51,4.179),(.216,.126,.18),.042,chrome,g,(-.28,-.35*s,0))
    for x,y,z,r in [(-2.1,-.84,3.42,.235),(1.64,-1.4,3.58,.153),(-1.49,-.52,4.88,.17),(1.7,.1,5.43,.263),(-.6,.42,5.3,.122),(-1.02,-1.19,2.81,.168)]:
        if r>.21: star((x,y,z),r*1.63,pink,g,(1.32,.12,x*.1))
        else: sphere((x,y,z),r,chrome if x>0 else pink,g)
    point((0,-.88,2.39),27,parent=g)
    render(name,1160,1160,24,21)
def capsule(name):
    # A mechanical send key, plugged into its destination.
    bigkey((0,0,.045),s=1.25,mode='RUN')
    pipe([(.6,.7,.67),(.94,1.931,.75),(1.513,2.526,1.45),(1.43,2.542,2.366),(.677,2.23,2.706),(-.36,2.1,2.234),(-1.44,2.09,2.441),(-2.2,1.86,2.15),(-2.45,1.463,1.545),(-2.56,.96,1.012)],.117,hot)
    g=group((-2.56,.96,1.023),rot=(2.38,0,0))
    cyl((0,0,-.06),.206,.308,red,g,bev=.07)
    cube((0,0,.34),(.61,.44,.78),.128,milk,g)
    cube((0,0,.883),(.453,.292,.48),.082,chrome,g)
    cube((0,0,1.132),(.342,.187,.052),.026,wine,g)
    star((-1,-.1,2.296),.54,pink,rot=face)
    star((.223,.123,2.987),.237,milk,rot=face)
    render(name,1000,880,26,33)
def mesh(name):
    for i,(x,y,z,az,fn) in enumerate([(-2.04,0,.94,-13,book),(1.97,.61,.99,18,computer),(.24,-2.242,.12,-12,node)]):
        fn((x,y,z),az,.886)
        cyl((x,y,z-.152),1.59,.219,ruby,bev=.084)
        ring((x,y,z-.046),1.37,.027,led)
    for i in (-1,1):
        pipe([(0,-2.188,.02),(i*1.66,-2.64,.051),(i*2.718,-2.038,.277),(i*2.933,-.91,.716),(i*2.18,.56,.732)],.066,led)
        sphere((i*2.62,-2.206,.242),.138,milk)
    pipe([(-2.282,1.186,.894),(-1.3,2.368,1.136),(0,2.66,1.435),(1.528,1.982,1.187),(1.945,1.324,.924)],.076,hot)
    render(name,1160,1000,-9,29)
def tendril(x,y,z,k=1,s=1,parent=None):
    g=group((x,y,z),s=s,parent=parent)
    knots=[(-.037,0,0),(-.267,.114,.53),(-.166,.03,1.11),(.325,-.057,1.53),(.562,-.115,2.122),(.239,-.17,2.512),(-.217,-.133,2.424),(-.351,-.111,2.12),(-.19,-.13,1.952),(.013,-.118,2.007)]
    radii=[1,.944,.787,.621,.483,.324,.24,.169,.104,.006]
    pipe([(a*k,b,c) for a,b,c in knots],.382,fuchsia,g,taper=radii)
    for i in range(len(knots)-2):
        a=Vector(knots[i]);d=Vector(knots[i+1]);l=Vector(knots[max(0,i-1)]);f=Vector(knots[i+2])
        count=[2,3,3,3,3,4,3,3][i]
        for j in range(count):
            t=(j+.4)/count
            u=.5*((2*a)+(-l+d)*t+(2*l-5*a+4*d-f)*(t*t)+(-l+3*a-3*d+f)*t*t*t)
            r=.382*((1-t)*radii[i]+t*radii[i+1])
            for sign in (-1,1):
                p=(u.x*k+sign*.318*r,u.y-r*.905,u.z)
                ring(p,r*.189,r*.064,rose,g,face)
                cyl(p,r*.178,r*.069,red,g,face)
def pearlcore(name):
    g=group()
    tendril(0,-.093,-1.31,1,.89,g)
    for i in range(16):
        a=random.random()*6.28
        sphere((1.026*cos(a),random.uniform(-.55,.45),1.06*sin(a)),random.uniform(.016,.086),chrome,g,n=20)
    shell=mat('Blown pink sugar','ffe0eb',.051,0,.19,0,.981)
    sphere((0,0,0),1.51,shell,g,n=96)
    sphere((0,0,0),1.491,shell,g,n=80)
    ring((0,0,-1.28),.829,.103,chrome,g)
    cyl((0,0,-1.451),1.012,.212,ruby,g,bev=.08)
    cyl((0,0,-1.55),.91,.125,steel,g,bev=.05)
    ring((0,0,-1.416),.995,.032,led,g)
    point((-.836,.368,.083),11,parent=g)
    render(name,930,970,13,8,level=.84)
def cluster(name):
    for i,(pos,m,r) in enumerate([((0,0,.75),fuchsia,.77),((1.32,.05,1.582),milk,.57),((-.57,-.27,2.232),pink,.72),((-1.48,-.1,.623),chrome,.486),((.44,-.58,-.41),rose,.54),((.68,1.234,.792),violet,.466)]):
        sphere(pos,r,m)
        if i:pipe([pos,(0,0,.75)],.128,chrome)
    render(name,666,604,23,18)


def layers(name):
    # A cutaway, with a Mac underneath a connected board and a command tile.
    g=group()
    slab((0,0,.145),(3.61,3.61,.272),.71,dark,g,edge=.082)
    slab((0,0,.595),(4,4,.94),.68,milk,g,edge=.117)
    slab((0,0,1.035),(3.78,3.78,.13),.594,steel,g)
    slab((0,0,1.104),(3.55,3.55,.068),.57,tan,g)
    for i in range(5):
        slab((-1.066+i*.318,-1.999,.59),(.191,.079,.037),.036,dark,g,face)
    for i in range(2):cyl((1.132-.22*i,-2.001,.591),.058,.054,apple if i==0 else led,g,face)
    for i in range(19):slab((1.997,.133*(i-9),.536),(.047,.377,.017),.021,tan,g,(pi/2,0,pi/2))
    for level in (1.22,3.08):
        for x in (-1.54,1.54):
            for y in (-1.54,1.54):
                cyl((x,y,level),.126,.25,chrome,g)
                cyl((x,y,level+.159),.066,.131,led,g)
    for z in (1.14,3.09):
        star((0,0,z),.735,ruby,g)
    slab((0,0,2.627),(4.3,4.3,.331),.61,ruby,g,edge=.124)
    slab((0,0,2.797),(4.027,4.027,.064),.54,smoke,g)
    for i in range(4):
        sub=group((0,0,2.846),90*i,1,g)
        for j in range(8):
            x=(j-3.5)*.192
            tx=x*1.877
            pipe([(x,.785,0),(x,1.023,0),(tx,1.459,0),(tx,1.82,0)],.022,led if j%3==0 else chrome,sub,sharp=True)
            cyl((tx,1.82,.003),.056,.028,white if j%3==0 else chrome,sub)
    slab((0,0,2.911),(1.74,1.74,.245),.237,chrome,g,edge=.075)
    slab((0,0,3.035),(1.524,1.524,.088),.197,dark,g)
    star((0,0,3.077),.602,led,g)
    slab((0,0,4.6),(3.796,3.796,.251),.611,glass,g,edge=.119)
    slab((0,0,4.744),(3.465,3.465,.209),.567,rose,g,edge=.095)
    slab((0,0,4.889),(3.15,3.15,.291),.44,red,g,edge=.104)
    slab((0,0,5.105),(2.879,2.879,.355),.38,fuchsia,g,edge=.156)
    for x in [-1,1]:
        pipe([(.56*x,.562,5.316),(x*.992,0,5.316),(.56*x,-.562,5.316)],.096,white,g,sharp=True)
    cube((0,0,5.314),(.178,1.618,.174),.08,white,g,(0,0,-.326))
    point((-.738,-1.356,2.051),22)
    render(name,1080,1360,33,28,pad=1.058)
def lampdesk(pos,s=1,parent=None):
    g=group(pos,s=s,parent=parent)
    cyl((0,0,.093),.507,.186,fuchsia,g,bev=.09)
    cyl((0,0,.214),.16,.17,chrome,g)
    pipe([(0,0,.226),(-.25,.06,1.39),(-.196,.07,1.965),(.355,.07,2.23),(.763,0,1.94)],.072,rose,g)
    hood=group((.788,0,1.874),parent=g,rot=(-.45,-.53,0))
    sphere((0,0,.087),(.535,.535,.553),fuchsia,hood)
    cyl((0,0,-.028),.54,.249,pearl,hood,bev=.062)
    cyl((0,0,-.137),.507,.115,white,hood)
    sphere((0,0,-.207),.233,white,hood)
    point((0,0,-.386),24,(1,.38,.107),hood)
def plant(pos,s,parent):
    g=group(pos,s=s,parent=parent)
    cyl((0,0,.36),.483,.696,rose,g,bev=.149)
    cyl((0,0,.68),.377,.089,tan,g)
    for i in range(7):
        a=i*2.45;s=random.uniform(.31,.88)
        v=Vector((s*cos(a),s*sin(a),random.uniform(.53,1.294)))
        leaf=group(Vector((0,0,.7))+.45*v,parent=g,rot=v.to_track_quat('Z','X').to_euler())
        sphere((0,0,0),(.251,.126,v.length*.55),[pearl,fuchsia,red,pink][i%4],leaf)
        pipe([(0,.111,-v.length*.45),(0,.131,.192)],.011,rose,leaf)
def cup(pos,s,parent):
    g=group(pos,s=s,parent=parent)
    cyl((0,0,.318),.325,.626,fuchsia,g,bev=.093)
    ring((0,0,.606),.284,.044,rose,g)
    cyl((0,0,.615),.258,.023,wine,g)
    ring((.321,0,.379),.192,.056,fuchsia,g,face)
    star((0,-.325,.317),.148,milk,g,face)
def study(name):
    g=group()
    slab((0,0,.207),(6,3.84,.35),.85,rose,g,edge=.162)
    slab((0,0,.42),(5.94,3.78,.228),.85,ivory,g,edge=.11)
    computer((0,.235,.534),-6,1.234,g)
    lampdesk((-2.265,.396,.538),1.09,g)
    plant((2.175,.756,.545),.78,g)
    cup((1.894,-1.03,.538),1.137,g)
    for i in range(2):slab((-2,-1,.635+i*.197),(1.104,.863,.176),.085,[pearl,pink][i],g,(0,0,.283+i*.18))
    render(name,850,741,14,22)
def servers(name):
    g=group()
    slab((0,0,.12),(5.347,4.123,.377),.834,dark,g,edge=.15)
    slab((0,0,.275),(5.228,4,.172),.758,smoke,g,edge=.064)
    for i in range(3):
        gg=group(((i-1)*1.587,0,.327),parent=g)
        count=[4,6,3][i]
        for j in range(count):
            sub=group((0,0,.288+.577*j),parent=gg)
            slab((0,0,0),(1.494,2.028,.544),.192,rose if i==1 else ivory,sub,edge=.07)
            slab((0,-1.013,.002),(1.31,.396,.045),.109,red if i==1 else wine,sub,face)
            for k in range(6):cube((-.501+k*.112,-1.046,0),(.046,.034,.211),.015,pearl if i==1 else tan,sub)
            for k in range(2):cyl((.314+k*.15,-1.057,.054),.047,.049,apple if j%2==0 else led,sub,face)
        star((0,0,count*.577),.469,ruby,gg)
        pipe([(.33,-1.061,.239),(.298,-1.361,.216),(.044,-1.612,.134),(-i*.81,-1.829,.135)],.072,led,gg)
    point((.816,-1.122,.695),14,parent=g)
    render(name,828,760,29,24)
def results(name):
    root=group()
    slab((0,0,.266),(3.97,2.551,.5),.478,red,root,edge=.177)
    slab((0,0,.631),(4.074,2.66,.801),.53,rose,root,edge=.232)
    slab((0,0,1.052),(3.878,2.5,.418),.466,milk,root,edge=.193)
    slab((0,.39,1.227),(3.16,.521,.093),.218,wine,root)
    slab((0,-.651,1.251),(1.984,.66,.165),.168,dark,root,edge=.078)
    label('PASS',(0,-.654,1.354),.56,apple,root,(0,0,0))
    for i in (-1,1):cyl((i*1.369,-.608,1.288),.174,.117,fuchsia,root)
    page=group((0,.357,1.265),parent=root,rot=(deg(-12),0,0))
    slab((0,0,1.507),(2.527,3.141,.043),.083,milk,page,face)
    cyl((0,-.036,2.204),.651,.081,red,page,face)
    symbols(page,0,-.106,2.204,.531,'check')
    for j in range(4):
        cube((-.054,-.033,.223+j*.322),(1.549,.022,.062),.011,rose,page)
        cyl((.946,-.033,.221+j*.322),.079,.028,fuchsia,page,face)
    for i in (-1,1):
        star((2.042*i,0,2.248+.464*i),.355,led,root,face)
        star((1.62*i,.188,2.83+.448*i),.207,pink,root,face)
    render(name,817,879,23,24)
def nightshift(name):
    # An isometric corner room looking into a blue, star-filled city.
    g=group()
    ink=mat('Indigo velvet','211c44',.32)
    sky=mat('Midnight','311b5f',.4,glow=.58)
    glow=mat('Warm lamplight','ffb254',.2,glow=3.6)
    moon=mat('Moon','ffe3a2',.3,glow=2)
    periwinkle=mat('Periwinkle','9160eb',.33,glow=.18)
    slab((0,0,.037),(8.91,5.646,.653),.89,ink,g,edge=.24)
    slab((0,0,.29),(8.799,5.507,.217),.83,violet,g,edge=.084)
    slab((0,0,.37),(8.636,5.32,.159),.777,night,g)
    slab((0,2.363,3.12),(8.76,6.332,.547),.857,night,g,face,.229)
    slab((0,2.135,3.293),(8.444,5.606,.354),.803,violet,g,face,.129)
    slab((0,1.952,3.353),(8.114,5.35,.221),.597,night,g,face,.109)
    slab((.133,1.856,3.921),(6.881,3.64,.292),.567,periwinkle,g,face,.121)
    slab((.133,1.689,3.921),(6.533,3.331,.264),.441,ink,g,face,.095)
    slab((.133,1.549,3.921),(6.25,3.061,.116),.357,sky,g,face,.051)
    for i in range(21):
        height=random.uniform(.239,.896)
        x=-2.75+i*.284
        slab((x,1.465,2.496+height*.5),(.283,height,.094),.019,ink,g,face)
        for k in range(3):
            for v in range(2):
                if random.random()>.55:cube((x-.073+v*.139,1.402,2.592+k*height/4),(.055,.032,.065),.013,glow if k%2 else lilac,g)
    for i in range(37):
        x=random.uniform(-2.792,3.022);z=random.uniform(3.488,5.34)
        if abs(x-1.84)<.751:continue
        star((x,1.427,z),random.choice([.045,.062,.114]),moon if i%2 else lilac,g,face)
    # Moon with a darker inset.
    cyl((1.787,1.394,4.537),.627,.071,moon,g,face)
    cyl((2.056,1.338,4.736),.578,.08,sky,g,face)
    for x in (-.887,.795):cube((x,1.367,3.875),(.124,.24,3.317),.054,night,g)
    slab((.105,1.553,2.361),(6.975,1.098,.218),.181,violet,g)
    for x in (-3.017,3.017):
        slab((x,0,1.045),(.466,2.77,1.514),.176,pearl,g)
    slab((0,-.061,1.772),(7.955,3.203,.294),.434,pearl,g,edge=.129)
    slab((0,-.061,1.923),(7.916,3.166,.09),.418,ivory,g)
    phase={'nightshift':'terminal','push':'code','working':'sleep','complete':'check'}[name]
    computer((-.391,.18,1.96),-4,1.149,g,phase,True)
    if name=='working':
        for i in range(8):
            x=1.54+i*.17
            cyl((x,-.871,2.68),.052,.052,led if i!=5 else milk,g,face)
        point((2.22,-1.08,2.394),26,(1,.071,.175),g,r=.498)
    if name=='complete':
        point((-.52,-1.35,3.854),16,(.023,1,.73),g,r=.53)
        point((2.43,-.982,2.228),10,(.074,1,.74),g,r=.38)
    lampdesk((-3.034,-.071,1.965),1.013,g)
    node((2.145,.038,1.957),5,.734,g)
    plant((3.187,.873,1.981),.681,g)
    cup((1.286,-.99,1.985),1,g)
    pipe([(-.838,-.267,2.057),(-1.617,-.81,2.008),(-1.56,-1.753,1.77),(-1.311,-1.833,.912),(-.372,-1.898,.632),(1.808,-1.949,.634),(2.626,-1.84,1.13),(2.782,-1.527,1.962),(2.58,-.222,2.083)],.051,led,g)
    point((-1.94,-1.484,3.252),77,(1,.295,.093),g,r=.774)
    point((.536,-1.486,.932),31,(1,.012,.211),g,r=.67)
    point((2.708,-1.429,2.681),26,(1,.038,.225),g)
    lamp((2.37,1.281,5),(1.204,-.434,1.59),108,1.7,(.307,.166,1),g)
    scene.world.color=(.071,.032,.13)
    render(name,1540,1190,23,19,pad=1.03,level=.082 if name=='working' else .166)


def tentacle(name):
    tendril(0,0,0,s=1.6)
    render(name,523,845,-12,4)
def dial(name):
    steelBlue=mat('Platinum','ddd1cb',.334,.82)
    outer=mat('Titanium','80717a',.288,.82)
    cyl((0,0,.2),1.93,.41,black,bev=.19,n=144)
    cyl((0,0,.49),1.772,.34,steelBlue,bev=.121,n=144)
    cyl((0,0,.67),1.748,.21,outer,bev=.062,n=144)
    for i in range(116):
        a=i*2*pi/116
        cube((1.641*cos(a),1.641*sin(a),.77),(.261,.054,.139),.024,chrome,rot=(0,0,a),n=2)
    cyl((0,0,.877),1.573,.337,chrome,bev=.113,n=144)
    ring((0,0,1.026),1.426,.035,outer)
    cyl((0,0,1.016),1.341,.177,steelBlue,bev=.081,n=132)
    for i in range(36):ring((0,0,1.1),.28+.028*i,.006,chrome)
    slab((0,1.122,1.146),(.144,.732,.062),.072,wine)
    slab((0,1.122,1.186),(.081,.663,.051),.039,led)
    star((0,0,1.102),.341,wine)
    render(name,660,660,0,89.999,pad=1.023,level=.832)

push = working = complete = nightshift
