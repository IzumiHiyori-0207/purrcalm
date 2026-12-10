from pathlib import Path
import json
from _round2_explode_plan import *

def move(key, dx=0, dy=0, along_x=0):
    world=np.array([along_x,0.,0.])
    world[1:]=np.linalg.solve(screen[:,1:],np.array([dx,dy])-screen@world)
    return (poses[key]+world).round(1).tolist()

changes={
    'housing_left':(-19,88,-70), 'boss_left':(-19,88,-70),
    'controls':(95,-3,35),
    'screws':(106,3,40),
    'tail_cover':(-3,0,0),
    'motor_carrier':(-5,-1,0),
    'cell_carrier':(-128,-49,-34),
    'pcb':(7,0,0), 'bms':(16,0,0),
    'wiring':(293,18,35),
    'cup':(32,10,-12),
    'front_trim':(-13,0,0), 'bulkhead':(1,0,0),
    'hepa':(19,0,0), 'screen':(28,0,0), 'cyclone':(25,0,0),
    'lid':(29,0,0), 'brush_adapter':(33,0,0),
    'brush_paddle':(25,43,0), 'brush_duct':(55,36,0),
    'brush_shell':(34,0,0), 'brush_springs':(49,-27,0),
    'brush_back':(68,7,0), 'brush_plate':(96,4,0), 'brush_pins':(119,0,0),
}
args={key:move(key,*d) for key,d in changes.items()}
(here/'_round2_explode_pose.json').write_text(json.dumps(args,indent=2))
for k in keys:
    raster[k]=render_mask(k)
items=transformed(args)
report(items)
from itertools import combinations
for (a,(A,m,M)),(b,(B,n,N)) in combinations(items.items(),2):
    beg=np.maximum(m,n)
    end=np.minimum(M,N)
    if np.any(beg-end>25):
        continue
    lo=np.minimum(m,n)
    hi=np.maximum(M,N)
    sz=hi-lo
    Ap=np.ones(sz[::-1],dtype=np.uint8)
    Bp=np.zeros_like(Ap)
    Ap[m[1]-lo[1]:M[1]-lo[1],m[0]-lo[0]:M[0]-lo[0]]=1-A
    Bp[n[1]-lo[1]:N[1]-lo[1],n[0]-lo[0]:N[0]-lo[0]]=B
    mine=cv2.distanceTransform(Ap,cv2.DIST_L2,5)[Bp>0].min()
    if 0<mine<25:
        print(f'GAP {a:16} - {b:16} | {mine/5:5.2f}mm')
draw(items,'proposed')
