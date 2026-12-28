"""New scenes for the illustrated step-by-step examples, numbers 11 to 20."""
def linecode(parent,x,y,z,k=1,rows=6):
    for row in range(rows):
        side=.095*(row%3)
        for col in range(3):
            d=.10+.30*random.random()
            slab((x+(side+d/2)*k,y,z-row*.154*k),(d*k,.062*k,.014*k),.03*k,[pink,white,peach,apple,lilac][(col+row*2)%5],parent,face)
            side+=d+.07
def indicator(parent,x,y,z,k=1):
    slab((x,y,z),(.41*k,.41*k,.08*k),.126*k,fuchsia,parent,face)
    star((x,y-.05*k,z),.134*k,white,parent,face)
def lantern(parent,x,y,z,k,active=True):
    g=group((x,y,z),s=k,parent=parent)
    slab((0,0,.028),(.87,.56,.066),.222,dark,g)
    slab((0,0,.06),(.876,.56,.042),.222,steel,g)
    sphere((0,0,.15),(.28,.19,.177),led if active else tan,g)
    if active:point((0,0,.28),2,parent=g)
def laptop2(pos=(0,0,0),angle=0,s=1,parent=None,mode='code'):
    g=book(pos,angle,s,parent,'sleep')
    panel=group((0,.905,.195),parent=g,rot=(-.23,0,0))
    if mode=='code':
        linecode(panel,-1.134,-.126,1.52,1.18)
        for i,f in enumerate([pink,peach,apple]):sphere((-1.157+i*.103,-.126,1.72),.0325,f,panel)
    elif mode not in ['smile','busy','done','sleep']:symbols(panel,0,-.146,1.008,.53,mode)
    elif mode!='sleep':expression(panel,(0,-.154,1.056),mode)
    if mode!='sleep':indicator(panel,1.033,-.158,.505,1.05)
    return g
def monitor(pos=(0,0,0),angle=0,s=1,parent=None,mode='terminal',tower=True,keys=True):
    g=group(pos,angle,s,parent)
    slab((0,.01,.055),(1.29,.795,.106),.13,steel,g)
    slab((0,.01,.102),(1.243,.761,.071),.13,milk,g)
    cube((0,.155,.63),(.537,.22,1.061),.093,steel,g)
    slab((0,0,1.541),(3.132,2.109,.365),.204,ivory,g,face,.145)
    slab((0,-.181,1.541),(3.117,2.082,.079),.194,milk,g,face)
    slab((0,-.226,1.589),(2.957,1.828,.045),.127,black,g,face)
    slab((0,-.245,1.589),(2.83,1.70,.04),.086,screen,g,face)
    cyl((1.239,-.222,.585),.039,.02,apple,g,face)
    star((0,-.223,.588),.08,pearl,g,face)
    if mode=='code':linecode(g,-1.193,-.272,2.112,1.25)
    elif mode in ['smile','busy','done']:expression(g,(0,-.287,1.632),mode)
    else:symbols(g,0,-.277,1.608,.538,mode)
    if mode!='sleep':indicator(g,1.05,-.28,1.078,.997)
    if keys:
        keyboard(g,y=-.895,s=1.16)
        sphere((1.365,-.864,.099),(.174,.287,.109),milk,g)
    if tower:
        host=group((2.255,.13,0),parent=g)
        for x in [-.362,.362]:
            for y in [-.612,.612]:cyl((x,y,.05),.093,.104,dark,host)
        cube((0,0,1.112),(1.135,1.584,2.064),.167,ivory,host)
        slab((0,-.785,1.12),(1.072,1.976,.107),.141,rose,host,face)
        slab((0,-.837,1.112),(.981,1.883,.044),.141,milk,host,face)
        for i in range(15):
            cube((.052*(i-7),-.863,.674),(.026,.021,.695),.01,tan,host)
        for i in range(3):cube((-.329+i*.15,-.862,1.81),(.083,.024,.051),.012,dark,host)
        cyl((.277,-.867,1.802),.111,.032,steel,host,face)
        cyl((.277,-.898,1.802),.079,.04,led if mode!='sleep' else wine,host,face)
        star((0,-.863,1.403),.196,fuchsia,host,face)
        for i in range(2):
            for j in range(6):cube((.569,.238+.067*j,.73+i*.801),(.035,.032,.56),.014,tan,host)
    return g

def table(parent,dx=0):
    for i,(w,h,z,d,m) in enumerate([(6.47,3.9,.158,.287,red),(6.51,3.937,.264,.162,led),(6.63,4.032,.423,.305,pearl),(6.71,4.076,.587,.283,ivory)]):
        slab((dx,0,z),(w,h,d),.963,m,parent,edge=.122)
    slab((dx,0,.722),(6.53,3.908,.045),.875,milk,parent)
    for i in range(4):
        cyl((dx-.296+i*.201,-2.033,.557),.038,.034,fuchsia if i==0 else tan,parent,face)
def notes(pos,parent,s=1):
    g=group(pos,-8,s,parent)
    for i in range(2):
        j=group((0,0,.144+.244*i),angle=i*16,parent=g)
        slab((0,0,0),(1.183,.948,.253),.073,[rose,fuchsia][i],j)
        slab((.036,-.027,0),(1.141,.942,.144),.063,milk,j)
        cube((-.534,0,0),(.144,.951,.251),.056,[peach,red][i],j)
    cyl((.096,-.054,.576),.055,1.206,yellow,g,(0,pi/2,-.329))
    cyl((-.465,.133,.576),.055,.171,pink,g,(0,pi/2,-.329))
def writer(name):
    g=group()
    table(g)
    laptop2((.079,-.27,.75),-5,1.327,g)
    lampdesk((-2.587,.786,.75),.994,g)
    notes((-2.457,-.741,.754),g,.981)
    cup((2.47,-.858,.745),1.269,g)
    plant((2.383,.957,.743),.92,g)
    render(name,1150,875,-21,24,1.029)
def worker(name):
    g=group()
    table(g)
    monitor((-.383,.232,.754),4,1.13,g)
    plant((-2.727,.729,.743),.843,g)
    notes((-2.506,-.901,.747),g,.86)
    render(name,1150,875,21,24,1.029)
def solo(name):
    if name=='codebook':laptop2()
    elif name=='station':monitor(mode='star')
    elif name=='minihost':
        node()
        for i in range(2):
            pipe([(-.58,0,1.55),(-.57,.55,2.1),(.041,.82,2.26),(.519,.55,2.11),(.58,0,1.55)],.045,chrome)
    elif name=='workpc':monitor(tower=False)
    elif name=='livenode':monitor(mode='check')
    elif name=='install':appIcon(rot=(deg(80),deg(-8),deg(-11)))
    elif name=='workingbook':laptop2(mode='check')
    render(name,840,628,(-18 if name in ['codebook','install','workingbook'] else 17),19)
codebook=station=minihost=workpc=livenode=install=workingbook=solo

def comic(name):
    g=group()
    before=name=='pair1'
    laptop2((-1.439,-.175,.121),-16,.799,g,'sleep' if before else 'code')
    monitor((1.53,.236,.121),16,.858,g,'sleep' if before else ('star' if name=='pair2' else 'check'),False)
    for i,x in enumerate([-1.49,1.49]):
        slab((x,0,0),(2.934,2.59,.208),.448,ivory,g,edge=.099)
        slab((x,0,.068),(2.85,2.504,.113),.401,milk,g)
        if not before:
            pipe([(x,-.78,.183),(x,-1.248,.16),(x*.95,-1.474,.14),(x*.77,-1.52,.14),(0,-1.52,.14)],.075,fuchsia,g)
            pipe([(x,-.78,.212),(x,-1.248,.19),(x*.95,-1.48,.177),(x*.77,-1.541,.175),(0,-1.541,.175)],.023,led,g)
    if before:
        appIcon(g,(0,-.42,2.971),(deg(79),0,-.175),.59)
    else:
        slab((0,-1.54,.169),(.937,.749,.205),.247,fuchsia,g)
        star((0,-1.54,.282),.27,milk,g)
    render(name,980,700,0,18,1.046)
pair1=pair2=pair3=comic

def expression(parent,loc,mode):
    head=group(loc,parent=parent)
    for i in [-1,1]:
        x=.366*i
        if mode!='busy':
            sphere((x,0,.137),(.103,.043,.183),white,head)
            sphere((x+.031,-.037,.203),.034,rose,head)
        else:
            pipe([(x-.102,0,.127),(x,0,.229),(x+.102,0,.127)],.044,white,head)
        sphere((.595*i,0,-.081),(.134,.03,.058),pink,head)
    pipe([(-.183,0,.045),(-.124,0,-.078),(0,0,-.112),(.124,0,-.078),(.183,0,.045)],.039,white,head)
    if mode=='busy':
        for i in range(3):slab((-.31+i*.311,0,-.46),(.257,.064,.014),.031,[pink,peach,lilac][i],head,face)
    else:
        for i in [-1,1]:star((i*.923,0,.264*i+.168),.157,pink,head,face)
    point((0,-.19,-.11),.43,parent=head)
def character(name):
    left=name.startswith('pal')
    working=name.endswith('run')
    mood='busy' if working else 'smile'
    actor=group()
    if left:
        laptop2((0,0,.1),-5,1,actor,mood)
        loc=(0,1.302,2.08)
    else:
        monitor((0,0,0),4,1,actor,mood,False)
        loc=(0,0,2.53)
    for side in [-1,1]:
        x=side*1.48
        parent=group(loc,parent=actor,angle=-5 if left else 4)
        if left:
            if side<0:
                pipe([(x+.03,.01,-.694),(-1.574,0,-.66),(-1.608,0,-.185),(-1.202,0,.28),(-.045,0,.401),(1.054,0,.302),(1.57,0,-.109),(1.583,0,-.811)],.089,fuchsia,parent)
            cyl((x*1.061,-.066,-.731),.37,.186,dark,parent,(0,pi/2,0),.088)
            cyl((x*1.14,-.066,-.731),.359,.209,pink,parent,(0,pi/2,0),.085)
            cyl((x*1.215,-.066,-.731),.235,.105,fuchsia,parent,(0,pi/2,0))
            star((x*1.252,-.066,-.731),.166,milk,parent,(0,pi/2,0))
        else:
            pipe([(side*.321,0,-.046),(side*.364,0,.151),(side*.486,0,.33)],.042,chrome,parent)
            sphere((side*.486,0,.33),.108,fuchsia,parent)
    if not left:
        cup((-1.391,-.632,.012),.872,actor)
    render(name,983,837,-18 if left else 18,14,1.057)
palplay=palrun=mateplay=materun=character

def chassis(name):
    # The screen is made of HTML. Leave the physical bezel visible around it.
    slab((0,0,0),(7.18,5.51,1.394),.693,ivory,None,face,.361)
    slab((0,-.681,0),(7.128,5.454,.292),.687,rose,None,face,.138)
    slab((0,-.791,0),(7.038,5.386,.267),.621,ivory,None,face,.12)
    slab((0,-.926,.338),(6.506,4.196,.203),.44,tan,None,face,.086)
    slab((0,-1.041,.339),(6.366,4.095,.179),.39,black,None,face,.078)
    slab((0,-1.127,.34),(6.16,3.871,.188),.321,dark,None,face,.093)
    for i in range(11):
        slab((-2.89+i*.146,-.943,-2.139),(.081,.419,.032),.04,wine,None,face)
    for i in range(2):
        cyl((1.989+i*.388,-.944,-2.147),.124,.067,tan,None,face)
        cyl((1.989+i*.388,-.989,-2.147),.081,.067,[apple,hot][i],None,face)
    cyl((2.929,-.929,-2.148),.299,.086,tan,None,face)
    cyl((2.929,-1.022,-2.149),.237,.196,fuchsia,None,face,.075)
    star((0,-.972,-2.126),.258,fuchsia,None,face)
    label("M U T A T I N G",(.896,-.945,-2.126),.119,tan,None)
    render(name,1440,1106,0,0,1.003)

def job(name):
    col={'zipjob':peach,'pyjob':lilac,'testjob':pink,'jobdone':apple}[name]
    g=group(rot=(.16,-.138,-.33))
    slab((0,0,.07),(2.23,2.197,.673),.354,wine,g,edge=.103)
    slab((0,0,.098),(2.27,2.23,.513),.369,col,g,edge=.153)
    slab((0,0,.342),(2.12,2.113,.11),.34,col,g)
    slab((0,0,.394),(1.919,1.912,.05),.288,milk,g)
    path=group((0,0,.416),rot=(-pi/2,0,0),parent=g)
    if name=='zipjob':
        for pos in [(-.466,0,.471),(-.466,0,-.494),(.46,0,.455)]:
            cyl(pos,.196,.131,fuchsia,path,face)
            cyl((pos[0],-.067,pos[2]),.084,.058,milk,path,face)
        pipe([(-.466,0,.456),(-.466,0,-.49)],.078,fuchsia,path)
        pipe([(-.411,0,-.365),(-.1,0,-.077),(.353,0,.037),(.46,0,.46)],.078,fuchsia,path)
    elif name=='pyjob':symbols(path,0,-.062,0,.655,'code')
    else:
        pipe([(-.564,-.042,0),(-.112,-.042,-.399),(.576,-.042,.458)],.117,violet if name=='jobdone' else fuchsia,path,sharp=True)
        for x,z in [(-.564,0),(-.112,-.399),(.576,.458)]:sphere((x,-.043,z),.117,violet if name=='jobdone' else fuchsia,path)
    render(name,490,490,12,52,1.03)
zipjob=pyjob=testjob=jobdone=job


def scenery(name):
    # Two cutaway interiors show the physical separation of the hosts.
    coffee=name=='coffeeshop'
    g=group()
    for z,h,w,d,m in [(.042,.359,5.91,4.416,steel),(.134,.237,5.92,4.443,hot),(.299,.328,6.024,4.57,rose),(.475,.168,5.966,4.505,ivory)]:
        slab((0,0,z),(w,d,h),.78,m,g,edge=.078)
    for x in range(-5,6):
        cube((x*.472,0,.566),(.017,4.011,.02),.009,rose,g)
    side=-1 if coffee else 1
    body=peach if coffee else lilac
    cube((0,1.848,2.184),(5.39,.362,3.344),.154,body,g)
    cube((side*2.506,.207,2.179),(.398,3.569,3.319),.145,body,g)
    for x in [-1.15,1.15]:
        slab((x,1.66,2.365),(2.09,2.267,.192),.285,ivory,g,face)
        slab((x,1.541,2.376),(1.845,1.995,.112),.225,white,g,face)
        cube((x,1.451,2.395),(.085,.106,2.014),.037,pearl,g)
        cube((x,1.447,2.401),(1.92,.101,.096),.035,pearl,g)
    if coffee:
        for i in range(13):
            x=(i-6)*.412
            color=milk if i%2 else fuchsia
            slab((x,1.439,3.804),(.427,1.44,.137),.062,color,g,(.307,0,0))
            sphere((x,.778,3.477),(.213,.107,.215),color,g)
        slab((-2.273,-.369,2.528),(1.395,1.853,.064),.093,wine,g,(pi/2,0,pi/2))
        for i in range(4):
            cube((-2.215,-.369,2.606-i*.174),(.055,1.04-i*.133,.059),.014,ivory,g)
        star((-2.212,-.372,2.994),.199,milk,g,(0,pi/2,0))
    else:
        for s in [-1,1]:
            roof=group((0,.351,5.028),parent=g,rot=(0,s*.44,0))
            cube((1.49*s,0,0),(3.183,3.841,.227),.102,red,roof)
            for i in range(11):
                cyl((1.479*s,1.758-i*.351,.148),.168,3.162,fuchsia,roof,(0,pi/2,0),.057)
        for i in range(16):
            cube((0,1.858,3.852+.07*i),(5.166-.311*i,.334,.134),.044,rose,g)
        cube((1.724,.699,4.684),(.613,.71,1.764),.058,rose,g)
        cube((1.724,.699,5.442),(.773,.834,.288),.048,ivory,g)
        star((0,1.607,4.147),.39,milk,g,face)
    for x in [-1.436,1.436]:
        for y in [-.883,.257]:cube((x,y,.991),(.211,.217,1.041),.061,tan,g)
    slab((0,-.335,1.473),(3.75,1.872,.253),.318,ivory,g,edge=.081)
    if coffee:
        laptop2((.074,-.289,1.616),-11,.803,g)
        cup((-1.402,-.715,1.618),1,g)
        plant((2.216,.721,.554),1.081,g)
        cyl((-.448,-1.646,.879),.152,.648,steel,g)
        cyl((-.448,-1.646,1.182),.516,.26,fuchsia,g,bev=.089)
    else:
        monitor((-.451,-.127,1.606),7,.796,g,mode='terminal')
        plant((-2.255,.559,.554),1.143,g)
    lantern(g,1.719 if coffee else -1.719,-1.692,.567,1.24)
    render(name,1100,1012,-side*23,21,1.023)
coffeeshop=cottage=scenery

def cabletray(name):
    # A single horizontal cross-section with three lit sockets.
    g=group()
    slab((0,0,0),(11,3.599,.587),.891,rose,g,edge=.216)
    slab((0,0,.263),(10.945,3.51,.134),.876,led,g)
    slab((0,0,.41),(11.028,3.594,.289),.907,ivory,g,edge=.122)
    for i,x in enumerate([-3.47,0,3.47]):
        slab((x,.237,.559),(3.371,2.75,.05),.437,tan,g)
        slab((x,.237,.586),(3.312,2.714,.042),.407,milk,g)
        pipe([(x,-.406,.635),(x,-1.18,.63),(x,-1.423,.633)],.071,fuchsia,g)
        lantern(g,x,-1.451,.586,.812)
    pipe([(-3.47,-1.444,.632),(3.47,-1.444,.632)],.057,fuchsia,g)
    pipe([(-3.47,-1.46,.671),(3.47,-1.46,.671)],.026,led,g)
    laptop2((-3.506,.01,.621),-12,.937,g)
    monitor((0,.523,.613),0,1.031,g,'check',False)
    node((3.47,.252,.606),15,.974,g)
    render(name,2112,753,0,17,1.027)
