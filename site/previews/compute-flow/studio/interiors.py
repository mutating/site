"""A collection of lit rooms for the second set of 21 × 25 studies.
Render the working and idle passes from the same camera. All materials,
props and architectural details are local Blender geometry."""
def interiors():
    workshop()
    global apricot,trim,berry,wall,nectar,iris,mauve,lacquer,fur,glg
    apricot=mat('Baked clay','ef9376',.55)
    trim=mat('Plaster','ffd4a7',.605)
    berry=mat('Frame','b93856',.4)
    wall=mat('Velvet','d2737a',.514)
    nectar=mat('Paper shade','ffb066',.38,0,.27,4.317)
    iris=mat('Iris','995779',.64)
    mauve=mat('Night sky','613254',.487)
    lacquer=mat('Paint','ea1d68',.18,.18,.519)
    fur=mat('Orange plush','ea7649',.82)
    glg=mat('Gas','ff075f',.164,.093,.269,6.616)
    for m in [apricot,trim,wall,fur,berry]:
        nt=m.node_tree
        noise=nt.nodes.new('ShaderNodeTexNoise')
        noise.inputs['Scale'].default_value=149
        noise.inputs['Detail'].default_value=3
        bump=nt.nodes.new('ShaderNodeBump')
        bump.inputs['Strength'].default_value=.67 if m==fur else .31
        bump.inputs['Distance'].default_value=.039
        nt.links.new(noise.outputs['Fac'],bump.inputs['Height'])
        nt.links.new(bump.outputs['Normal'],nt.nodes.get('Principled BSDF').inputs['Normal'])
def photograph(name,center,width,w,h,az=0,alt=10,power=1):
    scene.render.resolution_x=int(w*scale);scene.render.resolution_y=int(h*scale)
    a,e=deg(az),deg(alt)
    eye=Vector((sin(a)*cos(e),-cos(a)*cos(e),sin(e)))
    b.object.camera_add()
    cam=bpy.context.object;scene.camera=cam;cam.data.type='ORTHO'
    cam.rotation_euler=eye.to_track_quat('Z','Y').to_euler()
    c=Vector(center)
    cam.data.ortho_scale=width*max(1,h/w);cam.location=c+eye*40
    def strip(pos,p,s,color):
        lamp(c+Vector(pos)*width,c,p*width**2*power,s*width,color)
    strip((-.46,-.732,.886),19,.66,(1,.812,.713))
    strip((.478,.446,.91),26,.614,(1,.426,.525))
    strip((-.77,.55,.46),17,.484,(1,.133,.296))
    strip((.536,-.714,.213),6.78,.818,(.858,.72,1))
    scene.world.color=(.337,.18,.211)
    scene.render.filepath=str(out/(name+'.png'))
    print('RENDER',name,w,h,flush=True)
    b.render.render(write_still=True)
def tomcat(pos,s,parent):
    c=group(pos,-18,s,parent)
    sphere((0,0,.22),(.92,.527,.427),fur,c)
    for i in range(3):
        sphere((.12+i*.232,-.131,.47-i*.027),(.071,.319,.17),apricot,c,(0,-.1,-.128))
    sphere((-.56,-.222,.34),(.504,.478,.429),peach,c)
    for d in [-1,1]:
        ear=group((-.568+d*.302,-.239,.693),parent=c,rot=(-.056,d*.484,0))
        sphere((0,0,0),(.131,.152,.267),fur,ear)
        sphere((0,-.117,-.065),(.099,.074,.199),rose,ear)
        sphere((-.534+.16*d,-.651,.25),(.167,.071,.093),trim,c)
        pipe([(-.562+d*x,-.662,.405+y) for x,y in [(.101,.01),(.181,-.044),(.265,.017)]],.017,dark,c)
        sphere((-.513+d*.23,-.572,.081),(.146,.275,.116),trim,c)
    sphere((-.536,-.737,.286),(.061,.027,.043),wine,c)
    pipe([(.624,.26,.372),(.963,.081,.275),(.85,-.405,.199),(.355,-.568,.151),(-.021,-.582,.165)],.147,fur,c)
    sphere((-.021,-.582,.165),.15,trim,c)
def venetian(g,x,z,w,h,night=False):
    t=group((x,1.407,z),parent=g)
    for j,m in enumerate([apricot,alabaster,berry if night else peach,mauve if night else nectar]):
        slab((0,-.083*j,0),(w-j*.132,h-j*.145,.186),w*.375-.064*j,m,t,face,.09)
    if night:
        for j in range(14):
            xx=random.uniform(-.28,.28)*w
            sphere((xx,-.36,random.uniform(-.09,.305)*h),.019,white,t)
        cyl((w*.137,-.35,h*.234),w*.112,.069,glowcream,t,face)
        cyl((w*.171,-.385,h*.259),w*.092,.071,mauve,t,face)
    for j in [-1,1]:cube((0,-.411,j*.14*h),(w-.22,.139,.074),.033,alabaster,t)
    cube((0,-.415,0),(.073,.126,h-.13),.033,alabaster,t)
    slab((0,-.33,-h*.471),(w+.161,.552,.146),.072,trim,t,edge=.059)
    point((0,-.69,h*.051),11 if night else 69,(1,.299,.046) if not night else (.364,.124,.619),t)
def wallclock(g,x,z,r=.483):
    t=group((x,1.244,z),s=r,parent=g)
    for y,radius,m in [(0,1.05,berry),(-.186,.989,rose),(-.273,.86,milk)]:
        cyl((0,y,0),radius,.209,m,t,face,.091)
    for j in range(12):
        a=j*pi/6
        sphere((.705*sin(a),-.391,.705*cos(a)),.047,berry,t,n=14)
    pipe([(-.344,-.413,.317),(0,-.413,0),(.441,-.413,.234)],.053,wine,t,sharp=True)
    sphere((0,-.423,0),.094,cherry,t)
def shelf(g,x,z,w):
    slab((x,1.096,z),(w,.723,.153),.071,trim,g,edge=.065)
    pos=x-w/2+.152
    for j in range(min(5,int(w/.342))):
        h=random.uniform(.429,.665)
        cube((pos,1.112,z+.08+h/2),(.174,.416,h),.035,[berry,pearl,alabaster,lacquer,rose][j],g)
        cube((pos,.896,z+.203),(.116,.022,.046),.011,trim,g)
        pos+=.193
    plant((x+w/2-.456,1.057,z+.078),.486,g)
def interior(name):
    interiors()
    active=name.endswith('lit')
    office=name.startswith('studybay')
    rack=name.startswith('serverbay')
    g=group()
    # A single moulded surround, with a ribbed inner wall and inset base.
    backdrop=iris if rack else apricot if office else wall
    for y,w,h,r,m in [(2.041,7.58,5.41,.992,berry),(1.886,7.495,5.303,.951,trim),(1.624,7.139,5.015,.821,backdrop)]:
        slab((0,y,2.585),(w,h,.34),r,m,g,face,.147)
    for i in range(-17,18):
        x=i*.184
        slab((x,1.429,1.253),(.157,1.782,.117),.074,backdrop,g,face,.057)
    slab((0,1.366,2.152),(6.972,.112,.165),.045,alabaster,g,face)
    for j in [-1,1]:
        slab((j*3.388,.347,2.386),(2.894,4.963,.37),.677,trim,g,(pi/2,0,pi/2),.183)
        slab((j*3.371,.346,2.599),(2.623,4.193,.419),.526,backdrop,g,(pi/2,0,pi/2),.185)
    for z,w,h,m in [(-.038,7.863,.412,berry),(.147,7.83,.149,led if active else rose),(.313,7.948,.271,alabaster),(.436,7.75,.135,trim)]:
        slab((0,0,z),(w,4.451,h),.583,m,g,edge=.119)
    for x in [-2.359,2.359]:cube((x,.156,.86),(.428,1.443,.81),.174,apricot,g)
    slab((0,.026,1.307),(6.139,2.527,.246),.411,trim,g,edge=.12)
    if office:
        venetian(g,-1.717,3.315,2.519,2.863)
        shelf(g,1.48,3.878,2.421)
        laptop2((-.109,-.643,1.434),-5,1.045,g)
        lampdesk((-2.412,.143,1.443),.768,g)
        cup((1.873,-.76,1.447),1.161,g)
        plant((2.327,.448,1.437),.91,g)
    elif rack:
        venetian(g,1.716,3.28,2.363,2.87,True)
        wallclock(g,-1.806,3.786,.731)
        node((.02,.13,1.456),-4,1.056,g)
        plant((-2.327,.312,1.444),1.019,g)
        for j in range(2):
            slab((2.214,.144,1.592+.293*j),(1.215,1.281,.29),.133,[rose,berry][j],g,edge=.091)
        tomcat((2.25,-.011,2.197),.739,g)
        star((.005,.948,4.037),.348,glg if active else white,g,face)
        point((.005,.616,4.012),18,parent=g)
    else:
        shelf(g,-1.812,3.761,2.306)
        venetian(g,2.016,3.339,1.909,2.96)
        computer((0,.304,1.429),2,1.047,g,'star' if active else 'sleep',True,alabaster)
        lampdesk((-2.413,.157,1.431),.793,g)
        cup((-1.64,-.782,1.443),.721,g)
        tomcat((2.251,.11,1.554),.777,g)
        wallclock(g,.367,4.408,.354)
    for j in range(2):
        x=-2.042+j*4.084
        for k in range(4):
            cube((x+.155*k,-2.237,.303),(.069,.031,.11),.014,apricot,g)
    if active:
        point((0,-1.216,2.084),19,(1,.004,.145),g)
        point((0,1.092,2.982),63,(1,.011,.087),g)
        for d in [-1,1]:
            point((2.476*d,-.176,.733),18,parent=g)
    photograph(name,(0,0,2.537),8.196,1176,938,0,10,.968 if active or office else .637)
studybay=homebay=homebaylit=serverbay=serverbaylit=interior

def sunroom(name):
    """The corner of an apartment, drawn from the southeast. The screens
       supply fixed anchors for the SVG that draws on top of this set."""
    interiors()
    g=group()
    # Oak parquet, wainscot, curved plaster walls.
    for z,w,d,h,m in [(-.283,9.6,7.58,.461,berry),(-.049,9.59,7.57,.136,led),(.164,9.76,7.738,.412,trim),(.355,9.582,7.557,.128,apricot)]:
        slab((0,0,z),(w,d,h),.862,m,g,edge=.159)
    for j in range(-8,9):
        slab((j*.506,0,.432),(.498,7.216,.061),.097,[ivory,alabaster][j%2],g)
    for j in range(2):
        p=group((0,3.434,3.024) if j==0 else (-4.444,0,3.024),angle=90*j,parent=g)
        w=[9.526,7.55][j]
        for y,h,d,m in [(.011,5.98,.723,trim),(-.214,5.631,.46,pearl),(-.309,5.506,.377,wall if j==0 else rose)]:
            slab((0,y,-.029),(w+(y-.101)*1.014,h,d),.661,m,p,face,.174)
        slab((0,-.561,-1.568),(w-.42,1.986,.168),.123,apricot,p,face)
        for k in range(-10+j*2,11-j*2):
            cube((k*.413,-.672,-1.592),(.083,.062,1.916),.03,trim,p)
        cube((0,-.636,-.559),(w-.442,.214,.141),.068,trim,p)
        slots=group((0,-1.871,0),parent=p)
        if j==0:
            shelf(slots,-1.806,1.031,3.229)
            wallclock(slots,.572,1.596,.631)
            venetian(slots,2.673,.802,2.715,3.124)
            star((-.692,-.806,1.462),.371,nectar,p,face)
            point((-.67,-1.115,1.369),21,(1,.246,.031),p)
        else:
            venetian(slots,-1.375,.794,2.586,3.197)
            venetian(slots,1.347,.794,2.586,3.197)
    # Two desks and a low table facing the reader.
    def desk(x,y,z,w,d):
        for a in [-1,1]:
            for c in [-1,1]:
                cyl((x+a*(w/2-.305),y+c*(d/2-.32),z/2+.218),.163,z-.436,apricot,g)
        slab((x,y,z),(w,d,.247),.33,trim,g,edge=.11)
    desk(.283,1.204,1.527,7.347,2.517)
    computer((.071,1.476,1.674),8,1.024,g,'sleep',True,alabaster)
    lampdesk((-1.783,1.384,1.65),.779,g)
    node((2.678,1.231,1.657),-3,.819,g)
    cup((1.331,.508,1.665),.823,g)
    desk(-2.57,-1.116,1.499,2.357,3.922)
    laptop2((-2.102,-1.802,1.638),46,.786,g)
    plant((-3.025,.243,1.623),.607,g)
    # Stitched rug, pouffe and a dozing cat.
    for r,z,m in [(1.923,.488,berry),(1.868,.534,rose)]:
        cyl((.41,-1.372,z),r,.092,m,g,bev=.045,n=120)
    for j in [1.43,1.562,1.632]:
        ring((.41,-1.372,.584),j,.023,pearl,g)
    for j in range(29):
        a=j*pi*2/29
        sphere((.41+1.751*cos(a),-1.372+1.751*sin(a),.581),.056,milk,g,n=16)
    for r,z,m in [(1.07,.729,berry),(1.114,.836,rose),(1.104,1.049,pearl)]:
        cyl((2.868,-1.819,z),r,.422,m,g,bev=.192,n=96)
    ring((2.868,-1.819,1.227),.954,.043,rose,g)
    tomcat((2.859,-1.762,1.404),.911,g)
    plant((4.017,-.746,.477),1.281,g)
    for j in [-1,1]:
        x=1.442+j*1.303;y=-.297+j*1.101
        pipe([(x,2.921,5.637),(x,2.117,5.884),(x,y,5.87),(x,y,5.321)],.045,berry,g)
        cyl((x,2.848,5.636),.167,.127,berry,g,face)
        cyl((x,y,5.28),.141,.253,red,g)
        sphere((x,y,5.013),(.49,.49,.258),lacquer,g)
        sphere((x,y,4.891),(.354,.354,.21),nectar,g)
        point((x,y,4.654),42,(1,.238,.083),g)
    fibre([(-2.974,-.894,1.682),(-3.647,-2.428,1.689),(-3.573,-3.289,.831),(-3.15,-3.386,.59),(-2.405,-3.251,.572),(-1.621,-2.512,.591),(-1.454,-.716,.63),(-1.401,.493,1.631),(-.529,1.41,1.763)],g,.051)
    fibre([(.574,1.88,1.693),(1.306,1.569,1.7),(2.115,.356,1.689),(2.715,.201,1.691),(3.175,.686,1.719)],g,.052)
    photograph(name,(0,0,2.742),13.198,1482,1412,29,27,.863)
atrium=sunroom

def relay(name):
    interiors()
    g=group()
    if name=='lumina':
        # Spherical optical relay, pinched chrome rim and porcelain foot.
        for r,z,h,m in [(2.19,-2.185,.287,berry),(2.21,-1.981,.246,alabaster),(2.005,-1.77,.236,steel),(1.951,-1.615,.164,led),(1.957,-1.348,.343,rose),(1.893,-1.149,.182,alabaster)]:
            cyl((0,0,z),r,h,m,g,bev=h*.42,n=128)
        glassball=mat('Fused quartz','fff7ec',.079,0,.28,0,.967)
        sphere((0,0,.77),2.39,glassball,g,n=112)
        sphere((0,0,.77),2.329,glassball,g,n=112)
        star((0,0,.76),1.51,cherry,g,face,.383)
        star((0,-.187,.76),1.196,led,g,face,.325)
        for j in range(55):
            a=2*pi*random.random();u=random.uniform(-1,1);r=random.uniform(1.717,2.153)
            p=(r*cos(a)*sqrt(1-u*u),r*sin(a)*sqrt(1-u*u),u*r+.76)
            sphere(p,random.uniform(.023,.081),[chrome,glg,white][j%3],g,n=16)
        for side in [-1,1]:
            h=group((side*1.88,0,-1.787),parent=g,rot=(0,deg(90)*side,0))
            for z,r,m in [(0,.257,wine),(.096,.298,chrome),(.242,.178,fuchsia),(.4,.144,cherry)]:
                cyl((0,0,z),r,.19,m,h)
        point((0,-1.107,.281),26,parent=g)
        photograph(name,(0,0,.393),5.471,808,893,0,9,.966)
    elif name=='anemone':
        # The tentacles grow around a display, leaving its glass readable.
        for j in [-1,1]:
            tendril(1.48*j,.33,.315,j,1.12,g)
            tendril(1.098*j,.701,.488,-j,1.562,g)
        for i in range(20):
            a=pi*i/21
            sphere((2.246*cos(a),.18,1.851+sin(a)*2.367),random.uniform(.029,.111),[led,pearl,jelly][i%3],g,n=20)
        computer((0,-.153,.307),7,1.287,g,'sleep',True,alabaster)
        for r,z,m in [(2.66,.072,rose),(2.693,.161,hot),(2.746,.261,milk)]:
            cyl((0,0,z),r,.165,m,g,bev=.076,n=128)
        photograph(name,(0,-.025,2.154),5.968,1184,1068,6,13)
    else:
        appIcon(rot=(pi/2,0,0),s=1.06)
        for d in [-1,1]:
            tendril(d*1.617,.081,-1.214,d,.957,g)
        for i in range(20):
            a=pi*i/10
            sphere((2.069*cos(a),-.442,1.57*sin(a)),random.uniform(.028,.091),[white,jelly,chrome][i%3],g,n=19)
        photograph(name,(0,0,.096),4.983,876,723,14,12)
lumina=anemone=oddstar=relay
