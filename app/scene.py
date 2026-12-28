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
        if not ok: e=L[0]; N.append(f"{a} 击杀 {b} 时，{a} 在{e['ap']}、{b} 在{e['vp']}，不是在“{z}”")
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
        if not any(c[q]>c[1-q] for c in L): N.append(f"第 {r['n']} 回合 {w.replace('队',' 队')} 的人数从没领先过")
    for x in re.finditer(r'(?:场上|人数|变成|拉回|打成|剩下?)[^，。；\d]{0,8}([1-5])(?:对|打|v|V|比)([1-5])(?![\d.米秒])',t):
        c=(int(x[1]),int(x[2]))
        if c not in L and c[::-1] not in L: N.append(f"第 {r['n']} 回合没有出现过 {c[0]} 对 {c[1]} 的人数")
    return N
def plant(bk,R,t):
    r=R[0]; N=[]; s=r['site']
    for x in re.finditer(r'(?P<pre>[^，。；]{0,10})(?P<x>没(?:有|能)?(?:成功)?(?:进点|进到点|下包|下到包|下成包|下得了包)|进不了点|(?:没能|无法|没有)(?:成功|顺利|再|真正)?(?:进点|下包))(?P<post>[^，。；]{0,4})',t):
        if r['plant'] and not re.search(r'前|之前|时|还|暂|先|一度|P\d',x['pre']+x['post']): N.append(f"第 {r['n']} 回合其实下了包（{s or '?'} 点）")
    if not re.search(r'没|未|想|准备|打算|计划|如果|若|目标|前',t):
        if not r['plant'] and re.search(r'(?:在[AB]?(?:点|包点)|完成|成功)下包|下包后|下了包|已下包',t): N.append(f"第 {r['n']} 回合没有下包")
        if r['plant'] and s:
            for z in re.findall(r'在([AB])(?:点|包点)下包',t):
                if z!=s: N.append(f"第 {r['n']} 回合的包下在 {s} 点，不是 {z} 点")
    return N
def flash(bk,F,t):
    """一颗闪光只报一半：说闪到己方，却不提同时闪到对手 1 秒以上；或者说没闪到人，其实闪到了"""
    N=[]
    for s in re.split(r'[。；;]',t):
        if '闪' not in s: continue
        L=[e for e in F if re.search(rf"{bk.c(e['a'])}(?!\d)",s)]
        for e in L:
            en=[(p,d) for p,d in e['en'] if d>=1]; tm=[(p,d) for p,d in e['tm'] if d>=.5]; c=bk.c(e['a']); sec=lambda d:f'{d:.1f}秒'
            one=len([x for x in F if x['a']==e['a']])==1   # 这个人只引用了一颗，才敢按名字对
            here=[p for p,d in tm if sec(d) in s or f'{d:g}秒' in s] or (tm if one and len(L)==1 and re.search(r'闪到[^，]{0,12}(?:自己|己方|队友|自家|自己人)',s) else []) or [p for p,_ in tm if one and p!=e['a'] and re.search(rf'闪到[^，。；]*{bk.c(p)}(?!\d)',s)]
            who='、'.join(f'{bk.c(p)} {d} 秒' for p,d in en)
            if en and here and not any(re.search(rf'{bk.c(p)}(?!\d)',t) for p,_ in en) and not re.search(r'闪到[^，。；]{0,6}(?:敌|对手|对方)|(?:敌人|对手)[^，。；]{0,8}[闪白]',t): N.append(f"{c} 这颗闪光（{e['clock']}）同时闪到对手 {who}，不能只说闪到己方")
        if re.search(r'没(?:有)?闪到(?:敌人|对手|人)|(?:全|只)闪到(?:自己人|队友|己方)',s) and L and all(any(d>=1 for _,d in e['en']) for e in L):
            e=L[0]; N.append(f"{bk.c(e['a'])} 这颗闪光（{e['clock']}）其实闪到了对手 "+'、'.join(f'{bk.c(p)} {d} 秒' for p,d in e['en'] if d>=1))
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
            if re.search(r'别|不|少|留|晚|等|被|后',tip[max(0,x.start()-3):x.start()]+x[0]) or not re.search(r'用|扔|丢|交|拿|先|再',x[0]): continue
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
    N+=flash(bk,[e for _,e in E if e['k']=='nade' and e['type']=='flashbang'],t)
    if len(R)==1:
        tip=flat(' '.join(str(x[k]) for k in('better','fix','advice') if isinstance(x.get(k),str)))
        ev=[e for _,e in E]; N+=lead(bk,R,t)+plant(bk,R,t)+items(bk,R,ev,t,tip)+trade(bk,R,ev,t)
    else:   # 提到好几个回合：只看写明是哪个回合的那一小句
        q=[]
        for s in re.split(r'[，。；;：]',t):
            z=[]
            for a in re.findall(r'第([\d、和至到第-]+)回合',s):
                for b in re.split(r'[、和]',a.replace('第','')):
                    b=[int(n) for n in re.findall(r'\d+',b)]; z+=range(b[0],b[-1]+1) if b and b[-1]-b[0]<30 else []
            z+=[int(n) for n in re.findall(r'(?<![A-Za-z])R(\d+)(?!-?\d)',s)]; q=z or q
            if re.search(r'[。；;]$',s): q=[]
            for n in dict.fromkeys(q):
                if n in RR: N+=lead(bk,[RR[n]],s)+plant(bk,[RR[n]],s)
    return N
