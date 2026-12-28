"""从 2D 回放里取每个人的位置：走过的路线、有人阵亡时队友在哪、T 全灭后拆包来不来得及。
只读回放数据，旧比赛不用重新解析。米数都是直线距离，不代表看得见，也不代表能马上赶到。"""
import math
TR=64.0; M=.01905   # 每秒 tick 数；游戏单位换成米
OLD='T 全灭了包还是炸了'   # 第 7 版及以前把这件事算到一个人头上，现在改成整队的 wiped

def clock(m,r,t):
    if r['plant'] and t>=r['plant']: return f"下包后 {round((t-r['plant'])/TR)} 秒"
    x=max(0,min(m.get('rtime') or 115,(m.get('rtime') or 115)-(t-r['fe'])/TR)); return '%d:%02d'%(int(x)//60,int(x)%60)
def side(m,r,p): return r['side0'] if m['players'][p]['team']==0 else ('CT' if r['side0']=='T' else 'T')
def ix(rep,p,t): return max(0,min(len(rep['fr'][p]['x'])-1,(t-rep['t0'])//rep['step']))
def spot(rep,p,i):
    L=rep['place'][p]; return rep['places'][L[min(i//4,len(L)-1)]] or '未知位置'
def dist(rep,p,i,xyz): f=rep['fr'][p]; return math.dist((f['x'][i],f['y'][i],f['z'][i]),xyz)*M

def routes(m,r,rep,stay=3):
    """每个人换点位的时刻。停留不到 stay 秒的只算路过，不写"""
    o={}
    for p,f in enumerate(rep['fr']):
        if not f: continue
        L=[]; end=r['fe']
        for t in range(max(rep['t0'],r['fe']),min(rep['t1'],r['end'])+1,rep['step']*4):
            i=ix(rep,p,t)
            if f['h'][i]<=0: break
            end=t; z=rep['places'][rep['place'][p][min(i//4,len(rep['place'][p])-1)]]
            if z and (not L or z!=L[-1][1]): L.append((t,z))
        K=[]
        for a,(t,z) in enumerate(L):
            out=L[a+1][0] if a+1<len(L) else None
            if (out is None or out-t>=stay*TR or not K) and (not K or K[-1][1]!=z): K.append((t,z))   # 最后停下的地方总要写
        if K: o[p]=K
    return o
def mates(m,r,rep):
    """每次击杀前一刻，死者还活着的队友各在哪、离死者多远，近的在前"""
    o={}; dead={e['v']:e['t'] for e in reversed(r['ev']) if e['k']=='kill'}   # 回放每 8 tick 一格，同一瞬间倒下的靠击杀时间分先后
    for e in r['ev']:
        if e['k']!='kill' or e['a'] is None or e['su'] or e['after']: continue
        v=e['v']; f=rep['fr'][v]
        if not f: continue
        i=max(0,ix(rep,v,e['t'])-1); at=(f['x'][i],f['y'][i],f['z'][i])
        o[e['id']]=sorted(((q,spot(rep,q,i),round(dist(rep,q,i,at))) for q,g in enumerate(rep['fr']) if g and q!=v and g['h'][i]>0 and dead.get(q,1e9)>e['t'] and m['players'][q]['team']==m['players'][v]['team']),key=lambda x:x[2])
    return o

def lastT(m,r):
    """包炸了、而 T 在爆炸前已经全灭：返回最后一个 T 倒下的时刻，否则 None"""
    if r['reason']!='C4 爆炸' or not r['plant']: return None
    T={q['p'] for t in r['eco'] if t['side']=='T' for q in t['pl']}; K={e['v']:e['t'] for e in r['ev'] if e['k']=='kill' and e['v'] in T and e['t']<=r['end']-32}
    return max(K.values()) if T and set(K)==T else None
def wiped(m,r,rep):
    """T 全灭后包还是炸了：剩的时间够不够拆。按直线距离算最快要多久，够不够都只是推算，是整队的事"""
    t=lastT(m,r)
    if t is None: return None
    left=(r['end']-t)/TR; pos=next((b['pos'] for b in rep['bomb'] if b['e']=='finish_plant' and b['pos']),None); who=[]; can=[]
    for p,f in enumerate(rep['fr']):
        if not f or side(m,r,p)!='CT': continue
        i=ix(rep,p,t)
        if f['h'][i]<=0: continue
        kit=bool(f['f'][i]&32); d=dist(rep,p,i,pos) if pos else None; cut=5 if kit else 10
        who.append(dict(p=p,place=spot(rep,p,i),dist=None if d is None else round(d),kit=kit))
        # 最快：全程拿刀直线跑过去；稳妥：绕路算 1.5 倍、拿枪跑，再留 3 秒找包和确认安全
        can.append('maybe' if d is None and left>=cut else 'no' if left<cut+(d or 0)/4.76 else 'yes' if left>=cut+d*1.5/4.1+3 else 'maybe')
    if not who: return None
    return dict(t=t,left=round(left),who=who,can='yes' if 'yes' in can else 'maybe' if 'maybe' in can else 'no',tried=any(e['k']=='bomb' and e['e']=='start_defuse' and e['t']>=r['plant'] for e in r['ev']))
def upgrade(m,rd=None):
    """旧比赛：去掉算到一个人头上的旧判定；给了 rd（按回合号取回放）就补上整队的"""
    if not m or (m.get('ver') or 0)>=8: return m
    if m.get('blunders'): m['blunders']=[b for b in m['blunders'] if b['kind']!=OLD]
    for r in m['rounds'] if rd else []:
        try:
            if lastT(m,r) is not None and (rep:=rd(r['n'])): r['wiped']=wiped(m,r,rep)
        except (KeyError,TypeError,IndexError): pass   # 太旧的比赛缺字段，不影响别的
    return m
