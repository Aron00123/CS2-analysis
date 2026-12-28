"""核对正文里关于局面的说法：在哪击杀的、有没有下包、人数领没领先、闪光说全没有、身上有没有这颗道具、队友够不够得着。
只用解析结果，不读回放。拿不准的一律不标：宁可漏掉，也不要把说对的标错。"""
import re
P=r'(?<![A-Za-z])P(?:10|[1-9])(?!\d)'; KILL=r'(?:击杀|打死|杀掉|收掉|爆头)了?'
ITEM=(('闪','flash','flashbang'),('烟','smoke','smokegrenade'),('火','fire','molotov'),('雷','he','hegrenade'))
def flat(t):
    """去掉空格再匹配；“P1 10 米”去掉空格会连成 P110，先垫一个点"""
    return re.sub(r'\s+','',re.sub(r'(P(?:10|[1-9]))\s+(?=\d)',r'\1·',t))
def places(m): return {flat(e[k]) for r in m['rounds'] for e in r['ev'] for k in('ap','vp','frm','zone') if e.get(k)}
def kills(r): return [e for e in r['ev'] if e['k']=='kill' and e['a'] is not None and not e['su']]
def near(a,b): return a.startswith(b) or b.startswith(a)   # “中路”和“中路上端”这种不算说错
def where(bk,R,t):
    """谁在哪击杀了谁"""
    if not hasattr(bk,'_pl'): bk._pl='|'.join(sorted(places(bk.m),key=len,reverse=True)) or '无'
    Z=f'(?P<z>{bk._pl})'; K=[e for r in R for e in kills(r)]; N=[]
    def one(a,b,z,who):
        if a not in bk.idx or b not in bk.idx: return
        L=[e for e in K if e['a']==bk.idx[a] and e['v']==bk.idx[b]]
        if not L: return
        ok=any(near(z,flat(e[k])) for e in L for k in who if e.get(k))
        if not ok: e=L[0]; N.append(f"{a} 击杀 {b} 时，{a} 在{e['ap']}、{b} 在{e['vp']}，{'两个人都' if len(who)>1 else (a if who[0]=='ap' else b)+' '}不在“{z}”")
    W=r'(?:用(?:MP\d|(?!P\d)[^，。；：、你]){1,12}?)?(?:先手|穿烟|穿墙|正面|直接|补枪|再|又|也|先|随后)*'
    for x in re.finditer(rf'(?P<a>{P})(?P<w>在|从|于){Z}{W}{KILL}(?P<b>{P})',t): one(x['a'],x['b'],x['z'],('ap',) if x['w']=='从' else ('ap','vp'))   # “在香蕉道击杀”可能说的是死的人在哪，两边都算对
    for x in re.finditer(rf'(?P<a>{P}){W}{KILL}(?:同?在|留在|守在)?{Z}的(?P<b>{P})',t): one(x['a'],x['b'],x['z'],('vp',))
    for x in re.finditer(rf'(?P<a>{P})(?:在|从|于){Z}{W}{KILL}(?:{bk._pl})的(?P<b>{P})',t): one(x['a'],x['b'],x['z'],('ap',))
    for x in re.finditer(rf'(?P<b>{P})(?:单独|独自)?在{Z}(?:又|也|先)?被(?:(?:在)?(?P<z2>{bk._pl})的)?(?P<a>{P}){W}{KILL}',t):
        one(x['a'],x['b'],x['z'],('vp',)); x['z2'] and one(x['a'],x['b'],x['z2'],('ap',))
    return N
def counts(bk,r):
    n=[0,0]
    for z in r['eco']: n[0 if z['side']==r['side0'] else 1]+=len(z['pl'])
    L=[tuple(n)]
    for e in r['ev']:
        if e['k']=='kill' and not e['after']: n[bk.P[e['v']]['team']]-=1; L.append(tuple(n))
    return L
def lead(bk,R,t):
    """说谁人数领先，那一队这回合至少要领先过一次；说几对几，这个人数要出现过"""
    N=[]; r=R[0]; L=counts(bk,r)
    for x in re.finditer(r'(?P<w>[AB]队|CT|T方|我方|敌方|对手)[^，。；：]{0,10}?人数(?:占优|领先|优势|占据优势)',t):
        if re.search(r'没|未|不|想|若|如果|等|抵消|追|打没',x[0]) : continue
        if re.search(r'没让|不让|没给|避免|防止',t[max(0,x.start()-4):x.start()]): continue
        w=x['w']; q={'A队':0,'B队':1,'我方':bk.my,'敌方':1-bk.my,'对手':1-bk.my}.get(w)
        if q is None: q=0 if r['side0']==w.replace('方','') else 1
        if not any(c[q]>c[1-q] for c in L): N.append(f"第 {r['n']} 回合 {w.replace('队',' 队')}的人数从没领先过")
    for x in re.finditer(r'(?:场上|人数|变成|拉回|打成|剩下?)[^，。；\d]{0,8}([1-5])(?:对|打|v|V|比)([1-5])(?![\d.米秒])',t):
        c=(int(x[1]),int(x[2]))
        if c not in L and c[::-1] not in L: N.append(f"第 {r['n']} 回合没有出现过 {c[0]} 对 {c[1]} 的人数")
    return N
def plant(bk,R,t):
    r=R[0]; N=[]; s=r['site']
    for x in re.finditer(r'(?P<pre>[^，。；]{0,10})(?P<x>没(?:有|能)?(?:成功)?(?:进点|进到点|下包|下到包|下成包|下得了包)|进不了点|(?:没能|无法|没有)(?:成功|顺利|再|真正)?(?:进点|下包))(?!的)(?P<post>[^，。；]{0,4})',t):
        if r['plant'] and not re.search(r'前|之前|时|还|暂|先|一度|P\d',x['pre']+x['post']): N.append(f"第 {r['n']} 回合其实下了包（{s or '?'} 点）")
    if not re.search(r'没|未|想|准备|打算|计划|如果|若|目标|前',t):
        if not r['plant'] and re.search(r'(?:在[AB]?(?:点|包点)|完成|成功)下包|下包后|下了包|已下包',t): N.append(f"第 {r['n']} 回合没有下包")
        if r['plant'] and s:
            for z in re.findall(r'在([AB])(?:点|包点)下包',t):
                if z!=s: N.append(f"第 {r['n']} 回合的包下在 {s} 点，不是 {z} 点")
    return N
CLOCK=r'下包后\d+秒|(?<![\d:])[01]:\d\d'
def units(t):
    """把正文切成一颗闪光一段：遇到新的回合、时刻、句号，或者另一个人的闪光，就另起一段"""
    L=[]
    for s in re.split(r'(?<=[。；;])',t):
        cur=''
        for c in re.split(r'(?<=，)',s):
            if cur and re.search(rf'第[\d、和至到第]+回合|(?<![A-Za-z])R\d+(?![\d-])|{CLOCK}|{P}(?:(?!P\d|被(?!自己))[^，。；])*?闪',c): L.append(cur); cur=''
            cur+=c
        if cur: L.append(cur)
    return L
def flash(bk,F,t):
    """一颗闪光只报一半：说闪到己方，却不提同时闪到对手 1 秒以上；或者说没闪到人，其实闪到了。F 是引用的 [(回合, 闪光)]"""
    N=[]; half={}; told=set()   # 同一颗闪光别处已经说全了，后面再提就不算漏
    for s in units(t):
        if '闪' not in s: continue
        q=re.findall(r'第(\d+)回合|(?<![A-Za-z])R(\d+)(?![\d-])',s); q={int(a or b) for a,b in q}; ck=re.findall(CLOCK,s)
        for c in dict.fromkeys(x[1] for x in re.finditer(rf'(?<!闪到)(?<!被)(?<!把)(?<!让)({P})(?:(?!P\d|被(?!自己))[^，。；])*?闪',s)):
            L=[(r,e) for r,e in F if bk.c(e['a'])==c and (not q or r in q) and (not ck or flat(e['clock']) in ck)]
            if len(L)>1: L=[(r,e) for r,e in L if any(f'{d:.1f}秒' in s for _,d in e['tm'] if d>=.5)]
            if len(L)!=1: continue   # 分不清说的是哪一颗，不判
            e=L[0][1]; en=[(p,d) for p,d in e['en'] if d>=1]; tm=[p for p,d in e['tm'] if d>=.5]; who='、'.join(f'{bk.c(p)} {d} 秒' for p,d in en)
            if not en: continue
            if re.search(r'没(?:有)?闪到(?:敌人|对手|人)|(?:全|只)闪到(?:自己人|自己|队友|己方)',s): N.append(f"{c} 这颗闪光（{e['clock']}）其实闪到了对手 {who}"); continue
            HIT=r'(?:闪到|闪白|闪了|闪着|落到|伤到|让)'; here=re.search(HIT+r'[^。；]*(?:自己|己方|队友|自家)|被(?:自己|己方|队友|自家)[^。；]*闪|(?:把|连)(?:自己|己方|队友|自家)[^。；]*闪',s) or any(p!=e['a'] and re.search(rf'{HIT}[^。；]*{bk.c(p)}(?!\d)',s) for p in tm)
            if any(re.search(rf'{bk.c(p)}(?!\d)',s) for p,_ in en) or re.search(r'(?:闪到|闪白)[^，。；]{0,8}(?:敌|对手|对方)|(?:敌人|对手|对方)[^，。；]{0,8}[闪白]',s): told.add(e['id'])
            elif tm and here: half[e['id']]=f"{c} 这颗闪光（{e['clock']}）同时闪到对手 {who}，不能只说闪到己方"
    return N+[v for k,v in half.items() if k not in told]
def clauses(t):
    """拆成小句，每句带上说的是哪几个回合；没写就沿用同一句前面写的"""
    L=[]; q=[]; H=dict(zip('一二两三四五六七八九十',(1,2,2,3,4,5,6,7,8,9,10)))
    for s in re.split(r'(?<=[，。；;：])',t):
        z=[]
        for a in re.findall(r'第([\d、和至到第-]+)回合',s):
            for b in re.split(r'[、和]',a.replace('第','')):
                b=[int(n) for n in re.findall(r'\d+',b)]; z+=range(b[0],b[-1]+1) if b and b[-1]-b[0]<30 else []
        z+=[int(n) for n in re.findall(r'(?<![A-Za-z])R(\d+)(?!-?\d)',s)]
        for a in re.findall(r'(?<!之)前([一二两三四五六七八九十]|\d+)(?:个)?回合',s): z+=range(1,H.get(a,int(a) if a.isdigit() else 0)+1)
        q=z or q; L.append((s,list(dict.fromkeys(q))))
        if re.search(r'[。；;]$',s): q=[]
    return L
def side(r,q): return r['side0'] if q==0 else ('CT' if r['side0']=='T' else 'T')
def teams(bk,x,t,C):
    """整场总结里，哪一队在哪个回合做了什么：攻防身份、谁先倒、谁赢的、打的哪个点"""
    RR={r['n']:r for r in bk.m['rounds']}; N=[]; only=set(re.findall(r'([AB])队',t)); only=next(iter(only)) if len(only)==1 else None
    def out(why,B,tail=''): B and N.append(f"第 {'、'.join(str(n) for n in B)} 回合{why}{tail}")
    attack=re.search(r'没(?:能|有)?(?:下包|进点)|进不了点',str(x.get('title') or ''))
    for s,q in C:
        R=[RR[n] for n in q if n in RR]
        if not R: continue
        who=re.findall(r'([AB])队',s); w=who[-1] if len(set(who))==1 else only if not who else None
        if attack and w: out(f' {w} 队是 CT 方，不能算“{attack[0]}”',[r['n'] for r in R if side(r,'AB'.index(w))=='CT'])
        for k,mid in re.findall(r'([AB])队((?:[AB](?=点|包点)|[^，。；AB]){0,16}?)回防',s):
            if not re.search(r'挡|顶|打|清|破|拦|压|断|防住|对|逼|拖|等|被下包|让',mid): out(f' {k} 队是 T 方，是守包，不是回防',[r['n'] for r in R if side(r,'AB'.index(k))=='T'])
        for k in re.findall(r'([AB])队(?:(?!被|后|拦|阻|防|守|让|挡|对手|没)(?:[AB](?=点|包点)|[^，。；AB])){0,12}下包(?!后|的)',s): out(f' {k} 队是 CT 方，下包的不是他们',[r['n'] for r in R if side(r,'AB'.index(k))=='CT'])
        if w and re.search(r'先(?:丢人|掉人|少人|倒|减员|死人)|丢(?:掉|了)?首杀',s) and not re.search(r'没|未|后先',s):
            B=[]
            for r in R:
                e=next((e for e in r['ev'] if e['k']=='kill' and not e['after']),None)
                if e and bk.P[e['v']]['team']!='AB'.index(w): B.append((r['n'],bk.c(e['v']),e['vp']))
            out(f"先阵亡的不是 {w} 队",[b[0] for b in B],'，是对面的 '+'、'.join(f'{b[1]}（{b[2]}）' for b in B[:3]) if B else '')
        for k,mid in re.findall(r'([AB])队((?:(?!被|让|没|未|想|首杀)(?:[AB](?=点|包点)|[^，。；AB])){0,14}?)(?:连续|都|也|再|先)?(?:得分|拿分|赢下|收下|拿下(?!了?[^，。；]{0,5}(?:首杀|杀|人头|人数|优势|包点|点)))',s):
            if not (who.count('A') and who.count('B') and k!=who[-1]): out(f'其实不是 {k} 队赢的',[r['n'] for r in R if r['winteam']!='AB'.index(k)])
        if re.search(r'被[^，。；]{0,8}打穿',s): out('其实没让对面进点，守住了',[r['n'] for r in R if not r['plant'] and side(r,r['winteam'])=='CT'])
        z=re.search(r'(?:靠|打|在|从)([AB])(?:包点|点)(?!废墟|四箱)[^，。；]{0,8}(?:得分|拿下|收下|赢下|下包)',s)
        if z and not re.search(r'守|防|没|未',s): out(f'打的不是 {z[1]} 点',[r['n'] for r in R if r['asite'] and r['asite']!=z[1]])
    return N
def times(bk,R,t):
    """“某时刻某人击杀、闪到、扔”：这个人在那一刻前后要真有这件事"""
    r=R[0]; N=[]
    for x in re.finditer(rf'(?<!到)(?<!至)(?<!-)(?P<c>{CLOCK})，?(?P<a>{P})(?![、和与])(?P<s>[^，。；：]{{0,30}})',t):
        i=bk.idx.get(x['a']); v=re.search(r'击杀|爆头|闪到|扔',x['s'])
        if i is None or not v or re.search(r'后|再|到\d|之前|从\d',x['s'][:v.start()]): continue
        kind={'击杀':('kill',),'爆头':('kill',)}.get(v[0],('nade',)); L=[e for e in r['ev'] if e['k'] in kind and (e['a']==i or (e['k']=='kill' and e['v']==i))]
        if not L: continue
        def sec(c): z=re.findall(r'\d+',c); return (1,int(z[0])) if c.startswith('下包后') else (0,int(z[0])*60+int(z[1]))
        k=sec(x['c'])
        if not any(sec(flat(e['clock']))[0]==k[0] and abs(sec(flat(e['clock']))[1]-k[1])<=2 for e in L):
            at=re.sub(r'下包后(.+)秒',r'下包后 \1 秒',x['c']); N.append(f"{at} 没有 {x['a']} {v[0]}这件事，他{'击杀或阵亡' if kind[0]=='kill' else '扔道具'}的时刻是 "+'、'.join(e['clock'] for e in L[:6]))
    return N
def items(bk,R,E,t,tip):
    """说阵亡时身上有、或建议他用某颗道具，要和他当时剩下的对得上"""
    r=R[0]; N=[]; D={d['v']:d for d in bk.m['deaths'] if d['r']==r['n']}
    def has(c,z):
        d=D.get(bk.idx.get(c)); u=((d or {}).get('info') or {}).get('util')
        if not u: return
        for zh,k,_ in ITEM:
            for n in re.findall(rf'{zh}(?:光弹?|雾弹?|焰弹?)?(\d)?',z):
                if not u.get(k): N.append(f"{c} 阵亡时身上没有{zh}了")
                elif n and int(n)!=u[k]: N.append(f"{c} 阵亡时身上的{zh}是 {u[k]} 颗，不是 {n} 颗")
    HAS=r'(?:身上)?(?:都|还|仍|也)*(?:有|带着|留着|剩)(?P<z>[^，。；P你没]{1,14})'
    for x in re.finditer(rf'(?P<a>{P})[^，。；P你]{{0,6}}(?:阵亡|死)(?:时|前)?{HAS}',t): has(x['a'],x['z'])
    for s in re.split(r'[。；;]',t):
        for x in re.finditer(rf'(?:两|三|几)人(?:阵亡|死)时{HAS}',s):
            V=[e for e in E if e['k']=='kill' and re.search(rf"{bk.c(e['v'])}(?!\d)",s[:x.start()])]; L=list(dict.fromkeys(bk.c(e['v']) for e in V))
            if len(L)=={'两':2,'三':3}.get(x[0][0]): [has(c,x['z']) for c in L]
    T=[e['t'] for e in E if e['k'] in('kill','hurt')]
    if tip and T:
        t0=min(T)
        for x in re.finditer(rf'(?P<a>{P})(?:或(?P<b>{P}))?(?:可以|应该?|先|再|就|要|用|拿|把|自己|身上|的|手里|一颗|扔|丢|交|放|出|从[^，。；P你]{{1,8}}){{1,6}}(?P<z>闪(?!白|到)|烟|火(?!力)|燃烧弹|手雷)',tip):
            zh=x['z'][0].replace('燃','火').replace('手','雷'); k,ty=next((k,ty) for z,k,ty in ITEM if z==zh)
            if re.search(r'别|不|少|留|晚|等|被|后',tip[max(0,x.start()-3):x.start()]+x[0]) or '交火' in x[0] or not re.search(r'用|扔|丢|交|拿|先|再',x[0]): continue
            for c in filter(None,(x['a'],x['b'])):
                i=bk.idx.get(c); pl=next((q for z in r['eco'] for q in z['pl'] if q['p']==i),None); d=D.get(i)
                if pl is None or d is None: continue   # 活到最后的人剩什么没有记录
                left=((d.get('info') or {}).get('util') or {}).get(k)
                thrown=[e for e in r['ev'] if e['k']=='nade' and e['a']==i and e['type'] in(ty,{'molotov':'incgrenade'}.get(ty,ty))]
                if left is None or left: continue
                if d['t']<t0-64: N.append(f"{c} 在 {d['clock']} 已经阵亡，用不了{zh}"); continue
                if not thrown and not pl['u'][{'flash':0,'smoke':1,'he':2,'fire':3}[k]]: N.append(f"{c} 这回合没有{zh}，不能建议他用")
                elif thrown and max(e['t'] for e in thrown)<t0-15*64: N.append(f"{c} 的{zh}在 {thrown[-1]['clock']} 就扔完了，后面没有{zh}可用")
    return N
def trade(bk,R,E,t):
    """说队友补不到，其实就在旁边；怪队友没补，其实离得很远"""
    N=[]
    for e in E:
        if e['k']!='kill': continue
        d=next((d for d in bk.m['deaths'] if d['r']==R[0]['n'] and d['v']==e['v'] and d['t']==e['t']),None); i=(d or {}).get('info') or {}; n=i.get('mate'); c=bk.c(e['v'])
        if n is None or i.get('mate_p') is None: continue
        for s in re.split(r'[。；;]',t):
            if not re.search(rf'{c}(?!\d)',s) or re.search(r'\d米',s): continue
            if n<=8 and re.search(r'(?:队友|人|都)[^，]{0,6}(?:补不(?:上|到|了)|够不着)|无人可补|没人能补',s): N.append(f"{c} 阵亡时最近的队友 {bk.c(i['mate_p'])} 就在 {n} 米，不是补不到")
            elif n>=25 and re.search(r'(?:队友|没人|没有人|都)[^，]{0,8}(?:没有?补|不补|没跟上)|没人补|没有补枪',s) and not re.search(r'远|够不着|补不',s): N.append(f"{c} 阵亡时最近的队友在 {n} 米外，本来就补不到")
    return N
def check(bk,x,txt,E,rs):
    """x 是一条结论，txt 是它的正文，E 是引用的 [(回合, 事件)]，rs 是提到的回合。返回说明列表"""
    t=flat(txt); RR={r['n']:r for r in bk.m['rounds']}; N=[]
    R=[RR[n] for n in sorted(rs) if n in RR]
    if not R: return N
    if len(R)<=12: N+=where(bk,R,t)
    N+=flash(bk,[(r,e) for r,e in E if e['k']=='nade' and e['type']=='flashbang'],t)
    if len(R)==1:
        tip=flat(' '.join(str(x[k]) for k in('better','fix','advice') if isinstance(x.get(k),str)))
        ev=[e for _,e in E]; N+=lead(bk,R,t)+plant(bk,R,t)+items(bk,R,ev,t,tip)+trade(bk,R,ev,t)+times(bk,R,t)
    else:   # 提到好几个回合：只看写明是哪个回合的那一小句
        for s,q in clauses(t):
            for n in q:
                if n in RR: N+=lead(bk,[RR[n]],s)+plant(bk,[RR[n]],s)
    if bk.whole: N+=teams(bk,x,t,clauses(t))
    return N
