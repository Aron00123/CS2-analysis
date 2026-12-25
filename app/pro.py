"""对照职业：同一张图、同一侧、同一个固点，把你开局的站位、道具和时机与职业 demo 放在一起比。
只比开局阶段（多数时候还是 5 打 5），数字全由程序算。不判断谁对谁错，样本少就直说。"""
import math, statistics
from collections import Counter
import decide
S=64; W0,W1=10,35; NEED=5
ITEMS=[('near','离最近队友',' 米'),('stay','待在这个点的时间占比','%'),('nades','前 45 秒扔的道具',' 个'),('nade1','第一颗道具出手',' 秒'),('see','第一次看见敌人',' 秒'),('dmg','第一次造成或受到伤害',' 秒')]
def level(eq): return '长枪局' if eq>=3700 else '半起或小枪局'
def sample(m,rep,p):
    """一名选手一回合的开局。取 10–35 秒待得最久的点位当固点；到处跑、太早阵亡的不算"""
    if not rep['fr'][p]: return None
    R=decide.Round(m,rep,p); r=R.r; fe=r['fe']; end=min(fe+W1*S,r['end'])
    if end<fe+(W0+10)*S or not R.alive(p,end-S): return None
    ts=[t for t in range(fe+W0*S,end,S//2) if R.alive(p,t)]; c=Counter(R.place(p,t) for t in ts); c.pop('未知区域',None)
    if not c: return None
    pl,n=c.most_common(1)[0]
    if n/len(ts)<.4: return None
    here=[t for t in ts if R.place(p,t)==pl]; near=[min((R.dist(p,q,t) for q in R.mates if q!=p and R.alive(q,t)),default=None) for t in here]; near=[x for x in near if x is not None]
    nd=[e for e in r['ev'] if e['k']=='nade' and e['a']==p and fe<=e['t']<=fe+45*S]; see=min((max(t0,fe) for a,b,t0,t1,_ in rep.get('see',[]) if a==p and t1>=fe),default=None); hurt=min((e['t'] for e in r['ev'] if e['k'] in('hurt','kill') and p in(e.get('a'),e.get('v')) and e['t']>=fe),default=None)
    eq=next((x['eq'] for t in r['eco'] for x in t['pl'] if x['p']==p),0); mid=here[len(here)//2]; s=lambda t:None if t is None else round((t-fe)/S,1)
    return dict(match=m['id'],r=r['n'],p=p,name=m['players'][p]['name'],side=R.side,place=pl,buy=level(eq),t=mid,pos=list(R.pos(p,mid)),near=round(statistics.median(near)) if near else None,stay=round(100*n/len(ts)),nades=len(nd),nade1=s(min((e['t'] for e in nd),default=None)),see=s(see) if rep.get('see') else None,dmg=s(hurt),
      util=[[e['type'],e.get('zone') or '未知区域',s(e['t'])] for e in nd],won=r['winteam']==R.my)
def samples(m,load,ps=None):
    out=[]
    for r in m['rounds']:
        rep=load(r['n'])
        if rep: out+=[x for p in (ps if ps is not None else range(len(m['players']))) for x in [sample(m,rep,p)] if x]
    return out
def stat(L,k):
    v=sorted(x[k] for x in L if x[k] is not None)
    if not v: return None
    q=statistics.quantiles(v,n=4,method='inclusive') if len(v)>1 else [v[0]]*3
    f=lambda x:round(x,1) if k in('nade1','see','dmg','nades') else round(x)
    return dict(n=len(v),mid=f(q[1]),lo=f(q[0]),hi=f(q[2]))
def rounds(L): return len({(x['match'],x['r']) for x in L})
def compare(mine,pros):
    """按 侧+固点 分组。固点、地图、哪一侧都不放宽；同经济的职业回合不够 5 个才放宽经济，并写明"""
    G={}
    for x in mine: G.setdefault((x['side'],x['place']),[]).append(x)
    out=[]
    for (side,place),L in sorted(G.items(),key=lambda z:-len(z[1])):
        same=[x for x in pros if x['side']==side and x['place']==place]; buy=Counter(x['buy'] for x in L).most_common(1)[0][0]; A=[x for x in same if x['buy']==buy]; B=[x for x in L if x['buy']==buy]; loose=rounds(A)<NEED and rounds(same)>rounds(A)
        P,Y=(same,L) if loose else (A,B); few=rounds(P)<NEED or rounds(Y)<NEED; rows=[]
        for k,n,u in ITEMS:
            a,b=stat(Y,k),stat(P,k)
            if a and b: rows.append(dict(k=k,name=n,unit=u,you=a,pro=b,diff=0 if few or a['n']<NEED or b['n']<NEED or b['lo']<=a['mid']<=b['hi'] else 1 if a['mid']>b['hi'] else -1))
        z=lambda L:[dict(type=t,zone=w,n=n) for (t,w),n in Counter((u[0],u[1]) for x in L for u in x['util']).most_common(4)]
        out.append(dict(side=side,place=place,buy=None if loose else buy,loose='同经济的职业回合不够，放宽成所有经济一起比' if loose else '',few=few,ny=rounds(Y),np=rounds(P),who=sorted({x['name'] for x in P}),rows=rows,util=dict(you=z(Y),pro=z(P)),you=Y,pro=P))
    return out
