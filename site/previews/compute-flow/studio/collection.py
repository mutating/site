"""Tactile tabletop dioramas and small instruments for the 'one time' studies."""
def workshop():
    global jelly, cherry, alabaster, glowcream
    jelly=mat('Confection','ff589f',.20,.04,.62,0,.08)
    cherry=mat('Juice','fe1a75',.21,0,.47,0,.16)
    alabaster=mat('Shell','ffe1c6',.43)
    glowcream=mat('Warm light','ffc674',.18,0,.56,2.9)
    for material in [alabaster,ivory,rose,pearl,milk,peach]:
        nodes=material.node_tree.nodes
        links=material.node_tree.links
        shader=nodes.get('Principled BSDF')
        shader.inputs['Subsurface Weight'].default_value=.053
        shader.inputs['Subsurface Scale'].default_value=.042
        shader.inputs['Roughness'].default_value=.48
        noise=nodes.new('ShaderNodeTexNoise')
        noise.inputs['Scale'].default_value=87
        noise.inputs['Detail'].default_value=2.3
        bump=nodes.new('ShaderNodeBump')
        bump.inputs['Strength'].default_value=.24
        bump.inputs['Distance'].default_value=.027
        links.new(noise.outputs['Fac'],bump.inputs['Height'])
        links.new(bump.outputs['Normal'],shader.inputs['Normal'])
def board(root,w,d):
    for z,r,h,m in [(0,.9,.33,rose),(.176,.91,.087,led),(.327,.97,.252,alabaster)]:
        slab((0,0,z),(w,d,h),r,m,root,edge=.124)
    slab((0,0,.434),(w-.22,d-.22,.087),.88,milk,root)
def fibre(path,parent=None,size=.068):
    pipe(path,size*1.18,cherry,parent)
    pipe([(x,y-size*.63,z+size*.614) for x,y,z in path],size*.48,led,parent)
    for x,y,z in path[1:-1:2]:
        point((x,y-.049,z+.12),3.1,parent=parent)
def homebase(name):
    workshop()
    root=group()
    board(root,9.55,4.49)
    slab((0,1.746,2.634),(8.956,4.953,.473),.971,alabaster,root,face,.218)
    slab((0,1.521,2.669),(8.537,4.53,.174),.808,pearl,root,face,.079)
    slab((0,1.4,2.69),(8.337,4.31,.083),.774,rose,root,face)
    for s in [-1,1]:
        # Soft window pockets, warm diffused light.
        x=s*3.276
        slab((x,1.35,2.921),(1.282,2.667,.196),.6,ivory,root,face,.081)
        slab((x,1.228,2.92),(1.108,2.448,.169),.519,white,root,face,.082)
        cube((x,1.119,2.955),(.078,.129,2.519),.037,alabaster,root)
        cube((x,1.12,2.918),(1.204,.128,.096),.043,alabaster,root)
        slab((x,1.03,1.782),(1.573,.608,.165),.123,milk,root,edge=.075)
        point((x,1,3.25),26,(1,.369,.108),root)
    # Shelf, books and a little luminous four-pointed star.
    slab((-.04,1.026,3.808),(4.77,.656,.183),.105,ivory,root,edge=.073)
    for i,m in enumerate([fuchsia,alabaster,pearl,milk,red]):
        h=[.61,.705,.622,.51,.482][i]
        cube((-1.95+i*.232,.885,3.88+h/2),(.21,.434,h),.04,m,root)
        cube((-1.95+i*.232,.668,4.03),(.163,.013,.04),.005,tan,root)
    star((0,.917,4.36),.462,glowcream,root,face)
    point((0,.87,4.4),15,(1,.452,.137),root)
    plant((1.683,.954,3.89),.62,root)
    for i in [0,1]:
        slab((-.521,.91,3.965+i*.113),(.597,.319,.108),.055,[pearl,ivory][i],root)
    laptop2((-2.72,-.47,.472),-18,.968,root)
    computer((.13,.219,.486),-4,1.114,root,'star',True,alabaster)
    node((2.854,-.116,.484),18,.952,root)
    cup((3.752,-1.494,.484),.842,root)
    lampdesk((1.853,.921,.486),.848,root)
    for s in [-1,1]:
        fibre([(s*2.632,-1.061,.519),(s*2.556,-1.637,.55),(s*2.108,-1.896,.543),(s*1.286,-1.9,.548),(s*1.136,-.695,.549),(.146,-.33,.555)],root)
    render(name,1450,916,1,15,1.031)
def ribbonpool(name):
    workshop()
    g=group()
    for j,(x,y,s,angle) in enumerate([(-5.1,-.25,.996,-9),(0,.378,1.096,0),(5.1,-.207,1,14)]):
        t=group((x,y,0),angle,s,g)
        cyl((0,0,.146),1.94,.244,rose,t,bev=.113)
        cyl((0,0,.304),1.978,.213,alabaster,t,bev=.104)
        ring((0,0,.395),1.705,.033,led,t)
        if j==0:laptop2((.112,-.193,.414),-7,1.057,t)
        elif j==1:
            computer((0,.092,.413),0,1.056,t,'star',True,alabaster)
            plant((1.399,-.32,.418),.592,t)
        else:node((0,0,.424),0,1.08,t)
    for s in [-1,1]:
        path=[(s*5.046,-1.356,.523),(s*4.679,-1.927,.365),(s*3.67,-2.009,.434),(s*2.989,-1.426,.821),(s*3.176,-.525,1.242),(s*3.73,-.886,1.052),(s*3.385,-1.214,.524),(s*2.474,-1.218,.249),(s*1.72,-.892,.349),(s*1.21,-.513,.513),(s*.569,-.116,.545)]
        fibre(path,g,.103)
        for k in range(8):
            t=k/7
            sphere((s*(7.436+t*1.606),-.49+.193*cos(t*3),1.08+.59*sin(t*2)),.141-.11*t,jelly,g)
        star((s*3.502,.376,1.965),.273,led,g,face)
    render(name,2340,622,0,18,1.015)
def branchpiece(name):
    workshop()
    g=group(rot=(.022,-.21,.04))
    if name=='sprout':
        pipe([(-.525,0,1.381),(-.517,0,-1.235)],.146,cherry,g)
        pipe([(-.476,0,-.794),(-.196,0,-.294),(.761,0,.093),(.898,0,.876)],.146,cherry,g)
        for x,z in [(-.53,1.289),(-.53,-1.213),(.904,.961)]:
            cyl((x,0,z),.527,.324,pearl,g,face,.113)
            cyl((x,-.105,z),.487,.371,alabaster,g,face,.157)
            cyl((x,-.308,z),.306,.092,red,g,face,.036)
            sphere((x,-.36,z),(.256,.087,.256),jelly,g)
    elif name=='brackets':
        for sign in [-1,1]:
            pts=[(.805*sign,0,1.012),(1.63*sign,0,0),(.805*sign,0,-1.012)]
            pipe(pts,.254,alabaster,g,sharp=True)
            for p in pts:sphere(p,.254,alabaster,g)
        a=(.329,0,1.423);b=(-.329,0,-1.423)
        pipe([a,b],.222,jelly,g)
        for p in [a,b]:sphere(p,.222,jelly,g)
    else:
        slab((0,.056,0),(2.551,3.346,.472),.396,alabaster,g,face,.204)
        slab((0,-.181,-.012),(2.269,3.043,.139),.311,milk,g,face,.068)
        slab((0,-.226,1.444),(1.381,.596,.361),.249,jelly,g,face,.139)
        for z in (-.936,-.35,.236):
            slab((.258,-.267,z),(1.017,.118,.092),.045,tan,g,face)
            pts=[(-.859,-.341,z+.099),(-.691,-.341,z-.105),(-.439,-.341,z+.19)]
            pipe(pts,.084,cherry,g,sharp=True)
            for p in pts:sphere(p,.084,cherry,g)
    render(name,522,532,20,15,1.071)
sprout=brackets=verify=branchpiece

def connector(name):
    workshop()
    g=group()
    clay=mat('Caramel','ffc935',.25,.14,.38,.26)
    goo=mat('Candy body','ff408b',.178,0,.57,0,.018)
    # A soft asymmetrical desk creature, with a gripper cable to each host.
    verts=[]; faces=[]; rings=64; count=112
    for j in range(rings+1):
        t=pi*j/rings
        v=(1+cos(t))*.5
        for i in range(count):
            a=2*pi*i/count
            r=(1.18+.68*(1-v)**2)*sin(t)
            r+=.78*math.exp(-((v-.125)*9.5)**2)*(.72+.275*cos(6*a+.5))
            x=.24*v+r*cos(a)
            y=.66+r*.766*sin(a)
            z=.187+3.026*v+.035*sin(2*a)*sin(t)
            verts.append((x,y,z))
            if j<rings:
                idx=j*count+i;nxt=j*count+(i+1)%count
                faces.append((idx,idx+count,nxt+count,nxt))
    me=bpy.data.meshes.new('Spirit');me.from_pydata(verts,[],faces);o=bpy.data.objects.new('Spirit',me);scene.collection.objects.link(o)
    finish(o,goo,g)
    for p in me.polygons:p.use_smooth=True
    ring((.17,-.188,2.195),.528,.151,goo,g,face)
    sphere((.17,-.21,2.195),(.521,.366,.534),clay,g)
    sphere((.127,-.572,2.173),(.112,.089,.37),black,g)
    sphere((.07,-.65,2.338),.051,milk,g)
    for s in [-1,1]:
        sphere((.142+s*.646,-.195,1.525),(.148,.06,.058),rose,g)
        pipe([(s*.814,.603,.958),(s*1.497,-.268,.511),(s*1.984,-.543,.699),(s*2.108,-.403,1.084),(s*2.67,-.297,1.176)],.247,goo,g,taper=[1.42,1,.73,.5,.3])
        pipe([(s*.389,-.027,.737),(s*.918,-1.183,.373),(s*1.638,-1.53,.22),(s*2.126,-1.935,.237),(s*2.362,-2.216,.498),(s*2.266,-2.23,.771)],.244,goo,g,taper=[1.32,1.14,.92,.677,.36,.018])
        for j in range(5):sphere((s*(1.019+j*.185),-1.481-j*.109,.342-j*.016),.064,rose,g)
    pipe([(-.149,-.372,1.446),(.111,-.388,1.335),(.394,-.363,1.489)],.043,dark,g)
    # Tiny hosts are visibly plugged into the same system.
    laptop2((-3.49,-.504,.26),-21,.923,g)
    node((3.365,-.468,.251),18,.995,g)
    for x in [-3.43,3.43]:
        cyl((x,-.403,.13),1.571,.234,alabaster,g,bev=.09)
        ring((x,-.403,.137),1.56,.02,led,g)
    computer((0,-1.702,.026),0,.555,g,'star',False,milk)
    for s,x in [(1,-2.522),(-1,2.354)]:
        star((x,.375,2.751),.288 if s==1 else .358,hot,g,face)
        sphere((x+s*.434,.249,2.527),.061,peach,g)
    render(name,1500,787,0,15,1.036)
def numbergel(name):
    workshop()
    one=name=='single'
    m=mat('Polished gel','ff408c' if not one else 'fa2779',.144,.081,.71,.045,.061)
    g=group(rot=(.046,-.077,-.031 if one else .043))
    path=([(-1.084,0,.929),(-.445,0,1.383),(.227,0,1.75),(.265,0,.939),(.27,0,-.19),(.27,0,-1.57)] if one else
          [(-1.186,0,1.55),(-.53,0,1.886),(.381,0,1.859),(1.055,0,1.29),(.974,0,.607),(.397,0,.133),(-.266,0,.013),(.47,0,-.116),(1.174,0,-.764),(1.034,0,-1.546),(.262,0,-1.989),(-.53,0,-1.92),(-1.184,0,-1.527)])
    pipe(path,.562,m,g)
    for p in (path[0],path[-1]):sphere(p,.56,m,g)
    if one:
        pipe([(-.859,0,-1.768),(.156,0,-1.767),(1.215,0,-1.746)],.509,m,g)
        for x in [-.846,1.231]:sphere((x,0,-1.76),.506,m,g)
    else:sphere((-.226,0,0),.56,m,g)
    for x,y,z,s in [(-1.636,.015,-.902 if one else -.401,.154),(1.398,.13,.83 if one else 2.17,.112),(-1.813,-.186,-1.181 if one else -.757,.06)]:
        sphere((x,y,z),s,m,g)
    render(name,667,778,15,9,1.059)
single=triple=numbergel
def keycap(name):
    workshop()
    g=group()
    body={'keyci':jelly,'keypy':alabaster,'keytests':peach}[name]
    # Physical switches on one board; legends modeled as raised dark resin.
    slab((0,0,.056),(3.384,2.848,.109),.394,wine,g)
    slab((0,0,.234),(3.308,2.756,.364),.411,steel,g,edge=.159)
    slab((0,0,.447),(3.297,2.756,.347),.417,body,g,edge=.141)
    slab((0,0,.769),(3.14,2.578,.572),.41,body,g,edge=.228)
    slab((0,0,1.006),(2.924,2.358,.108),.373,body,g,edge=.051)
    h=group((0,.24,1.055),s=.812,parent=g,rot=(-pi/2,0,0))
    m=dark
    if name=='keyci':
        for p in [(-.483,0,.455),(-.483,0,-.467),(.476,0,.432)]:ring(p,.174,.072,m,h,face)
        pipe([(-.48,0,.302),(-.48,0,-.325)],.068,m,h)
        pipe([(-.346,0,-.389),(-.084,0,-.165),(.383,0,-.018),(.476,0,.285)],.07,m,h)
    elif name=='keypy':
        for i in [-1,1]:
            pipe([(.488*i,0,-.457),(.969*i,0,0),(.488*i,0,.457)],.105,m,h,sharp=True)
        pipe([(-.19,0,-.684),(.19,0,.684)],.096,m,h)
    else:
        pipe([(-.632,0,.013),(-.176,0,-.437),(.71,0,.52)],.13,m,h,sharp=True)
    label({'keyci':'PUSH','keypy':'RUN','keytests':'TEST'}[name],(0,-.699,1.059),.244,wine,g,(0,0,0))
    render(name,771,596,0,46,1.045)
keyci=keypy=keytests=keycap


def pocket(pos,angle,s,parent):
    g=group(pos,s=s,angle=angle,parent=parent)
    slab((0,0,.086),(1.831,1.261,.169),.31,steel,g,edge=.076)
    slab((0,0,.193),(1.668,1.134,.157),.22,milk,g,edge=.072)
    k=group((0,-.014,1.716),rot=(-.217,0,0),parent=g)
    for y,w,h,d,r,m in [(0,1.538,3.08,.247,.316,cherry),(-.124,1.46,2.966,.155,.278,black),(-.183,1.394,2.893,.112,.261,screen)]:
        slab((0,y,0),(w,h,d),r,m,k,face,.052)
    slab((0,-.258,1.272),(.427,.12,.041),.059,black,k,face)
    star((0,-.261,0),.444,led,k,face)
    slab((0,-.256,-1.292),(.569,.041,.024),.02,white,k,face)
    for z in [.33,.689]:cube((-.77,-.026,z),(.064,.123,.254),.026,rose,k)
def homeset(name):
    workshop()
    g=group()
    if name=='handset':
        pocket((0,0,0),0,1,g)
        render(name,512,585,-24,14,1.027)
        return
    board(g,8.83,4.716)
    monitor((.197,.94,.48),0,1.37,g,'star',False,False)
    laptop2((-2.401,-.64,.48),-21,1.048,g)
    pocket((2.894,.238,.483),21,.894,g)
    node((1.474,-1.016,.498),8,.663,g)
    fibre([(-1.371,-1.316,.572),(-1.106,-1.771,.548),(-.493,-1.818,.544),(.478,-1.649,.537),(1.043,-1.566,.541)],g)
    fibre([(.044,1.06,.524),(-.421,-.422,.534),(-.288,-1.43,.547),(-.124,-1.779,.548)],g)
    fibre([(1.452,-1.122,.526),(2.245,-1.425,.572),(2.775,-1.31,.547),(2.945,-.105,.527)],g)
    for k in [-1,1]:
        ring((k*2.887,.811,.55),.677,.024,led,g)
    render(name,1420,908,0,21,1.018)
handset=homeset
def terrarium(name):
    workshop()
    root=group()
    glassShell=mat('Lustre','ffe9f2',.059,0,.37,0,.986)
    for z,r,h,m in [(0,2.78,.312,steel),(.189,2.873,.167,fuchsia),(.346,2.94,.286,alabaster),(.519,2.781,.183,milk)]:
        cyl((0,0,z),r,h,m,root,bev=h*.436,n=128)
    ring((0,0,.575),2.374,.079,led,root)
    for s in [-1,1]:
        tendril(s*1.533,.39,.633,-s,.792,root)
    computer((0,.557,.64),0,1.04,root,'star',True,alabaster)
    for j in range(44):
        a=random.random()*2*pi;r=random.uniform(1.36,2.11);z=random.uniform(.837,3.69)
        if r*r+(z-1.916)**2>6.13 or (abs(a-4.712)<.78 and z<3.11):continue
        sphere((cos(a)*r,sin(a)*r,z),random.uniform(.022,.084),[steel,led,milk][j%3],root)
    # A blown glass bell with a rim and glass handle.
    for delta in (0,-.033):
        verts=[];faces=[];count=128
        for j in range(45):
            theta=min(pi/2,j/38*pi*.5)
            for i in range(count):
                a=pi*2*i/count;r=(2.513+delta)*sin(theta)
                verts.append((r*cos(a),r*sin(a),2.167+(2.516+delta)*cos(theta)-max(0,j-38)*.26))
                if j<44:
                    k=j*count+i;u=j*count+(i+1)%count
                    f=(k,k+count,u+count,u)
                    faces.append(f if not delta else f[::-1])
        me=bpy.data.meshes.new('Glass');me.from_pydata(verts,[],faces);o=bpy.data.objects.new('Bell',me);scene.collection.objects.link(o)
        finish(o,glassShell,root)
        for p in me.polygons:p.use_smooth=True
    ring((0,0,.678),2.504,.074,glassShell,root)
    ring((0,0,4.681),.324,.069,steel,root)
    sphere((0,0,4.856),.295,jelly,root)
    render(name,1296,1180,9,13,1.036,.812)
def workstation(name):
    workshop()
    root=group(angle=0)
    board(root,7.624,4.408)
    computer((-.221,.36,.481),-6,1.281,root,'terminal',True,alabaster)
    node((2.343,.049,.488),16,.853,root)
    pocket((-2.747,-.015,.481),-12,.81,root)
    fibre([(-2.61,-.651,.551),(-2.427,-1.366,.559),(-1.674,-1.538,.554),(-1.331,-.336,.59),(-.391,0,.543),(1.343,-.367,.573),(1.584,-1.441,.537),(2.18,-1.399,.537),(2.33,-.882,.541)],root)
    for j in [0,1]:
        s=1 if j==0 else -1
        tendril(2.314*s,1.466,.667,-s,1.006,root)
    render(name,1278,834,12,20,1.029)
def boxparts(name):
    workshop()
    g=group()
    if name=='flasks':
        for pos,angle,color in [(-.78,-.14,fuchsia),(0,.01,peach),(.78,.144,pink)]:
            # Rounded glass sample tube in a little porcelain rack.
            h=group((pos,.11,.208),parent=g,rot=(0,angle,0))
            cyl((0,0,1.15),.32,2.1,trans,h,bev=.192)
            cyl((0,0,.776),.268,1.34,color,h,bev=.239)
            ring((0,0,2.167),.31,.074,rose,h)
            cyl((0,0,2.285),.319,.191,ivory,h)
            for j in range(3):
                slab((.095,-.314,1.04+.282*j),(.211,.036,.024),.014,milk,h,face)
        slab((0,0,.105),(3.092,1.214,.249),.288,pearl,g,edge=.11)
        slab((0,0,.203),(3.148,1.301,.274),.286,alabaster,g,edge=.119)
        for x in [-1.424,1.424]:cyl((x,0,.52),.101,.801,steel,g)
        slab((0,-.306,.921),(3.056,.226,.29),.103,ivory,g)
        star((0,-.44,.931),.19,hot,g,face)
    elif name=='gitbox':
        for i in range(3):
            h=group(((-.476 if i==1 else .135),.064,i*.723+.408),angle=[-8,12,-8][i],parent=g)
            slab((0,0,0),(2.31,1.971,.777),.253,[alabaster,rose,ivory][i],h,edge=.12)
            slab((0,0,.241),(2.379,2.036,.277),.282,[milk,pearl,milk][i],h,edge=.115)
            cube((0,-1.018,-.041),(.372,.062,.724),.022,jelly,h)
            cube((0,0,.389),(.375,1.927,.022),.011,jelly,h)
            star((.632,-1.036,-.083),.194,red,h,face)
    else:
        for i in range(3):
            cube((0,.003,.219+i*.137),(2.751,2.117,.123),.048,[steel,rose,ivory][i],g)
        slab((0,0,.614),(2.596,2.063,.226),.346,red,g,edge=.091)
        slab((0,0,.776),(2.452,1.969,.219),.351,jelly,g,edge=.094)
        h=group((0,0,.879),s=.76,parent=g,rot=(-pi/2,0,0))
        for sign in [-1,1]:
            pipe([(.598*sign,0,.546),(1.106*sign,0,0),(.598*sign,0,-.546)],.111,white,h,sharp=True)
            for j in range(9):
                cube((sign*1.403,.229*(j-4),.315),(.207,.153,.318),.052,chrome,g)
        pipe([(-.197,0,-.673),(.19,0,.673)],.098,white,h)
    render(name,740,606,23 if name!='flasks' else -19,38 if name=='programchip' else 18,1.039)
flasks=gitbox=programchip=boxparts
