import klayout.db as pya, sys
gds=sys.argv[1]
ly=pya.Layout(); ly.read(gds); top=ly.top_cell(); dbu=ly.dbu
bb=top.bbox(); A=bb.area()*dbu*dbu
print("top",top.name,"bbox_um",bb.width()*dbu,bb.height()*dbu,"area",A)
for name,l in [("Metal1",8),("Metal2",10),("Metal3",30),("Metal4",50),("Metal5",67),("TopMetal1",126),("TopMetal2",134)]:
    out=[]
    for dt in (0,22):
        li=ly.find_layer(l,dt)
        r=pya.Region(top.begin_shapes_rec(li)) if li is not None else pya.Region()
        r.merge(); out.append(r)
    m=out[0].area()*dbu*dbu; f=out[1].area()*dbu*dbu; u=(out[0]+out[1]).merged().area()*dbu*dbu
    print(f"{name:10s} drawn={m:10.1f} ({100*m/A:5.2f}%) filler={f:10.1f} ({100*f/A:5.2f}%) union={100*u/A:5.2f}% fill_shapes={out[1].count()}")
