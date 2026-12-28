"""能跨场比较的指标，作业就是「某项指标达到某个目标」。次数类统一折算成每 24 回合。"""
import math
def pwin(t,ct,planted,eq):
    """T 方拿下回合的粗略概率：看双方人数、是否下包、装备差。只用来比较每次击杀的分量。"""
    if t==0: return 0.30 if planted and ct>0 else 0.0
    if ct==0: return 1.0
    x=0.95*(t-ct)*math.sqrt(5/max(t,ct))+1.15*planted+0.45*math.tanh(eq/12000)-0.05
    return 1/(1+math.exp(-x))
def _p(m,i): return m['players'][i]
def _n(m,i): return max(1,_p(m,i)['basic']['rounds'])
def _r(m,i,c): return round(c*24/_n(m,i),1)
def _d(m,i): return [d for d in m['deaths'] if d['v']==i]
def nofire(m,i,side=None):
    """手里有枪、看见了凶手，却没对着他开过枪就阵亡的那几次。预瞄和反应只统计开了枪的交火，不含这些。整场都没有视线数据时返回 None"""
    if not any(d['info'].get('saw') for d in m['deaths']): return None
    return [d for d in _d(m,i) if d['info'].get('saw') and d['info'].get('shots')==0 and '切着刀或道具' not in d['tags'] and side in(None,d['side'])]
def _v(m,i): return next((v for v in m.get('verdict') or [] if v['p']==i),None)
# key: (名称, 越低越好, 单位, 是否需要参数, 取值函数)
M={
 'spot_deaths':('死在 {p} ',1,'次',1,lambda m,i,p:_r(m,i,sum(f"{d['side']} 方 {d['pos']}"==p for d in _d(m,i)))),
 'tag_deaths':('死因「{p}」',1,'次',1,lambda m,i,p:_r(m,i,sum(p in d['tags'] for d in _d(m,i)))),
 'untraded':('死后没人补',1,'次',0,lambda m,i,p:_r(m,i,_p(m,i)['basic']['untraded'])),
 'first_deaths':('首死',1,'次',0,lambda m,i,p:_r(m,i,_p(m,i)['basic']['od'])),
 'blunders':('下饭操作候选',1,'次',0,lambda m,i,p:_r(m,i,sum(b['p']==i for b in m['blunders'])) if 'blunders' in m else None),
 'bait':('看着队友死没动作',1,'次',0,lambda m,i,p:_r(m,i,len(_v(m,i)['tp']['bait'])) if _v(m,i) and 'tp' in _v(m,i) else None),
 'unused_util':('每次死亡剩余道具',1,'$',0,lambda m,i,p:_p(m,i)['util']['unused_avg']),
 'flash_thrown':('扔出闪光',0,'颗',0,lambda m,i,p:_r(m,i,_p(m,i)['util']['flash'])),
 'flash_good':('有效闪光',0,'颗',0,lambda m,i,p:_r(m,i,_p(m,i)['util']['fl_good'])),
 'util_per_round':('每回合扔道具',0,'颗',0,lambda m,i,p:_p(m,i)['util']['per_round']),
 'trade_rate':('附近队友阵亡后自己补掉的比例',0,'%',0,lambda m,i,p:round(100*_p(m,i)['basic']['tr_me']/_p(m,i)['basic']['tr_op'],1) if _p(m,i)['basic']['tr_op']>=5 else None),
 'stop_ok':('急停合格率',0,'%',0,lambda m,i,p:_p(m,i)['aim']['stop_ok'] if _p(m,i)['aim']['stop_n']>=8 else None),
 'first_acc':('首发命中率',0,'%',0,lambda m,i,p:_p(m,i)['aim']['first_acc'] if _p(m,i)['aim']['first_n']>=10 else None),
 'cross':('预瞄偏差',1,'°',0,lambda m,i,p:_p(m,i)['aim']['cross'] if _p(m,i)['aim']['cross_n']>=10 else None),
 'react':('看到人到开枪',1,'毫秒',0,lambda m,i,p:_p(m,i)['aim']['react'] if _p(m,i)['aim']['react_n']>=10 else None),
 'adr':('每回合伤害 ADR',0,'',0,lambda m,i,p:_p(m,i)['basic']['adr']),
 'kast':('有贡献的回合 KAST',0,'%',0,lambda m,i,p:_p(m,i)['basic']['kast']),
}
COUNT={'spot_deaths','tag_deaths','untraded','first_deaths','blunders','bait','flash_thrown','flash_good'}
def label(k,p=''): return M[k][0].replace('{p}',p or '').strip()+('（每 24 回合）' if k in COUNT else '')
def value(m,i,k,p=''):
    try: return M[k][4](m,i,p)
    except Exception: return None
def params(m,i):
    from collections import Counter
    return dict(spot_deaths=[a for a,_ in Counter(f"{d['side']} 方 {d['pos']}" for d in _d(m,i)).most_common(6)],tag_deaths=[a for a,_ in Counter(t for d in _d(m,i) for t in d['tags']).most_common(8)])
def options(m,i):
    """这场里可以拿来当作业的指标和当前值"""
    P=params(m,i); o=[]
    for k,(n,low,u,need,_) in M.items():
        for p in (P[k] if need else ['']):
            v=value(m,i,k,p)
            if v is not None: o.append(dict(k=k,p=p,label=label(k,p),v=v,low=low,u=u))
    return o
def clean(m,i,k,p,t):
    """校验一条作业；目标必须比现状好，否则按 25% 的进步给一个"""
    if k not in M: return None
    if M[k][3] and p not in params(m,i)[k]: return None
    if not M[k][3]: p=''
    v=value(m,i,k,p)
    if v is None: return None
    low=M[k][1]
    try: t=float(t)
    except Exception: t=None
    if t is None or (low and t>=v) or (not low and t<=v) or t<0:
        t=v*(.7 if low else 1.25)
        if not low and M[k][2]=='%': t=min(95,max(t,v+5))
        if k=='flash_thrown' and v<8: t=v+4
        if k=='flash_good' and v<4: t=v+2
    return dict(metric=k,param=p,label=label(k,p),base=v,target=round(t,1) if t<100 else round(t),low=low,unit=M[k][2],map=m['map'] if k=='spot_deaths' else '',mapzh=m['mapzh'] if k=='spot_deaths' else '')
def suggest(m,i):
    """不靠 AI 的建议：挑这场最突出的几项"""
    b,u=_p(m,i)['basic'],_p(m,i)['util']; P=params(m,i); c=[]; sc=lambda k,p,s:c.append((s,k,p))
    if P['spot_deaths']:
        v=value(m,i,'spot_deaths',P['spot_deaths'][0]); sc('spot_deaths',P['spot_deaths'][0],v/3) if v>=3 else None
    for t in P['tag_deaths']:
        if t in('正面对枪输了','被 C4 炸死'): continue
        v=value(m,i,'tag_deaths',t); sc('tag_deaths',t,v/3.2) if v>=3 else None
    if u['flash']*24/_n(m,i)<5: sc('flash_thrown','',1.5-u['flash']/10)
    if (u['unused_avg'] or 0)>=350: sc('unused_util','',u['unused_avg']/320)
    v=value(m,i,'trade_rate'); sc('trade_rate','',1.2-v/30) if v is not None and v<15 else None
    v=value(m,i,'first_deaths'); sc('first_deaths','',v/4) if v>=4 else None
    v=value(m,i,'stop_ok'); sc('stop_ok','',(75-v)/12) if v is not None and v<65 else None
    v=value(m,i,'cross'); sc('cross','',v/4.5) if v is not None and v>4.5 else None
    c.sort(reverse=True); out=[]; seen=set()
    for s,k,p in c:
        if k in seen and k!='tag_deaths': continue
        seen.add(k); x=clean(m,i,k,p,None)
        if x: out.append(x)
        if len(out)>=4: break
    return out
def judge(h,m,i):
    if h.get('map') and h['map']!=m['map']: return None
    v=value(m,i,h['metric'],h.get('param',''))
    if v is None: return None
    return dict(v=v,ok=(v<=h['target']) if h['low'] else (v>=h['target']),better=(v<h['base']) if h['low'] else (v>h['base']))
