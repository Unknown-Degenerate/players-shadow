"""Small convolutional classifier in NumPy (CPU, no extra dependency)."""
import io
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from PIL import Image

W,H=96,60
D=W*H+32
CH=(1,8,16,32)
FLAT=32*8*12

def normalize(image):
    """The game draws 2560x1440 centred in a larger window; cut off the black border."""
    w,h=image.size
    if w<2560 or h<1440: return image
    x,y=(w-2560)//2,(h-1440)//2
    return image.crop((x,y,x+2560,y+1440))

def encode(image,key):
    """Grayscale frame plus the 32 key slots used by the Rust classifiers."""
    return normalize(image).convert('L').resize((W,H),Image.Resampling.BOX).tobytes()+bytes(key)

def unpack(rows):
    img=np.sqrt(rows[:,:W*H].astype(np.float32)/255).reshape(-1,H,W,1)
    return img,rows[:,W*H:].astype(np.float32)/255

def init(n,rng):
    sizes=[(9*a,b) for a,b in zip(CH,CH[1:])]+[(FLAT+32,64),(64,n)]
    p=[]
    for a,b in sizes:
        p+=[(rng.standard_normal((a,b))*np.sqrt(2/a)).astype(np.float32),np.zeros(b,np.float32)]
    return p

def forward(p,img,key):
    cache=[]; x=img
    for i in range(3):
        pad=np.pad(x,((0,0),(1,1),(1,1),(0,0)))
        cols=sliding_window_view(pad,(3,3),axis=(1,2))[:,::2,::2]
        shape=cols.shape[:3]
        cols=cols.reshape(-1,9*CH[i])
        z=cols@p[2*i]+p[2*i+1]
        cache.append((cols,z>0,x.shape))
        x=np.maximum(z,0).reshape(*shape,CH[i+1])
    flat=np.concatenate([x.reshape(len(x),-1),key],1)
    z=flat@p[6]+p[7]; h=np.maximum(z,0)
    return h@p[8]+p[9],(cache,flat,z>0,h,x.shape)

def softmax(z):
    e=np.exp(z-z.max(1,keepdims=True))
    return e/e.sum(1,keepdims=True)

def backward(p,logits,y,state):
    cache,flat,on,h,last=state
    g=[None]*10
    d=softmax(logits); d[np.arange(len(y)),y]-=1; d/=len(y)
    g[8],g[9]=h.T@d,d.sum(0)
    d=(d@p[8].T)*on
    g[6],g[7]=flat.T@d,d.sum(0)
    d=(d@p[6].T)[:,:FLAT].reshape(last)
    for i in (2,1,0):
        cols,active,shape=cache[i]
        out=d.shape[1:3]
        d=d.reshape(-1,CH[i+1])*active
        g[2*i],g[2*i+1]=cols.T@d,d.sum(0)
        if i==0: break
        cols=(d@p[2*i].T).reshape(shape[0],*out,CH[i],3,3)
        pad=np.zeros((shape[0],shape[1]+2,shape[2]+2,CH[i]),np.float32)
        for r in range(3):
            for c in range(3):
                pad[:,r:r+2*out[0]:2,c:c+2*out[1]:2]+=cols[...,r,c]
        d=pad[:,1:-1,1:-1]
    return g

def fit(rows,y,epochs=8,seed=0):
    """rows: uint8 [n, D]. Rare classes are sampled more often."""
    rng=np.random.default_rng(seed)
    classes,y=np.unique(y,return_inverse=True)
    count=np.bincount(y)
    weight=1/np.sqrt(count[y]); weight/=weight.sum()
    p=init(len(classes),rng)
    m=[np.zeros_like(v) for v in p]; s=[np.zeros_like(v) for v in p]
    steps=max(150,epochs*len(y)//32)
    for t in range(1,steps+1):
        ids=rng.choice(len(y),32,p=weight)
        img,key=unpack(rows[ids])
        # Small shifts and brightness changes, so one window position is not memorised.
        dy,dx=rng.integers(-2,3,2)
        img=np.roll(img,(dy,dx),(1,2))*rng.uniform(.85,1.15)
        logits,state=forward(p,img.astype(np.float32),key)
        for j,g in enumerate(backward(p,logits,y[ids],state)):
            m[j]=.9*m[j]+.1*g; s[j]=.999*s[j]+.001*g*g
            p[j]-=1e-3*(m[j]/(1-.9**t))/(np.sqrt(s[j]/(1-.999**t))+1e-8)
    return dict(classes=classes,count=count,**{f'p{j}':v for j,v in enumerate(p)})

def probabilities(model,rows):
    p=[model[f'p{j}'] for j in range(10)]
    return np.concatenate([softmax(forward(p,*unpack(rows[i:i+128]))[0])
                           for i in range(0,len(rows),128)])

def dumps(model):
    b=io.BytesIO(); np.savez_compressed(b,**model); return b.getvalue()

def predict(path,data):
    """Per row: (class index, margin, unfamiliar, training support) like the Rust tool."""
    with np.load(path,allow_pickle=False) as f: model=dict(f)
    rows=np.frombuffer(bytes(data),np.uint8).reshape(-1,D)
    for q in probabilities(model,rows):
        a,b=np.argsort(q)[::-1][:2]
        yield int(model['classes'][a]),float(q[a]-q[b]),'true' if q[a]<.6 else 'false',int(model['count'][a])
