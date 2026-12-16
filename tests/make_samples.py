from build123d import *
src = open('/tmp/rail/sample.py').read()
exec(src[src.index('T2, R2, K2'):src.index("part = bp.part")]); export_step(bp.part, '/tmp/smt/bracket.step')
T=1.5; R=1.5
def fil(bp, pts_out, pts_in):
    for (y,z),r in pts_out:
        fillet(bp.edges().filter_by(Axis.X).filter_by(lambda e,y=y,z=z: abs(e.center().Y-y)<1e-6 and abs(e.center().Z-z)<1e-6), r)
# U channel: web 60 wide (y 0..60) along x 200, flanges 25 up (outer)
with BuildPart() as u:
    Box(200,60,T,align=(Align.MIN,)*3)
    Box(200,T,25,align=(Align.MIN,)*3)
    with Locations((0,60-T,0)): Box(200,T,25,align=(Align.MIN,)*3)
    fil(u,[((0,0),R+T),((60,0),R+T)],[])
    fil(u,[((T,T),R),((60-T,T),R)],[])
    with Locations(*[(x,30,T) for x in (20,100,180)]): Hole(4.25,T)
    pl = Plane(origin=(0,0,0), x_dir=(1,0,0), z_dir=(0,1,0))
    with BuildSketch(pl):
        with Locations((50,-15),(150,-15)): SlotCenterToCenter(10, 5.5)
    extrude(amount=T, mode=Mode.SUBTRACT)
export_step(u.part,'/tmp/smt/uchannel.step')
# Z bracket: base 40 (y 0..40), up flange 30 at y=0, down flange 25 at y=40
with BuildPart() as z:
    Box(80,40,T,align=(Align.MIN,)*3)
    Box(80,T,30,align=(Align.MIN,)*3)
    with Locations((0,40-T,-25+T)): Box(80,T,25,align=(Align.MIN,)*3)
    fil(z,[((0,0),R+T)],[]); fil(z,[((T,T),R)],[])
    fil(z,[((40,T),R+T)],[]); fil(z,[((40-T,0),R)],[])
    with Locations((20,20,T),(60,20,T)): Hole(3.3,T)
export_step(z.part,'/tmp/smt/zbracket.step')
with BuildPart() as f:
    Box(150,80,3,align=(Align.MIN,)*3)
    with Locations(*[(x,y,3) for x in (10,140) for y in (10,70)]): Hole(3.25,3)
    with Locations((75,40,3)): Hole(10,3)
    fillet(f.edges().filter_by(Axis.Z).group_by(Axis.Z)[0] if False else f.edges().filter_by(Axis.Z).filter_by(lambda e: e.length>2.9 and (e.center().X in (0,150))), 8)
export_step(f.part,'/tmp/smt/plate.step')
for n in ('bracket','uchannel','zbracket','plate'): print(n, import_step(f'/tmp/smt/{n}.step').volume)
