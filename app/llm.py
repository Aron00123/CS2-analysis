"""DeepSeek（或任何 OpenAI 兼容接口）复盘。模型只看整理好的事实，每条结论都要带事件编号，由程序核对。"""
import json, re, math, asyncio, time, datetime, copy
import httpx
import scene
import metrics as MT, team, where as W, claims

DEFAULT=dict(base_url='https://api.deepseek.com',api_key='',model_round='deepseek-flash',model_match='deepseek-v4-pro',effort='high',anon=True,style='roast')
# 每百万 token 美元价：(缓存命中, 未命中, 输出)，非高峰；高峰翻倍。2026-12 官网价，仅用于估算
PRICE={'deepseek-flash':(.003,.15,.6),'deepseek-v4-pro':(.022,.66,1.98)}
BUYN={}
class LLMError(Exception): pass

def cost(model,u):
    if model not in PRICE: return None
    now=datetime.datetime.now(datetime.timezone.utc); pk=now.weekday()<5 and (1<=now.hour<4 or 6<=now.hour<10)
    h,m,o=PRICE[model]; hit=u.get('prompt_cache_hit_tokens') or 0; miss=u.get('prompt_cache_miss_tokens'); miss=(u.get('prompt_tokens',0)-hit) if miss is None else miss
    return (hit*h+miss*m+u.get('completion_tokens',0)*o)/1e6*(2 if pk else 1)

def body(cfg,model,msgs,js,stream):
    b=dict(model=model,messages=msgs,stream=stream)
    if js: b['response_format']={'type':'json_object'}
    if 'deepseek' in cfg['base_url']: b['reasoning_effort']=cfg.get('effort') or 'high'
    if stream: b['stream_options']={'include_usage':True}
    return b
def url(cfg): return cfg['base_url'].rstrip('/')+'/chat/completions'
def explain(code,txt):
    d={400:'请求格式不被接受',401:'API 密钥不对，请到「设置」里检查',402:'DeepSeek 账户余额不足，请先充值',404:'接口地址或模型名不对，请到「设置」里检查',422:'参数不被接受',429:'请求太频繁，被限流了，稍后再试',500:'DeepSeek 服务器出错，稍后再试',503:'DeepSeek 服务器繁忙，稍后再试',504:'DeepSeek 响应超时，稍后再试'}
    try: more=json.loads(txt).get('error',{}).get('message','')
    except Exception: more=''
    return d.get(code,f'接口返回错误 {code}')+(f'（{more[:160]}）' if more and code in(400,404,422) else '')
NET='连不上 LLM 接口，请检查网络、代理或「设置」里的接口地址'

async def ask_json(cfg,model,msgs,client,use):
    err=None
    for k in range(4):
        try:
            r=await client.post(url(cfg),headers={'Authorization':'Bearer '+cfg['api_key']},json=body(cfg,model,msgs,True,False))
        except httpx.HTTPError as e:
            err=LLMError(NET); await asyncio.sleep(1.5*(k+1)); continue
        if r.status_code in(429,500,502,503,504): err=LLMError(explain(r.status_code,r.text)); await asyncio.sleep(2.5*(k+1)**1.5); continue
        if r.status_code!=200: raise LLMError(explain(r.status_code,r.text))
        try: j=r.json(); ch=j['choices'][0]; txt=(ch['message'].get('content') or '').strip()
        except Exception: err=LLMError('接口返回的内容看不懂，请检查接口地址'); continue
        u=j.get('usage') or {}; add(use,model,u)
        txt=re.sub(r'^```(?:json)?|```$','',txt).strip()
        try:
            o=json.loads(txt)
            if isinstance(o,dict) and o: return o
        except Exception: pass
        err=LLMError('模型没有按格式回答，已重试多次' if ch.get('finish_reason')!='length' else '模型回答太长被截断')
    raise err or LLMError('分析失败')
def add(use,model,u):
    use['in']=use.get('in',0)+u.get('prompt_tokens',0); use['out']=use.get('out',0)+u.get('completion_tokens',0); c=cost(model,u)
    if c is None: use['unknown']=True
    else: use['usd']=use.get('usd',0)+c

# ---------------- 把对局整理成文字 ----------------
CLAIM=('headline','overall','summary','text','detail','t_plan','ct_plan','what','key','why','pro','con','followup')   # 陈述事实的字段；建议、练法、目标里的数字是模型给的，不核对
def digits(t,unit=False):
    """抽出文字里的数字。unit=True 时只要带单位、带 $ 或带小数的，并返回原文"""
    t=re.sub(r'R\d+(?:-\d+)?|\d+:\d+|\d+[vV]\d+|第\s*\d+\s*回合|[A-Za-z]+[A-Za-z\d]*(?:-\d+)?|SSG 08|SG 553','　',t); o=[]
    for x in re.finditer(r'(\$?)(\d+(?:\.\d+)?)\s*(%|°|度|毫秒|血|点?伤害|米|次|颗|杀)?',t):
        if not unit or x[1] or x[3] or '.' in x[2]: o.append((float(x[2]),x[0].strip()))
    return o
def pc(v,u='%'): return '样本不足' if v is None else f'{v}{u}'
NZ={'flashbang':'闪光','smoke':'烟雾','he':'手雷','molotov':'燃烧弹','decoy':'诱饵'}
class Book:
    def __init__(s,m,me,anon=True,rd=None):
        """me 是复盘对象的序号；-1 表示整场分析，不针对谁，两队叫 A 队、B 队。rd 按回合号取回放，给了才有每个人的位置"""
        s.rd=rd; s.walk={}; s.near={}
        s.m=m; s.whole=me<0; s.me=None if s.whole else me; s.P=m['players']; s.my=0 if s.whole else s.P[me]['team']; s.anon=anon; s.us,s.them=team.N if s.whole else ('我方','敌方')
        order=[i for i,p in enumerate(s.P) if p['team']==s.my]+[i for i,p in enumerate(s.P) if p['team']!=s.my]
        s.code={i:f'P{n+1}' for n,i in enumerate(order)}; s.idx={v:k for k,v in s.code.items()}
        s.ev={e['id']:e for r in m['rounds'] for e in r['ev']}
        s.rn={r['n'] for r in m['rounds']}
        s.by={}   # 事件里没有名字、但程序认定当时就在旁边的人，核对时也算相关
        for v in m.get('verdict') or []:
            for x in (v.get('tp') or {}).get('bait') or []: s.by.setdefault(x.get('ev'),set()).add(v['p'])
        for b in m.get('blunders') or []: s.by.setdefault(b.get('ev'),set()).add(b['p'])
        s.left={}; s.how={}   # 每次击杀后双方还剩几人；每次死亡是不是穿烟、穿墙
        for r in m['rounds']:
            n=[0,0]
            for t in r['eco']:
                for q in t['pl']: n[s.P[q['p']]['team']]+=1
            for e in r['ev']:
                if e['k']!='kill': continue
                s.how[(r['n'],e['v'],e['t'])]=e
                if not e['after'] and n[s.P[e['v']]['team']]: n[s.P[e['v']]['team']]-=1; s.left[e['id']]=(n[s.my],n[1-s.my])
    def load(s,r):
        """取这一回合每个人的路线，以及每次阵亡时队友在哪"""
        n=r['n']
        if n not in s.walk:
            rep=s.rd(n) if s.rd else None; s.walk[n]=W.routes(s.m,r,rep) if rep else {}
            if rep: s.near.update(W.mates(s.m,r,rep))
        return s.walk[n]
    def near_text(s,e): return '；'+s.c(e['v'])+' 的队友：'+('、'.join(f'{s.c(q)} {z} {d}米' for q,z,d in s.near[e['id']]) or '都已阵亡') if e['id'] in s.near else ''
    def wiped_text(s,r):
        w=r.get('wiped')
        if not w: return ''
        k={'no':'按距离推算来不及拆，不算失误','yes':'按距离推算时间够，是这一队回防或拆包慢了，不要怪到一个人头上','maybe':'够不够拆说不准，不要下结论'}[w['can']]
        return f"T 方全灭后包还是炸了：全灭时离爆炸还有 {w['left']} 秒，活着的 CT："+'；'.join(f"{s.c(x['p'])} 在{x['place']}"+(f"，离包 {x['dist']} 米，" if x['dist'] is not None else '，')+('有钳子' if x['kit'] else '没钳子') for x in w['who'])+f"。{'有人开始拆过。' if w['tried'] else ''}拆包要 10 秒，有钳子 5 秒；{k}"
    def left_text(s,e): return f"，场上剩 {s.us} {s.left[e['id']][0]} 对 {s.left[e['id']][1]}"+(f' {s.them}' if s.whole else '') if e['id'] in s.left else ''
    def tags(s,d):
        e=s.how.get((d['r'],d['v'],d['t'])) or {}; x=[z for z in ('穿烟','穿墙') if z in (e.get('ex') or [])]
        return '、'.join('和'.join(x)+'被打' if t=='穿烟/穿墙被打' and x else '拿着'+d['myw'] if t=='切着刀或道具' and d.get('myw') else t for t in d['tags'])
    def notes(s,d):
        """死亡备注：写明最近的队友是谁，刚击杀过人就写明隔了多久、挪了多远"""
        o=[]; q=(d.get('info') or {}).get('mate_p')
        for t in d['notes']:
            if q is not None and t.startswith('最近的队友在'): t=f"最近的队友 {s.c(q)} 在"+t[6:]
            elif q is not None and t.startswith('队友在'): t=f"最近的队友 {s.c(q)} 在"+t[3:].replace('但没','，没')
            o.append(t)
        u=(d.get('info') or {}).get('util') or {}; left=''.join(f'{zh}{u[k]}' for zh,k in(('闪','flash'),('烟','smoke'),('雷','he'),('火','fire')) if u.get(k))
        if left: o.append('阵亡时身上还有 '+left)
        me=next((k for k in s.m['kills'] if k['r']==d['r'] and k['v']==d['v'] and k['t']==d['t']),None); k=next((k for k in reversed(s.m['kills']) if k['r']==d['r'] and k['a']==d['v'] and not k['tk'] and 0<d['t']-k['t']<=640),None)
        if k: o.append(f"阵亡前 {(d['t']-k['t'])/64:.1f} 秒刚击杀 {s.c(k['v'])}"+(f"，这期间位置变了 {math.dist(k['ap'],me['vp'])*.01905:.0f} 米" if me and me.get('vp') and k.get('ap') else ''))
        return f"（{'，'.join(o)}）" if o else ''
    def c(s,i): return s.code.get(i,'?')
    def roster(s):
        L=[]
        for i in s.code:
            n='' if s.anon else f"（{s.P[i]['name']}）"; L.append(f"{s.c(i)}{n}：{s.us if s.P[i]['team']==s.my else s.them}{'，就是“你”，复盘对象' if i==s.me else ''}")
        return '\n'.join(L)
    def side(s,r,mine=True):
        x=r['side0'] if s.my==0 else ('CT' if r['side0']=='T' else 'T'); return x if mine else ('CT' if x=='T' else 'T')
    def res(s,r): return (s.us if r['winteam']==s.my else s.them)+'胜'
    def hurt_text(s,e):
        """道具伤害按人分开写。旧比赛只存了总数，就写明是几个人加起来的"""
        if e.get('hits'): return '造成伤害 '+'、'.join(f'{s.c(v)} {n}' for v,n in e['hits'])
        V=[s.c(v) for v in e['vict']]; return f"造成 {e['dmg']} 伤害（{V[0]}）" if len(V)==1 else f"{'、'.join(V)} 合计受到 {e['dmg']} 伤害，每人各多少不清楚"
    def event(s,e):
        c=s.c; h=f"[{e['id']}] {e['clock']} "
        if e['k']=='kill':
            if e['a'] is None or e['su']: return h+f"{c(e['v'])} 在{e['vp']}死亡（{e['w']}，非对手击杀）"+s.left_text(e)
            x=f"（{'、'.join(e['ex'])}）" if e['ex'] else ''
            return h+f"{c(e['a'])}（{e['ap']}）用 {e['w']} 击杀 {c(e['v'])}（{e['vp']}）{x}"+(f"，{c(e['ass'])} 助攻" if e['ass'] is not None else '')+('，发生在回合结束后' if e['after'] else s.left_text(e)+s.near_text(e))
        if e['k']=='nade':
            t=f"{team.N[s.P[e['a']]['team']]+' ' if s.whole else ''}{c(e['a'])} 从{e['frm']}扔{NZ.get(e['type'],e['type'])}，落在{e['zone']}"; x=[]
            if e['type']=='flashbang':
                en=[f"{c(p)} {d}秒" for p,d in e['en'] if d>=.5]; tm=[f"{'自己' if p==e['a'] else c(p)} {d}秒" for p,d in e['tm'] if d>=.5]
                x.append('闪到敌人 '+'、'.join(en) if en else '没闪到敌人'); 
                if tm: x.append('闪到己方 '+'、'.join(tm))
            if e['dmg']: x.append(s.hurt_text(e))
            if e['tdmg']: x.append(f"误伤队友 {e['tdmg']}")
            return h+t+('；'+'，'.join(x) if x else '')
        if e['k']=='hurt': return h+f"{c(e['a'])} 用 {e['w']} 打了 {c(e['v'])} {e['dmg']} 血，{c(e['v'])} 剩 {e['hp']}"
        if e['k']=='bomb':
            w={'finish_plant':f"在 {e['site'] or '?'} 点下包",'drop':f"阵亡掉包（{e['zone']}）",'start_defuse':'开始拆包','finish_defuse':'拆包成功','defused':'拆包成功','explode':'C4 爆炸','exploded':'C4 爆炸'}.get(e['e'],e['e'])
            return h+(c(e['a'])+' ' if e['a'] is not None else '')+w
        return h
    def duties(s,sd=None):
        """我方各人的职责。给了 sd 就只列这一方的职责名，不给就连依据一起列"""
        if s.whole:
            S=[sd,{'T':'CT','CT':'T'}.get(sd)]   # 同一回合两队各在一边
            T=[[f"{s.c(v['p'])} "+((v['pos'].get(S[q]) or {}).get('role') or '认不出') if sd else f"{s.c(v['p'])}：{pos_text(s,v)}" for v in s.m.get('verdict') or [] if v['team']==q and v.get('pos')] for q in(0,1)]
            return '' if not any(T) else ''.join(f"{team.N[q]}{' '+S[q]+' 方' if sd else ''}的职责（程序按走位推算）："+('；' if sd else '\n').join(['']*(not sd)+T[q])+'\n' for q in(0,1))
        L=[]
        for v in s.m.get('verdict') or []:
            if v['team']!=s.my or not v.get('pos'): continue
            if sd: q=(v['pos'].get(sd) or {}).get('role'); L+=[f"{s.c(v['p'])} {q}"] if q else []
            elif v['p']!=s.me: L.append(f"{s.c(v['p'])}：{pos_text(s,v)}")
        if not L: return ''
        return f'我方本场 {sd} 方职责（程序按走位推算）：'+'；'.join(L)+'\n' if sd else '队友的职责（程序按走位推算）：\n'+'\n'.join(L)+'\n'
    def round(s,r,full=True):
        walk=s.load(r); my,en=s.side(r),s.side(r,False); b=r['before'] if s.my==0 else r['before'][::-1]
        L=[f"## 第 {r['n']} 回合：{s.us} {my}{'，'+s.them+' '+en if s.whole else ''}，开局比分 {s.us} {b[0]}:{b[1]} {s.them}，结果 {s.res(r)}（{r['reason']}）。程序判断的 T 方打法：{r['label']}"]
        for t in sorted(r['eco'],key=lambda t:t['side']!=my):
            L.append(f"{s.us if t['side']==my else s.them} {t['side']} 经济：{t['buy']}，全队装备 ${t['eq']}。"+'；'.join(f"{s.c(q['p'])} {q['w'] or '手枪'}{'+甲' if q['arm'] else ' 无甲'}，闪{q['u'][0]}烟{q['u'][1]}雷{q['u'][2]}火{q['u'][3]}"+(f"（{q['flag']}）" if q['flag'] else '') for q in t['pl']))
        L.append('存活队员站位（开局后秒数）：'+'；'.join(f"{k if '包' in k else k+'秒'} T[{'、'.join(f'{z}×{n}' for z,n in v['T'].items())}] CT[{'、'.join(f'{z}×{n}' for z,n in v['CT'].items())}]" for k,v in r['pos'].items()))
        if walk: L.append('每个人的路线（到达点位的时刻，只是路过的不写）：'+'；'.join(f"{s.c(p)} "+'→'.join(f'{W.clock(s.m,r,t)} {z}' for t,z in walk[p]) for p in s.code if p in walk))
        L.append('下包：'+(f"{W.clock(s.m,dict(r,plant=None),r['plant'])}，{r['site'] or '?'} 点" if r['plant'] else '这回合没有下包'))
        L.append('事件：'); L+=[s.event(e) for e in r['ev']]
        if r.get('wiped'): L.append(s.wiped_text(r))
        ds=[d for d in s.m['deaths'] if d['r']==r['n'] and (s.whole or s.P[d['v']]['team']==s.my)]
        if ds: L.append(('死亡' if s.whole else '我方死亡')+'的程序归因：'+'；'.join(f"{s.c(d['v'])} {d['clock']} 死于{d['pos']}：{s.tags(d)}"+s.notes(d) for d in ds))
        return '\n'.join(L)
    def nofire_text(s,i):
        L=MT.nofire(s.m,i)
        if L is None: return '看见凶手却没开枪就阵亡：这场算不出来'
        n=sum(d['info']['saw']>=500 for d in L); return f"看见凶手却没开枪就阵亡 {len(L)} 次（程序按视线推算，预瞄和反应不含这些）"+(f"，其中 {n} 次看见了 0.5 秒以上"+('' if n==len(L) else '，其余多半来不及反应')+('：'+'、'.join(f"R{d['r']} {d['clock']} 看见 {d['info']['saw']/1000:.1f} 秒" for d in L if d['info']['saw']>=500) if n and i==s.me else '') if L else '')
    def me_stats(s):
        if s.whole: return s.team_stats()
        p=s.P[s.me]; a,u,b=p['aim'],p['util'],p['basic']; A=[x for x in s.P]
        def rk(f,low=False):
            v=[f(x) for x in A]; m=f(p)
            if m is None: return '样本不足'
            w=[x for x in v if x is not None]; return f"{m}（全场第 {1+sum((x<m) if low else (x>m) for x in w)}/{len(w)}，中位 {sorted(w)[len(w)//2]}）"
        L=[f"战绩 {b['k']}/{b['d']}/{b['a']}，ADR {b['adr']}，KAST {b['kast']}%，Rating 估算 {b['rating']}，首杀 {b['ok']} 首死 {b['od']}",
         f"T 方 {p['sides']['T']['basic']['k']}/{p['sides']['T']['basic']['d']} ADR {p['sides']['T']['basic']['adr']}；CT 方 {p['sides']['CT']['basic']['k']}/{p['sides']['CT']['basic']['d']} ADR {p['sides']['CT']['basic']['adr']}",
         '交火命中率% '+rk(lambda x:x['aim']['eng_acc']),'首发命中率% '+rk(lambda x:x['aim']['first_acc']),'急停合格率% '+rk(lambda x:x['aim']['stop_ok']),f"停稳时首发命中 {pc(a['acc_still'])}（{a['n_still']} 次），移动中 {pc(a['acc_move'])}（{a['n_move']} 次）",
         '预瞄偏差（度，越小越好） '+rk(lambda x:x['aim']['cross'],True),f"其中水平 {pc(a['cross_h'],'')}，垂直 {pc(a['cross_v'],'')}，样本 {a['cross_n']}",'看到人到开枪（毫秒） '+rk(lambda x:x['aim']['react'],True),'看到人到首次命中（毫秒） '+rk(lambda x:x['aim']['ttd'],True),s.nofire_text(s.me),
         '步枪连射各段命中：'+'，'.join(f"{z['k']} {pc(z['acc'])}（{z['n']} 发）" for z in a['spray'] if z['n']),'各距离：'+'，'.join(f"{z['k']} 命中 {pc(z['acc'])}（{z['shots']} 发）杀{z['kills']} 死{z['deaths']}" for z in a['dist'] if z['shots'] or z['kills'] or z['deaths']),
         f"闪光 {u['flash']} 颗，有效 {u['fl_good']} 颗，致盲敌人 {u['fl_en']} 人次，致盲队友 {u['fl_tm']} 人次，闪后被击杀 {u['fl_kill']}；手雷 {u['he']} 颗，平均每颗 {u['he_avg']} 伤害；火 {u['fire']} 颗，平均每颗 {u['fire_avg']} 伤害；烟 {u['smoke']} 颗；每次死亡平均剩余道具 ${u['unused_avg']}",
         f"附近队友阵亡 {b['tr_op']} 次，你 5 秒内补掉 {b['tr_me']} 次；你阵亡后被补 {b['traded']} 次，没人补 {b['untraded']} 次",
         '主要死因：'+'，'.join(f"{k} {n} 次" for k,n in p['death_tags']),'残局：'+('，'.join(f"R{c['r']} 1v{c['vs']} {'赢' if c['win'] else '输'}" for c in p['clutch']) or '无'),
         '经济问题：'+('，'.join(f"R{c['r']} {c['flag']}" for c in p['eco_flags']) or '无')]
        v=next((v for v in s.m.get('verdict',[]) if v['p']==s.me),None)
        if v: L.append('你的职责：'+pos_text(s,v))
        if v: L.append(f"和队友比：个人输出 {v['out']:+.2f}，团队贡献 {v['tm']:+.2f}，"+'；'.join(c['t'] for c in v['parts']))
        L.append('你的每次死亡：'+'；'.join(f"R{d['r']} {d['clock']} {d['side']}方 {d['pos']} 被 {s.c(d['a'])} 用 {d['w']} 击杀，{s.tags(d)}"+s.notes(d) for d in s.m['deaths'] if d['v']==s.me))
        if s.leftover(): L.append(s.leftover())
        return '\n'.join(L)
    def team_stats(s):
        """整场分析用：两队合计、程序挑出的问题、10 个人的数据"""
        m=s.m; Z=team.analyze(m); c=s.c; wr=lambda x:f"{x[0]}/{x[1]}"+(f"（{team.pc(*x)}%）" if x[1] else ''); L=['（下面“赢/总”是赢的回合数和总回合数）']
        for q,d in enumerate(Z['teams']):
            L.append(f"{team.N[q]}：T 方 {wr(d['side']['T'])}，CT 方 {wr(d['side']['CT'])}，手枪局 {wr(d['pistol'])}，双方都全起 {wr(d['full'])}，自己全起对方没全起 {wr(d['over'])}，自己没全起对方全起 {wr(d['under'])}；拿到首杀的回合 {wr(d['fk'])}，先丢人的回合 {wr(d['fd'])}，领先过两人以上的回合 {wr(d['up'])}"+(f"（没收住的是第 {'、'.join(map(str,d['blown']))} 回合）" if d['blown'] else '')
              +f"；T 方下包后 {wr(d['plant'])}，CT 方被下包后 {wr(d['retake'])}；T 方打 A 点 {wr(d['site']['A'])}，打 B 点 {wr(d['site']['B'])}，没能进点 {wr(d['site']['-'])}；阵亡后被队友补掉 {wr(d['trade'])}；有效闪光 {wr(d['flash'])}，闪到队友 {d['fl_tm']} 人次；道具伤害 {d['ud']}，每次阵亡剩余道具 ${d['unused']}；残局 {wr(d['clutch'])}；倒下最多的点位："+'、'.join(f"{x['side']} 方 {x['pos']} {x['n']} 次（第 {'、'.join(map(str,x['r']))} 回合）" for x in d['spots']))
            for sd in('T','CT'):
                N={}
                for i,p in enumerate(s.P):
                    if p['team']!=q: continue
                    for g in p['util']['list']:
                        if g['type']!='decoy' and m['rounds'][g['r']-1]['eco'][q]['side']==sd: N.setdefault(NZ[g['type']]+'到'+g['zone'],set()).add(g['r'])
                if N: L.append(f"{team.N[q]} {sd} 方常扔的道具（按回合数）："+'，'.join(f"{k} {len(v)} 个回合" for k,v in sorted(N.items(),key=lambda x:-len(x[1]))[:7]))
        if Z['why']: L.append('程序看到的胜负差距：'+''.join(Z['why']))
        for q in(0,1):
            if Z['points'][q]: L.append(f"程序按规则给 {team.N[q]} 挑出的问题（阈值是经验值，可以不同意，但要说明依据）："+'；'.join(f"{x['title']}：{x['text'].rstrip('。')}" for x in Z['points'][q]))
        if Z['turning']: L.append('翻盘回合（胜率是粗略推算）：'+'；'.join(f"第 {x['r']} 回合 {team.N[x['q']]} 最难时 {x['me']} 打 {x['foe']}，胜率约 {x['w']}%，最后赢下" for x in Z['turning']))
        L.append('每个人的数据：')
        for i in s.code:
            p=s.P[i]; a,u,b=p['aim'],p['util'],p['basic']
            L.append(f"{c(i)}：T 方 {p['sides']['T']['basic']['k']}/{p['sides']['T']['basic']['d']}，CT 方 {p['sides']['CT']['basic']['k']}/{p['sides']['CT']['basic']['d']}；交火命中 {pc(a['eng_acc'])}，急停合格 {pc(a['stop_ok'])}，预瞄偏差 {pc(a['cross'],' 度')}（样本 {a['cross_n']}），看到人到开枪 {pc(a['react'],' 毫秒')}（样本 {a['react_n']}），{s.nofire_text(i)}；有效闪光 {u['fl_good']}/{u['flash']}，闪白队友 {u['fl_tm']} 人次，每次阵亡剩余道具 ${u['unused_avg']}；附近队友阵亡 {b['tr_op']} 次、补掉 {b['tr_me']} 次，自己阵亡后被补 {b['traded']} 次、没人补 {b['untraded']} 次；死因 "
              +('，'.join(f"{k} {n} 次" for k,n in p['death_tags'][:3]) or '没有死亡')+'；残局 '+('，'.join(f"R{z['r']} 1v{z['vs']} {'赢' if z['win'] else '输'}" for z in p['clutch']) or '无')+(('；经济 '+'，'.join(f"R{z['r']} {z['flag']}" for z in p['eco_flags'])) if p['eco_flags'] else ''))
        return '\n'.join(L)
    def table(s): return '\n'.join(f"{s.c(i)} {p['basic']['k']}/{p['basic']['d']}/{p['basic']['a']} ADR {p['basic']['adr']} KAST {p['basic']['kast']}% 首杀{p['basic']['ok']} 首死{p['basic']['od']} 闪白敌人{p['util']['fl_en']}" for i in s.code for p in [s.P[i]])
    def head(s):
        a,b=s.m['score'] if s.my==0 else s.m['score'][::-1]
        return f"地图 {s.m['mapzh']}，最终比分 {s.us} {a}:{b} {s.them}，共 {len(s.m['rounds'])} 回合。\n选手代号：\n{s.roster()}\n全场战绩：\n{s.table()}"
    # ------------ 核对 ------------
    def check(s,o,rn=None,facts=''):
        """给每个带 evidence 的结论打上核对结果；给了 facts（发给模型的事实原文）就再核对数字"""
        st=dict(ok=0,weak=0); known={v for v,_ in digits(facts)}; whole={round(v) for v in known}|{int(v) for v in known}
        def numbers(x):
            sure,wrong,done=claims.check(s,x); [x.pop(k,None) for k in('claim_note','exact','loose')]; bad=[]; loose=set()
            for k in CLAIM:
                for t in (x[k] if isinstance(x.get(k),list) else [x.get(k)]):
                    if isinstance(t,dict): t=t.get('text')
                    if not isinstance(t,str): continue
                    for v,w in digits(t,True):
                        if any(claims.same(z,v) for z in sure) or w=='100%': continue
                        elif v in known or (v==int(v) and int(v) in whole): loose.add(w)
                        else: bad.append(w)
            if wrong: x['claim_note']='；'.join(wrong)
            if done: x['exact']=done
            if loose: x['loose']=len(loose)
            x.pop('num_note',None)
            if bad: x['num_note']='、'.join(dict.fromkeys(bad))+' 在给 AI 的资料里没找到，可能是它自己算的或编的'
        def actors(e): 
            x={e.get('a'),e.get('v'),e.get('ass')}; [x.add(p) for p,_ in (e.get('en') or [])+(e.get('tm') or [])]; [x.add(v) for v in e.get('vict') or []]; return x
        def walk(x):
            if isinstance(x,dict):
                if facts: numbers(x)
                if 'evidence' in x:
                    ev=x['evidence'] if isinstance(x['evidence'],list) else [x['evidence']]; good=[]; bad=0
                    for q in ev:
                        z=re.findall(r'R\d+-\d+',str(q)); 
                        for i in z:
                            if i in s.ev and (rn is None or i.startswith(f'R{rn}-')): good.append(i)
                            else: bad+=1
                    txt=str(x.get('text') or x.get('detail') or x.get('what') or ''); good=list(dict.fromkeys(good)); said={s.idx[c] for c in re.findall(r'(?<![A-Za-z])P(?:10|[1-9])(?!\d)',txt) if c in s.idx}
                    if isinstance(x.get('p'),int): said={x['p']}        # 逐人评价：依据里要有被评价的人
                    elif s.me is not None and re.search(r'你(?!们|方|说)',txt): said.add(s.me)
                    seen=set().union(*[actors(s.ev[i])|s.by.get(i,set())|({q for q,_,_ in s.near.get(i,[])} if re.search(r'米|补|离|距|跟上|身边|附近',txt) else set()) for i in good]) if good else set()   # 说站位和补枪时，当时在场的队友也算
                    ghost=[n for n in re.findall(r'第\s*(\d+)\s*回合|(?<![A-Za-z])R(\d+)',txt) if int(n[0] or n[1]) not in s.rn]
                    note='没有给出可核对的事件' if not good else '引用了不存在的事件编号' if bad else '提到了不存在的回合' if ghost else '' if not said or said&seen else '引用的事件里没有你，要看回放确认' if said=={s.me} else '引用的事件里没有提到的选手'
                    x['evidence']=good; x['check']='weak' if note else 'ok'; x['check_note']=note; st[x['check']]+=1
                for k,v in list(x.items()):
                    if k not in('was','nums'): walk(v)
            elif isinstance(x,list): [walk(v) for v in x]
        walk(o); s.doubts(o); return st
    def leftover(s):
        """带着没用的道具阵亡了几次"""
        D=[(d.get('info') or {}).get('util') or {} for d in s.m.get('deaths',[]) if d['v']==s.me]; L=[f"{zh} {n} 次" for zh,k in(('烟','smoke'),('闪','flash'),('手雷','he'),('火','fire')) for n in [sum(bool(u.get(k)) for u in D)] if n]
        return f"你阵亡 {len(D)} 次，其中身上还带着没用的：{'、'.join(L)}" if L else ''
    def mytrades(s):
        """资料里属于你自己的“几次里补掉几次”"""
        if s.whole: return set()
        if not hasattr(s,'_tr'): s._tr={z for l in (s.me_stats()+'\n'+s.duties()).split('\n') if l.startswith(('附近队友','你的职责')) for z in re.findall(r'(\d+) 次[^。；]{0,14}?补掉 (\d+) 次',l)}
        return s._tr
    def doubts(s,o):
        """真实输出里常见的几种说错，程序能判断的就标出来"""
        def one(x):
            T=[t.get('text') if isinstance(t,dict) else t for k in CLAIM for t in (x[k] if isinstance(x.get(k),list) else [x.get(k)])]; txt='。'.join(t for t in T if isinstance(t,str)); N=[]
            if not txt: return
            ids=list(dict.fromkeys((x['evidence'] if isinstance(x.get('evidence'),list) else [])+re.findall(r'R\d+-\d+',txt))); E=[(int(i[1:].split('-')[0]),s.ev[i]) for i in ids if i in s.ev]
            rs={r for r,_ in E}|{int(z) for z in re.findall(r'(?<![A-Za-z])R(\d+)',txt)}
            for r in rs&s.rn:   # 一颗道具炸到几个人，总伤害不能算到一个人头上
                for e in s.m['rounds'][r-1]['ev']:
                    if e['k']=='nade' and len(e.get('vict') or [])>1 and not any(n==e['dmg'] for _,n in e.get('hits') or []) and any(not re.search(r'合计|一共|总共|共|加起来|[两二三四五]人',z) and sum(v==s.me and '你' in z or bool(re.search(r'(?<![A-Za-z])'+s.c(v)+r'(?!\d)',z)) for v in e['vict'])<2 for z in re.findall(r'[^。；]*(?<![\d.$])'+str(e['dmg'])+r' ?点? ?(?:伤害|血)[^。；]*',txt)): N.append(f"{e['dmg']} 伤害是 {len(e['vict'])} 个人加起来的，不是一个人")
            if E and '穿烟' in txt and any(e['k']=='kill' for _,e in E) and not any('穿烟' in (e.get('ex') or []) for _,e in E): N.append('引用的事件里没有穿烟击杀')
            kl=[e for r in rs&s.rn for e in s.m['rounds'][r-1]['ev'] if e['k']=='kill']; PP=r'(?<![A-Za-z])P(?:10|[1-9])(?!\d)'; AND=r'(?:、| ?和 ?)'; KILL=r'(?:击杀|打死|杀掉|收掉|爆头)了? ?'; MID=r'(?:MP\d|(?!P\d)[^，。；：、（你]){0,14}?'; each=lambda t:re.findall(PP,t)
            M=rf'({PP}(?:{AND}{PP}(?! ?(?:在|用|从|把|先|连|补|收|打))(?!(?! ?(?:并|后|又|再|也|随后|接着|然后|之后)){MID}{KILL}))*)'   # 被杀的几个人；“P7、P4 穿烟击杀 P6”里的 P4 是下一句的主语，不算
            for z in re.finditer(rf'({PP}(?:{AND}{PP})*)({MID}){KILL}{M}',txt) if kl else []:   # 谁杀了谁
                A,mid,V=each(z[1]),z[2],each(z[3])
                if re.search(r'(?:被|把|对|向|给|帮) ?$',txt[:z.start()]) or re.search(r'被|没|未|想|要|能|可|去|补|刚|秒|的|和',mid) or not all(c in s.idx for c in A+V): continue
                same=len(A)>1 and len(A)==len(V) and re.search(r'先后|依次|分别',mid)   # “P7、P6 先后击杀 P2、P1”按顺序对应
                for n,b in enumerate(V):
                    K=[A[n]] if same else A
                    if any(e['a']==s.idx[a] and e['v']==s.idx[b] for e in kl for a in K): continue
                    w=next((e for e in kl if e['v']==s.idx[b]),None); N.append(f"{'、'.join(K)} 没有击杀 {b}"+(f"，{b} 是被 {s.c(w['a'])} 击杀的" if w and w['a'] is not None and len({e['a'] for e in kl if e['v']==s.idx[b]})==1 else ''))
            for b in dict.fromkeys([b for L in re.findall(r'穿烟[^，。；、P你]{0,4}'+KILL+M,txt) for b in each(L)]+[b for L in re.findall(r'(?<!击杀)(?<!击杀 )(?<!掉)(?<!掉 )(?<!死)(?<!死 )(?<!了)(?<!了 )'+M+r' ?(?:依次|先后|都|也)?[^，。；、P]{0,14}被[^，。；、]{0,12}穿烟',txt) for b in each(L)]) if kl else []:   # 哪一次是穿烟
                z=[e for e in kl if b in s.idx and e['v']==s.idx[b]]
                if z and not any('穿烟' in (e.get('ex') or []) for e in z): N.append(f'{b} 这次阵亡不是穿烟')
            dt=[abs(a['t']-b['t'])/64 for i,(r,a) in enumerate(E) for q,b in E[i+1:] if r==q]
            if dt:
                for n in re.findall(r'(?<!下包后)(?<!下包后 )(?<!在)(?<!在 )(?<![\d.:])(\d+)\s*秒(?:之后|之前|以后|以前|后|前)',txt):
                    if not any(abs(d-int(n))<=1.5 for d in dt): N.append(f'“{n} 秒”和引用事件的时间差对不上')
            if re.search(r'贪枪|不换位|没换位|没有换位|(?:还|仍|继续)[^，。；]{0,4}(?:留|停|站|待)[^，。；]{0,2}在|原枪位|原地',txt) and (x.get('p',s.me)==s.me) and not s.whole:
                gap=[min(z) for r in {r for r,_ in E} for d in [next((e['t'] for q,e in E if q==r and e['k']=='kill' and e['v']==s.me),None)] if d for z in [[(d-e['t'])/64 for q,e in E if q==r and e['k']=='kill' and e['a']==s.me and e['t']<d]] if z]
                if gap and max(gap)<=2 and not re.search(r'不算贪|来不及换|不能算贪|不是贪',txt): N.append('你击杀后不到 2 秒就阵亡，来不及换位，更可能是站位同时暴露给了两个人')
            for d in s.m.get('deaths',[]):   # 你阵亡时手里和身上的东西，说反了就标出来
                if x.get('p',s.me)!=s.me or d['v']!=s.me or not any(r==d['r'] and e['k']=='kill' and e['v']==s.me for r,e in E): continue
                u=(d.get('info') or {}).get('util') or {}
                for zh,k in(('烟','smoke'),('闪','flash'),('火','fire'),('手雷','he')):
                    if u.get(k) and re.search(r'(?:你|身上|手里|手上)[^，。；]{0,8}没有(?:[^，。；]{0,4}没有)?'+zh+r'(?![^，。；]{0,4}(?:扔|交|用|丢|封|落|出))',txt): N.append(f'你阵亡时身上还有{zh}')
                if '切着刀或道具' in d.get('tags',[]) and re.search(r'(?:主动|强行)?拉(?:枪|出去)|对枪|先开枪',txt) and not re.search(r'切着|拿着(?:刀|C4|手雷|闪|烟|燃烧)|切刀|没拿枪|收枪',txt): N.append('你阵亡时手里不是枪，不是正常对枪')
            if x.get('p',s.me)==s.me:
                for z in re.finditer(r'(?:^|(?<=[。；]))([^。；]*?队友[^。；P]{0,12}?(\d+) 次[^。；P]{0,14}?补掉 ?(\d+) 次)',txt):
                    if not re.search(r'P\d|「',z[1]) and s.mytrades() and (z[2],z[3]) not in s.mytrades(): N.append(f'“{z[2]} 次里补掉 {z[3]} 次”不是你的数字，可能是把队友的写成了你的')
            if s.whole:
                if re.search(r'你|我方|敌方|本队',txt): N.append('整场分析不针对某个人，这里却写了“你”或“我方”，分不清说的是谁')
                for n,q in re.findall(r'第\s*(\d+)\s*回合[^，。；、]{0,4}?([AB]) ?队(?:赢下|赢了|拿下(?!了?[^，。；]{0,5}(?:首杀|杀|人头|人数|优势|包点|点))|获胜|翻盘)',txt):
                    r=next((r for r in s.m['rounds'] if r['n']==int(n)),None)
                    if r and r['winteam']!='AB'.index(q): N.append(f'第 {n} 回合其实是{team.N[r["winteam"]]}赢的'.replace('是A','是 A').replace('是B','是 B'))
                for q,z in re.findall(r'([AB]) ?队(?:的|选手|队员)? ?(P(?:10|[1-9]))(?!\d)',txt):
                    if z in s.idx and s.P[s.idx[z]]['team']!='AB'.index(q): N.append(f'{z} 不是 {q} 队的')
            N+=scene.check(s,x,txt,E,rs)
            if 'pro' not in x and re.search(r'报点|沟通|语音|指挥',txt): N.append('录像里听不到报点和沟通')
            x.pop('fact_note',None)
            if N: x['fact_note']='；'.join(dict.fromkeys(N))
        if isinstance(o,dict): one(o); [s.doubts(v) for k,v in o.items() if k not in('was','nums')]
        elif isinstance(o,list): [s.doubts(v) for v in o]
    def judge(s,v):
        """断案里程序能判断的错：把别人的操作说成你、人数、手枪局、杀敌数、绕后、贴脸、没有依据的标签"""
        if not isinstance(v,dict): return
        B={b['id']:b for b in s.m.get('blunders') or []}; H={h['id']:h for h in s.m.get('highlights') or []}; W={x['p']:x for x in s.m.get('verdict') or []}; R={r['n']:r for r in s.m['rounds']}; num=dict(zip('一二两三四五12345',(1,2,2,3,4,5,1,2,3,4,5)))
        def one(x,keys,owner,rn,ids,N):
            inv=not s.whole and any(s.me in(s.ev[i].get('a'),s.ev[i].get('v'),s.ev[i].get('ass')) or any(s.me==p for p,_ in (s.ev[i].get('en') or [])+(s.ev[i].get('tm') or [])) for i in ids if i in s.ev)
            if owner!=s.me and not inv:
                for k in keys: x[k]=re.sub(r' ?你(?!们) ?',f' {s.c(owner)} ',x.get(k) or '').strip()
            txt='。'.join(x.get(k) or '' for k in keys)
            if '手枪局' in txt and rn in R and '手枪局' not in (R[rn].get('label') or ''): N.append('这回合不是手枪局')
            x.pop('fact_note',None)
            if N: x['fact_note']='；'.join(dict.fromkeys(N))
        for L,keys in((v.get('plays'),('title','roast','right')),(v.get('cleared'),('why',))):
            for x in L or []:
                b=B.get(x.get('b'))
                if not b: continue
                txt='。'.join(x.get(k) or '' for k in keys); N=[]; d=next((d for d in s.m['deaths'] if d['v']==b['p'] and d['r']==b['r'] and d['t']==b['t']),None); i=(d or {}).get('info') or {}
                n=[(num[a],num[c]) for a,c in re.findall(r'(?<![\dRP.:-])([一二两三四五1-5])\s*(?:打|v|V|对)\s*([一二两三四五1-5])(?![\d枪发])',txt)]
                if n and i.get('alive') and not any(sorted(z)==sorted(i['alive']) for z in n): N.append(f"当时是 {i['alive'][0]} 打 {i['alive'][1]}")
                if d and re.search(r'绕后|背后|背身|偷背',txt) and not any('背后' in z for z in d['tags']): N.append('程序没有认出是从背后或侧面被打')
                if '贴脸' in (x.get('why') or '')+(x.get('roast') or '') and (i.get('dist') or 0)>8: N.append(f"当时距离约 {i['dist']} 米，不算贴脸")
                one(x,keys,b['p'],b['r'],[b.get('ev')],N)
        for x in v.get('highlights') or []:
            h=H.get(x.get('h'))
            if not h: continue
            N=[]; w=re.search(r'（([^）]*)）',h['text']); z=re.search(r'各(?:自)?(?:杀|收|拿)了?\s*([一二两三四五1-5])',x.get('text') or '')
            if w and z and num[z[1]]*len(w[1].split('、'))!=len(h['ev']): N.append(f"一共是 {len(h['ev'])} 杀")
            one(x,('title','text'),h['p'],h['r'],h['ev'],N)
        for x in v.get('players') or []:
            w=W.get(x.get('p')); t=(x.get('title') or '')+'。'+(x.get('text') or ''); N=[x['fact_note']] if x.get('fact_note') else []
            if not w: continue
            z=re.search(r'数据刷子|刷数据|混子|演员|内鬼|毒瘤|瘤子',t)
            if z and not any(q in ('背锅位','躺赢','瘤子嫌疑','战绩好配合差') for q in w['roles']): N.append(f'程序没有认定这名选手是“{z[0]}”这一类')
            for sd in('T','CT'):
                for q in ((w.get('pos') or {}).get(sd) or {}).get('duty') or []:
                    g=few(q)
                    if g and re.search(('防守' if sd=='CT' else 'T 方|进攻')+r'[^，。；]{0,6}只',t): N.append(f'这一项只有 {g} 个回合，看不出好坏')
            if N: x['fact_note']='；'.join(dict.fromkeys('；'.join(N).split('；')))
    def foresight(s,o,q):
        """决策讲解：推荐理由、选项评价和做法里，用了出题那一刻还不知道的事就标出来"""
        if not isinstance(o,dict): return
        ops=[x for x in o.get('options') or [] if isinstance(x,dict)]; why='。'.join([str(x) for x in o.get('why') or []]+[str(x.get('text') or '') for x in ops]); allt=why+'。'+str(o.get('how') or ''); N=[]; late=[]
        late+=[i for i in re.findall(r'R\d+-\d+',why) if i in s.ev and s.ev[i]['t']>q['t']]
        if q['planted']:
            late+=[f'下包后 {n} 秒' for n in re.findall(r'(?<!到)下包后 ?(\d+) ?秒',why) if int(n)>round((q['t']-s.plant(q['r']))/64)+1]
        else:
            a,b=q['clock'].split(':') if ':' in q['clock'] else (0,0)
            late+=[f'{x}:{y}' for x,y in re.findall(r'(?<![\d:到])([01]):([0-5]\d)(?!\d)',why) if int(x)*60+int(y)<int(a)*60+int(b) and [int(x),int(y)]!=list(q['score'])]
        if late: N.append(f"推荐理由用了出题之后才发生的事（{'、'.join(dict.fromkeys(late))}）")
        elif re.search(r'像实际|实际(?:上)?你?(?:没|被|在|就|开|挪|死|阵亡)|后来(?!再)|确实[^，。；]{0,4}(?:击杀|杀|打死)',why): N.append('推荐理由用了出题之后才发生的事')
        kn={x['p'] for x in q['now']+q['old']}|{x for k in q['feed'] for x in(k['a'],k['v'])}; my=s.P[s.me]['team']
        un=[c for c in dict.fromkeys(re.findall(r'(?<![A-Za-z0-9])P(?:10|[1-9])(?!\d)',allt)) if c in s.idx and s.P[s.idx[c]]['team']!=my and s.idx[c] not in kn]
        if un: N.append(f"提到了你们当时还没发现的敌人 {'、'.join(un)}")
        low=[x for x in q['mates'] if x['hp']<=35 and any(re.search(re.escape(s.c(x['p']))+r'(?!\d)[^。；]{0,24}(?:补|架)',t) for t in allt.split('。'))]
        if low and not re.search(r'残血|血量|\d+ ?血',allt): N.append('没提到 '+'、'.join(f"{s.c(x['p'])} 当时只剩 {x['hp']} 血" for x in low))
        ago=[x['ago'] for x in q['old']+q['feed']+q.get('smoke_at',[])+q.get('fire_at',[])]   # “7 秒前见过”说的是题面，不是事件之间的时间差
        N=[z for z in (o.pop('fact_note',None) or '').split('；') if z and not((w:=re.match(r'“(\d+) 秒”和引用事件的时间差对不上',z)) and any(abs(int(w[1])-a)<=1 for a in ago))]+N
        if N: o['fact_note']='；'.join(dict.fromkeys(N))
    def plant(s,n): return next((r['plant'] for r in s.m['rounds'] if r['n']==n),None) or 0
    def names(s,o):
        """把 P1 这类代号换回昵称"""
        def f(t): return re.sub(r' ?(?<![A-Za-z0-9])(P(?:10|[1-9]))(?!\d) ?',lambda m:('你' if s.idx[m[1]]==s.me else '「'+s.P[s.idx[m[1]]]['name']+'」') if m[1] in s.idx else m[0],t).replace('你（你）','你').replace('你(你)','你')
        if isinstance(o,str): return f(o)
        if isinstance(o,list): return [s.names(x) for x in o]
        if isinstance(o,dict): return {k:(v if k in('evidence','h','hw') or k=='b' and isinstance(v,str) else s.names(v)) for k,v in o.items()}
        return o

SYS="""你是一名严谨的 CS2 教练，用简体中文给玩家做复盘。你拿到的是程序从录像里提取的事实。
规则：
1. 只能依据给出的事实，不许编造事件、站位、语音沟通或玩家想法。事实不足时直接说看不出来。
2. 数字一律照抄事实里的数字，不要自己估算或重新计算。
3. 每条结论都要在 evidence 里列出支撑它的事件编号（形如 R5-12），编号必须在事实里真实存在，并且和结论说的是同一件事、同一个人。
4. 选手只用代号（P1、P2……）称呼，复盘对象 {me} 称为“你”。
5. 建议要具体到点位、时机、道具或配合，能在下一把直接照做。不要说“提高枪法”“加强沟通”这类空话。
6. 语气直接、不客套，也不贬低人。单纯枪法输了就说输了，不要硬找战术原因。
7. 时间是回合倒计时（1:55 开始往下走），下包后改为“下包后 N 秒”。
8. 只输出 json。
9. 站位表只有人数、没有名字，不能据此说某个人在哪。某个人的位置只能从他自己的击杀、死亡、扔道具里看。
10. 职责、死因、预瞄、反应时间和胜率影响都是程序推算的，会有误差。按职责评价人，不要拿一个位置的标准要求另一个位置；职责依据里的占比不到一半时，只能说“更接近”这个职责。
11. 事实里没写不等于没发生。没有报点、没有沟通、没有架枪这类结论，录像事实证明不了，不要写。
12. 每条建议都要写清什么情况下、在哪个点位、做什么动作。写不清的那条直接删掉，少写不扣分。
13. 人数只看击杀事件末尾的“场上剩”，不要自己数。时间差也不要自己算，需要时直接写两个时刻。
14. 击杀后不到 2 秒就阵亡，是对方补枪快，来不及换位，不能说成“贪枪”“不换位”。这种情况要看开枪前的站位同时暴露给了谁、有没有队友能补。
15. 穿烟、穿墙、闪白只能用在事件里这样标注的那一次。把几次事件归成同一类时，每一次都要符合。
16. 程序归因写了“拿着刀”“拿着闪光弹”这类，说明当时手里不是枪，是什么就写什么，不要写成主动拉枪或对枪。经济那一行是买完时的道具，之后可能捡到或用掉，阵亡时剩什么看死亡归因。
17. 每个人的数字只属于那个人。写“你”的次数时，只用你自己那几行，不要拿队友职责里的数字。
18. 点位只用事实里出现过的名字，不要写自己编的投掷点或缩写。
19. 一颗闪光同时闪到两边时，两边都要写，不能只报坏的一半。说“没能进点”“人数领先”之前，先看这回合的“下包”和“场上剩”。建议某人用某颗道具，要确认他那时身上还有。
分析顺序（像教练看录像那样）：先看局势（人数、经济、时间、包在哪），再看决策（该不该在这时去这个位置、该不该打这一枪），再看配合（有没有人能补、道具有没有到位），最后才是枪法。决策错了就算枪赢了也要指出，决策对了但枪没打过不算决策失误。抓反复出现的问题，不要罗列零碎小错。"""
ROUND_FMT="""分析这一回合，输出 json，格式：
{"summary":"一句话说清这回合怎么赢或怎么输的，40 字内","t_plan":"T 方实际打法，60 字内","ct_plan":"CT 方防守布置和应对，60 字内",
"turning":{"text":"决定胜负的那一下以及为什么","evidence":["R1-2"]},
"good":[{"text":"你做得好的地方","evidence":["R1-2"]}],
"fix":[{"text":"你的问题","better":"当时更好的选择","evidence":["R1-2"]}],
"team":[{"text":"我方配合上的问题或亮点","better":"改法，没有就留空","evidence":["R1-2"]}]}
good、fix、team 各 0 到 2 条，没有就给空数组，不要凑数。"""
MATCH_FMT="""做整场深度复盘，输出 json，格式：
{"headline":"一句话总结这场，30 字内","overall":"整场走势和胜负原因，200 字内",
"problems":[{"title":"你最该改的问题，15 字内","type":"决策、配合、执行、枪法 四选一","detail":"具体表现，引用数字和回合","fix":"对局里怎么改","drill":"怎么练，写明地图或模式、内容和量","goal":"用一句话写下一场的目标","metric":"从「可检验指标」里选一个最能反映这个问题的 key，没有合适的填空","param":"该指标需要参数时照抄列出的参数，否则填空","target":2.0,"evidence":["R1-2","R7-5"]}],
"followup":"如果有「上次布置的作业」，逐条说完成得怎么样、结合这场具体回合说原因，150 字内；没有就填空",
"strengths":[{"text":"你的优势","evidence":["R1-2"]}],
"our_t":{"text":"我方 T 方打法规律、有效和无效的套路","advice":"具体改进","evidence":["R1-2"]},
"our_ct":{"text":"我方 CT 方布防规律和漏洞","advice":"具体改进","evidence":["R1-2"]},
"enemy":[{"text":"对手的习惯（点位、进攻节奏、道具）","counter":"怎么针对","evidence":["R1-2"]}],
"aim":{"text":"结合枪法数据和排名的判断","advice":"改进"},"utility":{"text":"道具使用判断","advice":"改进"},"economy":{"text":"经济判断","advice":"改进"},
"key_rounds":[{"round":7,"text":"为什么关键，写清经过，中途扳回来过也要写","evidence":["R7-3"]}]}
target 必须比当前值更好，而且是一两场内能做到的幅度；3 条 problems 尽量选不同的指标。评价你时先看你的职责：把职责没做到的地方和队友没配合好的地方分清楚。problems 写 1 到 3 条，每条至少引用两个不同回合的事件，凑不够依据就少写；按对胜负的影响从大到小，优先写决策和配合上反复出现的问题，除非枪法确实是最大短板；strengths 1 到 3 条；enemy 1 到 4 条；key_rounds 2 到 4 条。规律类结论至少引用两个不同回合。"""
WHOLE_RULES=(('给玩家做复盘','给一整场比赛做复盘，看的人是教练，两队都要讲'),
 ('4. 选手只用代号（P1、P2……）称呼，复盘对象 {me} 称为“你”。','4. 选手只用代号（P1、P2……）称呼，两队只叫“A 队”“B 队”。这份分析不针对某个人，不要写“你”“我方”“敌方”“本队”。两队一视同仁，不替哪一边说话。'),
 ('17. 每个人的数字只属于那个人。写“你”的次数时，只用你自己那几行，不要拿队友职责里的数字。','17. 每个人的数字只属于那个人，每队的数字只属于那一队，不要张冠李戴。只有一场比赛，只能说“这场”，不能说成这队一贯如此。'))
POS9=('9. 站位表只有人数、没有名字，不能据此说某个人在哪。某个人的位置只能从他自己的击杀、死亡、扔道具里看。',
 '9. 某个人在哪，看“每个人的路线”、击杀事件末尾的“某某的队友”，和他自己的击杀、死亡、扔道具。事件末尾的米数是死者和队友的直线距离，隔着墙也会很近，不代表看得见，也不代表能马上赶到，不能只凭距离就怪队友没补。路线只写了点位，他面朝哪、在想什么、为什么过去，事实里没有，不要写。')
NOTES=('check_note','num_note','claim_note','fact_note'); FIXED=('b','h','p','verdict','type','metric','param','hw','round','level','style','models')+NOTES+('check','exact','loose','was')
def spots(o,path=()):
    """所有没通过核对的对象：[(路径, 对象)]"""
    if isinstance(o,dict):
        if o.get('check')=='weak' or any(o.get(k) for k in NOTES[1:]): yield path,o
        for k,v in o.items():
            if k not in('was','nums','usage'): yield from spots(v,path+(k,))
    elif isinstance(o,list):
        for i,v in enumerate(o): yield from spots(v,path+(i,))
def at(o,path):
    for k in path: o=o[k]
    return o
def own(x):
    """一个对象里可以改写的内容：自己的文字、依据和数字，不含下一层，也不含编号和指标"""
    return {k:v for k,v in x.items() if k not in FIXED and (k in('evidence','nums') or isinstance(v,str) or (isinstance(v,list) and v and all(isinstance(z,str) for z in v)))}
FIX_FMT="""程序拿你上面的回答和录像数据核对，下面这几条没通过。只改这几条，输出 json，格式：
{"fixes":[{"id":"1","new":{和原文一样的字段，写改好的内容}}]}
- 按“问题”里写的去改。数字照抄资料，依据要引用真正支持这句话的事件，说的人要出现在依据的事件里。
- 判断站不住就改成录像支持得了的说法，不要为了保留原来的判断去硬凑依据。原来说得对、只是没写清楚的，补清楚就行。
- 没有列出来的条目不要动，也不要输出。
"""
async def refine(cfg,model,bk,msgs,o,recheck,cl,use,cap=12):
    """核对 o；没通过的让模型改一次。改好的才换上，原文留在 was 里；改完还是不对就保留原文和提醒"""
    raw=copy.deepcopy(o); recheck(o); L=list(spots(o))[:cap]
    if not L: return o
    ask=[]
    for n,(p,x) in enumerate(L,1):
        why='；'.join(x[k] for k in NOTES if x.get(k)); ids=[i for i in dict.fromkeys(re.findall(r'R\d+-\d+',json.dumps(own(at(raw,p)),ensure_ascii=False))) if i in bk.ev][:12]
        ask.append(f"[{n}] 原文：{json.dumps(own(at(raw,p)),ensure_ascii=False)}\n问题：{why}"+(('\n它引用的事件：\n'+'\n'.join('  '+bk.event(bk.ev[i]) for i in ids)) if ids else ''))
    try: r=await ask_json(cfg,model,msgs+[{'role':'assistant','content':json.dumps(raw,ensure_ascii=False)},{'role':'user','content':FIX_FMT+'\n'+'\n'.join(ask)}],cl,use)
    except LLMError: return o   # 改写失败不影响已经有的结果
    new={}
    for f in r.get('fixes') if isinstance(r.get('fixes'),list) else []:
        try: n=int(re.sub(r'\D','',str(f['id'])))
        except (KeyError,ValueError,TypeError): continue
        if not 1<=n<=len(L): continue
        p=L[n-1][0]
        a=own(at(raw,p)); b=f.get('new'); 
        if not isinstance(b,dict): continue
        c={k:v for k,v in b.items() if (k in a or k=='nums') and (isinstance(v,list) if k in('evidence','nums') else type(v) is type(a[k])) and (v or not a.get(k))}
        if any(c.get(k,v)!=v for k,v in a.items() if k not in('evidence','nums')) or c.get('evidence',a.get('evidence'))!=a.get('evidence') or c.get('nums',a.get('nums'))!=a.get('nums'): new[p]={**a,**c}
    if not new: return o
    def put(ps):
        z=copy.deepcopy(raw)
        for p in ps:
            x=at(z,p); x.update(copy.deepcopy(new[p]))
            if 'pro' in x and 'con' in x: x['text']=x['pro']+x['con']
        recheck(z); return z
    z=put(new); good=[p for p in new if at(z,p).get('check')!='weak' and not any(at(z,p).get(k) for k in NOTES[1:])]
    if not good: return o
    z=put(good); 
    for p in good:   # 原文和当时的问题留着，页面上可以点开看
        a,b=own(at(raw,p)),new[p]; at(z,p)['was']=dict(why='；'.join(at(o,p)[k] for k in NOTES if at(o,p).get(k)),**{k:v for k,v in a.items() if k not in('evidence','nums') and b.get(k)!=v})
    return z

TIPS=('title','fix','advice','counter','drill','practice')   # 建议类的文字，只有这些允许在最后一遍里改
SETTLE_FMT="""最后检查一遍上面这份总结里的建议。只找下面几种毛病，没有就输出 {"fixes":[]}：
- 标题说的问题和改法对不上，比如标题说“没人补枪”，改法却是“队友倒下就退”。
- 改法和练法对不上，练的不是要改的那件事。
- 两条建议互相打架，照着一条做就没法照着另一条做。给两队的建议不用互相一致，只看同一队的。
下面是所有带建议的条目。只改有毛病的，不润色，不加新的结论和数字，说的事要有上面的事实支持。输出 json，格式：
{"fixes":[{"id":"1","why":"哪里对不上，30 字内","new":{只写要改的字段，字段名和原来一样}}]}
"""
def tips(o,path=()):
    """所有带建议的对象：[(路径, {字段: 文字})]"""
    if isinstance(o,dict):
        x={k:o[k] for k in TIPS if isinstance(o.get(k),str) and o[k]}
        if set(x)-{'title'}: yield path,x
        for k,v in o.items():
            if k not in('was','nums','usage','hw'): yield from tips(v,path+(k,))
    elif isinstance(o,list):
        for i,v in enumerate(o): yield from tips(v,path+(i,))
async def settle(cfg,model,bk,msgs,o,recheck,cl,use):
    """总结写完再问一次：建议有没有互相矛盾。只换建议文字，事实部分不动；出错就保留原样"""
    L=list(tips(o))
    if len(L)<2: return o
    say=json.dumps({k:v for k,v in o.items() if k!='usage'},ensure_ascii=False,default=str); ask='\n'.join(f"[{n}] {'／'.join(str(k) for k in p)}：{json.dumps(x,ensure_ascii=False)}" for n,(p,x) in enumerate(L,1))
    try: r=await ask_json(cfg,model,msgs+[{'role':'assistant','content':say},{'role':'user','content':SETTLE_FMT+ask}],cl,use)
    except LLMError: return o
    z=copy.deepcopy(o); done=set()
    for f in r.get('fixes') if isinstance(r.get('fixes'),list) else []:
        try: n=int(re.sub(r'\D','',str(f['id']))); why=str(f.get('why') or '').strip()[:120]; new=f.get('new')
        except (KeyError,ValueError,TypeError,AttributeError): continue
        if not 1<=n<=len(L) or n in done or not why or not isinstance(new,dict): continue
        p,a=L[n-1]; c={k:v.strip() for k,v in new.items() if k in a and isinstance(v,str) and v.strip() and v.strip()!=a[k]}
        if not c or any(q not in bk.idx for v in c.values() for q in re.findall(r'(?<![A-Za-z0-9])P\d+',v)): continue
        y=copy.deepcopy(z); x=at(y,p); w=x.get('was') or {}; x.update(c); x['was']={**{k:a[k] for k in c},**{k:v for k,v in w.items() if k!='why'},'why':'；'.join(filter(None,[w.get('why'),'建议前后对不上：'+why]))}
        recheck(y)
        if len(list(spots(y)))<=len(list(spots(z))): z=y; done.add(n)   # 改完反而多出对不上的，就不要这一条
    return z

def sysmsg(bk):
    S=SYS.replace(*POS9) if bk.rd else SYS
    if not bk.whole: return S.replace('{me}',bk.c(bk.me))
    t=S
    for a,b in WHOLE_RULES: t=t.replace(a,b)
    return t
WROUND_FMT="""站在中立教练的角度分析这一回合，输出 json，格式：
{"summary":"一句话说清这回合谁赢、怎么赢的，40 字内","t_plan":"T 方实际打法，60 字内","ct_plan":"CT 方防守布置和应对，60 字内",
"turning":{"text":"决定胜负的那一下以及为什么","evidence":["R1-2"]},
"a":[{"text":"A 队这回合的问题或亮点","better":"问题写当时更好的选择，亮点留空","evidence":["R1-2"]}],
"b":[{"text":"B 队这回合的问题或亮点","better":"同上","evidence":["R1-2"]}]}
a、b 各 0 到 2 条，没有就给空数组，不要凑数。输的一方优先讲问题，赢的一方有明显漏洞也要讲。"""
WMATCH_FMT="""像专业教练开赛后会那样，做整场两队复盘，输出 json，格式：
{"headline":"一句话总结这场，30 字内","overall":"整场走势和胜负原因，250 字内：上下半场各发生了什么，赢的一队靠什么，输的一队输在哪",
"phases":[{"text":"一段走势：哪几个回合拉开或追回比分，靠的是什么","evidence":["R1-2","R3-5"]}],
"a":{"t":{"text":"A 队 T 方打法规律、有效和无效的套路","advice":"具体改进","evidence":["R1-2"]},
 "ct":{"text":"A 队 CT 方布防规律和漏洞","advice":"具体改进","evidence":["R1-2"]},
 "problems":[{"title":"A 队最该改的团队问题，15 字内","type":"决策、配合、执行、道具、经济、枪法 六选一","detail":"具体表现，引用数字和回合，点名是哪几个人","fix":"对局里怎么改，谁来做","drill":"队伍怎么练，写明地图、人数、内容和次数","evidence":["R1-2","R7-5"]}],
 "strengths":[{"text":"A 队做得好、应该保留的","evidence":["R1-2"]}],
 "practice":"A 队下一场前先练的一件事，60 字内"},
"b":{"t":{},"ct":{},"problems":[],"strengths":[],"practice":"和 a 的格式一样，写 B 队"},
"economy":{"text":"两队的经济决策：哪次起枪、省钱影响了后面的回合","advice":"改进","evidence":["R1-2"]},
"utility":{"text":"两队的道具：哪些起了作用，哪些白扔或带着死","advice":"改进","evidence":["R1-2"]},
"key_rounds":[{"round":7,"text":"为什么关键，写清经过，中途扳回来过也要写","evidence":["R7-3"]}]}
phases 写 2 到 4 段；每队 problems 1 到 3 条，每条至少引用两个不同回合的事件，凑不够依据就少写，按对胜负的影响从大到小；每队 strengths 1 到 2 条；key_rounds 2 到 5 条。规律类结论至少引用两个不同回合。赢的一队也有问题，照样要写。不要把枪法差距说成战术问题，也不要反过来。"""
def verdict_fmt(bk):
    if not bk.whole: return VERDICT_FMT
    t=VERDICT_FMT
    for a,b in(('- 我方每个人都要写进 players；对方只写特别突出或特别差的，最多 2 人。','- 两队 10 个人都要写进 players，标准一样，不偏向哪一边。'),('- “你”只指复盘对象。点评别人的操作和高光时用他的代号，不要对着他说“你”。','- 点评操作和高光时用代号，不要出现“你”。'),('最多 8 条','最多 10 条，两队都要看'),('"views":[{"p":"P4","verdict":"站得住、部分站得住、站不住、录像里看不出来 四选一","for":"支持玩家看法的录像依据","against":"和玩家看法相反的录像依据","evidence":["R1-2"]}],\n','')): 
        assert a in t; t=t.replace(a,b)
    return '\n'.join(l for l in t.split('\n') if not l.startswith('- 如果有“玩家自己的看法”'))

STYLE={'roast':'语气：毒舌解说风，可以玩梗、夸张、阴阳怪气，让人看了想笑。只吐槽操作本身，不骂人，不说脏话，不攻击智商、家人、性别、地域或人格。',
 'serious':'语气：正经教练，直接、客观、不挖苦。'}
VERDICT_FMT="""根据上面的事实，评一评这场每个人的功过，以及哪些操作真的下饭。输出 json，格式：
{"headline":"一句话概括这场的功过，30 字内",
"players":[{"p":"P1","title":"2 到 6 字的称号","text":"个人输出和团队贡献合起来的评价，70 字内，要引用具体数据或回合","evidence":["R1-2"]}],
"views":[{"p":"P4","verdict":"站得住、部分站得住、站不住、录像里看不出来 四选一","for":"支持玩家看法的录像依据","against":"和玩家看法相反的录像依据","evidence":["R1-2"]}],
"plays":[{"b":"B3","level":4,"title":"8 字内的标题","roast":"点评这次操作，60 字内","right":"当时正确的做法，具体到动作"}],
"cleared":[{"b":"B5","why":"为什么情有可原，30 字内"}],
"highlights":[{"h":"H2","title":"8 字内的标题","text":"这波好在哪，50 字内"}]}
要求：
- 不能只看战绩。击杀多不等于有贡献：要看他有没有补枪、是不是看着队友死、闪光帮了谁、有没有顶在前面、发枪还是要枪、击杀是不是打在已经输掉的回合。击杀少也不等于差：先顶上去被打、给队友发枪、扔道具都算贡献。
- “程序判定”里的标签是按固定规则算的，可以不同意，但要在 text 里说明依据。先看每个人的职责再评价：突破位看有没有打开局面，他死了没人补是跟进的人的问题；潜伏位、狙击位天然离队友远、补枪少，别直接当成卖队友；守点的看有没有拖住或换掉人。职责是程序按实际走位认的，不一定是他们自己商量的。
- 差距不大就说差距不大，不要硬选背锅的人。
- 我方每个人都要写进 players；对方只写特别突出或特别差的，最多 2 人。
- 如果有“玩家自己的看法”，每一条都要在 views 里回应，拿录像里的事实去对照。不要迎合：依据不够就直说站不住或看不出来，正反两面都要写。没有就给空数组。玩家补充的场外情况（报点、态度等）只能当作背景，要写明“你说的”，不能当成录像事实。
- 逐条审查下饭候选：结合前后事件判断。被夹击、被闪白、刚打完一波正常换弹、残局无奈之举等，放进 cleared；真正不该犯的放进 plays，最多 8 条，按离谱程度从高到低，level 是 1 到 5 的下饭指数。不要为了凑数把正常失误说成下饭。
- 候选里说“看着敌人不开枪”是程序按视线推算的，可能只是露了一点身位，要谨慎。
- highlights 选 2 到 5 条。b 和 h 的编号必须来自候选列表。
- “你”只指复盘对象。点评别人的操作和高光时用他的代号，不要对着他说“你”。
- 标签写“无”的人，不要自己给他起“数据刷子”“混子”这类带定性的名字。
- 只有一两个回合的数据不能用来说谁防得好不好。几打几用候选里写的阵亡前人数。只有程序归因写了背后或侧面，才能说绕后。"""
VIEWTAG={'carry':'带飞','try':'尽力了','tumor':'瘤子（战绩好看但拖累团队）','blame':'背锅','ok':'没什么问题'}
OP_FMT="""只分析 {who} 在这个时刻前后的这次操作，输出 json，格式：
{"what":"客观还原这几秒发生了什么，80 字内","verdict":"神仙操作、好操作、正常、小失误、大失误、下饭 六选一",
"key":"一句话点出成败关键，40 字内","why":["具体原因，引用上面的数据，每条 50 字内，2 到 4 条"],
"better":[{"text":"更好的选择，具体到走位、准星、道具或时机","gain":"这样做能避免或得到什么"}],
"unknown":"录像里看不出来、可能影响结论的因素，没有就留空","evidence":["R1-2"]}
better 给 1 到 3 条；如果操作本身很好，better 可以是空数组。纯粹枪法对拼输了就直说。"""
def fill(bk,t): return re.sub(r'\{(\d+)\}',lambda m:bk.c(int(m[1])),t)

def few(d):
    """职责依据里的回合数太少（不超过 2 个），返回回合数"""
    z=re.search(r'(\d+) 个回合',d['t']); return int(z[1]) if z and int(z[1])<=2 else 0
def pos_text(bk,v):
    x=[]
    for sd in('T','CT'):
        q=(v.get('pos') or {}).get(sd) or {}
        if q.get('role'): x.append(f"{sd} 方是{q['role']}（{q['why']}）"+(''.join('；'+d['t']+('（回合太少，不能据此评价好坏）' if few(d) else {True:'，达标',False:'，没做到'}.get(d['ok'],'')) for d in q['duty'])))
    return '；'.join(x) or '回合太少，认不出职责'
def encode(bk,t):
    for i in sorted(bk.code,key=lambda i:-len(bk.P[i]['name'])):
        if len(bk.P[i]['name'])>=2: t=t.replace(bk.P[i]['name'],bk.c(i))
    return t
def views_text(bk,vw):
    L=[]
    for sid,v in (vw.get('players') or {}).items():
        i=next((i for i,p in enumerate(bk.P) if p['id']==sid),None)
        if i is not None and (v.get('tag') or v.get('note')): L.append(f"- {bk.c(i)}：玩家认为是「{VIEWTAG.get(v.get('tag'),'没选')}」"+(f"，理由：{encode(bk,v['note'])}" if v.get('note') else ''))
    if vw.get('note'): L.append('- 玩家补充的情况：'+encode(bk,vw['note']))
    return '\n# 玩家自己的看法（主观，录像未必支持）\n'+'\n'.join(L) if L else ''
def verdict_text(bk,vw=None):
    m=bk.m; P=m['players']; L=[bk.head(),'\n# 程序判定（胜率影响：每次击杀、死亡让所在回合胜率涨跌的总和，+1 约等于多赢 1 个回合）']
    for v in sorted(m['verdict'],key=lambda v:(v['team']!=bk.my,v['rank'])):
        p=P[v['p']]; b,u,a=p['basic'],p['util'],p['aim']
        pt='；'.join('%s %+.2f'%(c['t'],c['v']) for c in v['parts']) or '各项都接近队内平均'; dt='、'.join('%s×%d'%(k,n) for k,n in p['death_tags'][:3])
        L.append(f"{bk.c(v['p'])}（{bk.us if v['team']==bk.my else bk.them}综合第 {v['rank']}）标签：{'、'.join(v['roles']) or '无'}；和同队平均比，个人输出 {v['out']:+.2f}，团队贡献 {v['tm']:+.2f}（{pt}）；职责：{pos_text(bk,v)}；接敌靠前程度 {v['tp']['front']}；T 方离最近队友超过 25 米的时间占 {v['tp']['alone']}%；胜率影响 {v['swing']:+.2f}；{b['k']}/{b['d']}/{b['a']} ADR {b['adr']} KAST {b['kast']}%；首杀 {b['ok']} 首死 {b['od']}；补枪 {b['tr_me']}/{b['tr_op']}；有效闪光 {u['fl_good']}/{u['flash']}，闪白队友 {u['fl_tm']} 人次；每次死亡剩余道具 ${u['unused_avg']}；急停合格 {a['stop_ok']}%；主要死因 {dt}；残局 {'、'.join('R%d 1v%d %s'%(c['r'],c['vs'],'赢' if c['win'] else '输') for c in p['clutch']) or '无'}")
    L.append('\n# 每回合'); sw={}
    for r,p,v in m['rswing']: sw.setdefault(r,[]).append((v,p))
    for r in m['rounds']:
        x=sorted(sw.get(r['n'],[])); bk.load(r); L.append((f"R{r['n']} {bk.res(r)}（{r['reason']}），{bk.us} {bk.side(r)}；{r['label']}；胜率影响最大 {bk.c(x[-1][1])} {x[-1][0]:+.2f}，最小 {bk.c(x[0][1])} {x[0][0]:+.2f}" if x else f"R{r['n']} {bk.res(r)}")+('；'+bk.wiped_text(r) if r.get('wiped') else ''))
    def ctx(r,t,a=512,b=320): return '\n'.join('    '+bk.event(e) for e in m['rounds'][r-1]['ev'] if t-a<=e['t']<=t+b and (e['k']!='nade' or e['en'] or e['tm'] or e['dmg'] or e['tdmg']))[:1800]
    mine=sorted([b for b in m['blunders'] if P[b['p']]['team']==bk.my],key=lambda b:-b['sev'])[:13 if bk.whole else 18]; en=sorted([b for b in m['blunders'] if P[b['p']]['team']!=bk.my],key=lambda b:-b['sev'])[:13 if bk.whole else 7]
    L.append('\n# 下饭候选（程序按规则挑的，可能冤枉人）')
    def alive(b):
        d=next((d for d in m['deaths'] if d['v']==b['p'] and d['r']==b['r'] and d['t']==b['t']),None); i=(d or {}).get('info') or {}
        return f"。阵亡前他那边 {i['alive'][0]} 人对 {i['alive'][1]} 人"+(f"，被打时距离 {i['dist']} 米" if i.get('dist') else '')+f"，程序归因：{bk.tags(d)}" if i.get('alive') else ''
    def guns(h):
        W={}
        for i in h['ev']:
            e=bk.ev.get(i) or {}; e.get('w') and W.update({e['w']:W.get(e['w'],0)+1})
        return '（'+'、'.join(f'{w} {n} 个' for w,n in W.items())+'）' if W else ''
    for b in sorted(mine+en,key=lambda b:b['t']): L.append(f"[{b['id']}] R{b['r']} {b['clock']} {bk.c(b['p'])}（{bk.us if P[b['p']]['team']==bk.my else bk.them}）{b['kind']}：{fill(bk,b['text'])}{alive(b)}\n  前后事件：\n{ctx(b['r'],b['t'])}")
    L.append(f"\n# {'各队' if bk.whole else '我方'}队员“队友死在 15 米内，没人补，自己也没动作”的时刻（可能是在看别的方向，也可能是卖队友）")
    for v in m['verdict']:
        if (bk.whole or v['team']==bk.my) and v['tp']['bait']: L.append(f"{bk.c(v['p'])}（{len(v['tp']['bait'])}/{v['tp']['bait_n']} 次）："+'；'.join(f"[{x['ev']}] {x['clock']} {bk.c(x['dead'])} 在 {x['dist']} 米外被 {bk.c(x['k'])} 击杀" for x in v['tp']['bait'][:8]))
    L.append(views_text(bk,vw or {}))
    L.append('\n# 高光候选')
    for h in m['highlights']: L.append(f"[{h['id']}] R{h['r']} {bk.c(h['p'])}（{bk.us if P[h['p']]['team']==bk.my else bk.them}）{h['text']}{guns(h)}，这回合胜率影响 {h['val']:+.2f}，事件 {'、'.join(h['ev'])}")
    return '\n'.join(L)
async def run_verdict(cfg,m,me,store,save,prog,vw=None,rd=None):
    bk=Book(m,me,cfg.get('anon',True),rd); use=store.setdefault('usage',{}); prog(15,'整理证据'); s=sysmsg(bk).replace('6. 语气直接、不客套，也不贬低人。','6. '+STYLE.get(cfg.get('style'),STYLE['roast']))
    async with httpx.AsyncClient(timeout=httpx.Timeout(600,connect=20)) as cl:
        prog(30,'AI 正在断案'); msgs=[{'role':'system','content':s},{'role':'user','content':verdict_text(bk,vw)+'\n\n'+verdict_fmt(bk)+claims.rule(bk.whole)}]; o=await ask_json(cfg,cfg['model_match'],msgs,cl,use)
    B={b['id']:b for b in m['blunders']}; H={h['id']:h for h in m['highlights']}; R={v['p']:v for v in m['verdict']}; li=lambda k:[x for x in (o.get(k) or []) if isinstance(x,dict)]
    seen=set(); pl=[]
    for x in li('plays'):
        b=str(x.get('b'))
        if b in B and b not in seen:
            seen.add(b)
            try: lv=min(5,max(1,int(x.get('level') or 3)))
            except Exception: lv=3
            pl.append(dict(b=b,level=lv,title=str(x.get('title','')),roast=str(x.get('roast','')),right=str(x.get('right',''))))
    ev=lambda x:x.get('evidence') if isinstance(x.get('evidence'),list) else []; nu=lambda x:x.get('nums') if isinstance(x.get('nums'),list) else []; pid=lambda x:bk.idx.get(str(x.get('p','')).strip())
    vids={i for i,p in enumerate(bk.P) if ((vw or {}).get('players') or {}).get(p['id'])}
    out=dict(headline=str(o.get('headline','')),
      players=[dict(p=pid(x),title=str(x.get('title','')),text=str(x.get('text','')),evidence=ev(x),nums=nu(x)) for x in li('players') if pid(x) is not None],
      views=[dict(p=pid(x),verdict=next((q for q in('部分站得住','站不住','站得住') if q in str(x.get('verdict'))),'录像里看不出来'),pro=str(x.get('for','')),con=str(x.get('against','')),text=str(x.get('for',''))+str(x.get('against','')),evidence=ev(x),nums=nu(x)) for x in li('views') if pid(x) in vids],
      plays=sorted(pl,key=lambda x:-x['level']),cleared=[dict(b=str(x['b']),why=str(x.get('why',''))) for x in li('cleared') if x.get('b') in B and x['b'] not in seen],
      highlights=[dict(h=str(x['h']),title=str(x.get('title','')),text=str(x.get('text',''))) for x in li('highlights') if x.get('h') in H],style=cfg.get('style'))
    facts=verdict_text(bk); prog(80,'核对数字和依据，有出入的让 AI 改一次')
    def recheck(z): bk.check(z,facts=facts); bk.judge(z)
    async with httpx.AsyncClient(timeout=httpx.Timeout(600,connect=20)) as cl: store['verdict']=await refine(cfg,cfg['model_match'],bk,msgs,out,recheck,cl,use)
    save()

def moment(bk,rep,t,p):
    """把某一刻前后几秒整理成文字：站位、血量、武器、夹角、谁看见谁、开枪命中"""
    m=bk.m; r=m['rounds'][rep['n']-1]; F=rep['fr']; st=rep['step']; c=bk.c
    ix=lambda tk:max(0,min(len(F[p]['x'])-1,(tk-rep['t0'])//st)); rel=lambda tk:f"{(tk-t)/64:+.1f}秒"
    def pos(q,i): return F[q]['x'][i],F[q]['y'][i],F[q]['z'][i]
    team=lambda q:m['players'][q]['team']; L=[]
    L.append(f"分析时刻：第 {r['n']} 回合，记作 0 秒；{c(p)} 是{bk.side(r) if team(p)==bk.my else bk.side(r,False)} 方。下面的时间都相对这一刻。")
    for d in range(-6,4):
        tk=t+d*64
        if tk<rep['t0'] or tk>rep['t1']: continue
        i=ix(tk); j=max(0,i-2); a=pos(p,i); alive=[q for q in range(len(F)) if F[q] and F[q]['h'][i]>0]; b=pos(p,j); sp=((a[0]-b[0])**2+(a[1]-b[1])**2)**.5/max(1,(i-j)*st/64)
        me='已阵亡' if p not in alive else f"{F[p]['h'][i]} 血，在{rep['places'][rep['place'][p][i//4]]}，手持{rep['weapons'][F[p]['w'][i]] or '无'}，身上道具 闪{F[p]['u'][i]//1000%10}烟{F[p]['u'][i]//100%10}雷{F[p]['u'][i]//10%10}火{F[p]['u'][i]%10}，移动速度约 {sp:.0f}"+('，被闪白' if F[p]['f'][i]&1 else '')+('，开镜' if F[p]['f'][i]&2 else '')
        o=[]
        for q in alive:
            if q==p: continue
            z=pos(q,i); dx,dy=z[0]-a[0],z[1]-a[1]; ds=(dx*dx+dy*dy+(z[2]-a[2])**2)**.5*.01905; an=abs((math.degrees(math.atan2(dy,dx))-F[p]['a'][i]+180)%360-180)
            o.append((ds,f"{'队友' if team(q)==team(p) else '敌人'} {c(q)} {F[q]['h'][i]}血 {rep['places'][rep['place'][q][i//4]]} {rep['weapons'][F[q]['w'][i]]} 距 {ds:.0f} 米"+(f" 偏离准星 {an:.0f}°" if team(q)!=team(p) and p in alive else '')))
        L.append(f"[{d:+d}秒] {c(p)}：{me}。"+'；'.join(x for _,x in sorted(o)[:7]))
    see=[(a,b,t0,t1,g) for a,b,t0,t1,g in rep.get('see',[]) if p in(a,b) and t1>=t-400 and t0<=t+200]
    L.append('视线（按地图模型推算，烟雾边缘可能有误差）：'+('；'.join(f"{c(a)} 从 {rel(t0)} 到 {rel(t1)} 能看到 {c(b)}，刚看到时准星偏 {g}°" for a,b,t0,t1,g in see) or '这几秒没有和敌人互相看见'))
    bs=[]
    for x in rep['shots']:
        if not(t-400<=x[0]<=t+200) or (x[1]!=p and x[5]!=p): continue
        if bs and bs[-1]['p']==x[1] and x[0]-bs[-1]['e']<=20: b=bs[-1]
        else: b=dict(p=x[1],s=x[0],e=x[0],n=0,h=0,still=x[4],spd=x[3],w=x[6]); bs.append(b)
        b['e']=x[0]; b['n']+=1; b['h']+=x[2]
    L.append('开枪：'+('；'.join(f"{rel(b['s'])} {c(b['p'])} 用 {b['w']} 开 {b['n']} 枪中 {b['h']} 枪，第一枪{'已停稳' if b['still'] else '还在移动'}（速度 {b['spd']}）" for b in bs) or '没有'))
    L.append('事件：'); L+=[bk.event(e) for e in r['ev'] if t-700<=e['t']<=t+400]
    for d in m['deaths']:
        if d['r']==r['n'] and d['v']==p and abs(d['t']-t)<=260: L.append(f"程序对这次死亡的归因：{bk.tags(d)}"+bk.notes(d))
    return '\n'.join(L)
async def run_op(cfg,m,me,store,rep,t,p):
    bk=Book(m,me,cfg.get('anon',True)); use=store.setdefault('usage',{}); r=m['rounds'][rep['n']-1]; s=sysmsg(bk).replace('6. 语气直接、不客套，也不贬低人。','6. '+STYLE.get(cfg.get('style'),STYLE['roast']))
    head=bk.round(r).split('存活队员站位')[0]+bk.duties(bk.side(r)); facts=f"{head}\n{moment(bk,rep,t,p)}"
    async with httpx.AsyncClient(timeout=httpx.Timeout(300,connect=20)) as cl:
        msgs=[{'role':'system','content':s},{'role':'user','content':f"地图 {m['mapzh']}\n{bk.roster()}\n{facts}\n\n"+OP_FMT.replace('{who}',bk.c(p))+claims.rule(bk.whole,r['n'])}]; o=await ask_json(cfg,cfg['model_round'],msgs,cl,use)
        o=await refine(cfg,cfg['model_round'],bk,msgs,o,lambda z:bk.check(z,r['n'],facts),cl,use)
    v=str(o.get('verdict','正常')); o['verdict']=next((x for x in('神仙操作','好操作','小失误','大失误','下饭','正常') if x in v),'正常'); o.update(p=p,r=r['n'],t=t); return o

async def run_match(cfg,m,me,store,save,prog,hw='',rd=None):
    """store: 已有结果，可续跑"""
    bk=Book(m,me,cfg.get('anon',True),rd); use=store.setdefault('usage',{}); R=store.setdefault('rounds',{}); sem=asyncio.Semaphore(4); done=[len(R)]; n=len(m['rounds']); fails=[]
    async with httpx.AsyncClient(timeout=httpx.Timeout(600,connect=20)) as cl:
        async def one(r):
            async with sem:
                facts=bk.head()+'\n\n'+bk.duties(bk.side(r))+bk.round(r)
                msgs=[{'role':'system','content':sysmsg(bk)},{'role':'user','content':facts+'\n\n'+(WROUND_FMT if bk.whole else ROUND_FMT)+claims.rule(bk.whole,r['n'])}]; o=await ask_json(cfg,cfg['model_round'],msgs,cl,use)
                o=await refine(cfg,cfg['model_round'],bk,msgs,o,lambda z:bk.check(z,r['n'],facts),cl,use); R[str(r['n'])]=o; done[0]+=1; save(); prog(int(85*done[0]/n),f'分析回合 {done[0]}/{n}')
        todo=[r for r in m['rounds'] if str(r['n']) not in R]
        if todo:   # 先跑一个，密钥或余额有问题能立刻报出来
            prog(int(85*done[0]/n),f'分析回合 {done[0]}/{n}'); await one(todo[0])
            res=await asyncio.gather(*[one(r) for r in todo[1:]],return_exceptions=True); fails=[x for x in res if isinstance(x,Exception)]
            if len(fails)>max(2,n//4): raise fails[0]
        prog(88,'整场战术总结（这一步最久）')
        facts=bk.head()+f"\n\n# {'两队' if bk.whole else '你'}的数据\n"+bk.me_stats()+'\n'+bk.duties()+'\n# 每回合事实\n'+'\n\n'.join(bk.round(r) for r in m['rounds'])
        goals='' if bk.whole else '\n\n# 可检验指标（次数类已折算成每 24 回合）\n'+'\n'.join(f"{x['k']}{'｜参数 '+x['p'] if x['p'] else ''}：{x['label']}，当前 {x['v']}{x['u']}，{'越低越好' if x['low'] else '越高越好'}" for x in MT.options(m,me))+(('\n\n# 上次布置的作业\n'+hw) if hw else '')
        txt=facts+'\n\n# 每回合初步分析（可能有错，以事实为准）\n'+'\n'.join(f"第{k}回合：{v.get('summary','')}"+''.join(f"｜问题：{f.get('text','')}" for k2 in('fix','a','b') for f in (v.get(k2) if isinstance(v.get(k2),list) else []) if isinstance(f,dict) and (k2=='fix' or f.get('better'))) for k,v in sorted(R.items(),key=lambda z:int(z[0])))+goals+'\n\n'+(WMATCH_FMT if bk.whole else MATCH_FMT)+claims.rule(bk.whole)
        msgs=[{'role':'system','content':sysmsg(bk)},{'role':'user','content':txt}]; o=await ask_json(cfg,cfg['model_match'],msgs,cl,use)
        for x in (o.get('problems') or []) if not bk.whole else []:
            if isinstance(x,dict): x['hw']=MT.clean(m,me,str(x.get('metric') or ''),str(x.get('param') or ''),x.get('target'))
        def recheck(o):
            bk.check(o,facts=facts+goals)
            for x in (o.get('problems') or [])+[x for k in 'ab' if isinstance(o.get(k),dict) for x in (o[k].get('problems') if isinstance(o[k].get('problems'),list) else [])]:
                if isinstance(x,dict) and x.get('check')=='ok' and len({i.split('-')[0] for i in x['evidence']})<2: x.update(check='weak',check_note='只有一个回合的例子，还说不上反复出现')
        prog(95,'核对数字和依据，有出入的让 AI 改一次'); o=await refine(cfg,cfg['model_match'],bk,msgs,o,recheck,cl,use)
        prog(97,'查一遍建议有没有互相矛盾'); o=await settle(cfg,cfg['model_match'],bk,msgs,o,recheck,cl,use)
        store['match']=o; store['failed']=len(fails); store['at']=time.time(); store['models']=[cfg['model_round'],cfg['model_match']]; save()

def ghosts(bk,o):
    """旧版本把 ADR109 当成第 109 回合，误标“提到了不存在的回合”。显示时改回来"""
    if isinstance(o,dict):
        if o.get('check_note')=='提到了不存在的回合':
            t=str(o.get('text') or o.get('detail') or o.get('what') or '')
            if not any(int(a or b) not in bk.rn for a,b in re.findall(r'第\s*(\d+)\s*回合|(?<![A-Za-z])R(\d+)',t)): o.update(check='ok',check_note='')
        [ghosts(bk,v) for k,v in o.items() if k not in('was','nums')]
    elif isinstance(o,list): [ghosts(bk,v) for v in o]
def present(m,me,store,anon=True):
    bk=Book(m,me,anon); store=json.loads(json.dumps(store)); [bk.doubts(store.get(k)) for k in('rounds','match','verdict','ops')]; bk.judge(store.get('verdict')); ghosts(bk,store); st=dict(ok=0,weak=0,num=0,exact=0,loose=0,fixed=0)
    def cnt(x):
        if isinstance(x,dict):
            st['num']+=bool(x.get('num_note') or x.get('fact_note') or x.get('claim_note')); st['exact']+=x.get('exact') or 0; st['loose']+=x.get('loose') or 0; st['fixed']+=bool(x.get('was'))
            if x.get('check') in st: st[x['check']]+=1
            [cnt(v) for k,v in x.items() if k not in('was','nums')]
        elif isinstance(x,list): [cnt(v) for v in x]
    cnt(store.get('rounds')); cnt(store.get('match'))
    return dict(verdict=bk.names(store.get('verdict')) if store.get('verdict') else None,ops=bk.names(store.get('ops') or {}),rounds=bk.names(store.get('rounds') or {}),match=bk.names(store.get('match')) if store.get('match') else None,usage=store.get('usage'),checks=st,failed=store.get('failed',0),models=store.get('models'))

async def chat(cfg,m,me,store,hist,q,use,rd=None):
    bk=Book(m,me,cfg.get('anon',True),rd)
    s=sysmsg(bk).replace('8. 只输出 json。','8. 用简洁的中文直接回答，可以用短列表。在句子里引用事件编号，写成 [R5-12] 这样。不要输出 json。')
    ctx=bk.head()+f"\n\n# {'两队' if bk.whole else '你'}的数据\n"+bk.me_stats()+'\n'+bk.duties()+'\n# 每回合事实\n'+'\n\n'.join(bk.round(r) for r in m['rounds'])
    enc=encode(bk,q)
    msgs=[{'role':'system','content':s},{'role':'user','content':ctx+'\n\n以上是这场对局的全部事实，读完回复“好”。'},{'role':'assistant','content':'好'}]+[dict(role=h['role'],content=h['raw']) for h in hist[-12:]]+[{'role':'user','content':enc}]
    full=''
    async with httpx.AsyncClient(timeout=httpx.Timeout(600,connect=20)) as cl:
        try:
            async with cl.stream('POST',url(cfg),headers={'Authorization':'Bearer '+cfg['api_key']},json=body(cfg,cfg['model_match'],msgs,False,True)) as r:
                if r.status_code!=200: raise LLMError(explain(r.status_code,(await r.aread()).decode('utf-8','replace')))
                think=False
                async for ln in r.aiter_lines():
                    if not ln.startswith('data:'): continue
                    d=ln[5:].strip()
                    if d=='[DONE]': break
                    try: j=json.loads(d)
                    except Exception: continue
                    if j.get('usage'): add(use,cfg['model_match'],j['usage'])
                    if not j.get('choices'): continue
                    dl=j['choices'][0].get('delta') or {}
                    if dl.get('content'): full+=dl['content']; yield dict(text=bk.names(full))
                    elif dl.get('reasoning_content') and not think: think=True; yield dict(think=True)
        except httpx.HTTPError: raise LLMError(NET)
    ids=set(re.findall(r'R\d+-\d+',full)); bad=[i for i in ids if i not in bk.ev]
    yield dict(done=True,raw=full,rawq=enc,text=bk.names(full),bad=bad)

DECIDE_FMT="""上面是一道决策题。评价每个选项，输出 json，格式：
{"best":"最推荐的选项 key；几个都说得通就填 any","why":["推荐的理由，每条 60 字内，1 到 3 条"],
"options":[{"k":"选项 key","verdict":"合理、有风险、不合理 三选一","text":"为什么，50 字内"}],
"yours":"点评玩家的回答，60 字内；他自己写了想法就针对想法说","how":"按推荐的打法，接下来 5 秒具体怎么做，写明点位和动作，80 字内",
"unknown":"当时不可能知道、但影响结果的信息，没有就填空。上面已经给出的不要写进来，比如离爆炸还有几秒、队友手里拿着什么","evidence":["R1-2"]}
why、options、how 只能用“当时知道的”。不能提当时没见过的敌人，不能写出题之后的时间和击杀，也不能因为后来结果好或不好就倒推对错。先只看“当时知道的”把这三项写完，再看后面两段。
“玩家当时不知道的”和“后来发生的”只能写进 yours 和 unknown。
- 说队友能补枪、能架枪之前，先看他多少血、离你多远、手里拿着什么。残血的队友要写明，不能当成可靠的补枪。
- 判断对方想打哪边时，只算对方扔的烟和火，我方扔的不算。
- 说交道具之前，先看烟和火已经落在哪、快没了没有。
options 要覆盖每个选项。evidence 从“后来发生的”事件里选。几种打法都说得通就直说，不要硬给标准答案。"""
def decide_text(bk,q,a,rv):
    c=bk.c; U=lambda u:f"闪{u[0]}烟{u[1]}雷{u[2]}火{u[3]}"; me=q['me']; r=bk.m['rounds'][q['r']-1]
    L=[f"# 当时知道的\n第 {q['r']} 回合 {q['clock']}，你是 {q['side']} 方，比分 我方 {q['score'][0]}:{q['score'][1]} 敌方，场上 我方 {q['alive'][0]} 对 {q['alive'][1]}"+(f"，包已经下在 {q['site'] or '?'} 点"+(f"，离爆炸约 {q['left']} 秒" if q.get('left') is not None else '') if q['planted'] else '，包还没下')+(f"，包在 {c(q['carrier'])} 身上" if q['carrier'] is not None else ''),
     f"你：{me['place']}，{me['hp']} 血，{'有' if me['armor'] else '无'}甲，手持 {me['gun']}，{U(me['util'])}"+('，正被闪白' if me.get('blind') else '')+('，有钳子' if me['kit'] else ''),
     '队友：'+('；'.join(f"{c(x['p'])} 在{x['place']}，{x['hp']} 血{'（残血）' if x['hp']<=35 else ''}，{x['gun']}，离你 {x['dist']} 米" for x in q['mates']) or '都阵亡了'),
     '正看得见的敌人：'+('；'.join(f"{c(x['p'])} 在{x['place']}，{x['gun']}" for x in q['now']) or '没有'),'10 秒内见过的敌人：'+('；'.join(f"{c(x['p'])} {x['ago']} 秒前在{x['place']}" for x in q['old']) or '没有'),
     '当时的烟：'+('；'.join(f"{z['zone']}（{'我方' if z['ours'] else '对方'}扔的，已经起了 {z['ago']} 秒）" for z in q.get('smoke_at') or []) or '没有看到')+'。当时的火：'+('；'.join(f"{z['zone']}（{'我方' if z['ours'] else '对方'}扔的，已经烧了 {z['ago']} 秒）" for z in q.get('fire_at') or []) or '没有看到'),
     '选项：'+'；'.join(f"{o['k']}={o['t']}" for o in q['options']),'玩家选了：'+(next((o['t'] for o in q['options'] if o['k']==a.get('choice')),'没选'))+(f"；玩家的想法：{encode(bk,a['text'])}" if a.get('text') else ''),
     '\n# 玩家当时不知道的','出题那一刻，敌人真正的位置：'+'；'.join(f"{c(x['p'])} 在{x['place']}，{x['hp']} 血，{x['gun']}，离你 {x['dist']} 米" for x in rv['truth']),
     '\n# 后来发生的',f"你当时实际：{' → '.join(x['place'] for x in rv['path'])}，挪动 {rv['moved']} 米，开了 {rv['shots']} 枪中 {rv['hits']} 枪{'，随后阵亡' if rv['died'] else ''}"]+[bk.event(bk.ev[i]) for i in rv['ev']]+[f"这回合{bk.res(r)}（{r['reason']}）"]
    return '\n'.join(L)
async def run_decide(cfg,m,me,store,q,a,rv):
    bk=Book(m,me,cfg.get('anon',True)); use=store.setdefault('usage',{}); r=m['rounds'][q['r']-1]; facts=bk.duties(bk.side(r))+decide_text(bk,q,a,rv)
    async with httpx.AsyncClient(timeout=httpx.Timeout(300,connect=20)) as cl:
        o=await ask_json(cfg,cfg['model_round'],[{'role':'system','content':sysmsg(bk)},{'role':'user','content':f"地图 {m['mapzh']}\n{bk.roster()}\n{facts}\n\n{DECIDE_FMT}"}],cl,use)
    K={x['k'] for x in q['options']}; s=lambda k:str(o.get(k) or ''); L=lambda k:o[k] if isinstance(o.get(k),list) else []
    out=dict(best=s('best') if s('best') in K else 'any',why=[str(x) for x in L('why')][:3],options=[dict(k=x['k'],verdict=next((v for v in('不合理','有风险','合理') if v in str(x.get('verdict'))),'有风险'),text=str(x.get('text',''))) for x in L('options') if isinstance(x,dict) and x.get('k') in K],yours=s('yours'),how=s('how'),unknown=s('unknown'),evidence=o.get('evidence') or [])
    bk.check(out,q['r'],facts); bk.foresight(out,q); return out

TREND_FMT="""下面是同一名玩家多场比赛的统计（按时间从早到晚）。输出 json：
{"summary":"整体走势，120 字内","improving":["在变好的地方，引用数字"],"worse":["在变差或一直没改的地方，引用数字"],"focus":[{"title":"接下来重点练什么","why":"依据","plan":"一周怎么练，写明内容和量"}]}
focus 正好 2 条。场次少于 4 场时要说明样本少，只能参考。不要把单场波动说成趋势。"""
async def trend(cfg,rows,use):
    async with httpx.AsyncClient(timeout=httpx.Timeout(600,connect=20)) as cl:
        return await ask_json(cfg,cfg['model_match'],[{'role':'system','content':'你是严谨的 CS2 教练，只依据给出的数字说话，不编造。用简体中文，只输出 json。'},{'role':'user','content':json.dumps(rows,ensure_ascii=False)+'\n\n'+TREND_FMT}],cl,use)
async def test(cfg):
    async with httpx.AsyncClient(timeout=httpx.Timeout(60,connect=15)) as cl:
        for md in dict.fromkeys([cfg['model_round'],cfg['model_match']]):
            b=body(cfg,md,[{'role':'user','content':'回复一个字：好'}],False,False)
            if 'reasoning_effort' in b: b['reasoning_effort']='none'
            try: r=await cl.post(url(cfg),headers={'Authorization':'Bearer '+cfg['api_key']},json=b)
            except httpx.HTTPError: raise LLMError(NET)
            if r.status_code!=200: raise LLMError(f'{md}：'+explain(r.status_code,r.text))
