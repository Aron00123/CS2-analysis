"""AI 流程测试，不花钱、不联网、不写 data/：先开着 python dev/mock_llm.py，再运行本文件。
核对逻辑用手写的例子测，完整流程用 data/matches 里已有的比赛走模拟接口，结果只留在内存里。"""
import sys, json, gzip, asyncio, re
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT/'app')); sys.path.insert(0,str(ROOT/'dev'))
import llm, audit_ai, decide, pro, team, where, metrics, scene, claims, copy
CFG={**llm.DEFAULT,'base_url':'http://127.0.0.1:8899','api_key':'test'}; BAD=[]
def t(name,ok,got=''):
    print('OK  ' if ok else 'FAIL',name,'' if ok else got)
    if not ok: BAD.append(name)
def unit(m,me):
    bk=llm.Book(m,me); kill=[e for r in m['rounds'] for e in r['ev'] if e['k']=='kill' and e['a'] is not None]
    mine=next(e for e in kill if me in(e['a'],e['v'])); other=next(e for e in kill if me not in(e['a'],e['v'],e['ass']) and me not in bk.by.get(e['id'],set())); facts=bk.head()+bk.me_stats()+'\n'.join(bk.round(r) for r in m['rounds'])
    def c(x,rn=None): o=dict(x); bk.check(o,rn,facts); return o
    a=m['players'][me]['basic']['adr']
    t('依据对得上',c(dict(text='你在这里接敌',evidence=[mine['id']]))['check']=='ok')
    t('说的是你、事件里没有你',c(dict(text='你回防太晚',evidence=[other['id']]))['check']=='weak')
    t('编号不存在',c(dict(text='x',evidence=['R99-1']))['check']=='weak')
    t('回合不存在',c(dict(text='你在第 88 回合送了',evidence=[mine['id']]))['check']=='weak')
    t('逐人评价要有本人',c(dict(p=me,text='打得稳',evidence=[other['id']]))['check']=='weak')
    t('真实数字放行','num_note' not in c(dict(text=f'你的 ADR {a}，约 {round(a)} 点伤害',evidence=[mine['id']])))
    t('编造数字标出','98.7%' in c(dict(text='命中率 98.7%',evidence=[mine['id']])).get('num_note',''))
    t('照抄资料里的话一律不误报',not any('num_note' in c(dict(text=ln)) for ln in facts.split('\n')),[ln for ln in facts.split('\n') if 'num_note' in c(dict(text=ln))][:3])
    t('建议里的数字不管','num_note' not in c(dict(text='你接敌太急',fix='每天练 987 次',better='停 0.37 秒',evidence=[mine['id']])))
    t('武器名和时间不算数字',not llm.digits('AK-47、M4A1-S、SSG 08、MP7 在 1:24 打 1v3，见 R5-12，第 7 回合 P10',True),llm.digits('AK-47、M4A1-S、SSG 08、MP7 在 1:24 打 1v3，见 R5-12，第 7 回合 P10',True))
    def d(x): o=dict(x); bk.doubts(o); return o.get('fact_note','')
    P=[(k,v) for r in m['rounds'] for v in r['ev'] if v['k']=='kill' and v['v']==me for k in r['ev'] if k['k']=='kill' and k['a']==me and 0<v['t']-k['t']<=100]
    if P: t('秒被补枪不算贪枪','来不及换位' in d(dict(text='你贪枪不换位',evidence=[P[0][0]['id'],P[0][1]['id']])))
    t('没有穿烟却说穿烟','穿烟' in d(dict(text='你被穿烟打死',evidence=[next(e['id'] for e in kill if '穿烟' not in e['ex'])])))
    a,b=next(iter(bk.mytrades()),('0','0')); t('把队友的补枪数写成你的会标出','不是你的数字' in d(dict(text=f'队友死在 15 米内 {int(a)+3} 次，补掉 {b} 次')) and not d(dict(text=f'队友阵亡 {a} 次，你补掉 {b} 次')) if bk.mytrades() else True)
    n=sum(bool(d['info']['util']['smoke']) for d in m['deaths'] if d['v']==me); t('带烟阵亡次数和录像一致',(f'烟 {n} 次' in bk.me_stats())==bool(n))
    B=m['blunders']; D={(d['r'],d['v'],d['t']):d for d in m['deaths']}; bl=[(b,D[(b['r'],b['p'],b['t'])]) for b in B if (b['r'],b['p'],b['t']) in D]; J=lambda **k:(bk.judge(k),k)[1]
    x=next(((b,d) for b,d in bl if b['p']!=me and not (set(z for z in(bk.ev.get(b['ev']) or {}).values() if isinstance(z,int))&{me})),None)
    if x: t('点评别人时不说成你',J(plays=[dict(b=x[0]['id'],title='',roast='你真行，你们都看呆了',right='')])['plays'][0]['roast']==f"{bk.c(x[0]['p'])} 真行，你们都看呆了")
    x=next(((b,d) for b,d in bl if d['info']['alive'][0]!=d['info']['alive'][1]),None)
    if x: a,b=x[1]['info']['alive']; t('人数说错会标出、说对不误报','当时是' in J(plays=[dict(b=x[0]['id'],title='',roast='5v5 送了' if (a,b)!=(5,5) else '1v1 送了',right='')])['plays'][0].get('fact_note','') and 'fact_note' not in J(plays=[dict(b=x[0]['id'],title='',roast=f'{a}打{b} 送了',right='开了10枪')])['plays'][0])
    x=next(((b,d) for b,d in bl if not any('背后' in z for z in d['tags'])),None)
    if x: t('没依据的绕后会标出','背后' in J(cleared=[dict(b=x[0]['id'],why='被绕后')])['cleared'][0].get('fact_note',''))
    x=next((h for h in m['highlights'] if len(h['ev'])==3),None)
    if x: t('高光杀敌数说错会标出','一共是 3 杀' in J(highlights=[dict(h=x['id'],title='',text='两把枪各杀三个')])['highlights'][0].get('fact_note','') or len(x['text'].split('（')[1].split('）')[0].split('、'))==1)
    x=next((v for v in m['verdict'] if not v['roles']),None)
    if x: t('没标签的人被说成数据刷子会标出','数据刷子' in J(players=[dict(p=x['p'],title='',text='数据刷子')])['players'][0].get('fact_note',''))
    q={'v':dict(text='ADR109 很高',check='weak',check_note='提到了不存在的回合')}; llm.ghosts(bk,q); z=dict(text='ADR109，R99 送了',evidence=[kill[0]['id']]); bk.check(z); t('ADR109 不当成回合，R99 仍会标出',q['v']['check']=='ok' and z['check_note']=='提到了不存在的回合')
    if P: t('写明不算贪枪就不误标','来不及换位' not in d(dict(text='不要站在原地，这不算贪枪',evidence=[P[0][0]['id'],P[0][1]['id']])))
    kid=lambda x:next(e['id'] for e in m['rounds'][x['r']-1]['ev'] if e['k']=='kill' and e['v']==me and e['t']==x['t'])
    x=next((x for x in m['deaths'] if x['v']==me and '切着刀或道具' in x['tags']),None)
    if x: t('切着刀阵亡却说成对枪','不是枪' in d(dict(text='你主动拉枪输了',evidence=[kid(x)])) and not d(dict(text='你切着刀，没法对枪',evidence=[kid(x)])))
    x=next((x for x in m['deaths'] if x['v']==me and x['info']['util']['smoke']),None)
    if x: t('身上有烟却说没有','还有烟' in d(dict(text='你身上没有烟',evidence=[kid(x)])) and '还有烟' not in d(dict(text='你的烟没有扔，没有烟扔出去',evidence=[kid(x)])))
    a,b=next((a,b) for r in m['rounds'] for a in r['ev'] for b in r['ev'] if 640<=b['t']-a['t']<=1280); t('时间差算错会标出','对不上' in d(dict(text='3 秒后被打死',evidence=[a['id'],b['id']])) and not d(dict(text=f"{round((b['t']-a['t'])/64)} 秒后被打死",evidence=[a['id'],b['id']])))
    x=next((e for r in m['rounds'] for e in r['ev'] if e['k']=='nade' and e['dmg'] and len(e['vict'])>1),None)
    if x:
        old={k:v for k,v in x.items() if k!='hits'}; h=dict(old,hits=[[x['vict'][0],x['dmg']-1],[x['vict'][1],1]]); T=bk.event(old),bk.event(h); w=f"{x['dmg']} 伤害"
        t('多人受伤的道具按人写，旧比赛写明是合计','合计' in T[0] and f"{bk.c(x['vict'][0])} {x['dmg']-1}" in T[1] and w not in T[1],T)
        if not x.get('hits') or not any(n==x['dmg'] for _,n in x['hits']): t('把几个人的伤害算到一个人头上会标出','加起来的' in d(dict(text=f'你被手雷打出 {w}',evidence=[x['id']])) and '加起来的' not in d(dict(text=f'手雷对两人合计 {w}',evidence=[x['id']])) and '加起来的' not in d(dict(text=f"手雷炸到 {bk.c(x['vict'][0])}、{bk.c(x['vict'][1])}，{w}",evidence=[x['id']])))
    t('报点说法会标出',bool(d(dict(text='队友没报点'))))
    end=[bk.left[[e['id'] for e in r['ev'] if e['id'] in bk.left][-1]] for r in m['rounds'] if '全歼' in r['reason']]; t('全歼回合剩余人数归零',end and all(0 in z for z in end),end)
    t('发给 AI 的资料里没有 None','None' not in facts+bk.duties()+llm.verdict_text(bk))
    t('资料里带了队友职责',bk.duties().count('方是')>=4 and '职责' in bk.duties('T'))
def places(f,m):
    """路线、队友位置、拆包够不够：和回放逐项对，不用被测函数自己算"""
    rd=lambda n:json.loads(gzip.decompress((f.parent/'replay'/f'{n}.json.gz').read_bytes())); bad=set(); n=0; D={(d['r'],d['v'],d['t']):d for d in m['deaths']}
    for r in m['rounds']:
        rep=rd(r['n']); N=where.mates(m,r,rep); W=where.routes(m,r,rep); K={}
        for e in r['ev']:
            if e['k']!='kill': continue
            K.setdefault(e['v'],e['t'])
            if e['id'] not in N: continue
            n+=1; got=N[e['id']]; d=D.get((r['n'],e['v'],e['t'])); seen={q for q,_,_ in got}; t0=m['players'][e['v']]['team']
            if any(m['players'][q]['team']!=t0 or q==e['v'] or K.get(q,10**9)<=e['t'] for q in seen): bad.add('队友里混进了对手、本人或已阵亡的')
            if d and got and d['info']['mate'] is not None and abs(got[0][2]-d['info']['mate'])>2: bad.add(f"{e['id']} 最近队友 {got[0]}，解析时是 {d['info']['mate']} 米")
            if d and len(got)!=d['info']['alive'][0]-1 and not any(q!=e['v'] and abs(k-e['t'])<=16 for q,k in K.items()): bad.add(f"{e['id']} 队友人数不对")
        for p,L in W.items():
            for tk,z in L:
                if rep['places'][rep['place'][p][((tk-rep['t0'])//rep['step'])//4]]!=z: bad.add('路线和回放对不上')
                if tk<r['fe'] or tk>min(K.get(p,10**9),r['end']): bad.add('路线写到了阵亡或回合之后')
            if any(a[1]==b[1] or a[0]>=b[0] for a,b in zip(L,L[1:])): bad.add('路线重复或倒着走')
        if len(W)!=sum(x is not None for x in rep['fr']): bad.add('有人没有路线')
    t(f'路线和 {n} 次阵亡时的队友位置与回放一致',n and not bad,sorted(bad)[:5])
    a,b=llm.Book(m,0,rd=rd),llm.Book(m,0); r=m['rounds'][4]; x=a.round(r); e,q=next((e,z[0]) for e in r['ev'] for z in a.near.get(e['id'],[]) if z[0] not in {e['a'],e['ass']}|a.by.get(e['id'],set()))
    t('有回放才写每个人的位置，规则也跟着换','每个人的路线' in x and '的队友：' in x and '每个人的路线' not in b.round(r) and '看“每个人的路线”' in llm.sysmsg(a) and '只有人数' in llm.sysmsg(b) and '只有人数' not in llm.sysmsg(a))
    def c(txt): o=dict(text=txt,evidence=[e['id']]); a.check(o); return o['check']
    t('说队友离得近没补枪，算有依据；不谈位置就不算',c(f'{a.c(q)} 离得最近却没有补枪')=='ok' and c(f'{a.c(q)} 打得太急')=='weak')
    # 造一个 T 全灭后包炸了的回合：只改时间、位置和钳子
    r=next(r for r in m['rounds'] if r['reason']=='C4 爆炸'); rep=rd(r['n']); T=[q['p'] for z in r['eco'] if z['side']=='T' for q in z['pl']]; C=[q['p'] for z in r['eco'] if z['side']=='CT' for q in z['pl']]; pos=next(z['pos'] for z in rep['bomb'] if z['e']=='finish_plant')
    def wipe(left,far,kit,alive=1):
        z=json.loads(json.dumps(r)); y=json.loads(json.dumps(rep)); t1=r['end']-int(left*64); z['ev']=[e for e in z['ev'] if e['k']!='kill']+[dict(k='kill',v=p,a=C[0],t=t1,su=False,after=False,id=f"R{r['n']}-9{k}") for k,p in enumerate(T)]
        for k,p in enumerate(C):
            f=y['fr'][p]; f['h']=[100 if k<alive else 0]*len(f['h']); f['f']=[32 if kit else 0]*len(f['f'])
            for ax,v in zip('xyz',(pos[0]+far/.01905,pos[1],pos[2])): f[ax]=[round(v)]*len(f[ax])
        return where.wiped(m,z,y),z
    G=lambda *k:(wipe(*k)[0] or {}).get('can')
    t('T 全灭后拆包够不够按时间和距离判',[G(4,2,True),G(9,1,False),G(8,30,True),G(20,10,False),G(12,5,True),G(12,5,False)]==['no','no','no','yes','yes','maybe'],[G(4,2,True),G(9,1,False),G(8,30,True),G(20,10,False),G(12,5,True),G(12,5,False)])
    w,z=wipe(20,10,False,2); z['wiped']=w; x=b.wiped_text(z); t('这件事写成整队的，列出每个活着的 CT',len(w['who'])==2 and all(b.c(p) in x for p in C[:2]) and '不要怪到一个人头上' in x,x); t('CT 也全灭时不判',wipe(20,10,False,0)[0] is None)
    o=json.loads(json.dumps(m)); o['ver']=6; o['blunders'].append(dict(o['blunders'][0],id='B999',kind=where.OLD)); o['rounds'][r['n']-1]=wipe(20,10,False)[1]; k=len(o['blunders']); where.upgrade(o,lambda n:rep); t('旧比赛去掉怪到一个人头上的判定，补上整队的',len(o['blunders'])==k-1 and 'wiped' in o['rounds'][r['n']-1])
    A=[metrics.nofire(m,i) for i in range(len(m['players']))]; X=[d for L in A for d in L]; t(f'没开枪就阵亡 {len(X)} 次，都是有枪、看见了、没开枪',X and all(d['info']['shots']==0 and d['info']['saw']>0 and d['myw'] and '切着刀或道具' not in d['tags'] for d in X) and all(len(metrics.nofire(m,i))==len(metrics.nofire(m,i,'T'))+len(metrics.nofire(m,i,'CT')) for i in range(len(A))))
    z=json.loads(json.dumps(m)); [d['info'].pop('saw',None) for d in z['deaths']]; t('没有视线数据时说算不出，不写 0 次',metrics.nofire(z,0) is None and '算不出来' in llm.Book(z,0).me_stats())
def numbers(f,m):
    """逐项核对：每个人每一项，填对的要放行，填成别人的要抓出来"""
    rd=lambda n:json.loads(gzip.decompress((f.parent/'replay'/f'{n}.json.gz').read_bytes())); bk=llm.Book(m,0,rd=rd); W=llm.Book(m,-1); facts='\n'.join(bk.round(r) for r in m['rounds'])+bk.me_stats()+bk.head(); bad=[]; n=miss=0; ck=lambda b,**k:claims.check(b,dict(nums=[k]))
    for i,p in enumerate(m['players']):
        c=bk.c(i)
        for it,(g,k) in claims.P.items():
            for sd in(None,'T','CT'):
                v=(p['sides'][sd] if sd else p)[g].get(k); a=dict(who=c,item=it,**({'side':sd} if sd else {}))
                if v is None:
                    if not ck(bk,**a,value=1)[1]: bad.append(('样本不足却放行',c,it))
                    continue
                n+=1
                if ck(bk,**a,value=v)!=([float(v)],[],1) or not ck(bk,**a,value=f'{v}%')[0] or not ck(bk,**a,value=round(v))[0]: bad.append(('对的没放行',c,it,sd,v))
                if not ck(bk,**a,value=v+2)[1]: bad.append(('错的没抓到',c,it,sd,v))
        L=metrics.nofire(m,i); D=[d for d in m['deaths'] if d['v']==i]; x=D[0]
        if ck(bk,who=c,item='没开枪就阵亡',value=len(L))[1] or not ck(bk,who=c,item='没开枪就阵亡',value=len(L)+9)[1]: bad.append(('没开枪',c))
        k=sum(d['pos']==x['pos'] and d['side']==x['side'] for d in D)
        if ck(bk,who=c,item='点位阵亡次数',of=f"{x['side']} 方 {x['pos']}",value=k)[1] or not ck(bk,who=c,item='点位阵亡次数',of=f"{x['side']} 方 {x['pos']}",value=k+1)[1]: bad.append(('点位',c))
        k=sum(x['tags'][0] in d['tags'] for d in D)
        if ck(bk,who=c,item='死因次数',of=x['tags'][0],value=k)[1] or not ck(bk,who=c,item='死因次数',of=x['tags'][0],value=k+9)[1]: bad.append(('死因',c))
    t(f'逐项核对选手数据（{n} 项）',n>200 and not bad,bad[:5]); bad=[]; Z=team.analyze(m)['teams']; cnt=0
    for q,d in enumerate(Z):
        for it,k in list(claims.T.items())+[('T 方赢',None),('CT 方赢',None)]:
            a,b=d[k] if k else d['side'][it.split()[0]]; cnt+=1
            if ck(W,who=team.N[q],item=it,value=f'{a}/{b}')[1] or not ck(W,who=team.N[q],item=it,value=f'{a+1}/{b}')[1]: bad.append((q,it))
            if ck(bk,who='我方' if m['players'][0]['team']==q else '敌方',item=it,value=f'{a}/{b}')[1]: bad.append(('我方敌方反了',q,it))
    t(f'逐项核对队伍数据（{cnt} 项）',not bad,bad); bad=[]; cnt=0
    for r in m['rounds']:
        for e in r['ev']:
            z=[]
            if e['k']=='hurt': z=[('造成伤害',e['a'],e['dmg']),('受到伤害',e['v'],e['dmg']),('剩余血量',e['v'],e['hp'])]
            elif e['k']=='nade': z=[('闪白秒数',p,s) for p,s in e['en']]+[('受到伤害',p,e['dmg']) for p in e['vict'] if len(e['vict'])==1]
            elif e['id'] in bk.near: z=[('离死者米数',p,d) for p,_,d in bk.near[e['id']]]
            for it,p,v in z:
                cnt+=1; a=dict(who=bk.c(p),item=it,ev=e['id']); w=next(i for i in range(len(m['players'])) if i not in(e.get('a'),e.get('v')) and i not in [q for q,_ in (e.get('en') or [])+(e.get('tm') or [])] and i not in(e.get('vict') or []) and i not in [q for q,_,_ in bk.near.get(e['id'],[])])
                if ck(bk,**a,value=v)[1] or not ck(bk,**a,value=v+3)[1] or not ck(bk,**dict(a,who=bk.c(w)),value=v)[1]: bad.append((e['id'],it))
    t(f'逐项核对事件里的数（{cnt} 项）',cnt>100 and not bad,bad[:5])
    kill=[e for r in m['rounds'] for e in r['ev'] if e['k']=='kill' and e['a'] is not None and not e['su']]; nd=[e for r in m['rounds'] for e in r['ev'] if e['k']=='nade']; bad=[]
    for e in kill:
        o=bk.c(next(i for i in range(10) if i not in(e['a'],e['v'])))
        for it,v,w in(('击杀者位置',e['ap'],'月球'),('死者位置',e['vp'],'月球'),('击杀了谁',bk.c(e['v']),o),('用的武器',e['w'],'小刀子'),('是否穿烟','是' if '穿烟' in e['ex'] else '否','否' if '穿烟' in e['ex'] else '是')):
            if ck(bk,who=bk.c(e['a']),item=it,value=v,ev=e['id'])[1] or not ck(bk,who=bk.c(e['a']),item=it,value=w,ev=e['id'])[1] or not ck(bk,who=o,item=it,value=v,ev=e['id'])[1]: bad.append((e['id'],it))
    for e in nd:
        if ck(bk,who=bk.c(e['a']),item='道具起点',value=e['frm'],ev=e['id'])[1] or ck(bk,who=bk.c(e['a']),item='道具落点',value=e['zone'],ev=e['id'])[1] or not ck(bk,who=bk.c(e['a']),item='道具落点',value='火星',ev=e['id'])[1]: bad.append(e['id'])
    t(f'逐项核对击杀和道具（{len(kill)+len(nd)} 个事件）',not bad,bad[:5]); bad=[]
    def d(x,e): o=dict(text=x,evidence=[e['id']]); bk.doubts(o); return o.get('fact_note','')
    for e in kill:
        r=m['rounds'][int(e['id'][1:].split('-')[0])-1]; a,b=bk.c(e['a']),bk.c(e['v']); o=next((bk.c(i) for i in range(1,10) if i not in(e['a'],e['v']) and not any(k['k']=='kill' and k['a']==i and k['v']==e['v'] for k in r['ev'])),None)
        if '没有击杀' in d(f'{a} 在{e["ap"]}击杀 {b}',e) or f'没有击杀 {b}' not in d(f'{o} 从侧面击杀了 {b}',e) or d(f'{b} 被 {a} 击杀，{o} 没补上',e): bad.append((e['id'],'谁杀谁'))
        if ('不是穿烟' in d(f'{a} 穿烟击杀 {b}',e))==('穿烟' in e['ex']) or ('不是穿烟' in d(f'{b} 被 {a} 穿烟打死',e))==('穿烟' in e['ex']): bad.append((e['id'],'穿烟'))
    for x,y in zip(kill,kill[1:]):   # 真实输出里误报过的几种写法
        a,b,c,q=bk.c(x['a']),bk.c(x['v']),bk.c(y['a']),bk.c(y['v'])
        if x['id'].split('-')[0]!=y['id'].split('-')[0]: continue
        def d2(s): o=dict(text=s,evidence=[x['id'],y['id']]); bk.doubts(o); return '没有击杀' in o.get('fact_note','')
        if any(d2(s) for s in(f'{a} 击杀 {b}、{c} 在近点击杀 {q}',f'{c} 补掉刚击杀 {b} 的 {q}',f'闪到{q} 3.1秒、{b} 2.0秒后击杀{q}')): bad.append((x['id'],'误报'))
    # 2026-12-28 真实整场输出里误报过的句子：换成这场的人，说对不标，换错人要标
    def note(s,*E): o=dict(text=s,evidence=[e['id'] for e in E]); bk.doubts(o); return '没有击杀' in o.get('fact_note','')
    n=0
    for r in m['rounds']:
        K=[e for e in r['ev'] if e['k']=='kill' and e['a'] is not None and not e['su'] and m['players'][e['a']]['team']!=m['players'][e['v']]['team']]
        for x,y in zip(K,K[1:]):
            a,b,c,q=bk.c(x['a']),bk.c(x['v']),bk.c(y['a']),bk.c(y['v'])
            if a==c and b!=q:
                bad+=[(x['id'],'误报',s) for s in(f'{a} 在中路上端击杀 {b} 后又在警家收掉 {q}',f'{a} 连续击杀 {b}、{q} 并守住包点',f'{a} 连续击杀 {b}、{q} 并击杀 {b}',f'{a} 击杀 {b} 并击杀 {q}') if note(s,x,y)]
            if len({a,b,c,q})<4: continue
            n+=1; ok=[f'{a} 用 MP7 先击杀 {b}，随后再击杀 {b}',f'之后 {a} 击杀 {b}、{c} 穿烟击杀 {q}，每次少人都没有换回人',f'由 {a}、{c} 先后击杀 {b}、{q} 并在 B 点下包',f'1:05 被 {b} 打到剩 73 血后穿烟击杀 {b}']
            no=[f'之后 {a} 击杀 {q}、{c} 穿烟击杀 {b}',f'由 {a}、{c} 先后击杀 {q}、{b}',f'{a} 用 MP7 击杀 {q}']
            bad+=[(x['id'],'误报',s) for s in ok if note(s,x,y)]+[(x['id'],'没抓到',s) for s in no if not note(s,x,y)]
    t(f'真实句子的几种写法不误报，换错人能抓到（{n} 组）',n>5 and not bad,bad[:5])
    e=next((e for r in m['rounds'] for e in r['ev'] if e['k']=='nade' and e['tdmg'] and not e['dmg'] and not e['vict']),None)
    if e:
        f=next(p for p in range(10) if p!=e['a'] and m['players'][p]['team']==m['players'][e['a']]['team']); g=lambda w,i,v:ck(bk,who=bk.c(w),item=i,value=v,ev=e['id'])[1]
        t('误伤队友的伤害：填对放行，填错标出，伤的是谁不清楚就不判',not g(e['a'],'造成伤害',e['tdmg']) and g(e['a'],'造成伤害',e['tdmg']+7) and not g(f,'受到伤害',e['tdmg']) and g(next(p for p in range(10) if m['players'][p]['team']!=m['players'][e['a']]['team']),'受到伤害',e['tdmg']))
    X=[(r,bk.round(r)) for r in m['rounds']]; t('每回合都写明几点下包、下在哪，没下包也写明',all(('下包：这回合没有下包' in x)==(not r['plant']) and (not r['plant'] or re.search(r'下包：\d:\d\d，[AB] 点',x)) for r,x in X))
    D=[d for d in m['deaths'] if '切着刀或道具' in d['tags']]; t(f'手里不是枪时写明拿着什么（{len(D)} 次）',all('拿着'+d['myw'] in bk.tags(d) and '切着刀或道具' not in bk.tags(d) for d in D),[bk.tags(d) for d in D][:3])
    t('正文里谁杀了谁、哪次穿烟，说错会标出、说对不误报',not bad,bad[:5])
    t('认不出的项目、旧比赛没有的数据不乱标',not any(ck(bk,**k)[1] for k in(dict(who='P1',item='瞎编的',value=1),dict(who='P77',item='ADR',value=1),dict(who='P1',item='造成伤害',value=5),dict(who='P1',item='ADR'),dict(who='P1',item='ADR',value='很高'),dict(who='P1',item='死因次数',of='没有这种死因',value=2))) and claims.check(bk,dict(nums='x'))==([],[],0) and claims.check(bk,dict(nums=['x',None]))==([],[],0))
    a,b=next((a,b) for a in range(10) for b in range(10) if m['players'][a]['aim']['cross'] and m['players'][b]['aim']['cross'] and abs(m['players'][a]['aim']['cross']-m['players'][b]['aim']['cross'])>.5); v=m['players'][b]['aim']['cross']; o=dict(text=f'{bk.c(a)} 的预瞄偏差是 {v}°',evidence=[]); bk.check(o,None,facts); z=dict(o,nums=[dict(who=bk.c(a),item='预瞄偏差',value=v)]); bk.check(z,None,facts)
    t('把别人的数字安在他头上：以前放行，现在抓到','num_note' not in o and o['loose']==1 and f"是 {m['players'][a]['aim']['cross']:g}，不是 {v:g}" in z.get('claim_note',''),z)
def scenes(m):
    """局面的说法：照事实写的不标，写反的要标"""
    bk=llm.Book(m,-1); c=bk.c; bad=[]; n=dict(位置=0,下包=0,人数=0,闪光=0,道具=0,距离=0); Z=sorted({e['ap'] for r in m['rounds'] for e in r['ev'] if e['k']=='kill' and e.get('ap')})
    def note(s,E,**k): o=dict(text=s,evidence=[e['id'] for e in E],**k); bk.doubts(o); return o.get('fact_note','')
    def want(kind,yes,s,E,**k):
        n[kind]+=1; z=note(s,E,**k)
        if bool(z)!=bool(yes): bad.append((kind,E[0]['id'],s,k.get('better'),z))
    for r in m['rounds']:
        K=[e for e in r['ev'] if e['k']=='kill' and e['a'] is not None and not e['su'] and not e['after']]
        if not K: continue
        for e in K:
            a,v=c(e['a']),c(e['v']); far=next(z for z in Z if not scene.near(scene.flat(z),scene.flat(e['ap'])) and not scene.near(scene.flat(z),scene.flat(e['vp'])))
            if sum(x['a']==e['a'] and x['v']==e['v'] for x in K)>1: continue
            for s in(f"{a} 在{e['ap']}用 {e['w']} 击杀{e['vp']}的 {v}",f"{v} 在 {e['vp']} 被 {a} 击杀",f"{a} 从{e['ap']}击杀 {v}",f"{a} 在{e['vp']}击杀 {v}"): want('位置',False,s,[e])
            for s in(f"{a} 在{far}用 {e['w']} 击杀 {v}",f"{a} 击杀{far}的 {v}",f"{v} 在{far}被 {a} 击杀"): want('位置',True,s,[e])
            d=next(d for d in m['deaths'] if d['r']==r['n'] and d['v']==e['v'] and d['t']==e['t']); u=d['info'].get('util') or {}; near=d['info'].get('mate')
            if u:
                for zh,k in(('闪','flash'),('烟','smoke'),('火','fire'),('雷','he')): want('道具',not u[k],f"{v} 阵亡时身上还有{zh}",[e]); u[k] and want('道具',True,f"{v} 阵亡时身上还有{zh}{u[k]+1}",[e])
            if near is not None and d['info'].get('mate_p') is not None: want('距离',near<=8,f'{v} 阵亡，队友都补不到',[e]); want('距离',near>=25,f'{v} 阵亡后没人补枪',[e])
        e=K[0]; L=scene.counts(bk,r); want('下包',r['plant'],'T 方始终没能进点',[e]); want('下包',not r['plant'],'T 方完成下包',[e])
        for q in(0,1): want('人数',not any(x[q]>x[1-q] for x in L),f"{'AB'[q]} 队人数领先却没收住",[e])
        for x in((5,5),(5,4),(4,4),(3,4),(2,1),(1,3)): want('人数',x not in L and x[::-1] not in L,f'场上变成 {x[0]} 对 {x[1]}',[e])
        for e in r['ev']:
            if e['k']!='nade' or e['type']!='flashbang' or not any(d>=.5 for _,d in e['tm']): continue
            en=[(p,d) for p,d in e['en'] if d>=1]; p,d=max(e['tm'],key=lambda x:x[1]); s=f"{c(e['a'])} 的闪光闪到己方 {c(p)} {d} 秒"; want('闪光',en,s,[e])
            if en: want('闪光',False,s+f"，同时闪到 {c(en[0][0])} {en[0][1]} 秒",[e]); want('闪光',True,f"{c(e['a'])} 的闪光没闪到敌人",[e])
    t('局面的说法：照事实写不误报，写反能抓到 '+'、'.join(f'{k}{v}' for k,v in n.items()),not bad and all(n.values()),bad[:6])
    x=[(r,e,d) for r in m['rounds'] for d in m['deaths'] if d['r']==r['n'] for e in r['ev'] if e['k']=='kill' and e['v']==d['v'] and e['t']==d['t'] and (d['info'].get('util') or {}).get('smoke')==0]
    pl=lambda r,p:next(q for z in r['eco'] for q in z['pl'] if q['p']==p); no=next((r,e) for r,e,d in x if not pl(r,d['v'])['u'][1] and not any(z['k']=='nade' and z['a']==d['v'] and z['type']=='smokegrenade' for z in r['ev'])); v=c(no[1]['v'])
    t('建议用他没有的道具会标出，说队友的、说别用的不标',all('没有烟' in note(f'{v} 阵亡',[no[1]],better=s) for s in(f'{v} 先用身上的烟封路',f'{v} 先扔烟')) and not any(note(f'{v} 阵亡',[no[1]],better=s) for s in(f'{v} 等队友的烟落下再进',f'{v} 不要用烟',f'{v} 先退回去')))
    a=[r for r in m['rounds'] if r['plant']]; b=[r for r in m['rounds'] if not r['plant']]; k=lambda s:note(s,[x for r in m['rounds'][:3] for x in r['ev'][:1]])
    t('一句话说好几个回合，逐个回合核对',a and b and f"第 {a[0]['n']} 回合其实下了包" in k(f"第{b[0]['n']}、{a[0]['n']}回合都没能进点") and not k(f"第{b[0]['n']}回合没能进点，第{a[0]['n']}回合下包后守住") and f"第 {b[0]['n']} 回合没有下包" in k(f"第{a[0]['n']}、{b[0]['n']}回合都在 {a[0]['site']} 点下包"))
def scenes2(m):
    """2026-12-28 第三次真实输出里误报和漏掉的写法"""
    bk=llm.Book(m,-1); c=bk.c; bad=[]; n=dict(死者位置=0,闪光=0,补掉后=0,总结=0,时刻=0)
    def note(s,E,**k): o=dict(text=s,evidence=[e['id'] for e in E],**k); bk.doubts(o); return o.get('fact_note','')
    def want(kind,yes,s,E,has='',**k):
        n[kind]+=1; z=note(s,E,**k)
        if (not z or has not in z) if yes else z: bad.append((kind,E[0]['id'],s,z))
    for r in m['rounds']:
        K=[e for e in r['ev'] if e['k']=='kill' and e['a'] is not None and not e['su'] and not e['after']]
        for e in K:
            for w in(e['a'],e['v']):
                for it,v in(('死者位置',e['vp']),('击杀者位置',e['ap'])):
                    n['死者位置']+=1; g=lambda v:claims.check(bk,dict(nums=[dict(who=c(w),item=it,value=v,ev=e['id'])]))[1]
                    if g(v) or not g('月球'): bad.append((e['id'],it,c(w)))
            y=next((y for y in K if y['v']==e['a'] and y['t']>e['t'] and '穿烟' in y['ex']),None)
            if y and '穿烟' not in e['ex']: want('补掉后',False,f"{c(e['a'])} 补掉 {c(e['v'])} 后又被 {c(y['a'])} 穿烟击杀",[e,y])
        F=[e for e in r['ev'] if e['k']=='nade' and e['type']=='flashbang']
        for e in F:
            en=[p for p,d in e['en'] if d>=1]; tm=[(p,d) for p,d in e['tm'] if d>=.5 and p!=e['a']]
            if not en or not tm or sum(x['a']==e['a'] for x in F)>1: continue
            a,b,z=c(e['a']),c(tm[0][0]),c(en[0])
            for s in(f"第{r['n']}回合 {a} 一颗闪同时闪到己方多人",f"{a} 的闪光闪到 {b}；1:01 {z} 到了别处",f"{a} 的闪光闪到己方 {b}，1:01 {z} 到了别处"): want('闪光',True,s,[e],'同时闪到对手')
            want('闪光',False,f"{a} 的闪光闪到 {b}，也闪到 {z}（{e['id']}）。更好的做法是 {a} 的闪先等 {b} 退开",[e]); want('闪光',False,f"{a} 用火和闪光封住路口，{b} 在旁边架枪",[e])
        q=r['winteam']; w,l='AB'[q],'AB'[1-q]; ct='A' if scene.side(r,0)=='CT' else 'B'; T='B' if ct=='A' else 'A'; E=[r['ev'][0]]; N=f"第{r['n']}回合"
        first=next((e for e in r['ev'] if e['k']=='kill' and not e['after']),None); f='AB'[bk.P[first['v']]['team']]; o='B' if f=='A' else 'A'
        want('总结',False,f'{N} {w} 队最后拿下，{f} 队先丢人',E); want('总结',True,f'{N} {l} 队连续得分',E,'赢的'); want('总结',True,f'{N} {o} 队先丢人',E,'先阵亡')
        want('总结',False,f'{N} {ct} 队回防慢',E); want('总结',True,f'{N} {T} 队回防慢',E,'守包'); want('总结',True,f'{N} {ct} 队没有把握住',E,'CT 方',title='人数领先没下包')
        want('总结',False,f'{N} {T} 队顶住 {ct} 队回防',E); want('总结',False,f'{N} {ct} 队拿下首杀',E)
        for e in K[:3]:
            if e['clock'].startswith('下包后'): continue
            s=f"{c(e['a'])} 用枪击杀 {c(e['v'])}"; want('时刻',False,f"{e['clock']} {s}",[e]); want('时刻',True,f"下包后 99 秒 {s}",[e],'没有'); want('时刻',False,f"从 1:55 到 {e['clock']} {s}",[e])
    t('第三次真实输出里的写法：说对不误报，说错能抓到 '+'、'.join(f'{k}{v}' for k,v in n.items()),not bad and n['总结'] and n['时刻'] and n['闪光'],bad[:6])
    e=next(e for r in m['rounds'] for e in r['ev'] if e['k']=='kill' and e['a'] is not None and not e['su'] and not e['after']); t('建议里写“交火”不当成扔火',not any('火' in note(f"{c(e['v'])} 阵亡",[e],better=f'{c(p)} 与 {c(q)} 交火时，旁边的人同步拉出') for p in range(10) for q in range(10) if p!=q))
async def settles(m):
    """总结写完查建议矛盾：只换建议文字，事实不动，写坏的一律不收"""
    bk=llm.Book(m,-1); k=[next(e['id'] for e in r['ev'] if e['k']=='kill') for r in m['rounds'][:2]]; src=dict(a=dict(problems=[dict(title='没人补枪',detail='事实',fix='倒下就退',drill='练补枪',evidence=k,was=dict(why='旧问题',detail='旧文字'))],t=dict(text='打法',advice='多打 A',evidence=k)),practice='x'); old=llm.ask_json; calls=[]
    async def go(rep):
        async def fake(cfg,model,msgs,cl,use):
            calls.append(msgs)
            if isinstance(rep,Exception): raise rep
            return rep
        llm.ask_json=fake
        try: return await llm.settle(CFG,'x',bk,[{'role':'user','content':'q'}],copy.deepcopy(src),lambda o:bk.check(o),None,{})
        finally: llm.ask_json=old
    r=await go(dict(fixes=[dict(id='2',why='标题和改法相反',new=dict(fix='倒下就补',detail='想改事实'))])); p=r['a']['problems'][0]; q=calls[-1][-1]['content']
    t('矛盾的建议换掉，事实不动，原文和原因都留着',p['fix']=='倒下就补' and p['detail']=='事实' and p['was']['fix']=='倒下就退' and p['was']['detail']=='旧文字' and '旧问题' in p['was']['why'] and '相反' in p['was']['why'] and '事实' not in q.split('输出 json')[1] and calls[-1][0]['content']=='q',(p,q[-300:]))
    B=[llm.LLMError('断网'),{},dict(fixes=None),dict(fixes=['x',dict(id=0,why='x',new=dict(fix='y')),dict(id=99,why='x',new=dict(fix='y')),dict(id=2,new=dict(fix='没写原因')),dict(id=2,why='x',new='y'),dict(id=2,why='x',new=dict(fix='让 P77 补枪')),dict(id=2,why='x',new=dict(fix=5))])]
    t('请求失败或写坏时保留原样',all([(await go(b))==src for b in B]))
async def rewrite(m):
    """核对出错让 AI 改一次：改好才换，改不好、乱改、接口出错都保留原文"""
    bk=llm.Book(m,0); facts='\n'.join(bk.round(r) for r in m['rounds'])+bk.me_stats()+bk.head(); k,h=[next(e for r in m['rounds'] for e in r['ev'] if e['k']=='kill' and e['a'] is not None and e['a']!=q and e['v']!=q) for q in(1,2)]; v=m['players'][0]['basic']['adr']; c=bk.c(0); A=lambda x:dict(who=c,item='ADR',value=x)
    src=dict(headline='x',good=[dict(text=f'{c} 的 ADR 是 {v+7} 点伤害',nums=[A(v+7)],evidence=[]),dict(text=f"{bk.c(1)} 没跟上",evidence=[k['id']]),dict(text=f"{bk.c(k['a'])} 打得好",evidence=[k['id']])]); src['good'][0]['evidence']=[next(e['id'] for r in m['rounds'] for e in r['ev'] if e['k']=='kill' and 0 in(e['a'],e['v']))]
    old=llm.ask_json; calls=[]
    async def go(rep):
        async def fake(cfg,model,msgs,cl,use):
            calls.append(msgs)
            if isinstance(rep,Exception): raise rep
            return rep
        llm.ask_json=fake
        try: return await llm.refine(CFG,'x',bk,[{'role':'user','content':'q'}],copy.deepcopy(src),lambda o:bk.check(o,None,facts),None,{})
        finally: llm.ask_json=old
    base=await go(llm.LLMError('断网')); q=calls[-1][-1]['content']; t('只把没通过的两条发回去，写明正确的数',q.count('原文：')==2 and f'是 {v:g}，不是 {v+7:g}' in q and '打得好' not in q and calls[-1][0]['content']=='q',q)
    G=base['good']; t('改写请求失败时保留原文和提醒',G[0]['text']==src['good'][0]['text'] and G[0]['claim_note'] and G[1]['check']=='weak' and not any('was' in x for x in G))
    r=await go(dict(fixes=[dict(id='1',new=dict(text=f'{c} 的 ADR 是 {v} 点伤害',nums=[A(v)],level=9,evidence=src['good'][0]['evidence'])),dict(id='2',new=dict(text=f'{bk.c(1)} 太急',evidence=['R99-1']))])); G=r['good']
    t('改对的换上并留原文，改不对的保留原样',G[0]['text']==f'{c} 的 ADR 是 {v} 点伤害' and G[0]['was']['text']==src['good'][0]['text'] and f'不是 {v+7:g}' in G[0]['was']['why'] and 'claim_note' not in G[0] and 'level' not in G[0] and G[1]['text']==src['good'][1]['text'] and G[1]['check']=='weak' and 'was' not in G[1] and G[2]['check']=='ok',G)
    bad=[dict(fixes=None),dict(fixes=['x',None]),dict(fixes=[dict(id='一',new={}),dict(new={}),dict(id=50,new=dict(text='x')),dict(id=0,new=dict(text='x')),dict(id=1,new='x'),dict(id=1,new=dict(text=5,evidence='R1-1'))])]; t('改写的格式不对也不出错、不丢内容',all([(await go(b))==base for b in bad]))
    p=llm.present(m,0,dict(match=r)); t('改过的条数和逐项核对数能统计，原文不重复核对',p['checks']['fixed']==1 and p['checks']['exact']==1 and p['checks']['weak']==1 and bk.P[0]['name'] not in 'P1' and '你' in p['match']['good'][0]['was']['text'],p['checks'])
    n=len(calls); src['good']=src['good'][2:]; await go(dict(x=1)); t('全都对得上时不多问一次',len(calls)==n)
def quiz(f,m,me):
    rd=lambda n:json.loads(gzip.decompress((f.parent/'replay'/f'{n}.json.gz').read_bytes())); L=decide.pick(m,me,rd); bad=[]
    if not(3<=len(L)<=5 and len({x['r'] for x in L})==len(L)) or L!=decide.pick(m,me,rd): bad.append('题数不对或不可重复')
    for x in L:
        rep=rd(x['r']); q=decide.ask(m,rep,me,x); R=decide.Round(m,rep,me)
        if not R.alive(me,x['t']): bad.append('你已阵亡')
        if R.F[me]['f'][R.ix(x['t'])]&1: bad.append('出题时你正被闪白')
        if q['planted'] and not 0<q['left']<=40: bad.append('爆炸倒计时不对')
        if any(k in q for k in('reveal','truth','w0','w1','te','ev')): bad.append('题面有答案字段')
        ok={b for a,b,t0,t1,_ in rep['see'] if a in R.mates and t0<=x['t'] and t1>=x['t']-640}   # 当时 10 秒内真被我方看见过的
        if {p['p'] for p in q['now']+q['old']}-ok: bad.append('泄露看不见的敌人')
        if any('hp' in p for p in q['now']+q['old']): bad.append('泄露敌人血量')
        if len(q['smoke_at'])!=len(q['smokes']) or len(q['fire_at'])!=len(q['fires']) or any(z['ours']!=(s['a'] in R.mates) for k,s_ in(('smoke_at','smokes'),('fire_at','fires')) for z in q[k] for s in [next(s for s in rep[s_] if s['t0']<=x['t']<=s['t1'] and [round(v) for v in s['p']]==[round(v) for v in q[s_][q[k].index(z)]])]) or any(z['ago']<0 or z['zone']=='未知区域' for z in q['smoke_at']+q['fire_at']): bad.append('烟火落点或时间不对')
        w=decide.reveal(m,rep,me,x); T=llm.decide_text(llm.Book(m,me),q,{'choice':'','text':''},w).split('\n# '); K=T[0]
        if not T[1].startswith('玩家当时不知道的') or {f'P{n}' for n in re.findall(r'(?<![A-Za-z0-9])P(10|[1-9])(?!\d)',K)}&{llm.Book(m,me).c(p['p']) for p in w['truth'] if p['p'] not in {z['p'] for z in q['now']+q['old']}}: bad.append('给 AI 的“当时知道的”里有当时看不见的敌人')
        if any((z['hp']<=35)!=(f"{z['hp']} 血（残血）" in K) for z in q['mates']) and any(z['hp']<=35 for z in q['mates']): bad.append('残血队友没写明')
        if any(k['ago']<0 for k in q['feed']) or q['alive'][1]!=sum(R.alive(p,x['t']) for p in R.foes): bad.append('时间或人数不对')
        if not 2<=len(q['options'])<=4: bad.append('选项数不对')
        if not decide.reveal(m,rep,me,x)['truth']: bad.append('没有揭晓敌人位置')
    t(f"决策题不泄题（{m['players'][me]['name']}，{len(L)} 题）",not bad,set(bad)); return L,rd
def whole(m):
    """整场分析：两队的数要互相对得上，结论里的回合要真有其事"""
    Z=team.analyze(m); a,b=Z['teams']; n=len(m['rounds']); bad=[]
    if [sum(d['side'][s][0] for s in d['side']) for d in(a,b)]!=m['score'] or any(sum(d['side'][s][1] for s in d['side'])!=n for d in(a,b)): bad.append('阵营胜场和比分不一致')
    if a['full'][1]!=b['full'][1] or a['full'][0]+b['full'][0]!=a['full'][1]: bad.append('全起对全起不一致')
    if (a['fk'],a['fd'])!=([b['fd'][1]-b['fd'][0],b['fd'][1]],[b['fk'][1]-b['fk'][0],b['fk'][1]]): bad.append('首杀两边不一致')
    if any(x['plant'][1]!=y['retake'][1] or x['plant'][0]+y['retake'][0]!=x['plant'][1] for x,y in((a,b),(b,a))): bad.append('下包和回防不一致')
    if any(sum(v[1] for v in d['site'].values())!=d['side']['T'][1] for d in(a,b)): bad.append('进攻选点总数不对')
    if any(r['winteam']==q for q,d in enumerate((a,b)) for r in m['rounds'] if r['n'] in d['blown']): bad.append('领先被翻的回合其实赢了')
    if any(m['rounds'][x['r']-1]['winteam']!=x['q'] or x['me']>=x['foe'] for x in Z['turning']): bad.append('翻盘回合不对')
    t('整场分析两队数字对得上',not bad,bad)
async def flow_all(f,m):
    rd=lambda n:json.loads(gzip.decompress((f.parent/'replay'/f'{n}.json.gz').read_bytes())); st={}; no=lambda *a:None; await llm.run_match(CFG,m,-1,st,no,no,rd=rd); await llm.run_verdict(CFG,m,-1,st,no,no,rd=rd); v=llm.present(m,-1,st); M=v['match']; bk=llm.Book(m,-1,rd=rd)
    tx=bk.head()+bk.me_stats()+bk.duties()+''.join(bk.duties(bk.side(r))+bk.round(r) for r in m['rounds'])+llm.verdict_text(bk)+llm.verdict_fmt(bk).replace('不要出现“你”','')
    t('整场的规则都换掉了',not re.search(r'\{me\}|复盘对象|玩家做复盘|“你”的次数',llm.sysmsg(bk)))
    t('整场资料里没有你和我方',not re.search(r'你|我方|敌方|本队',tx),re.findall(r'.{0,15}(?:你|我方|敌方|本队).{0,15}',tx)[:3]); t('整场 AI 有结果',len(v['rounds'])==len(m['rounds']) and bool(M['a']['problems'] and M['b']['t']['text'] and v['verdict']['players']))
    t('整场结果里代号都换回昵称',not re.search(r'(?<![A-Za-z0-9])P(?:10|[1-9])(?!\d)',json.dumps([v['match'],v['rounds']],ensure_ascii=False)))
    t('整场照抄资料不误报',not any(z.get('num_note') for ln in (bk.head()+'\n'+bk.me_stats()).split('\n') for z in [dict(text=ln)] if bk.check(z,None,bk.head()+bk.me_stats())),'')
    t('整场里写“你”会标出','你' in M['utility'].get('fact_note',''),M['utility']); t('整场说错谁赢会标出','其实是' in M['key_rounds'][1].get('fact_note',''),M['key_rounds'][1]); t('整场编造数字会标出','98.7%' in M.get('num_note','')); t('整场单回合例子不算规律',M['b']['problems'][0]['check']=='weak' and M['a']['problems'][0]['check']=='ok',M['b']['problems'])
    c=next(k for k,i in bk.idx.items() if m['players'][i]['team']==1); z=dict(text=f'A 队的 {c} 倒下'); bk.doubts(z); t('整场把人算错队会标出','不是 A 队的' in z.get('fact_note',''),z); z=dict(text=f'B 队的 {c} 倒下'); bk.doubts(z); t('整场人和队对得上不标','fact_note' not in z,z)
    last=None
    async for x in llm.chat(CFG,m,-1,st,[],'两队谁的道具好',{},rd): last=x
    t('整场追问能用',bool(last.get('done'))); t('整场结果能检查',any(k=='数字' for k,_,_ in audit_ai.audit(m,-1,st)))
def versus(fs):
    """两场同图时，互相当职业参考，检查对照"""
    M=[(json.loads(f.read_text(encoding='utf-8')),lambda n,f=f:json.loads(gzip.decompress((f.parent/'replay'/f'{n}.json.gz').read_bytes()))) for f in fs]
    for i,(m,ld) in enumerate(M):
        A=pro.samples(m,ld); bad=set()
        for x in A:
            rep=ld(x['r']); r=m['rounds'][x['r']-1]; nd=[e for e in r['ev'] if e['k']=='nade' and e['a']==x['p'] and r['fe']<=e['t']<=r['fe']+45*64]
            if len(nd)!=x['nades'] or decide.Round(m,rep,x['p']).place(x['p'],x['t'])!=x['place'] or not 40<=x['stay']<=100: bad.add('道具、点位或占比不对')
            if any(x[k] is not None and x[k]<0 for k in('nade1','see','dmg')): bad.add('时机是负数')
        t(f'对照样本和录像一致（{len(A)} 个）',A and not bad,bad)
        o=next((z for j,z in enumerate(M) if j!=i and z[0]['map']==m['map']),None)
        if not o: continue
        P=pro.samples(*o); G=pro.compare(pro.samples(m,ld,[0]),P); bad=set()
        for g in G:
            if any((x['side'],x['place'])!=(g['side'],g['place']) for x in g['you']+g['pro']): bad.add('混进了别的侧或点位')
            if g['few']!=(g['np']<5 or g['ny']<5) or (g['few'] and any(r['diff'] for r in g['rows'])): bad.add('样本少却下了结论')
            if g['buy'] and any(x['buy']!=g['buy'] for x in g['you']+g['pro']): bad.add('没写放宽却混了经济')
        t('对照分组正确、样本少不下结论',G and not bad,bad); t('没有职业参考也不报错',all(not g['rows'] and g['few'] for g in pro.compare(pro.samples(m,ld,[0]),[])))
async def flow(f,m,me):
    st={}; no=lambda *a:None
    RD=lambda n:json.loads(gzip.decompress((f.parent/'replay'/f'{n}.json.gz').read_bytes())); await llm.run_match(CFG,m,me,st,no,no,rd=RD); await llm.run_verdict(CFG,m,me,st,no,no,rd=RD)
    v=llm.present(m,me,st); t('回合全部有结果',len(v['rounds'])==len(m['rounds']) and not v['failed'],v['failed']); t('整场和功过有结果',bool(v['match'] and v['verdict']))
    t('整场总结写完又查了一遍建议',any('建议前后对不上' in str((x.get('was') or {}).get('why')) and x['fix'].startswith('第二个人贴近') for x in st['match']['problems']),st['match']['problems'][:1])
    t('核对出错的让 AI 改过，改好的留着原文',v['checks']['fixed']>=len(m['rounds']) and v['checks']['exact']>=len(m['rounds']) and all(x['good'][0]['was']['why'] for x in st['rounds'].values()),v['checks'])
    t('编造的 98.7% 每回合都被标出',sum('98.7%' in str(x) and 'num_note' in str(x) for x in v['rounds'].values())==len(m['rounds']))
    t('单回合例子不算规律',all(p['check']=='weak' for p in st['match']['problems'] if len({i.split('-')[0] for i in p['evidence']})<2))
    d=next(d for d in m['deaths'] if d['v']==me); rep=json.loads(gzip.decompress((f.parent/'replay'/f"{d['r']}.json.gz").read_bytes())); o=await llm.run_op(CFG,m,me,{},rep,d['t'],me); t('单次操作有结果',o['verdict']=='下饭' and bool(o['evidence']))
    last=None
    async for x in llm.chat(CFG,m,me,st,[],'我该怎么打',{},RD): last=x
    t('追问标出不存在的编号',last.get('done') and 'R99-1' in last['bad'] and not any(any(e['id']==i for r in m['rounds'] for e in r['ev']) for i in last['bad']),last); L=audit_ai.audit(m,me,st); t('检查脚本能跑并抓到编造',any(k=='数字' for k,_,_ in L))
    L,rd=quiz(f,m,me); x=L[0]; o=await llm.run_decide(CFG,m,me,{},decide.ask(m,rd(x['r']),me,x),{'choice':'','text':'先等等'},decide.reveal(m,rd(x['r']),me,x)); t('决策讲解能跑、丢掉编的选项和编号',all(z['k']!='编的' for z in o['options']) and o['check']=='weak' and 'R99-9' not in o['evidence'],o)
    bk=llm.Book(m,me); x0=x
    d1=lambda q,**k:(bk.foresight(k,q),k.get('fact_note',''))[1]; qs=decide.ask(m,rd(x0['r']),me,x0); kn={z['p'] for z in qs['now']+qs['old']}|{z for k in qs['feed'] for z in(k['a'],k['v'])}; hid=next((z['p'] for z in decide.reveal(m,rd(x0['r']),me,x0)['truth'] if z['p'] not in kn),None); lt=next(i for r in m['rounds'] if r['n']==x0['r'] for i in [e['id'] for e in r['ev'] if e['t']>x0['t']])
    t('讲解用了后来的事会标出，只写进结果不误报','之后才发生' in d1(qs,why=[f'你杀了他（{lt}）']) and '之后才发生' in d1(qs,why=['像实际那样被打死']) and not d1(qs,why=['人数占优，烟能挡一条线，没有实际效果'],yours=f'你实际被打死（{lt}）',unknown='后来有人绕过来'))
    if hid is not None: t('讲解提到当时没发现的敌人会标出','还没发现' in d1(qs,why=['架住'],how=f'先打 {bk.c(hid)}') and not d1(qs,why=['架住'],unknown=f'{bk.c(hid)} 在包点'))
    z=json.loads(json.dumps(qs)); z['old']=[dict(p=hid if hid is not None else 0,place='x',ago=7)]; n='“7 秒”和引用事件的时间差对不上'; t('题面里的“7 秒前见过”不误标，编的秒数仍标出',not d1(z,why=['架住'],fact_note=n) and '40 秒' in d1(z,why=['架住'],fact_note=n.replace('7','40')))
    if qs['mates']: z=json.loads(json.dumps(qs)); z['mates'][0]['hp']=20; c=bk.c(z['mates'][0]['p']); t('让残血队友补枪又不说血量会标出','只剩 20 血' in d1(z,why=[f'{c} 能补枪']) and not d1(z,why=[f'{c} 残血，补枪不可靠']))
    old=json.loads(json.dumps(m)); [old.pop(k,None) for k in('verdict','blunders','highlights')]; b=llm.Book(old,me); t('旧比赛缺字段不报错',b.duties()=='' and bool(b.me_stats()))
def main():
    fs=sorted((ROOT/'data'/'matches').glob('*/analysis.json'))
    if not fs: print('data/matches 里没有比赛，没法测'); sys.exit(2)
    for f in fs:
        m=json.loads(f.read_text(encoding='utf-8')); print('\n'+m['mapzh'],m['score'])
        if not (m.get('verdict') and 'tp' in m['verdict'][0]): print('跳过：旧版本解析的比赛'); continue
        for me in (m['verdict'][0]['p'],m['verdict'][-1]['p']): unit(m,me)
        whole(m); places(f,m); numbers(f,m); asyncio.run(rewrite(m)); scenes(m); scenes2(m); asyncio.run(settles(m))
        for me in range(len(m['players'])): quiz(f,m,me)
        asyncio.run(flow(f,m,m['verdict'][0]['p'])); asyncio.run(flow_all(f,m))
    versus(fs)
    print('\n全部通过' if not BAD else f'\n{len(BAD)} 项不对：{BAD}'); sys.exit(bool(BAD))
if __name__=='__main__': main()
