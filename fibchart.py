"""A price chart with the Fibonacci levels already placed, as a house-style picture card (drawn by cardkit's headless Chrome).

The Fib runs from the low the run started at (1) to the top (0): the same two points the scanner itself used, so the picture can
never disagree with the call. Candles are built from the scanner's own price looks (add_bar), so no chart service is needed.
Any failure returns None and the caller sends its card without a picture.
"""
import cardkit as K

BAR=300                       # seconds per candle
MAX_BARS=200
GOLD,GREEN,RED,GREY,BLUE='#F2C230','#2EC27E','#FF5C5C','#AAB3A3','#5BC0EB'
LEVELS=(0,0.5,0.618,0.65,0.786,1)

def add_bar(bars, ts, px):
    """Add one price look to the candles [[start, open, high, low, close], ...]."""
    b=int(ts)//BAR*BAR; px=float('%.7g'%px)
    if bars and bars[-1][0]==b: x=bars[-1]; x[2]=max(x[2],px); x[3]=min(x[3],px); x[4]=px
    elif not bars or b>bars[-1][0]: o=bars[-1][4] if bars and b-bars[-1][0]<=3*BAR else px; bars.append([b,o,max(o,px),min(o,px),px]); del bars[:-MAX_BARS]
    return bars

def level(lo, hi, x): return hi-x*(hi-lo)

def usd(x): return '$%.2fM'%(x/1e6) if x>=999500 else '$%.1fK'%(x/1e3) if x>=1000 else '$%.0f'%x

def anchors(bars, lo, hi):
    """(index of the candle holding the run's low, index of the one holding its top): the last top, and the last low before it."""
    near=lambda a,b: abs(a-b)<=1e-5*b
    tops=[i for i,b in enumerate(bars) if near(b[2],hi)]; top=tops[0] if tops else max(range(len(bars)),key=lambda i:bars[i][2])
    lows=[i for i in range(top+1) if near(bars[i][3],lo)]
    return (lows[-1] if lows else 0),top

def spread(ys, gap, top, bottom):
    """Move label positions apart so none overlap, keeping their order and staying between top and bottom."""
    out=[]
    for y in ys: out.append(max(y,out[-1]+gap if out else top))
    over=out[-1]-bottom
    if over>0:
        out[-1]=bottom
        for i in range(len(out)-2,-1,-1): out[i]=min(out[i],out[i+1]-gap)
    return out

def page(symbol, bars, lo, hi, mcap_per_price, buy=None, sell=None, stop=None, pill='PAPER', height=716, names=('BUY','SOLD'), fib=True, title='GOLDEN ZONE', foot='Paper test'):
    """HTML of the card. buy / sell = (unix time, price), tagged with names. fib=False draws the candles only. None when there is too little to draw."""
    if len(bars)<4 or not 0<lo<hi or mcap_per_price<=0: return None
    w,h,right=896,480,250; pw=w-right
    pts=[b[2] for b in bars]+[hi]; low=[b[3] for b in bars]+[lo]
    for m in (buy,sell):
        if m: pts.append(m[1]); low.append(m[1])
    mx,mn=max(pts),min(low); pad=0.05*(mx-mn); mx+=pad; mn-=pad
    t0,t1=bars[0][0],max([bars[-1][0]+BAR]+[m[0] for m in (buy,sell) if m]); slot=pw/((t1-t0)/BAR+1)
    Y=lambda p: (mx-p)/(mx-mn)*h
    X=lambda t: min(pw-4,(t-t0)/BAR*slot)
    a,b=anchors(bars,lo,hi); x0=X(bars[a][0])+slot/2; L={x:Y(level(lo,hi,x)) for x in LEVELS}
    s=[] if not fib else ['<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" opacity=".10"/>'%(x0,L[0.5],pw-x0,L[0.65]-L[0.5],GOLD),
       '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" opacity=".34"/>'%(x0,L[0.618],pw-x0,max(3,L[0.65]-L[0.618]),GOLD)]
    for x,c,wd in ((0,GREY,2),(0.5,GREY,1.5),(0.618,GOLD,2.5),(0.65,GOLD,2.5),(0.786,BLUE,2.5),(1,GREY,2)) if fib else ():
        s.append('<line x1="%.1f" x2="%d" y1="%.1f" y2="%.1f" stroke="%s" stroke-width="%s"/>'%(x0,pw,L[x],L[x],c,wd))
    if fib: s.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#fff" stroke-width="2" stroke-dasharray="9 8" opacity=".45"/>'%(x0,L[1],X(bars[b][0])+slot/2,L[0]))
    cw=max(1.5,min(16,slot*0.68))
    for t,o,hh,ll,c in bars:
        x=X(t)+slot/2; col=GREEN if c>=o else RED
        s.append('<line x1="%.1f" x2="%.1f" y1="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/><rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>'%(x,x,Y(hh),Y(ll),col,x-cw/2,Y(max(o,c)),cw,max(2,abs(Y(o)-Y(c))),col))
    if stop: s.append('<line x1="%.1f" x2="%d" y1="%.1f" y2="%.1f" stroke="%s" stroke-width="2.5" stroke-dasharray="5 6"/>'%(x0,pw,Y(stop),Y(stop),RED))
    for m,name,col in ((buy,names[0],'#8BFF2E'),(sell,names[1],'#fff')):
        if not m: continue
        x,y=X(m[0]),Y(m[1]); tw={'BUY':70,'SOLD':86}.get(name,28+15*len(name)); tx=min(pw-tw,max(2,x-tw/2)); near=[b[2] for b in bars if abs(X(b[0])+slot/2-x)<tw/2+cw]
        ty=max(-14,Y(max(near+[m[1]]))-54)                            # above every candle it would otherwise cover
        s.append('<line x1="%.1f" x2="%.1f" y1="%.1f" y2="%.1f" stroke="%s" stroke-width="2"/>'%(x,x,ty+34,y,col))
        s.append('<circle cx="%.1f" cy="%.1f" r="9" fill="%s" stroke="#0c0f0a" stroke-width="3"/><rect x="%.1f" y="%.1f" width="%d" height="34" rx="8" fill="%s"/>'
                 '<text x="%.1f" y="%.1f" font-size="24" font-weight="800" fill="#0c0f0a" text-anchor="middle">%s</text>'%(x,y,col,tx,ty,tw,col,tx+tw/2,ty+26,name))
    mc=lambda p: usd(p*mcap_per_price); v=lambda x: mc(level(lo,hi,x))
    tags=[(L[0],'0 · top',v(0),GREY),(L[0.5],'0.5',v(0.5),GREY),((L[0.618]+L[0.65])/2,'0.618 gold',v(0.618),GOLD),(L[0.786],'0.786',v(0.786),BLUE)] if fib else []
    if stop: tags.append((Y(stop),'stop',mc(stop),RED))
    tags+=[(L[1],'1 · start',v(1),GREY)] if fib else [(L[0],'high',v(0),GREY),(L[1],'low',v(1),GREY)]; tags.sort(key=lambda z:z[0])
    for (y,name,val,col),ly in zip(tags,spread([z[0] for z in tags],31,14,h-10)):
        s.append('<path d="M%d %.1fL%d %.1f" stroke="%s" stroke-width="1.5" opacity=".6"/><text x="%d" y="%.1f" font-size="24" font-weight="700" fill="%s">%s</text>'
                 '<text x="%d" y="%.1f" font-size="24" font-weight="700" fill="%s" text-anchor="end">%s</text>'%(pw,y,pw+12,ly,col,pw+16,ly+8,col,name,w,ly+8,col,val))
    body=('<div class="ctx m" style="margin-top:20px;font-size:24px;letter-spacing:0;color:#fff"><b>$%s</b> <span style="color:#AAB3A3">· market cap · %d min candles</span></div>'
          '<svg width="%d" height="%d" viewBox="0 0 %d %d" style="display:block;margin-top:16px;overflow:visible" font-family="Arial,Liberation Sans,sans-serif">%s</svg>'
          %(K.esc(symbol),BAR//60,w,h,w,h,''.join(s)))
    return K.page(body,title,pill,height=height,foot_left=foot)

def draw(*a, height=716, name='fib.png', **k):
    """PNG path, or None. Never raises: a picture must not stop a call."""
    try:
        p=page(*a,height=height,**k); return K.render(p,name,height,timeout=20) if p else None
    except Exception as e: print('chart error',type(e).__name__); return None
