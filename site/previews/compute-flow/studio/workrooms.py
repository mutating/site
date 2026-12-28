"""Illustrations for the 21 / 25 / 49 combination.
An unlit contour pass of each miniature shares the camera of the colour pass.
Blender --background --python studio/start.py -- archpc archmini archpair
"""
def arched_wall(g,w,z,y,d,m,lip=.09):
    # Straight jambs, a flat sill and a genuine semicircular crown.
    r=w*.5
    curve=[(r,.04)]+[(r*cos(pi*k/72),z+r*sin(pi*k/72)) for k in range(73)]+[(-r,.04)]
    n=len(curve)
    pts=[(x,y+t*d,h) for t in (0,1) for x,h in curve]
    quads=[(j+n,((j+1)%n)+n,(j+1)%n,j) for j in range(n)]
    geo=bpy.data.meshes.new('Arch')
    geo.from_pydata(pts,[],[list(range(n)),list(range(n,n*2))[::-1]]+quads)
    o=bpy.data.objects.new('Alcove',geo);scene.collection.objects.link(o)
    for p in list(geo.polygons)[3:-1]:p.use_smooth=True
    finish(bevel(o,lip,6),m,g)
def outline_pass(name,thickness=2.66):
    if name.startswith('pen'):
        contours(name)
        scene.render.line_thickness=thickness
        bpy.context.view_layer.freestyle_settings.linesets[0].linestyle.color=(1,.765,.809)
def arcade(name):
    interiors()
    outline_pass(name)
    double=name.endswith('pair')
    blue=name.endswith('mini')
    g=group()
    core=2.614
    backdrop=mat('After hours','6e325f' if blue else 'ff815f',.61)
    for w,y,d,col in [(6.28,1.12,.49,berry),(6.133,.798,.672,alabaster),(5.69,.656,.274,rose),(5.443,.531,.17,backdrop)]:
        arched_wall(g,w,core,y,d,col)
    for w,y,d,col in [(4.952,.414,.293,trim),(4.731,.358,.152,mauve if blue else nectar)]:
        arched_wall(g,w,core,y,d,col,.055)
    for x in [-1.238,1.238]:
        cube((x,.289,2.109),(.078,.156,4.127),.039,ivory,g)
    cube((0,.251,2.533),(4.88,.149,.109),.051,ivory,g)
    pipe([(2.442*cos(a*pi/36),.125,core+2.442*sin(a*pi/36)) for a in range(37)],.075,alabaster,g)
    for i in range(22 if blue else 7):
        x=random.uniform(-2,2)
        z=core+random.uniform(.123,sqrt(2.26**2-x**2))
        r=random.uniform(.024,.094)
        if i%4==0:star((x,.222,z),r*1.973,white,g,face)
        else:sphere((x,.22,z),r,white,g,n=12)
    if blue:
        for x,y,z,r,m in [(0,.165,4.165,.537,white),(.201,.084,4.274,.474,mauve)]:
            cyl((x,y,z),r,.109,m,g,face,.035)
    else:
        star((0,.17,4.247),.392 if not double else .573,hot,g,face,.224)
        point((0,-.15,4.04),9,(1,.086,.122),g)
    for x in [-1.81,1.81]:
        h=3.47+(.102 if x>0 else -.029)
        pipe([(x,-.228,4.243),(x,-.228,h)],.034,berry,g)
        cyl((x,-.228,h),.112,.278,berry,g)
        sphere((x,-.228,h-.149),(.323,.323,.195),lacquer,g)
        sphere((x,-.228,h-.252),(.241,.241,.159),white,g)
        point((x,-.23,h-.437),12,(1,.451,.151),g)
    for z,w,d,h,m in [(.014,6.518,4.181,.365,berry),(.166,6.549,4.231,.126,led),(.302,6.744,4.337,.247,trim),(.452,6.569,4.21,.166,milk)]:
        slab((0,-.439,z),(w,d,h),.694,m,g,edge=.118)
    for x in [-2.224,2.224]:
        cube((x,-.678,.808),(.27,1.861,.63),.106,rose,g)
    slab((0,-.854,1.118),(5.873,2.739,.239),.417,apricot,g,edge=.106)
    slab((0,-.854,1.219),(5.869,2.74,.112),.417,alabaster,g,edge=.051)
    if double:
        computer((-1.12,-.525,1.288),-6,.9,g,'star',True,alabaster)
        node((1.122,-.876,1.294),8,.821,g)
        plant((1.874,-.118,2.56),.635,g)
        fibre([(-.36,-1.273,1.33),(.048,-2.208,1.331),(.763,-2.306,1.288),(1.148,-2.21,1.329),(1.328,-1.844,1.331)],g,.049)
    elif blue:
        node((0,-.926,1.3),-6,1.073,g)
        tomcat((.095,-.781,3.011),.954,g)
        for j in range(3):
            slab((1.969,-.777,1.369+.167*j),(.988,1.228,.147),.119,[rose,trim,pearl][j],g,(0,0,.223*j),.067)
        plant((-1.994,-.599,1.291),.937,g)
        cup((1.969,-.776,1.798),.826,g)
        point((-.21,-.118,2.998),27,(.441,.012,.719),g)
    else:
        computer((0,-.62,1.294),3,.967,g,'star',True,alabaster)
        tomcat((1.968,-.961,1.394),.855,g)
        plant((-2.008,-.327,1.291),.834,g)
        cup((-1.843,-1.577,1.284),.913,g)
    point((0,-1.276,.791),27,(1,.004,.141),g)
    for sign in [-1,1]:
        point((2.48*sign,-.127,2.133),24,(1,.182,.094),g)
    photograph(name,(0,-.442,2.723),7.04,1070,1000,0,9,.89)
archpc=archmini=archpair=penpc=penmini=penpair=arcade

def feed(name):
    """Output slot at y = 69% of the frame. The moving paper is live HTML."""
    interiors()
    g=group()
    for y,z,w,h,r,d,m in [(.054,0,8.017,2.37,.642,1.74,berry),(-.42,.09,8.16,2.427,.64,1.41,pearl),(-.802,.11,8.275,2.29,.62,1.04,alabaster),(-1.283,.048,7.962,1.945,.511,.21,trim)]:
        slab((0,y,z),(w,h,d),r,m,g,face,d*.439)
    for x in [-3.7,3.7]:
        flange(g,x,-1.34,.07,.145)
        cube((x*.92,.551,-1.271),(.768,.853,.39),.169,wine,g)
    for i in range(16):
        x=-3.162+i*.17
        slab((x,-1.39,.411),(.086,.413,.056),.042,apricot,g,face,.022)
        slab((x,-1.415,.426),(.057,.37,.032),.026,tan,g,face,.013)
    for j in range(3):
        x=2.036+j*.443
        cyl((x,-1.394,.412),.174,.068,berry,g,face,.032)
        sphere((x,-1.442,.412),(.133,.076,.133),[rose,led,apple][j],g)
    star((0,-1.466,.461),.357,fuchsia,g,face,.206)
    for y,w,h,c in [(-1.421,6.696,.567,apricot),(-1.512,6.496,.465,steel),(-1.583,6.279,.329,black)]:
        slab((0,y,-.388),(w,h,.16),h*.479,c,g,face,.072)
    for side in (-1,1):
        x=3.06*side
        ring((x,.193,1.17),.264,.058,alabaster,g)
    tomcat((.646,-.036,1.325),1.341,g)
    plant((-2.791,.116,1.306),.748,g)
    for j in range(2):
        slab((2.821,-.099,1.39+.196*j),(1.214,1.061,.192),.095,[berry,rose][j],g,(0,0,-.092+j*.283),.069)
    cup((2.927,-.24,1.686),.959,g)
    photograph(name,(0,-.149,.643),8.606,1260,690,0,9,.92)
feedunit=feed

def blockhouse(name):
    """Three spaces on a single slab. Centre lines 18/50/82 percent."""
    interiors()
    outline_pass(name,1.9)
    g=group()
    board(g,16.24,4.495)
    for j in range(3):
        x=(j-1)*5.325
        t=group((x,0,0),parent=g)
        slab((0,1.592,2.611),(5.302,4.634,.55),.516,alabaster,t,face,.256)
        slab((0,1.329,2.564),(4.989,4.352,.144),.392,[rose,apricot,iris][j],t,face,.067)
        w=group((0,-.377,0),parent=t)
        venetian(w,[-1.06,.966,.985][j],2.856,2.029,2.941,j==2)
        if not j:shelf(w,1.01,3.273,1.822)
        else:wallclock(w,-1.386,3.765,.449)
        for s in [-1,1]:
            cube((s*1.571,-.18,.793),(.211,1.536,.736),.09,pearl,t)
        slab((0,-.368,1.134),(4.664,2.644,.241),.338,alabaster,t,edge=.109)
        if j==0:
            laptop2((-.107,-.603,1.267),-8,1.04,t)
            cup((1.719,-1.119,1.271),.808,t)
            plant((-1.811,.012,1.262),.693,t)
        elif j==1:
            computer((0,.103,1.272),-4,1.037,t,'star',True,alabaster)
            lampdesk((-1.802,.062,1.266),.748,t)
            tomcat((1.629,-.455,1.323),.65,t)
        else:
            node((-.115,-.383,1.283),9,.984,t)
            plant((1.684,-.272,1.26),.772,t)
            for k in range(3):
                slab((-1.72,.011,1.347+k*.17),(.847,1.127,.169),.103,[pearl,berry,rose][k],t)
            star((-.326,.67,3.266),.419,led,t,face)
        for k in range(6):
            slab((.319*(k-2.5),-2.257,.332),(.181,.086,.03),.04,apricot,t,face)
    for x in [-7.9,-2.649,2.649,7.9]:
        slab((x,.033,2.536),(2.824,4.606,.222),.331,alabaster,g,(pi/2,0,pi/2),.104)
    for n in range(-16,17):
        c=[rose,berry][n%2]
        tile=group((n*.485,.177,4.973),parent=g,rot=(.244,0,0))
        slab((0,0,0),(.504,3.382,.274),.238,c,tile,edge=.129)
        slab((0,-1.527,-.146),(.504,.503,.282),.248,c,tile,face,.134)
    point((0,.062,.79),16,parent=g)
    photograph(name,(0,0,2.586),16.679,2080,780,0,8,.768)
blockhouse3d=penhouse=blockhouse
def writing(name):
    # Preserve the centring of the original small icons when switching states.
    global out
    target=name[3:]
    outline_pass(name,3.32 if target.startswith('bay') else 3.0 if target=='install' else 6.35 if target in ['sprout','brackets','verify'] else 4.7)
    # The source functions select their geometry by name. Use a subfolder
    # so the illustration being traced remains available in the same batch.
    work=out/'contours'
    work.mkdir(exist_ok=True)
    original=out
    try:
        out=work
        globals()[target](target)
        (out/(target+'.png')).replace(original/(name+'.png'))
    finally:
        out=original
pensprout=penbrackets=penverify=pengitbox=penprogramchip=penflasks=peninstall=penbaypc=penbaymini=penbaybook=writing
