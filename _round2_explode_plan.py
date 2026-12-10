from pathlib import Path
import json, itertools, sys
import cv2
import numpy as np

here = Path(__file__).parent
data = np.load(here/'_round2_explode_data.npz')
config = json.loads((here/'_round2_explode_data.json').read_text())
scale=5
poses={k:np.array(v) for k,v in config['poses'].items()}
screen=np.array(config['projection'])[:2]
keys=list(poses)
raster={}

def render_mask(key):
    point=data[key+'__points'][:, :2]
    triangles=data[key+'__faces']
    pixels=np.rint(point*scale).astype(np.int32)
    lo=pixels.min(0)
    sz=pixels.max(0)-lo+1
    pic=np.zeros(sz[::-1],dtype=np.uint8)
    local = pixels[triangles]-lo
    for tri in local:
        cv2.fillConvexPoly(pic,tri,1)
    return pic,lo

def transformed(targets):
    out={}
    for k,(mask,lo) in raster.items():
        offset=np.rint(screen@(np.array(targets.get(k,poses[k]))-poses[k])*scale).astype(int)
        lo2=lo+offset
        out[k]=(mask,lo2,lo2+mask.shape[::-1])
    return out

def overlaps(items):
    collision=[]
    for (a,(A,m,M)),(b,(B,n,N)) in itertools.combinations(items.items(),2):
        start=np.maximum(m,n)
        end=np.minimum(M,N)
        if np.any(start>=end):
            continue
        ra,sa=start-m,end-m
        rb,sb=start-n,end-n
        overlap=np.sum(A[ra[1]:sa[1],ra[0]:sa[0]] * B[rb[1]:sb[1],rb[0]:sb[0]])
        if overlap:
            collision.append((int(overlap),a,b))
    return sorted(collision, reverse=True)

def draw(items, name):
    lo=np.min([m for _,m,_ in items.values()],0)-40
    hi=np.max([M for _,_,M in items.values()],0)+40
    pic=np.full((hi-lo)[::-1].tolist()+[3], 245, dtype=np.uint8)
    rng=np.random.default_rng(17)
    for k,(mask,m,M) in items.items():
        ro=m-lo
        en=M-lo
        sub=pic[ro[1]:en[1],ro[0]:en[0],:]
        sub[mask.astype(bool)]=rng.integers(30,180,3)
    pic=pic[::-1].copy()
    for k,(mask,m,M) in items.items():
        center=np.rint((m+M)/2-lo).astype(int)
        cv2.putText(pic,k,(center[0]-35,pic.shape[0]-center[1]),cv2.FONT_HERSHEY_SIMPLEX,.43,(15,15,15),1)
    if pic.shape[1]>1600:
        pic=cv2.resize(pic,(1600,round(pic.shape[0]*1600/pic.shape[1])),interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(here/f'_round2_explode_{name}.png'),pic)

def report(items):
    for overlap,a,b in overlaps(items):
        smaller=min(items[a][0].sum(),items[b][0].sum())
        print(f'{a:16} - {b:16} | {overlap/25:7.2f}mm2 | {overlap/smaller:5.1%}')

if __name__=='__main__':
    for k in keys:
        raster[k]=render_mask(k)
    if len(sys.argv)==1:
        tgt={}
    else:
        tgt=json.loads((here/sys.argv[1]).read_text())
    items=transformed(tgt)
    report(items)
    for k,(mask,lo,hi) in sorted(items.items(),key=lambda t:t[1][1][0]):
        print(k,lo/scale,hi/scale)
    draw(items,'map')
