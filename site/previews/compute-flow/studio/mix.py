"""Fourth round. Render the individual parts of a working tabletop crane.
The optical centres of the three sockets are at 20, 50, and 80% of the slab.
The rail, spindle and grabber are separate rigid bodies in the browser.
"""
def flange(g,x,y,z,r,screw=True):
    cyl((x,y,z),r,.136,wine,g,face,.047)
    cyl((x,y-.069,z),r*.922,.09,chrome,g,face,.034)
    cyl((x,y-.109,z),r*.679,.098,cherry,g,face,.037)
    if screw:
        cube((x,y-.162,z),(r*.91,.023,r*.206),.011,wine,g,(0,-.712,0))
    else:
        cyl((x,y-.158,z),r*.416,.057,led,g,face)
def track(name):
    workshop()
    t=group()
    slab((0,.14,0),(12.01,.599,.324),.294,rose,t,face,.139)
    slab((0,.03,0),(12.061,.553,.23),.267,milk,t,face,.11)
    slab((0,-.079,0),(11.603,.289,.096),.142,steel,t,face,.042)
    slab((0,-.133,0),(11.07,.154,.072),.075,wine,t,face)
    for i in range(-44,45):
        cube((i*.122,-.167,.034),(.051,.037,.071),.017,pearl,t)
    for d in [-1,1]:
        flange(t,5.713*d,-.083,0,.193)
    render(name,1530,103,0,7,1.013)
def shuttle(name):
    workshop()
    g=group()
    for d in [-1,1]:
        cyl((d*.639,0,0),.319,.275,red,g,face,.05)
        ring((d*.639,-.081,0),.224,.066,pearl,g,face)
    slab((0,-.178,0),(2.191,.912,.479),.237,alabaster,g,face,.175)
    slab((0,-.422,.014),(1.026,.779,.203),.162,rose,g,face,.083)
    slab((0,-.543,.024),(.827,.594,.132),.152,fuchsia,g,face,.057)
    star((0,-.648,.022),.247,white,g,face)
    for d in [-1,1]:
        flange(g,d*.794,-.414,0,.187)
        cube((d*.31,-.205,-.479),(.176,.274,.279),.049,chrome,g)
    slab((0,-.188,-.639),(.999,.425,.152),.1,rose,g,edge=.064)
    render(name,560,343,0,4,1.025)
def picker(name):
    workshop()
    g=group()
    cyl((0,0,1.227),.284,.784,steel,g,bev=.071)
    for z in [1.008,1.173,1.338,1.503]:
        ring((0,0,z),.296,.065,red,g)
    cyl((0,0,1.543),.394,.176,alabaster,g,bev=.078)
    cyl((0,0,.909),.412,.205,rose,g,bev=.071)
    for d in [-1,1]:
        pipe([(0,0,.868),(.697*d,0,.528)],.133,steel,g)
        pipe([(.683*d,0,.553),(.794*d,0,.265),(.69*d,0,-.054),(.423*d,0,-.293)],.159,alabaster,g,taper=[1,1.02,.86,.28])
        pipe([(.804*d,-.131,.193),(.682*d,-.13,-.038),(.529*d,-.07,-.213)],.046,pearl,g,taper=[1,1,.26])
        flange(g,d*.705,-.11,.542,.264)
    flange(g,0,-.194,.81,.253,False)
    render(name,524,527,0,5,1.025)
def starlet(name):
    workshop()
    g=group(rot=(.044,.094,-.164))
    star((0,0,0),1.03,cherry,g,face,.412)
    star((0,-.103,0),.924,hot,g,face,.357)
    star((0,-.272,0),.704,led,g,face,.124)
    render(name,331,331,0,7,1.04)

def trio(g,dim=False):
    laptop2((-3.66,-.49,.492),-10,1.018,g)
    computer((0,.138,.487),0,1.092,g,'sleep',True,alabaster)
    node((3.592,-.032,.484),13,1.029,g)
    cup((-5.13,-1.118,.488),.696,g)
    plant((4.932,.728,.463),.758,g)
    for d in [-1,1]:
        fibre([(d*3.502,-.741,.532),(d*3.427,-1.619,.539),(d*2.667,-1.912,.533),(d*1.54,-1.801,.542),(d*1.191,-.909,.54),(.073,-.48,.567)],g,.061)
        for i in range(5):
            cube((d*(5.146-i*.136),-2.332,.345),(.057,.02,.094),.01,tan,g)
        for i in range(2):
            cyl((d*(3.587+i*.212),-2.34,.349),.058,.039,led if i else milk,g,face)
def dock(name):
    workshop()
    root=group()
    board(root,11.847,4.684)
    trio(root)
    render(name,1594,580,0,13,1.025)
def socket(name):
    workshop()
    g=group()
    cyl((0,0,.093),1.914,.207,pearl,g,bev=.097)
    cyl((0,0,.227),1.947,.118,led,g,bev=.052)
    cyl((0,0,.401),2.04,.291,alabaster,g,bev=.141)
    cyl((0,0,.557),1.97,.134,milk,g,bev=.066)
    for i in range(36):
        a=i*pi/18
        sphere((1.832*sin(a),1.832*cos(a),.627),.031,rose,g)
    ring((0,0,.628),1.697,.025,pink,g)
    if name=='baybook':
        laptop2((0,-.338,.648),-14,.955,g)
    elif name=='baypc':
        computer((0,.267,.642),0,1.029,g,'sleep',True,alabaster)
    elif name=='baymini':
        node((0,0,.644),18,.969,g)
    render(name,812,765,0,14,1.041)
baybook=baypc=baymini=socket
# A second pass with the same camera for the movable drawing in the cutaway.
def contours(name):
    scene.render.use_freestyle=True
    scene.render.line_thickness=1.65
    settings=bpy.context.view_layer.freestyle_settings
    lines=settings.linesets[0] if len(settings.linesets) else settings.linesets.new('Ink')
    lines.select_silhouette=True
    lines.select_crease=True
    lines.select_material_boundary=True
    lines.select_border=True
    lines.select_external_contour=True
    if not lines.linestyle:lines.linestyle=bpy.data.linestyles.new('Porcelain')
    lines.linestyle.color=(1,.68,.81)
    lines.linestyle.thickness=1.25
    m=mat('Blueprint','120f16',.82)
    nt=m.node_tree
    emit=nt.nodes.new('ShaderNodeEmission')
    emit.inputs['Color'].default_value=(.014,.008,.017,1)
    nt.links.new(emit.outputs[0],nt.nodes.get('Material Output').inputs[0])
    bpy.context.view_layer.material_override=m
    scene.view_settings.view_transform='Standard'
    scene.view_settings.look='None'
    scene.view_settings.exposure=0
    scene.cycles.samples=1
    if name=='inkdock':dock(name)
    if name=='inkbase':homebase(name)
inkbase=inkdock=contours

def twilight(name):
    workshop()
    sun=mat('Sundown','ffcb84',.24,0,.57,2.87)
    twilight=mat('Dusk','854264',.33)
    glazed=mat('Frame','aa4463',.281,.2)
    warm=mat('Sunset','ff8b69',.27,0,.22,.35)
    root=group()
    board(root,11.847,4.684)
    slab((0,1.833,2.882),(11.391,5.937,.51),.787,glazed,root,face,.207)
    slab((0,1.621,2.861),(11.126,5.676,.376),.65,pearl,root,face,.169)
    slab((0,1.505,2.84),(10.88,5.47,.301),.519,rose,root,face,.126)
    for j in range(3):
        x=(j-1)*3.549
        w=group((x,1.381,2.85),parent=root)
        for k,m in enumerate([peach,milk,warm]):
            slab((0,-k*.092,.038),(3.124-k*.211,4.728-k*.219,.287),1.482-k*.098,m,w,face,.123)
        if not j:
            cyl((-.188,-.314,1.023),.544,.077,sun,w,face,.033)
            point((-.255,-.639,1.425),45,(1,.353,.049),w)
        for i in range(8):
            a=(i-3.5)*.34
            if abs(a)>1.15:continue
            t=random.uniform(.281,1.033)
            slab((a,-.326,t/2-.255),(.381,t+.654,.115),.029,[twilight,glazed,pearl][(i+j)%3],w,face)
            for k in range(int(t*5)):
                for d in [-1,1]:
                    if random.random()<.38:
                        cube((a+.078*d,-.402,k*.185-.156),(.07,.039,.091),.018,glowcream,w)
        for k in [-1,1]:cube((k*.781,-.402,-.21),(.083,.133,3.971),.04,alabaster,w)
        cube((0,-.439,.824),(2.851,.152,.111),.053,alabaster,w)
        for k in range(4):
            a=random.uniform(-.683,.66)
            h=random.uniform(1.007,1.679)
            if j:sphere((a,-.421,h),.052,milk,w)
        if j==1:
            star((0,-.516,1.44),.394,white,w,face)
            point((0,-.75,1.46),15,(1,.693,.173),w)
    trio(root)
    for d in [-1,1]:
        x=d*1.747
        pipe([(x,.915,5.523),(x,.926,4.286)],.026,red,root)
        cyl((x,.91,4.242),.142,.318,chrome,root,bev=.033)
        sphere((x,.916,4.01),(.44,.44,.301),cherry,root)
        sphere((x,.915,3.828),(.294,.269,.217),glowcream,root)
        point((x,.351,3.542),59,(1,.32,.088),root)
    render(name,1680,953,-2,10,1.035,.674)
def cabinet(name):
    workshop()
    root=group()
    # Enamel cabinet, recessed berry interior and separate dashboard.
    deep=mat('Arcade enamel','520d36',.233,.144,.578)
    satin=mat('Velour','3a122d',.47)
    for i,m in enumerate([red,rose,alabaster,cherry,steel,deep,satin]):
        slab((0,1-i*.109,3.949),(12.475-.261*i,8.412-.266*i,.418),1.216-.114*i,m,root,face,.203)
    for d in [-1,1]:
        slab((d*5.85,-.359,4.035),(.691,6.924,.764),.335,rose,root,face,.328)
        slab((d*5.85,-.763,4.035),(.272,5.889,.083),.131,glowcream,root,face,.04)
        for i in [-1,1]:flange(root,d*5.859,-.787,4.035+3.169*i,.137)
        slab((d*4.122,.039,7.473),(2.611,.572,.172),.233,red,root,face,.077)
        for j in range(-3,4):
            cyl((d*4.12+.332*j,-.087,7.489),.113,.089,white if j%2 else hot,root,face)
    slab((0,.081,7.771),(5.227,1.393,.579),.573,alabaster,root,face,.187)
    slab((0,-.228,7.81),(4.951,1.065,.217),.459,fuchsia,root,face,.106)
    label('COMPUTE',(0,-.386,7.834),.815,white,root)
    for d in [-1,1]:
        star((d*2.061,-.366,7.827),.256,white,root,face)
    for i in range(8):
        for j in range(24):
            sphere(((j-11.5)*.436,.283,i*.498+2.646),.018,rose,root,n=10)
    slab((0,-.276,.632),(12.415,3.181,1.788),.872,rose,root,edge=.329)
    slab((0,-.279,1.446),(12.391,3.139,.384),.878,alabaster,root,edge=.168)
    slab((0,-1.843,.622),(10.982,1.202,.409),.322,pearl,root,face,.196)
    for d in [-1,1]:
        for i in range(9):
            slab((d*4.247+(i-4)*.146,-2.039,.636),(.086,.608,.097),.041,wine,root,face)
    slab((0,-2.022,.639),(4.344,.791,.128),.146,dark,root,face)
    for j in range(5):
        star(((j-2)*.691,-2.127,.636),.225,led if j!=2 else white,root,face)
    for i in [-1,1]:
        slab((i*4.377,0,-.315),(2.114,1.935,.381),.335,red,root,edge=.16)
    render(name,1420,1073,0,9,1.011)
def rotary(name):
    workshop()
    g=group(rot=(pi/2,0,0))
    for z,r,h,m in [(0,2.861,.37,pearl),(.182,2.874,.119,chrome),(.381,2.86,.336,alabaster),(.573,2.695,.186,rose),(.644,2.609,.191,milk),(.748,2.234,.118,steel),(.867,2.148,.219,dark),(.997,1.949,.197,wine),(1.08,1.801,.184,pearl),(1.195,1.752,.274,red),(1.326,1.618,.337,cherry),(1.471,1.485,.207,jelly)]:
        cyl((0,0,z),r,h,m,g,bev=.098,n=144)
    for j in range(60):
        a=pi*j/30
        h=group((2.43*sin(a),2.43*cos(a),.747),-j*6,parent=g)
        slab((0,0,.007),(.046,.24 if j%5==0 else .101,.024),.022,wine,h)
        if not j%5:
            cyl((0,.152,.012),.042,.044,cherry,h)
    for j in range(36):
        a=pi*j/18
        sphere((1.743*sin(a),1.743*cos(a),1.21),(.092,.093,.127),rose,g)
    star((0,.013,1.589),.813,milk,g,th=.186)
    slab((0,1.191,1.585),(.17,.495,.132),.082,white,g)
    cyl((0,1.987,1.104),.109,.124,led,g)
    render(name,814,814,0,0,1.044)
