"""逐项核对数字：AI 在 nums 里写明“谁、哪一项、多少”，这里拿去和真实数据比。
正文里没列进 nums 的数字不归这里管，仍由 Book.check 粗略核对（只看资料里有没有出现过）。"""
import re
import metrics as MT, team

# 选手的数据：名称 -> (放在哪一组, 字段)。写了 side 就取那一方的
P={'击杀':('basic','k'),'死亡':('basic','d'),'助攻':('basic','a'),'ADR':('basic','adr'),'KAST':('basic','kast'),'首杀':('basic','ok'),'首死':('basic','od'),
 '交火命中率':('aim','eng_acc'),'首发命中率':('aim','first_acc'),'急停合格率':('aim','stop_ok'),'预瞄偏差':('aim','cross'),'看到人到开枪':('aim','react'),'看到人到打中':('aim','ttd'),
 '闪光颗数':('util','flash'),'有效闪光':('util','fl_good'),'闪白敌人':('util','fl_en'),'闪白队友':('util','fl_tm'),'每次阵亡剩余道具':('util','unused_avg'),
 '附近队友阵亡':('basic','tr_op'),'补掉队友':('basic','tr_me'),'阵亡后被补':('basic','traded'),'阵亡后没人补':('basic','untraded')}
SP=('没开枪就阵亡','死因次数','点位阵亡次数')   # 选手数据里要另算的
T={'手枪局赢':'pistol','双方全起赢':'full','拿到首杀的回合赢':'fk','先丢人的回合赢':'fd','领先两人以上的回合赢':'up','下包后赢':'plant','被下包后赢':'retake','被队友补掉':'trade','队伍有效闪光':'flash','残局赢':'clutch'}
E=('造成伤害','受到伤害','剩余血量','闪白秒数','离死者米数')   # 某个事件里的数，要写 ev
S=('击杀了谁','用的武器','是否穿烟','击杀者位置','死者位置','道具起点','道具落点')   # 某个事件里的文字，也要写 ev
def rule(whole,rn=None):
    """接在输出格式后面的说明。单回合只核对事件里的数，不给整场的项目"""
    L=['\n\n除了 evidence，凡是正文里写了下面这些数字、击杀或道具的对象，都要在同一个对象里加 nums，逐项写明是谁的哪一项，程序会逐个和录像数据比对。没写到就不加。格式：']
    L.append('"nums":['+('' if rn else '{"who":"P7","item":"预瞄偏差","value":5.0},{"who":"P7","item":"死因次数","of":"换弹时被打","value":3},')+'{"who":"P3","item":"受到伤害","value":98,"ev":"R5-8"},{"who":"P7","item":"是否穿烟","value":"是","ev":"R5-20"}]')
    if not rn: L.append('选手的 item：'+'、'.join(P)+'、'+'、'.join(SP)+'。只说某一方时加 "side":"T" 或 "CT"。死因次数的 of 写死因，点位阵亡次数的 of 写点位名。次数填这场的原始次数，不要填折算成每 24 回合的数。')
    if not rn and whole: L.append('队伍的 who 写“A 队”或“B 队”，item：T 方赢、CT 方赢、'+'、'.join(T)+'。value 照抄资料里的“赢/总”，比如 "7/13"。')
    L.append('事件里的 item：'+'、'.join(E)+'，要写 ev。造成伤害写打人的人，受到伤害和剩余血量写挨打的人，闪白秒数写被闪的人，离死者米数写那名队友。还有 '+'、'.join(S)+'，也要写 ev：击杀了谁填代号，是否穿烟填“是”或“否”，两个位置照抄事件里括号写的点位，who 都写开枪或扔道具的人（死者位置也可以写死的人）。复盘对象在 who 里也写代号，不写“你”。')
    return '\n'.join(L)
def num(v):
    if isinstance(v,bool): return None
    if isinstance(v,(int,float)): return float(v)
    x=re.search(r'-?\d+(?:\.\d+)?',str(v or '').replace(',','')); return float(x[0]) if x else None
def same(real,said):
    """照抄或四舍五入到整数都算对"""
    return abs(real-said)<=.051 or (said==int(said) and real!=int(real) and int(said) in(round(real),int(real)))
def show(v): return f'{v:g}' if isinstance(v,(int,float)) else str(v)

UNKNOWN=object()   # 没法核对：不认识的项目、旧比赛没有的数据
def real(bk,c):
    """返回所有算对的取值；None 表示资料里样本不足；UNKNOWN 表示没法核对"""
    m=bk.m; w=str(c.get('who') or '').strip(); it=str(c.get('item') or '').strip(); of=str(c.get('of') or '').strip(); sd=c.get('side') if c.get('side') in('T','CT') else None
    q=next((q for q,z in enumerate((bk.us,bk.them)) if w.replace(' ','')==z.replace(' ','')),None)
    if q is not None:
        q=q if bk.my==0 else 1-q
        if not hasattr(bk,'_team'):
            try: bk._team=team.analyze(m)['teams']
            except Exception: bk._team=None
        if not bk._team: return UNKNOWN
        d=bk._team[q]; x=re.fullmatch(r'(T|CT) ?方赢',it); return [d['side'][x[1]]] if x else [d[T[it]]] if it in T else UNKNOWN
    i=bk.me if w=='你' and bk.me is not None else bk.idx.get(w)
    if i is None: return UNKNOWN
    if it in E+S:
        e=bk.ev.get(str(c.get('ev') or '').strip('[] '))
        if not e: return UNKNOWN
        if it in S:
            if not (e.get('a')==i or (e['k']=='kill' and e['v']==i and it in('击杀者位置','死者位置'))) or (it.startswith('道具'))!=(e['k']=='nade') or e['k'] not in('kill','nade','hurt') or (e['k']=='hurt' and it!='用的武器'): return 'none'
            return [{'击杀了谁':lambda:bk.c(e['v']),'用的武器':lambda:e['w'],'是否穿烟':lambda:'是' if '穿烟' in e['ex'] else '否','击杀者位置':lambda:e['ap'],'死者位置':lambda:e['vp'],'道具起点':lambda:e['frm'],'道具落点':lambda:e['zone']}[it]()]
        if it=='离死者米数': L=bk.near.get(e['id']); return UNKNOWN if L is None else [d for p,_,d in L if p==i] or 'none'
        if it=='闪白秒数': return [d for p,d in (e.get('en') or [])+(e.get('tm') or []) if p==i] or 'none'
        if it=='剩余血量': return [e['hp']] if e['k']=='hurt' and e['v']==i else [0] if e['k']=='kill' and e['v']==i else 'none'
        if it=='造成伤害': return [e['dmg']]+[n for _,n in e.get('hits') or []]+([e['tdmg']] if e.get('tdmg') else []) if e['k'] in('hurt','nade') and e['a']==i else 'none'
        if e['k']=='hurt': return [e['dmg']] if e['v']==i else 'none'
        if e['k']=='nade' and i in (e.get('vict') or []): return [n for v,n in e['hits'] if v==i] if e.get('hits') else [e['dmg']] if len(e['vict'])==1 else UNKNOWN
        if e['k']=='nade' and e.get('tdmg') and m['players'][i]['team']==m['players'][e['a']]['team']: return UNKNOWN   # 误伤队友只存了总数，不知道伤的是谁
        return UNKNOWN if e['k']=='kill' and e['v']==i else 'none'
    p=m['players'][i]; g=p['sides'][sd] if sd else p
    if it in P: v=(g.get(P[it][0]) or {}).get(P[it][1],UNKNOWN); return v if v is UNKNOWN or v is None else [v]
    D=[d for d in m['deaths'] if d['v']==i and sd in(None,d['side'])]
    if it=='没开枪就阵亡': L=MT.nofire(m,i,sd); return None if L is None else [len(L),sum(d['info']['saw']>=500 for d in L)]
    if it=='死因次数':
        if not any(of in d['tags'] for d in m['deaths']): return UNKNOWN
        return [sum(of in d['tags'] for d in D),sum(d['tags'][0]==of for d in D)]   # 只算主因、或把次要原因也算上，都行
    if it=='点位阵亡次数':
        z=re.sub(r'^(T|CT) ?方 ?','',of); s=re.match(r'(T|CT) ?方',of); D=[d for d in D if not s or d['side']==s[1]]
        return [sum(d['pos']==z for d in D)] if any(d['pos']==z for d in m['deaths']) else UNKNOWN
    return UNKNOWN
def check(bk,x):
    """核对一个对象的 nums。返回 (对上的数值, 说明列表, 对上几项)。没法核对的不算对也不算错"""
    good=[]; bad=[]; n_ok=0
    for c in x.get('nums') if isinstance(x.get('nums'),list) else []:
        if not isinstance(c,dict) or c.get('value') is None: continue
        r=real(bk,c)
        if r is UNKNOWN: continue
        it=(f"{c['side']} 方的" if c.get('side') in('T','CT') else '')+(f"{'死因' if c.get('item')=='死因次数' else '死在'}“{c['of']}”的次数" if c.get('of') and c.get('item') in SP else str(c.get('item')))+(f"（{c['ev']}）" if c.get('item') in E+S else ''); n=f"{c['who']} 的{it}"; v=c['value']
        if r=='none': bad.append(f"{c['ev']} 里没有 {c['who']} 的{c['item']}"); continue
        if r is None: bad.append(f'{n}样本不足，算不出来，不能写成 {show(v)}'); continue
        if isinstance(r[0],(list,tuple)):   # 赢/总
            a,b=r[0]; z=re.fullmatch(r'\s*(\d+)\s*/\s*(\d+)\s*',str(v)); k=num(v)
            if (int(z[1]),int(z[2]))==(a,b) if z else k is not None and (k==a or (b and abs(k-100*a/b)<=.51 and '%' in str(v))): n_ok+=1; good+=[float(a),float(b)]+([k] if not z else [])
            else: bad.append(f'{n}是 {a}/{b}，不是 {show(v)}')
            continue
        if isinstance(r[0],str):
            z=lambda t:re.sub(r'\s','',str(t)).lower()
            if v=='你' and bk.me is not None: v=bk.c(bk.me)
            if z(v) not in {z(y) for y in r}: bad.append(f'{n}：录像里是“{r[0]}”，不是“{v}”')
            else: n_ok+=1
            continue
        k=num(v)
        if k is None: continue
        if any(same(float(y),k) for y in r): good.append(k); n_ok+=1
        else: bad.append(f'{n}是 {show(r[0])}，不是 {show(v)}')
    return good,list(dict.fromkeys(bad)),n_ok
