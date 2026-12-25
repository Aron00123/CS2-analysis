"""关键决策点：挑出一场里最影响胜负、你还有得选的几个时刻。先按你们队当时知道的信息出题，答完再给结果。
出题用的内容（ask）里不能有看不见的敌人，也不能有之后发生的事。"""
import math
import metrics as MT
S=64; UNIT=.01905
OPT={ # 选项按局面固定给出，不看答案，所以不会泄题
 'hold':'守住现在的位置，等对方先动','back':'后撤到能和队友互相补枪的位置','util':'先交道具，再决定打不打','push':'主动往前找对枪',
 'go':'马上和队友一起进点','wait':'先停下，等队友和道具到位','rotate':'放弃这一侧，转去另一边',
 'retake':'马上去打包点','group':'等队友到齐再一起回防','save':'不打了，保枪',
 'plant':'马上下包，其他人架枪','clear':'先把包点清干净，再下包',
 'cross':'留在包点附近，和队友架交叉','far':'拉远，架住拆包的人'}
def opts(side,planted,util,mates,onsite=False):
    k=['plant','clear','util','rotate'] if side=='T' and onsite and not planted else (['retake','group','util','save'] if side=='CT' else ['cross','far','util','push']) if planted else (['hold','back','util','push'] if side=='CT' else ['go','wait','util','rotate'])
    if not mates: k=[{'group':'hold','back':'far','wait':'hold','go':'push'}.get(x,x) for x in k]
    k=[x for x in dict.fromkeys(k) if x!='util' or util]
    alone={'plant':'马上下包','cross':'留在包点附近守着','push':'主动去找对枪','far':'拉开距离，换个位置架'}
    return [dict(k=x,t=alone.get(x,OPT[x]) if not mates else OPT[x]) for x in k]

class Round:
    """一回合的回放数据，按时刻取人、取视线"""
    def __init__(s,m,rep,me):
        s.m=m; s.rep=rep; s.me=me; s.r=m['rounds'][rep['n']-1]; s.my=m['players'][me]['team']; s.F=rep['fr']; s.side=s.r['side0'] if s.my==0 else ('CT' if s.r['side0']=='T' else 'T')
        s.mates=[p for p in range(len(s.F)) if s.F[p] and s.team(p)==s.my]; s.foes=[p for p in range(len(s.F)) if s.F[p] and s.team(p)!=s.my]
    def team(s,p): return s.m['players'][p]['team']
    def ix(s,t): return max(0,min(len(s.F[s.me]['x'])-1,int((t-s.rep['t0'])//s.rep['step'])))
    def pos(s,p,t): i=s.ix(t); f=s.F[p]; return f['x'][i],f['y'][i],f['z'][i]
    def alive(s,p,t): return bool(s.F[p]) and s.F[p]['h'][s.ix(t)]>0
    def dist(s,a,b,t): return math.dist(s.pos(a,t),s.pos(b,t))*UNIT
    def place(s,p,t): return s.rep['places'][s.rep['place'][p][min(len(s.rep['place'][p])-1,s.ix(t)//4)]] or '未知区域'
    def gun(s,p,t):
        """手里拿的；拿着刀、包、道具时，补上之前最后用过的枪"""
        W=s.rep['weapons']; i=s.ix(t); no={'','C4','刀','燃烧弹','incendiary','闪光弹','烟雾弹','手雷','诱饵弹'}; w=W[s.F[p]['w'][i]]
        if w not in no: return w
        b=next((W[x] for x in reversed(s.F[p]['w'][:i]) if W[x] not in no),''); w='燃烧弹' if w=='incendiary' else w; return f'{w}（之前用{b}）' if w and b else w or b or '无'
    def util(s,p,t): u=s.F[p]['u'][s.ix(t)]; return [u//1000%10,u//100%10,u//10%10,u%10]
    def clock(s,t):
        if s.r['plant'] and t>=s.r['plant']: return '下包后 %d 秒'%round((t-s.r['plant'])/S)
        x=max(0,min(s.m['rtime'],s.m['rtime']-(t-s.r['fe'])/S)); return '%d:%02d'%(int(x)//60,int(x)%60)
    def person(s,p,t): i=s.ix(t); x,y,z=s.pos(p,t); return dict(p=p,x=x,y=y,z=z,a=s.F[p]['a'][i],hp=s.F[p]['h'][i],place=s.place(p,t),gun=s.gun(p,t),dist=round(s.dist(s.me,p,t)))
    def seen(s,t):
        """这一刻我方看得见的敌人，和 10 秒内看见过的敌人最后出现的位置"""
        now,old={},{}
        for a,b,t0,t1,_ in s.rep.get('see',[]):
            if a not in s.mates or b not in s.foes or t0>t or not s.alive(b,t): continue
            if t<=t1: now[b]=1
            elif t1>=t-640: old[b]=max(old.get(b,0),t1)
        return [s.person(b,t) for b in now if s.alive(b,t)],[dict(p=b,x=q['x'],y=q['y'],z=q['z'],place=q['place'],ago=max(1,round((t-u)/S))) for b,u in old.items() if b not in now for q in [s.person(b,u)]]

def spots(m,rep,me):
    """一回合里的候选时刻"""
    if not rep['fr'][me]: return []
    R=Round(m,rep,me); r=R.r; al={R.my:len(R.mates),1-R.my:len(R.foes)}; eq={t['side']:t['eq'] for t in r['eco']}; e=eq.get('T',0)-eq.get('CT',0); planted=False; tt=R.my if R.side=='T' else 1-R.my
    def win(): w=MT.pwin(al[tt],al[1-tt],planted,e); return w if R.side=='T' else 1-w
    seq=[(k['t'],k) for k in m['kills'] if k['r']==r['n'] and k['t']<=r['end']]+([(r['plant'],None)] if r['plant'] and r['plant']<=r['end'] else []); seq.sort(key=lambda x:x[0]); C=[]
    for t,k in seq:
        w=win()
        if k: al[R.team(k['v'])]=max(0,al[R.team(k['v'])]-1)
        else: planted=True
        x=dict(t=t,w0=w,w1=win(),who={k['a'],k['v']} if k else set())
        if C and t-C[-1]['t1']<=4*S: C[-1].update(t1=t,w1=x['w1']); C[-1]['who']|=x['who']
        else: C.append(dict(t0=t,t1=t,w0=x['w0'],w1=x['w1'],who=x['who']))
    out=[]
    for i,c in enumerate(C):
        t=c['t0']-4*S
        for a,b,t0,t1,_ in rep.get('see',[]):   # 已经和人对上枪就没得选了，退到看见之前
            if me in(a,b) and t0<=c['t0'] and t1>=t-S: t=min(t,t0-int(1.5*S))
        t=max(t,C[i-1]['t1']+S//2 if i else 0)
        if t<r['fe']+5*S or t>c['t0']-S or not R.alive(me,t) or not any(R.alive(f,t) for f in R.foes): continue
        if R.F[me]['f'][R.ix(t)]&1: continue   # 正被闪白，谈不上选择
        if any(me in(a,b) and t0<=t<=t1 for a,b,t0,t1,_ in rep.get('see',[])): continue
        near=min((R.dist(me,p,t) for p in c['who'] if p in R.mates and p!=me and R.alive(p,t)),default=99); rel=1 if me in c['who'] else .8 if near<=20 else .45
        out.append(dict(id=f"{r['n']}-{t}",r=r['n'],t=int(t),te=int(c['t1']),w0=round(c['w0'],3),w1=round(c['w1'],3),v=round(abs(c['w1']-c['w0'])*rel,4)))
    return out
def pick(m,me,load):
    """load(n) 返回第 n 回合的回放。每回合最多一个，一共 3 到 5 个，尽量有好有坏。按时间排好"""
    best=[]
    for r in m['rounds']:
        rep=load(r['n']); c=spots(m,rep,me) if rep else []
        if c: best.append(max(c,key=lambda x:x['v']))
    best.sort(key=lambda x:-x['v']); top=[x for x in best if x['v']>=.12][:5]
    if len(top)<3: top=best[:3]
    good=lambda x:x['w1']>x['w0']; rest=[x for x in best if x not in top and x['v']>=.08]
    if len(top)>=3 and len({good(x) for x in top})==1:
        o=next((x for x in rest if good(x)!=good(top[0])),None)
        if o: top=top[:4]+[o]
    return sorted(top,key=lambda x:(x['r'],x['t']))
def ask(m,rep,me,q):
    """题面：只有我方当时能知道的事"""
    R=Round(m,rep,me); r,t=R.r,q['t']; i=R.ix(t); f=R.F[me]; now,old=R.seen(t); mates=[R.person(p,t) for p in R.mates if p!=me and R.alive(p,t)]; u=R.util(me,t); pl=bool(r['plant'] and t>=r['plant'])
    who=next((p for p in R.mates if R.alive(p,t) and R.F[p]['f'][i]&8),None) if R.side=='T' and not pl else None; ours=set(R.mates); eyes=[R.pos(p,t) for p in R.mates if R.alive(p,t)]
    near=lambda z:any(math.dist(z['p'],e)*UNIT<=25 for e in eyes)
    on=lambda k:[z for z in rep[k] if z['t0']<=t<=z['t1'] and (z['a'] in ours or near(z))]
    def spot_of(z,ty):   # 落点名字取这个人在它生效前最近扔的那一颗
        e=[e for e in r['ev'] if e['k']=='nade' and e['a']==z['a'] and e['type'] in ty and e['t']<=z['t0']+S]
        return dict(zone=(e[-1].get('zone') if e else '') or '未知区域',ago=round((t-z['t0'])/S),ours=z['a'] in ours)
    b=r['before'] if R.my==0 else r['before'][::-1]; spot=next((x['pos'] for x in rep['bomb'] if x['e']=='finish_plant' and x['pos']),None) if pl else None
    return dict(id=q['id'],r=r['n'],t=t,clock=R.clock(t),side=R.side,score=b,alive=[len(mates)+1,sum(R.alive(p,t) for p in R.foes)],planted=pl,site=r['site'] if pl else None,bomb=spot,left=max(0,round(40-(t-r['plant'])/S)) if pl else None,carrier=who,
      me=dict(R.person(me,t),armor=f['ar'][i],helm=bool(f['f'][i]&64),kit=bool(f['f'][i]&32),blind=bool(f['f'][i]&1),money=f['m'][i],util=u),mates=sorted(mates,key=lambda x:x['dist']),now=[{k:v for k,v in x.items() if k not in('hp','a')} for x in now],old=old,
      smokes=[z['p'] for z in on('smokes')],fires=[z['p'] for z in on('fires')],smoke_at=[spot_of(z,('smoke',)) for z in on('smokes')],fire_at=[spot_of(z,('molotov','incendiary')) for z in on('fires')],
      feed=[dict(a=k['a'],v=k['v'],w=k['w'],ago=round((t-k['t'])/S)) for k in m['kills'] if k['r']==r['n'] and k['t']<=t][-5:],sight=bool(rep.get('see')),options=opts(R.side,pl,sum(u),len(mates),'包点' in R.place(me,t)))
def reveal(m,rep,me,q):
    """答案：当时敌人真正在哪、你实际做了什么、结果怎样"""
    R=Round(m,rep,me); r,t=R.r,q['t']; end=min(max(q['te'],t+6*S),rep['t1']); path=[]
    for u in range(t,end+1,S):
        if not R.alive(me,u): break
        z=R.place(me,u)
        if not path or path[-1]['place']!=z: path.append(dict(s=round((u-t)/S),place=z))
    last=max((u for u in range(t,end+1,8) if R.alive(me,u)),default=t); sh=[x for x in rep['shots'] if x[1]==me and t<=x[0]<=end]
    return dict(truth=[R.person(p,t) for p in R.foes if R.alive(p,t)],path=path,moved=round(math.dist(R.pos(me,t),R.pos(me,last))*UNIT),died=not R.alive(me,end),shots=len(sh),hits=sum(x[2] for x in sh),
      ev=[e['id'] for e in r['ev'] if t<e['t']<=end+S and (e['k'] in('kill','bomb') or me in(e.get('a'),e.get('v')))],w0=q['w0'],w1=q['w1'],won=r['winteam']==R.my)
