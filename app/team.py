"""整场分析：不站在哪个人的角度，把两队放在一起比。数字和结论全由规则算，不用 AI。
每条结论都带数字和回合，样本不够就不下结论。旧比赛缺字段时，缺的那一项不写。"""
from collections import Counter
import metrics as MT
N=['A 队','B 队']; FULL='全起'
def sp(t): return (' ' if t[:1].isascii() else '')+t+(' ' if t[-1:].isascii() else '')
def pc(w,n): return round(100*w/n) if n else None
def flow(m,r):
    """一回合里人数和胜率怎么变：[(时刻, A 队人数, B 队人数, A 队胜率, 击杀)]"""
    e=r['eco']; al=[len(e[0]['pl']) or 5,len(e[1]['pl']) or 5]; t=0 if e[0]['side']=='T' else 1; eq=e[t]['eq']-e[1-t]['eq']; pl=False
    def win(): w=MT.pwin(al[t],al[1-t],pl,eq); return w if t==0 else 1-w
    seq=[(k['t'],k) for k in m['kills'] if k['r']==r['n'] and k['t']<=r['end']]+([(r['plant'],None)] if r['plant'] and r['plant']<=r['end'] else []); seq.sort(key=lambda x:x[0]); out=[(r['fe'],al[0],al[1],win(),None)]
    for x,k in seq:
        if k: q=m['players'][k['v']]['team']; al[q]=max(0,al[q]-1)
        else: pl=True
        out.append((x,al[0],al[1],win(),k))
    return out
def stats(m):
    P=m['players']; T=[]; F={r['n']:flow(m,r) for r in m['rounds']}
    first={}
    for k in sorted(m['kills'],key=lambda k:k['t']):
        if k['a'] is not None and not k['tk'] and not k['su']: first.setdefault(k['r'],k)
    for q in(0,1):
        d=dict(side={},buy={},site={}); L=[(r,r['eco'][q],r['eco'][1-q],r['winteam']==q) for r in m['rounds']]; wn=lambda X:[sum(w for *_,w in X),len(X)]
        for s in('T','CT'): d['side'][s]=wn([x for x in L if x[1]['side']==s])
        d['pistol']=wn([x for x in L if x[1]['buy']=='手枪局']); d['full']=wn([x for x in L if x[1]['buy']==x[2]['buy']==FULL])
        d['under']=wn([x for x in L if x[1]['buy']!=FULL and x[2]['buy']==FULL]); d['over']=wn([x for x in L if x[1]['buy']==FULL and x[2]['buy']!=FULL])
        fk=lambda x:x[0]['n'] in first and P[first[x[0]['n']]['a']]['team']==q
        d['fk']=wn([x for x in L if fk(x)]); d['fd']=wn([x for x in L if x[0]['n'] in first and not fk(x)])
        d['plant']=wn([x for x in L if x[1]['side']=='T' and x[0]['plant']]); d['retake']=wn([x for x in L if x[1]['side']=='CT' and x[0]['plant']])
        for s in('A','B',None): d['site'][s or '-']=wn([x for x in L if x[1]['side']=='T' and x[0]['asite']==s])
        lead=lambda r:max((b[1+q]-b[2-q] for b in F[r['n']] if b[1+q] and b[2-q]),default=0)
        up=[(x,lead(x[0])) for x in L if lead(x[0])>=2]; d['up']=wn([x for x,_ in up]); d['blown']=[x[0]['n'] for x,_ in up if not x[3]]
        M=[p for p in P if p['team']==q]; S=lambda g,k:sum(p[g][k] or 0 for p in M); die=S('basic','traded')+S('basic','untraded')
        d['trade']=[S('basic','traded'),die]; d['flash']=[S('util','fl_good'),S('util','flash')]; d['fl_tm']=S('util','fl_tm'); d['ud']=S('basic','ud'); d['unused']=round(S('util','unused')/max(1,S('util','deaths'))); d['clutch']=[sum(c['win'] for p in M for c in p['clutch']),sum(len(p['clutch']) for p in M)]
        c=Counter((x['side'],x['pos']) for x in m['deaths'] if P[x['v']]['team']==q); d['spots']=[dict(side=a,pos=b,n=n,r=sorted({x['r'] for x in m['deaths'] if P[x['v']]['team']==q and (x['side'],x['pos'])==(a,b)})) for (a,b),n in c.most_common(4)]
        T.append(d)
    return T,F,first
def turning(m,F):
    """翻盘最大的几个回合：赢的一方胜率最低时是什么局面、之后谁拿的击杀"""
    out=[]
    for r in m['rounds']:
        q=r['winteam']; f=F[r['n']]; i=min(range(len(f)),key=lambda i:f[i][3] if q==0 else 1-f[i][3]); b=f[i]; w=b[3] if q==0 else 1-b[3]
        if w<=.35 and b[1+q]<b[2-q]:
            c=Counter(k['a'] for *_,k in f[i+1:] if k and k['a'] is not None and not k['tk'] and m['players'][k['a']]['team']==q)
            out.append(dict(r=r['n'],q=q,w=round(100*w),me=b[1+q],foe=b[2-q],planted=bool(r['plant'] and r['plant']<=b[0]),who=[[p,n] for p,n in c.most_common(3)],reason=r['reason']))
    return sorted(sorted(out,key=lambda x:x['w'])[:4],key=lambda x:x['r'])
def points(m,T):
    """每队最值得改的几条。v 是排序用的分量，约等于牵涉的回合数"""
    out=[]; rs=lambda L:'第 '+'、'.join(map(str,L))+' 回合'
    for q,d in enumerate(T):
        o=T[1-q]; L=[]; add=lambda v,k,t,x,f:L.append(dict(v=v,kind=k,title=t,text=x,fix=f))
        if len(d['blown'])>=2: add(len(d['blown'])*1.3,'决策','多打少没有收住',f"有 {d['up'][1]} 个回合曾领先两人以上，输了 {len(d['blown'])} 个（{rs(d['blown'])}）。",'领先两人后先停下来，两人一组清点位，不再单独找人。包没下就守住出口拖时间，包下了就只架拆包。')
        w,n=d['full']
        if n>=6 and pc(w,n)<=40: add((n/2-w)*1.2,'执行','长枪局对长枪局吃亏',f"双方都全起的 {n} 个回合只赢 {w} 个。装备没有差距，差在首杀、换人和道具。",'挑两个输掉的全起回合从头看：第一个倒下的人有没有人能补，进点或回防前道具有没有先到。')
        w,n=d['fd']; a=sum(T[z]['fk'][1] for z in(0,1))
        if a>=10 and n/a>=.58: add((n-a/2)*1.1,'决策','首杀总被对方拿走',f"{a} 个有首杀的回合里 {n} 个先丢人，先丢人后只赢了 {w} 个。",'第一个接触的位置要有队友能立刻补枪，或者先用闪光再露头。做不到就先让出这个位置。')
        for s in('T','CT'):
            w,n=d['side'][s]
            if n>=8 and pc(w,n)<=38: add((n/2-w)*1.1,'执行',f'{s} 方拿分太少',f"{s} 方 {n} 个回合只赢 {w} 个。"+(f"没能进点的有 {d['site']['-'][1]} 个。" if s=='T' and d['site']['-'][1] else f"对方下包 {d['retake'][1]} 次，拆掉或守住 {d['retake'][0]} 次。" if s=='CT' and d['retake'][1] else ''),'没能进点的回合先看第一波接触：人倒了以后，其余人是继续进、转点还是散开了。提前约定好。' if s=='T' else '看丢分回合里第一个倒下的人在哪，那个点要么加一个能补枪的人，要么早退到包点后再打。')
        w,n=d['plant']
        if n>=4 and pc(w,n)<=55: add((n-w)*.9,'执行','下了包守不住',f"下包 {n} 次，只赢下 {w} 个回合。",'下包后至少两个人能同时看到包，站位互相能补。听到拆包再一起出，不要提前散出去找人。')
        a=d['site']['A'],d['site']['B']
        if min(a[0][1],a[1][1])>=3 and abs(pc(*a[0])-pc(*a[1]))>=40:
            g,b=(0,1) if pc(*a[0])>pc(*a[1]) else (1,0); add(2.2,'战术',f"进攻 {'AB'[b]} 点效果差",f"打 {'AB'[g]} 点 {a[g][1]} 次赢 {a[g][0]} 次，打 {'AB'[b]} 点 {a[b][1]} 次只赢 {a[b][0]} 次。",f"先查 {'AB'[b]} 点的输法是进不去还是守不住包。样本不多，不急着放弃这个点，但关键回合先走 {'AB'[g]} 点。")
        x,y=(pc(*z['trade']) for z in(d,o))
        if min(d['trade'][1],o['trade'][1])>=30 and y-x>=8: add(1.5+(y-x)/8,'配合','倒下后没人补枪',f"{d['trade'][1]} 次阵亡只有 {d['trade'][0]} 次被队友补掉（{x}%），对方是 {y}%。",'两人一组行动，后面的人跟到能看见同一个敌人的位置。前面的人开枪，后面的人就要同时露头。')
        s=d['spots'][0] if d['spots'] else None
        if s and s['n']>=max(7,.08*d['trade'][1]): add(min(3.5,s['n']/3),'站位',f"总在{sp(s['pos'])}倒下",f"{s['side']} 方在{sp(s['pos'])}阵亡 {s['n']} 次（{rs(s['r'])}）。",'过这里之前先用烟或闪光断掉对方的枪线，两个人一起过。连着两回合在这里丢人，下一回合就换路线或换时机。' if s['side']=='T' else '不要每回合都站同一个位置。打完第一枪就换位，另一个人站在能补枪的角度；人少时先退出来，等回防的人到齐再一起打。')
        if d['unused']>=350 and d['unused']-o['unused']>=80: add(1.6,'道具','道具带着死',f"每次阵亡平均还剩 ${d['unused']} 的道具没用，对方是 ${o['unused']}。",'进点或回防前先把闪光和烟扔掉，不要留到最后。每个人开局就定好自己哪颗道具在什么时候扔。')
        w,n=d['flash']
        if n>=15 and pc(w,n)<=30: add(1.4,'道具','闪光很少起作用',f"{n} 颗闪光只有 {w} 颗有效（{pc(w,n)}%），闪到队友 {d['fl_tm']} 人次。",'闪光要配合队友露头的时机扔，扔之前先报一声。没人跟就先不扔。')
        out.append(sorted(L,key=lambda z:-z['v'])[:4])
    return out
def why(m,T):
    """赢的那一队靠什么赢：只列两队差得明显的"""
    s=m['score']
    if s[0]==s[1]: q,l=0,1
    else: q=0 if s[0]>s[1] else 1; l=1-q
    a,b=T[q],T[l]; L=[]; n1,n2=N[q],N[l]
    if a['full'][1]>=4 and a['full'][0]!=b['full'][0]: z=q if a['full'][0]>b['full'][0] else l; L.append((abs(a['full'][0]-b['full'][0]),f"双方都全起的 {a['full'][1]} 个回合，{N[z]}赢了 {T[z]['full'][0]} 个。"))
    if abs(a['fk'][1]-b['fk'][1])>=3: z=q if a['fk'][1]>b['fk'][1] else l; L.append((abs(a['fk'][1]-b['fk'][1])*.8,f"{N[z]}拿到 {T[z]['fk'][1]} 次首杀，赢下其中 {T[z]['fk'][0]} 个回合；{N[1-z]}拿到 {T[1-z]['fk'][1]} 次，赢下 {T[1-z]['fk'][0]} 个。"))
    if abs(len(a['blown'])-len(b['blown']))>=2: z=l if len(b['blown'])>len(a['blown']) else q; L.append((abs(len(a['blown'])-len(b['blown'])),f"{N[z]}有 {len(T[z]['blown'])} 个回合领先两人以上还是输了，{N[1-z]}"+(f"只有 {len(T[1-z]['blown'])} 个。" if T[1-z]['blown'] else '一个都没有。')))
    x,y=pc(*a['trade']),pc(*b['trade'])
    if x is not None and y is not None and abs(x-y)>=6: L.append((abs(x-y)/4,f"阵亡后被队友补掉的比例，{n1} {x}%，{n2} {y}%。"))
    if a['pistol'][1] and a['pistol'][0]!=b['pistol'][0]: z=q if a['pistol'][0]>b['pistol'][0] else l; L.append((1.5,f"{a['pistol'][1]} 个手枪局，{N[z]}赢了 {T[z]['pistol'][0]} 个。"))
    return [t for _,t in sorted(L,key=lambda z:-z[0])[:4]]
def analyze(m):
    T,F,first=stats(m); rd={}
    for r in m['rounds']:
        k=first.get(r['n']); rd[r['n']]=dict(fk=[k['a'],k['v'],k['w']] if k else None)
    return dict(teams=T,why=why(m,T),points=points(m,T),turning=turning(m,F),rounds=rd)
