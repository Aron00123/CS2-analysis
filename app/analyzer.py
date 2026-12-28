"""demo -> 结构化分析。所有数字都在这里由代码算出，LLM 不参与计算。"""
from __future__ import annotations
import os, json, math, hashlib, statistics
from collections import defaultdict, Counter
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parent.parent
os.environ.setdefault('AWPY_DATA_DIR', str(ROOT/'mapdata'))
import polars as pl
import awpy
from awpy import Demo
import names as N
import metrics as MT

VERSION=7   # 7：道具事件多了 hits，写明每个人各受多少伤害
TR=64.0
T='terrorist'; CT='counter-terrorist'
SIDE={T:'T',CT:'CT'}
EYE,EYE_D=64.0,46.0
HEAD,HEAD_D=62.0,44.0
CHEST,CHEST_D=44.0,32.0
SMOKE_R=135.0
UNIT_M=0.01905

def rd(x,n=1):
    if x is None: return None
    x=float(x)
    return None if math.isnan(x) or math.isinf(x) else round(x,n)
def pct(a,b,n=1): return round(100*a/b,n) if b else None
def med(v,n=1): return round(float(statistics.median(v)),n) if v else None

class Engine:
    def __init__(s, path, progress=lambda p,m:None):
        s.path=str(path); s.pg=progress
        s.d=Demo(s.path)
        s.map=s.d.header.get('map_name') or '未知地图'
        s.warn=[]
    # ---------- 读取 ----------
    def load(s):
        d=s.d; s.pg(8,'读取对局事件')
        d.load('rounds','kills','damages','bomb','grenades','fires','smokes','shots','stats','players','round_economy','blinds','kill_assists')
        rs=[r for r in d.rounds.iter_rows(named=True)]
        s.knife=[r for r in rs if r['is_knife_round']]
        rs=[r for r in rs if not r['is_knife_round'] and r['freeze_end_tick'] and r['end_tick'] and r['winner_side'] in (T,CT)]
        if not rs: raise ValueError('这个 demo 里没有完整的回合，可能录像不完整或不是 5v5 对局')
        s.R=[]
        for i,r in enumerate(rs):
            nxt=rs[i+1]['start_tick'] if i+1<len(rs) else (r['official_end_tick'] or r['end_tick'])+192
            s.R.append(dict(n=i+1,raw=r['round_num'],start=r['start_tick'],fe=r['freeze_end_tick'],end=r['end_tick'],off=min(max(r['official_end_tick'] or 0,r['end_tick']),nxt) or nxt,
                            win=SIDE[r['winner_side']],reason=r['reason_name']))
        s.T0=s.R[0]['start']-8; s.T1=max(x['off'] for x in s.R)+200
        s.pg(15,'还原每一刻的位置和视角')
        cols=['x','y','z','velocity_x','velocity_y','pitch','yaw','health','armor']
        flags=['is_crouched','is_jumping','is_scoped','is_reloading','is_blinded','is_defusing','has_helmet','has_defuser','has_bomb']
        ints=['fire_grenades','smoke_grenades','he_grenades','flashbangs','decoy_grenades','equipment_value','money']
        snap=d.snapshots(start_tick=s.T0,end_tick=s.T1)
        snap=snap.filter((pl.col('steamid')>0)&pl.col('side').is_in([T,CT]))
        ids=snap.group_by('steamid').agg(pl.col('name').last(),pl.len().alias('n')).sort('steamid')
        s.ids=[r['steamid'] for r in ids.iter_rows(named=True) if r['n']>TR*20]
        s.pi={v:i for i,v in enumerate(s.ids)}
        s.name={r['steamid']:r['name'] or str(r['steamid']) for r in ids.iter_rows(named=True)}
        for q in s.ids:
            if s.name[q].strip()==str(q): s.name[q]='昵称未显示 '+str(q)[-4:]
        nT=s.T1-s.T0+1; P=len(s.ids); s.nT=nT; s.P=P
        snap=snap.filter(pl.col('steamid').is_in(s.ids))
        pi=snap['steamid'].replace_strict(s.ids,list(range(P)),return_dtype=pl.Int32).to_numpy(); ti=snap['tick'].to_numpy()-s.T0
        s.A={}
        for c in cols:
            a=np.zeros((P,nT),np.float32); a[pi,ti]=np.nan_to_num(snap[c].cast(pl.Float32).fill_null(0).to_numpy()); s.A[c]=a
        for c in flags:
            a=np.zeros((P,nT),bool); a[pi,ti]=snap[c].fill_null(False).to_numpy(); s.A[c]=a
        for c in ints:
            a=np.zeros((P,nT),np.int32); a[pi,ti]=snap[c].fill_null(0).to_numpy(); s.A[c]=a
        s.wlist=['']+sorted({N.wclean(w) for c in ('active_weapon','primary_weapon') for w in snap[c].unique().to_list() if w})
        wi={w:i for i,w in enumerate(s.wlist)}
        for c in ('active_weapon','primary_weapon'):
            u=snap[c].unique().to_list(); mp={x:wi[N.wclean(x)] if x else 0 for x in u}
            a=np.zeros((P,nT),np.int16); a[pi,ti]=np.array([mp[x] for x in snap[c].to_list()],np.int16); s.A[c]=a
        sd=np.zeros((P,nT),np.int8); sd[pi,ti]=(snap['side']==CT).cast(pl.Int8).to_numpy()+1; s.side=sd  # 1=T 2=CT
        s.alive=(s.A['health']>0)
        del snap
        # 空洞补齐：个别 tick 没记录时沿用上一刻
        have=np.zeros((P,nT),bool); have[pi,ti]=True
        s.gap=float(1-have.any(0).mean())
        idx=np.where(have,np.arange(nT)[None,:],0); np.maximum.accumulate(idx,axis=1,out=idx)
        if s.gap>0.0005:
            for k in list(s.A): s.A[k]=np.take_along_axis(s.A[k],idx,1)
            s.side=np.take_along_axis(s.side,idx,1); s.alive=np.take_along_axis(s.alive,idx,1)
        # 游戏内点位
        s.pg(28,'识别点位')
        pd_=d.ticks(['m_szLastPlaceName']); pc=[c for c in pd_.columns if c not in('tick','steamid')][0]
        pd_=pd_.filter(pl.col('steamid').is_in(s.ids)&pl.col('tick').is_between(s.T0,s.T1))
        s.plist=['']+sorted({x for x in pd_[pc].unique().to_list() if x}); mp={x:i for i,x in enumerate(s.plist)}; mp[None]=0
        a=np.zeros((P,nT),np.int16)
        a[pd_['steamid'].replace_strict(s.ids,list(range(P)),return_dtype=pl.Int32).to_numpy(),pd_['tick'].to_numpy()-s.T0]=np.array([mp[x] for x in pd_[pc].to_list()],np.int16)
        ix=np.where(a>0,np.arange(nT)[None,:],0); np.maximum.accumulate(ix,axis=1,out=ix); s.placeA=np.take_along_axis(a,ix,1)
        s.assets()
        s.teams()
    def assets(s):
        base=s.map
        try:
            s.hulls=json.loads((Path(__file__).parent/'maps'/'callouts.json').read_text())[base]
        except Exception: s.hulls=[]
        s.vis=None
        try:
            from awpy import VisibilityChecker
            mesh=None
            for p in sorted((ROOT/'mapdata').glob(f'*/geometry/{base}.mesh'),reverse=True): mesh=p; break
            s.vis=VisibilityChecker(mesh) if mesh else None
        except Exception as e: s.warn.append(f'地图模型读取失败：{e}')
        if s.vis is None: s.warn.append(f'没有 {base} 的地图模型，预瞄、反应时间和“没看到对手”这几项无法计算')
    def zone(s,x,y,z):
        for dz in (0,40,90,160,-40):
            for h in s.hulls:
                if all(a*x+b*y+c*(z+dz)<=dd+1e-3 for a,b,c,dd in h['planes']): return h['name']
        # 不在任何命名区域内：取玩家走过的最近一处命名点位
        if not hasattr(s,'_smp'):
            j=np.arange(0,s.nT,48); al=s.alive[:,j]&(s.placeA[:,j]>0)
            s._smp=(np.stack([s.A[c][:,j][al] for c in 'xyz'],1),s.placeA[:,j][al])
        if len(s._smp[1]):
            q=((s._smp[0]-np.array([x,y,z]))**2*np.array([1,1,1.5])).sum(1); k=int(q.argmin())
            if q[k]<700**2: return s.plist[s._smp[1][k]]
        return ''
    def zh(s,p): return N.place(s.map,p)
    def pplace(s,p,t):
        return s.plist[s.placeA[p,min(max(t-s.T0,0),s.nT-1)]]
    def ix(s,t): return min(max(int(t)-s.T0,0),s.nT-1)
    def rnd(s,t):
        for r in s.R:
            if r['start']<=t<=r['off']: return r
        return None
    def teams(s):
        s.team={}
        for r in s.R:
            i=s.ix(r['fe']+16); sides={p:s.side[p,i] for p in range(s.P) if s.side[p,i]}
            if not s.team: 
                s.team={p:0 if v==1 else 1 for p,v in sides.items()}; tside=1
            else:
                vote=sum((1 if (v==1)==(s.team[p]==0) else -1) for p,v in sides.items() if p in s.team)
                tside=1 if vote>=0 else 2     # 0 队当前所在方
                for p,v in sides.items(): s.team.setdefault(p,0 if v==tside else 1)
            r['side0']='T' if tside==1 else 'CT'
        sc=[0,0]
        for r in s.R:
            r['before']=sc[:]
            w=0 if r['win']==r['side0'] else 1
            r['winteam']=w; sc[w]+=1; r['after']=sc[:]
        s.score=sc
        for p in range(s.P): s.team.setdefault(p,0)
        s.members=[[p for p in range(s.P) if s.team[p]==k] for k in (0,1)]
    def pside(s,p,r): 
        o=r['side0']; return o if s.team[p]==0 else ('CT' if o=='T' else 'T')

    # ---------- 事件整理 ----------
    def events(s):
        d=s.d; s.pg(34,'整理击杀、伤害和道具')
        s.K=[]; s.postgame=Counter()
        for k in d.kills.iter_rows(named=True):
            r=s.rnd(k['tick']); v=s.pi.get(k['victim_steamid'])
            self_=k['attacker_steamid']==k['victim_steamid'] or not k['attacker_steamid']
            if v is not None and self_ and k['tick']>s.R[-1]['end']: s.postgame[v]+=1; continue   # 终场后自己摔死的不算
            if not r or v is None: continue
            a=s.pi.get(k['attacker_steamid']); 
            if a==v: a=None
            s.K.append(dict(t=k['tick'],r=r['n'],a=a,v=v,ass=s.pi.get(k['assister_steamid']),w=N.wclean(k['weapon']),hs=bool(k['headshot']),flash_ass=bool(k['assist_flash']),
              smoke=bool(k['thrusmoke']),wall=(k['penetrated'] or 0)>0,noscope=bool(k['noscope']),suicide=self_ or a is None,tk=a is not None and s.team[a]==s.team[v],
              trade=bool(k['is_trade']),traded=bool(k['victim_traded']),after=k['tick']>r['end'],
              apos=[k['attacker_x'],k['attacker_y'],k['attacker_z']],vpos=[k['victim_x'],k['victim_y'],k['victim_z']]))
        s.K.sort(key=lambda k:k['t'])
        s.D=[]
        for g in d.damages.iter_rows(named=True):
            v=s.pi.get(g['victim_steamid']); a=s.pi.get(g['attacker_steamid']); r=s.rnd(g['tick'])
            if v is None or not r: continue
            s.D.append(dict(t=g['tick'],r=r['n'],a=a,v=v,w=N.wclean(g['weapon']),dmg=min(g['dmg_health'] or 0,g['health_pre'] or 0),hg=g['hitgroup_name'],pre=g['health_pre'],post=g['health_post'],
                            tk=a is not None and s.team[a]==s.team[v]))
        s.D.sort(key=lambda h:h['t']); hp={}
        for h in s.D:   # 用上一次受伤后的剩余血量封顶，避免同一段血被重复计算
            key=(h['r'],h['v']); last=hp.get(key,100); h['pre']=min(h['pre'] or last,last); h['dmg']=min(h['dmg'],h['pre']); h['post']=min(h['post'] if h['post'] is not None else 0,h['pre']); hp[key]=h['post']
        s.death={}
        for k in s.K: s.death.setdefault((k['r'],k['v']),k['t'])
        s.B=[]
        for b in d.blinds.iter_rows(named=True):
            v=s.pi.get(b['victim_steamid']); a=s.pi.get(b['attacker_steamid']); r=s.rnd(b['tick'])
            if v is None or a is None or not r: continue
            s.B.append(dict(t=b['tick'],r=r['n'],a=a,v=v,dur=float(b['duration'] or 0),tk=s.team[a]==s.team[v],me=a==v))
        s.SM=[dict(t0=x['start_tick'],t1=x['end_tick'] or x['start_tick']+1150,a=s.pi.get(x['thrower_steamid']),p=(x['x'],x['y'],x['z'])) for x in d.smokes.iter_rows(named=True)]
        s.FI=[dict(t0=x['start_tick'],t1=x['end_tick'] or x['start_tick']+448,a=s.pi.get(x['thrower_steamid']),p=(x['x'],x['y'],x['z'])) for x in d.fires.iter_rows(named=True)]
        s.G=[]
        g=d.grenades.sort('tick')
        for key,x in g.group_by(['entity_id','entity_serial','thrower_steamid','type','start_tick'],maintain_order=True):
            a=s.pi.get(key[2]); tt=x['tick'].to_list(); r=s.rnd(tt[0])
            if a is None or not r: continue
            X,Y,Z=x['x'].to_list(),x['y'].to_list(),x['z'].to_list()
            step=max(1,len(tt)//40); path=[[tt[i],round(X[i]),round(Y[i]),round(Z[i])] for i in range(0,len(tt),step)]
            if path[-1][0]!=tt[-1]: path.append([tt[-1],round(X[-1]),round(Y[-1]),round(Z[-1])])
            typ='molotov' if key[3] in('molotov','incendiary','incgrenade') else key[3]
            z=s.zone(X[-1],Y[-1],Z[-1])
            s.G.append(dict(t=tt[0],det=tt[-1],r=r['n'],a=a,type=typ,path=path,land=[X[-1],Y[-1],Z[-1]],zone=z,frm=s.pplace(a,tt[0]),blind=[],dmg=0,tdmg=0,vict=[],hits={},kills=0,early=tt[0]<r['fe'],
                            late=tt[0]>r['end']))
        for b in s.B:
            c=[q for q in s.G if q['type']=='flashbang' and q['a']==b['a'] and abs(q['det']-b['t'])<=6]
            if c: min(c,key=lambda q:abs(q['det']-b['t']))['blind'].append(b); b['g']=True
        for h in s.D:
            if h['a'] is None: continue
            if h['w']=='hegrenade': c=[q for q in s.G if q['type']=='he' and q['a']==h['a'] and -2<=h['t']-q['det']<=8]
            elif h['w'] in('inferno','molotov','incgrenade'): 
                c=[q for q in s.G if q['type']=='molotov' and q['a']==h['a'] and -2<=h['t']-q['det']<=520]
                vi=s.ix(h['t']); c.sort(key=lambda q:math.hypot(q['land'][0]-s.A['x'][h['v'],vi],q['land'][1]-s.A['y'][h['v'],vi]))
            else: continue
            if c:
                q=c[0]
                if h['tk']: q['tdmg']+=h['dmg']
                else: 
                    q['dmg']+=h['dmg']; q['hits'][h['v']]=q['hits'].get(h['v'],0)+h['dmg']
                    if h['v'] not in q['vict']: q['vict'].append(h['v'])
                    if h['post']==0: q['kills']+=1
        s.G.sort(key=lambda q:q['t'])
        s.BM=[]
        for b in d.bomb.iter_rows(named=True):
            r=s.rnd(b['tick'])
            if r: s.BM.append(dict(t=b['tick'],r=r['n'],e=b['event'],p=s.pi.get(b['steamid']),site=b['bombsite'],pos=[b['x'],b['y'],b['z']]))
        for r in s.R:
            pl_=[b for b in s.BM if b['r']==r['n'] and b['e']=='finish_plant']; r['plant']=pl_[0]['t'] if pl_ else None
            r['site']=None
            if pl_:
                q=pl_[0]['pos']; z=s.zone(*q) if q[0] is not None else ''
                r['site']=pl_[0]['site'] or ('A' if z=='BombsiteA' else 'B' if z=='BombsiteB' else None)
                r['ppos']=q
        s.S=[]
        for q in d.shots.iter_rows(named=True):
            p=s.pi.get(q['steamid']); w=N.wclean(q['weapon']); r=s.rnd(q['tick'])
            if p is None or w not in N.GUNS or not r or q['tick']<r['fe']: continue
            s.S.append(dict(t=q['tick'],r=r['n'],p=p,w=w))
        s.S.sort(key=lambda q:(q['p'],q['t']))

    # ---------- 视线 ----------
    def eyes(s,p,i,d=False):
        A=s.A; c=A['is_crouched'][p,i]
        return np.stack([A['x'][p,i],A['y'][p,i],A['z'][p,i]+np.where(c,EYE_D,EYE)],-1)
    def part(s,p,i,hi,lo):
        A=s.A; c=A['is_crouched'][p,i]
        return np.stack([A['x'][p,i],A['y'][p,i],A['z'][p,i]+np.where(c,lo,hi)],-1)
    @staticmethod
    def angles(eye,tgt,yaw,pitch):
        dl=tgt-eye; ty=np.degrees(np.arctan2(dl[:,1],dl[:,0])); tp=-np.degrees(np.arctan2(dl[:,2],np.hypot(dl[:,0],dl[:,1])))
        dy=(ty-yaw+180)%360-180; dp=tp-pitch
        return dy,dp,np.hypot(dy*np.cos(np.radians(tp)),dp)
    def smoked(s,a,b,ticks):
        out=np.zeros(len(a),bool)
        if not len(a): return out
        t0,t1=ticks.min(),ticks.max()
        for m in s.SM:
            if m['t1']<t0 or m['t0']>t1: continue
            k=(ticks>=m['t0']+20)&(ticks<=m['t1']-40)&~out
            if not k.any(): continue
            c=np.array([m['p'][0],m['p'][1],m['p'][2]+55]); A_,B_=a[k],b[k]; dv=B_-A_; L=(dv**2).sum(1)+1e-6
            u=np.clip(((c-A_)*dv).sum(1)/L,0,1); out[k]=((A_+dv*u[:,None]-c)**2).sum(1)<SMOKE_R**2
        return out
    def sight(s):
        """逐 tick 计算每名玩家对每名敌人的可见性，再切成“看到对手”的片段。"""
        s.pg(45,'逐帧计算视线'); s.SEE={}; s.EP=[]
        if s.vis is None: return
        for ri,r in enumerate(s.R):
            s.pg(45+int(30*ri/len(s.R)),f'逐帧计算视线（第 {r["n"]}/{len(s.R)} 回合）')
            i0,i1=s.ix(r['fe']),s.ix(r['end']+64); rng=np.arange(i0,i1+1)
            for p in range(s.P):
                for e in range(s.P):
                    if s.team[p]==s.team[e]: continue
                    k=s.alive[p,rng]&s.alive[e,rng]
                    # 死亡当刻血量已为 0，补回最后一刻
                    ii=rng[k]
                    if len(ii)<2: continue
                    eye=s.eyes(p,ii); hd=s.part(e,ii,HEAD,HEAD_D)
                    dy,dp,an=s.angles(eye,hd,s.A['yaw'][p,ii],s.A['pitch'][p,ii])
                    near=(np.abs(dy)<75)&(np.abs(dp)<50)
                    if not near.any(): continue
                    jj=np.nonzero(near)[0]; los=np.zeros(len(ii),bool)
                    h=s.vis.is_visible_many(eye[jj].astype(np.float64),hd[jj].astype(np.float64)).to_numpy()
                    rest=jj[~h]; los[jj[h]]=True
                    if len(rest):
                        ch=s.part(e,ii[rest],CHEST,CHEST_D); h2=s.vis.is_visible_many(eye[rest].astype(np.float64),ch.astype(np.float64)).to_numpy(); los[rest[h2]]=True
                    q=np.nonzero(los)[0]
                    if len(q): los[q[s.smoked(eye[q],hd[q],ii[q]+s.T0)]]=False
                    fov=(np.abs(dy)<48)&(np.abs(dp)<34)
                    see=los&fov&~s.A['is_blinded'][p,ii]
                    if not see.any(): continue
                    s.SEE[(r['n'],p,e)]=(ii,see,los,an,dy,dp)
                    q=np.nonzero(see)[0]; br=np.nonzero(np.diff(ii[q])>16)[0]
                    st=np.r_[0,br+1]; en=np.r_[br,len(q)-1]
                    for n_,(a,b) in enumerate(zip(st,en)):
                        f,l=q[a],q[b]; prev=ii[q[a-1]] if a>0 else -10**9
                        dist=float(np.linalg.norm(hd[f]-eye[f]))
                        lo_before=los[max(0,f-3):f].any() if f>0 else True
                        s.EP.append(dict(r=r['n'],p=p,e=e,t0=int(ii[f])+s.T0,t1=int(ii[l])+s.T0,fresh=(ii[f]-prev)>64,peek=not lo_before,ang=float(an[f]),dy=float(dy[f]),dp=float(dp[f]),dist=dist))
        s.EP.sort(key=lambda e:e['t0'])
        s.epi=defaultdict(list)
        for e in s.EP: s.epi[(e['p'],e['e'],e['r'])].append(e)
    def seen_before(s,r,p,e,t,win,cone=999):
        """t 之前 win 个 tick 内看到对手的 tick 数和最早看到的时刻"""
        x=s.SEE.get((r,p,e))
        if not x: return 0,None
        ii,see=x[0],x[1]; k=(ii+s.T0>=t-win)&(ii+s.T0<=t)&see&(x[3]<cone)
        return int(k.sum()),(int(ii[k][0])+s.T0 if k.any() else None)

    # ---------- 枪法 ----------
    def aim(s):
        s.pg(78,'计算枪法')
        hits=defaultdict(list)
        for h in s.D:
            if h['a'] is not None and not h['tk'] and h['w'] in N.GUNS: hits[(h['a'],h['t'])].append(h)
        lastp=None; bi=0; burst=-1
        for q in s.S:
            p,t,i=q['p'],q['t'],s.ix(q['t']); w=q['w']
            if lastp and lastp['p']==p and lastp['w']==w and t-lastp['t']<=14 and lastp['r']==q['r']: bi+=1
            else: bi=1; burst+=1
            q['bi']=bi; q['burst']=burst; lastp=q
            q['spd']=float(math.hypot(s.A['velocity_x'][p,i],s.A['velocity_y'][p,i])); q['air']=bool(s.A['is_jumping'][p,i])
            mx=N.MAXSPEED.get(w,230)
            if w=='awp' and s.A['is_scoped'][p,i]: mx=100
            q['still']=q['spd']<=0.34*mx and not q['air']; q['duck']=bool(s.A['is_crouched'][p,i])
            hh=hits.get((p,t),[]); q['hit']=bool(hh); q['hs']=any(h['hg']=='head' for h in hh); q['dmg']=sum(h['dmg'] for h in hh)
            tgt=None; best=999
            for e in s.members[1-s.team[p]]:
                x=s.SEE.get((q['r'],p,e))
                if not x: continue
                j=np.searchsorted(x[0],i); 
                if j>=len(x[0]) or abs(x[0][j]-i)>1: continue
                if x[1][max(0,j-20):j+1].any() and x[3][j]<best: best=float(x[3][j]); tgt=e
            if hh: tgt=hh[0]['v']; best=min(best,3.0)
            q['tgt']=tgt; q['eng']=bool(hh) or (tgt is not None and best<9)
            if tgt is not None: q['dist']=float(math.dist((s.A['x'][p,i],s.A['y'][p,i],s.A['z'][p,i]),(s.A['x'][tgt,i],s.A['y'][tgt,i],s.A['z'][tgt,i])))
            else: q['dist']=None
        s.shots_by=defaultdict(list)
        for q in s.S: s.shots_by[q['p']].append(q)
        s.shot_t={p:np.array([q['t'] for q in v]) for p,v in s.shots_by.items()}
        # 每次“刚看到对手”之后的反应
        for e in s.EP:
            p=e['p']; arr=s.shot_t.get(p); e['shot']=e['dmg']=None
            i=s.ix(e['t0']); e['gun']=s.wlist[s.A['active_weapon'][p,i]] in N.GUNS
            if arr is not None and len(arr):
                j=np.searchsorted(arr,e['t0']); 
                e['pre']=bool(j>0 and e['t0']-arr[j-1]<24)
                while j<len(arr) and arr[j]<=min(e['t1']+16,e['t0']+128):
                    q=s.shots_by[p][j]
                    if q['tgt']==e['e'] and q['eng']: e['shot']=int(arr[j])-e['t0']; break
                    j+=1
            else: e['pre']=False
            for h in s.D:
                if h['a']==p and h['v']==e['e'] and e['t0']<=h['t']<=e['t0']+160 and h['w'] in N.GUNS: e['dmg']=h['t']-e['t0']; break
    def aim_stats(s,p,side=None):
        f=lambda q: side is None or s.pside(p,s.R[q['r']-1])==side
        S=[q for q in s.shots_by.get(p,[]) if f(q)]; E=[q for q in S if q['eng']]
        o={'shots':len(S),'eng_shots':len(E),'hits':sum(q['hit'] for q in S),'acc':pct(sum(q['hit'] for q in S),len(S)),'eng_acc':pct(sum(q['hit'] for q in E),len(E))}
        H=[q for q in S if q['hit']]; o['head_rate']=pct(sum(q['hs'] for q in H),len(H))
        F=[q for q in E if q['bi']==1]; o['first_acc']=pct(sum(q['hit'] for q in F),len(F)); o['first_n']=len(F)
        C=[q for q in F if q['w'] in N.RIFLE|{'deagle','awp','ssg08','revolver'}]
        o['stop_n']=len(C); o['stop_ok']=pct(sum(q['still'] for q in C),len(C)); o['stop_spd']=med([q['spd'] for q in C],0)
        mv=[q for q in C if not q['still']]; st=[q for q in C if q['still']]
        o['acc_still']=pct(sum(q['hit'] for q in st),len(st)); o['acc_move']=pct(sum(q['hit'] for q in mv),len(mv)); o['n_still']=len(st); o['n_move']=len(mv)
        R=[q for q in E if q['w'] in N.RIFLE]; o['spray']=[]
        for lab,a,b in (('第 1 发',1,1),('第 2–4 发',2,4),('第 5–9 发',5,9),('第 10 发以后',10,99)):
            k=[q for q in R if a<=q['bi']<=b]; o['spray'].append(dict(k=lab,n=len(k),acc=pct(sum(q['hit'] for q in k),len(k))))
        bl=Counter(q['burst'] for q in R); o['bursts']=dict(tap=sum(v<=2 for v in bl.values()),burst=sum(3<=v<=5 for v in bl.values()),spray=sum(v>=6 for v in bl.values()))
        EP=[e for e in s.EP if e['p']==p and f(e) and e['gun'] and e['fresh']]
        PK=[e for e in EP if e['peek'] and e['dist']<3200 and e['ang']<45 and (e['shot'] is not None or e['dmg'] is not None)]
        o['cross']=med([e['ang'] for e in PK]); o['cross_h']=med([abs(e['dy']) for e in PK]); o['cross_v']=med([abs(e['dp']) for e in PK]); o['cross_n']=len(PK)
        o['cross_low']=pct(sum(e['dp']<-1.5 for e in PK),len(PK)); o['cross_high']=pct(sum(e['dp']>1.5 for e in PK),len(PK))
        RT=[e['shot']/TR*1000 for e in EP if e['shot'] is not None and not e['pre'] and e['shot']>=6]
        o['react']=med(RT,0); o['react_n']=len(RT); TD=[e['dmg']/TR*1000 for e in EP if e['dmg'] is not None and not e['pre'] and e['dmg']>=6]
        o['ttd']=med(TD,0); o['ttd_n']=len(TD)
        o['prefire']=sum(1 for e in EP if e['shot'] is not None and (e['pre'] or e['shot']<6))
        wp=defaultdict(list)
        for q in S: wp[q['w']].append(q)
        kc=Counter(k['w'] for k in s.K if k['a']==p and not k['tk'] and f(k)); kh=Counter(k['w'] for k in s.K if k['a']==p and not k['tk'] and k['hs'] and f(k)); dc=Counter()
        for h in s.D:
            if h['a']==p and not h['tk'] and f(h): dc['molotov' if h['w']=='inferno' else h['w']]+=h['dmg']
        o['weapons']=sorted([dict(w=N.weapon(w),cls=N.wclass(w),kills=kc.get(w,0),hs=kh.get(w,0),dmg=dc.get(w,0),shots=len(v),acc=pct(sum(q['hit'] for q in v if q['eng']),sum(q['eng'] for q in v))) for w,v in wp.items()],key=lambda x:(-x['kills'],-x['dmg']))
        o['dist']=[]
        for lab,a,b in (('近距离 <10 米',0,525),('中距离 10–20 米',525,1050),('中远 20–35 米',1050,1837),('远距离 >35 米',1837,1e9)):
            k=[q for q in E if q['dist'] is not None and a<=q['dist']<b]
            kk=[x for x in s.K if x['a']==p and not x['tk'] and f(x) and x['w'] in N.GUNS and a<=math.dist(x['apos'],x['vpos'])<b]; dd=[x for x in s.K if x['v']==p and x['a'] is not None and not x['tk'] and f(x) and x['w'] in N.GUNS and a<=math.dist(x['apos'],x['vpos'])<b]
            o['dist'].append(dict(k=lab,shots=len(k),acc=pct(sum(q['hit'] for q in k),len(k)),kills=len(kk),deaths=len(dd)))
        return o

    # ---------- 死亡归因 ----------
    PRIORITY=['队友误杀','摔死/自己炸死','被 C4 炸死','被道具炸死/烧死','被队友闪白','被敌人闪白','切着刀或道具','换弹时被打','背后/侧面被打','穿烟/穿墙被打','同时面对多人','残血对枪','移动中开枪','看到了没开枪','先开枪没打赢','武器劣势','被对手先手','正面对枪输了']
    def deaths(s):
        s.pg(84,'分析每次死亡'); s.DE=[]
        for k in s.K:
            if k['after'] and k['suicide']: continue
            v,a,t,r=k['v'],k['a'],k['t'],s.R[k['r']-1]; i=s.ix(t-1); tags=[]; info={}
            info['hp']=0; pre=[h for h in s.D if h['v']==v and h['r']==k['r'] and h['t']<=t]; 
            fight=[h for h in pre if h['t']>=t-192]; hp0=fight[0]['pre'] if fight else 100; info['hp']=int(hp0)
            info['weapon']=s.wlist[s.A['active_weapon'][v,i]]; info['pos']=s.pplace(v,t); info['kpos']=s.pplace(a,t) if a is not None else ''
            u=dict(flash=int(s.A['flashbangs'][v,i]),smoke=int(s.A['smoke_grenades'][v,i]),he=int(s.A['he_grenades'][v,i]),fire=int(s.A['fire_grenades'][v,i])); info['util']=u
            info['util_val']=u['flash']*200+u['smoke']*300+u['he']*300+u['fire']*(400 if s.pside(v,r)=='T' else 500)
            mates=[m for m in s.members[s.team[v]] if m!=v and s.alive[m,i]]; foes=[e for e in s.members[1-s.team[v]] if s.alive[e,i]]
            info['alive']=[len(mates)+1,len(foes)]
            ds=sorted((math.dist([s.A[c][v,i] for c in 'xyz'],[s.A[c][m,i] for c in 'xyz']),m) for m in mates); info['mate']=round(ds[0][0]*UNIT_M) if ds else None; info['mate_p']=ds[0][1] if ds else None
            info['traded']=k['traded']; info['dist']=round(math.dist(k['apos'],k['vpos'])*UNIT_M) if a is not None and None not in k['apos'] else None
            if k['tk']: tags.append('队友误杀')
            elif k['w']=='planted_c4': tags.append('被 C4 炸死')
            elif k['suicide']: tags.append('被 C4 炸死' if (r['plant'] and r['reason']=='target_bombed' and abs(t-r['end'])<40) else '摔死/自己炸死')
            elif k['w'] in('hegrenade','inferno','molotov','incgrenade'): tags.append('被道具炸死/烧死')
            else:
                for b in s.B:
                    if b['v']==v and b['t']<=t and b['t']+b['dur']*TR>t+13 and b['dur']>=0.7: tags.append('被队友闪白' if b['tk'] else '被敌人闪白'); info['flasher']=b['a']; break
                aw=info['weapon']
                if aw and aw not in N.GUNS: tags.append('切着刀或道具')
                if s.A['is_reloading'][v,i]: tags.append('换弹时被打')
                eye=s.eyes(v,np.array([i])); hd=s.part(a,np.array([i]),HEAD,HEAD_D); dy,_,an=s.angles(eye,hd,s.A['yaw'][v,[i]],s.A['pitch'][v,[i]]); info['ang']=round(float(abs(dy[0])))
                firsthit=next((h['t'] for h in fight if h['a']==a),t); j=s.ix(firsthit-1)
                dy0=s.angles(s.eyes(v,np.array([j])),s.part(a,np.array([j]),HEAD,HEAD_D),s.A['yaw'][v,[j]],s.A['pitch'][v,[j]])[0]
                n,ft=s.seen_before(k['r'],v,a,t,160); n2,ft2=s.seen_before(k['r'],a,v,t,160)
                if abs(dy0[0])>60 and n<8: tags.append('背后/侧面被打')
                if k['smoke'] or k['wall']: tags.append('穿烟/穿墙被打')
                att={h['a'] for h in fight if h['a'] is not None and not h['tk']}
                vis_n=[e for e in foes if s.seen_before(k['r'],v,e,t,48)[0]>6 and s.seen_before(k['r'],e,v,t,48)[0]>6]
                if len(att)>=2 or len(set(vis_n)|{a})>=2: tags.append('同时面对多人'); info['foes']=len(set(vis_n)|att|{a})
                if hp0<=40: tags.append('残血对枪')
                sh=[q for q in s.shots_by.get(v,[]) if t-128<=q['t']<=t and q['eng']]; info['shots']=len(sh); info['hits']=sum(q['hit'] for q in sh)
                fs=[q for q in sh if q['bi']==1]
                if fs and sum(not q['still'] for q in fs)>len(fs)/2 and any(q['w'] in N.RIFLE|N.SNIPER|{'deagle'} for q in fs): tags.append('移动中开枪')
                if ft: info['saw']=round((t-ft)/TR*1000)
                if ft2: info['ksaw']=round((t-ft2)/TR*1000)
                if s.vis is not None and aw in N.GUNS and s.seen_before(k['r'],v,a,t,160,25)[0]>=26 and not any(t-160<=q['t']<=t for q in s.shots_by.get(v,[])): tags.append('看到了没开枪')
                ksh=[q for q in s.shots_by.get(a,[]) if t-128<=q['t']<=t and q['tgt']==v]
                if sh and ksh and sh[0]['t']<ksh[0]['t']-3: tags.append('先开枪没打赢')
                cls=lambda w: 2 if w in N.RIFLE|N.SNIPER else 1 if w in N.SMG|N.HEAVY else 0
                if aw in N.GUNS and cls(aw)<cls(k['w']) and cls(k['w'])==2: tags.append('武器劣势')
                if not tags or tags==['武器劣势']:
                    if ft2 and (not ft or ft2<ft-12): tags.append('被对手先手')
                if not tags: tags.append('正面对枪输了')
            tags.sort(key=s.PRIORITY.index); info['alone']=bool(mates) and (info['mate'] or 0)>18
            nt=[]
            if not k['traded'] and a is not None and not k['tk']:
                nt.append('最近的队友在 %d 米外，补不到'%info['mate'] if info['alone'] else '残局无人可补' if not mates else '队友在 %d 米内但没补上'%max(info['mate'],1))
            if info['util_val']>=500: nt.append('死时还有 $%d 道具没用'%info['util_val'])
            s.DE.append(dict(t=t,r=k['r'],v=v,a=a,w=k['w'],hs=k['hs'],tags=tags,notes=nt,info=info,side=s.pside(v,r),first=False))
        for r in s.R:
            x=[e for e in s.DE if e['r']==r['n'] and e['t']<=r['end']]
            if x: x[0]['first']=True
        cnt=Counter((e['v'],e['side'],e['info']['pos']) for e in s.DE)
        for e in s.DE:
            c=cnt[(e['v'],e['side'],e['info']['pos'])]; e['repeat']=c
            if c>=3: e['notes'].append(f'这个点位本场{e["side"]}方死了 {c} 次')

    # ---------- 补枪 / 残局 / 经济 ----------
    def situational(s):
        s.pg(89,'统计补枪、残局和经济'); s.TR=[]; s.CL=[]; s.EC=[]
        for k in s.K:
            if k['suicide'] or k['tk'] or k['a'] is None: continue
            i=s.ix(k['t']); a=k['a']; dead=next((x for x in s.K if x['r']==k['r'] and x['v']==a and k['t']<=x['t']<=k['t']+336),None)
            for m in s.members[s.team[k['v']]]:
                if m==k['v'] or not s.alive[m,i]: continue
                dd=math.dist([s.A[c][m,i] for c in 'xyz'],[s.A[c][k['v'],s.ix(k['t']-1)] for c in 'xyz'])
                see=s.seen_before(k['r'],m,a,k['t']+192,256)[0]>10
                if dd<950 or see: s.TR.append(dict(t=k['t'],r=k['r'],p=m,dead=k['v'],k=a,dist=round(dd*UNIT_M),by_me=bool(dead and dead['a']==m),team=bool(dead)))
        for r in s.R:
            al=[set(p for p in s.members[x] if s.alive[p,s.ix(r['fe']+16)]) for x in (0,1)]; done=set()
            for k in [k for k in s.K if k['r']==r['n'] and k['t']<=r['end']]:
                al[s.team[k['v']]].discard(k['v'])
                for x in (0,1):
                    if len(al[x])==1 and al[1-x] and x not in done:
                        p=next(iter(al[x])); done.add(x); ks=sum(1 for q in s.K if q['r']==r['n'] and q['a']==p and not q['tk'] and k['t']<q['t']<=r['end'])
                        dt=s.death.get((r['n'],p)); s.CL.append(dict(r=r['n'],p=p,t=k['t'],vs=len(al[1-x]),win=r['winteam']==x,kills=ks,saved=not(dt and dt<=r['off']) and r['winteam']!=x))
        ec={(e['round_num'],SIDE.get(e['side'])):e for e in s.d.round_economy.iter_rows(named=True)}
        for r in s.R:
            row={'r':r['n'],'team':[]}; b0,b1=s.ix(r['fe']),s.ix(min(r['fe']+1300,r['end']))
            def at(p):   # 购买时间结束前装备价值最高的那一刻（有人开局后才补买）
                v=np.where(s.alive[p,b0:b1+1],s.A['equipment_value'][p,b0:b1+1],-1); return b0+int(v.argmax())
            for x in (0,1):
                sd=r['side0'] if x==0 else ('CT' if r['side0']=='T' else 'T'); e=ec.get((r['raw'],sd)) or {}
                pl_=[dict(p=p,eq=int(s.A['equipment_value'][p,i]),money=int(s.A['money'][p,i]),w=s.wlist[s.A['primary_weapon'][p,i]],
                     u=[int(s.A[c][p,b0:i+1].max()) for c in('flashbangs','smoke_grenades','he_grenades','fire_grenades')],arm=int(s.A['armor'][p,i]),helm=bool(s.A['has_helmet'][p,i]),kit=bool(s.A['has_defuser'][p,i])) for p in s.members[x] if s.side[p,b0] for i in [at(p)]]
                tot=sum(q['eq'] for q in pl_); buy='pistol' if e.get('buy_type')=='pistol' else 'eco' if tot<5000 else 'force' if tot<20000 else 'full'
                row['team'].append(dict(side=sd,eq=tot,buy=buy,pl=pl_))
            s.EC.append(row); r['eco']=row
        for row in s.EC:
            for tm in row['team']:
                eq=[q['eq'] for q in tm['pl']]
                for q in tm['pl']:
                    q['flag']=None; oth=[z['eq'] for z in tm['pl'] if z is not q]
                    if tm['buy']=='pistol' or not oth: continue
                    m=statistics.median(oth)
                    if q['eq']>=3500 and m<=1800: q['flag']='全队 ECO 时单独起全枪'
                    elif q['eq']<=1500 and m>=3800 and q['money']>=2500: q['flag']='全队全起时没买，手里还有 $%d'%q['money']
                    elif q['eq']>=3500 and sum(q['u'])==0 and q['money']>=600: q['flag']='全起但没买道具，还剩 $%d'%q['money']
                    elif q['eq']>=2500 and q['arm']==0 and q['money']>=650: q['flag']='买了枪没买甲，还剩 $%d'%q['money']

    def util_stats(s,p,side=None):
        f=lambda q: side is None or s.pside(p,s.R[q['r']-1])==side
        G=[g for g in s.G if g['a']==p and f(g) and not g['early']]; F=[g for g in G if g['type']=='flashbang']; o={}
        en=[b for g in F for b in g['blind'] if not b['tk']]; tm=[b for g in F for b in g['blind'] if b['tk'] and not b['me']]; me=[b for g in F for b in g['blind'] if b['me']]
        o['flash']=len(F); o['fl_en']=sum(b['dur']>=1.1 for b in en); o['fl_en_all']=len(en); o['fl_en_dur']=rd(np.mean([b['dur'] for b in en]) if en else 0,1); o['fl_tm']=sum(b['dur']>=1.1 for b in tm); o['fl_me']=sum(b['dur']>=1.1 for b in me)
        o['fl_good']=sum(any((not b['tk']) and b['dur']>=1.1 for b in g['blind']) for g in F); o['fl_rate']=pct(o['fl_good'],len(F),0)
        o['fl_kill']=0
        for b in en:
            if any(k['v']==b['v'] and k['r']==b['r'] and b['t']<=k['t']<=b['t']+b['dur']*TR+16 and k['a'] is not None and s.team[k['a']]==s.team[p] for k in s.K): o['fl_kill']+=1
        H=[g for g in G if g['type']=='he']; M=[g for g in G if g['type']=='molotov']; Sm=[g for g in G if g['type']=='smoke']
        o['he']=len(H); o['he_dmg']=sum(g['dmg'] for g in H); o['he_avg']=rd(o['he_dmg']/len(H) if H else 0,1); o['fire']=len(M); o['fire_dmg']=sum(g['dmg'] for g in M); o['fire_avg']=rd(o['fire_dmg']/len(M) if M else 0,1); o['smoke']=len(Sm)
        o['tdmg']=sum(g['tdmg'] for g in H+M)
        D=[e for e in s.DE if e['v']==p and f(e)]; o['unused']=sum(e['info']['util_val'] for e in D); o['unused_avg']=rd(o['unused']/len(D) if D else 0,0); o['unused_n']=sum(e['info']['util_val']>=500 for e in D); o['deaths']=len(D)
        nr=sum(1 for r in s.R if side is None or s.pside(p,r)==side); o['per_round']=rd(len(G)/nr if nr else 0,2)
        o['list']=[dict(r=g['r'],t=g['t'],type=g['type'],zone=s.zh(g['zone']),frm=s.zh(g['frm']),en=[[b['v'],rd(b['dur'])] for b in g['blind'] if not b['tk']],tm=[[b['v'],rd(b['dur'])] for b in g['blind'] if b['tk']],dmg=g['dmg'],tdmg=g['tdmg'],clock=s.clock(g['r'],g['t'])) for g in G] if side is None else None
        return o

    def clock(s,rn,t):
        r=s.R[rn-1]
        if r['plant'] and t>=r['plant']: return '下包后 %d 秒'%round((t-r['plant'])/TR)
        left=s.rtime-(t-r['fe'])/TR; left=max(0,min(s.rtime,left)); return '%d:%02d'%(int(left)//60,int(left)%60)

    # ---------- 战术标签 ----------
    def tactics(s):
        for r in s.R:
            n=r['n']; ts=s.members[0] if r['side0']=='T' else s.members[1]; cs=s.members[1] if r['side0']=='T' else s.members[0]
            pos={}
            for sec in (10,20,30,45,60,75,90,105):
                t=int(r['fe']+sec*TR)
                if t>=min(r['end'],r['plant'] or 10**9): break
                i=s.ix(t); pos[sec]={sd:Counter(s.zh(s.pplace(p,t)) for p in g if s.alive[p,i]) for sd,g in(('T',ts),('CT',cs))}
            if r['plant']:
                i=s.ix(r['plant']); pos['下包时']={sd:Counter(s.zh(s.pplace(p,r['plant'])) for p in g if s.alive[p,i]) for sd,g in(('T',ts),('CT',cs))}
            r['pos']={str(k):{a:dict(b) for a,b in v.items()} for k,v in pos.items()}
            fc=[h['t'] for h in s.D if h['r']==n and h['a'] is not None and not h['tk'] and h['w'] in N.GUNS and h['t']>=r['fe']]; r['contact']=min(fc) if fc else None
            tg=[g for g in s.G if g['r']==n and g['a'] in ts and not g['early'] and g['t']<=r['end']]; best=[]
            for g in tg:
                w=[x for x in tg if g['t']<=x['t']<=g['t']+640]
                if len(w)>len(best): best=w
            r['exec']=[x for x in best] if len(best)>=3 else []
            # T 首次踏进包点
            ent={}
            for site in('A','B'):
                try: z=s.plist.index('Bombsite'+site)
                except ValueError: continue
                i0,i1=s.ix(r['fe']),s.ix(min(r['end'],r['plant'] or r['end'])); m=(s.placeA[ts,i0:i1]==z)&s.alive[ts,i0:i1]; c=m.sum(0); q=np.nonzero(c>=2)[0]
                if len(q): ent[site]=(q[0])/TR
            r['entry']={k:round(v) for k,v in ent.items()}
            site=r['site'] or (min(ent,key=ent.get) if ent else None); ref=(r['plant']-r['fe'])/TR if r['plant'] else (min(ent.values()) if ent else None)
            buyT=next(x for x in r['eco']['team'] if x['side']=='T')['buy']; lab=[]
            if ref is not None:
                lab.append(('快攻' if ref<38 else '中速进攻' if ref<65 else '慢打后期提速')+(f' {site} 点' if site else ''))
                if r['exec'] and len(r['exec'])>=4: lab.append('道具爆弹')
            else: lab.append('没能进点')
            r['label']='，'.join(lab)+('（ECO）' if buyT=='eco' else '（手枪局）' if buyT=='pistol' else ''); r['asite']=site; r['ref']=ref

    # ---------- 胜率影响、下饭操作、高光 ----------
    pwin=staticmethod(MT.pwin)
    def impact(s):
        s.swing=np.zeros(s.P); s.swr=defaultdict(float); s.ksw={}
        for r in s.R:
            n=r['n']; i=s.ix(r['fe']+16); al={sd:{p for p in range(s.P) if s.alive[p,i] and s.pside(p,r)==sd} for sd in('T','CT')}
            eq={t['side']:t['eq'] for t in r['eco']['team']}; e=eq.get('T',0)-eq.get('CT',0); planted=False; P=s.pwin(len(al['T']),len(al['CT']),False,e)
            def give(p,v): s.swing[p]+=v; s.swr[(n,p)]+=v
            seq=[(k['t'],1,k) for k in s.K if k['r']==n and k['t']<=r['end']]
            if r['plant']: seq.append((r['plant'],0,next((b['p'] for b in s.BM if b['r']==n and b['e']=='finish_plant'),None)))
            for t,ty,k in sorted(seq,key=lambda x:x[:2]):
                if ty==0:
                    planted=True; q=s.pwin(len(al['T']),len(al['CT']),True,e)
                    if k is not None: give(k,(q-P)*.4)
                    P=q; continue
                v=k['v']; sd=s.pside(v,r); al[sd].discard(v); q=s.pwin(len(al['T']),len(al['CT']),planted,e); d=(q-P) if sd=='CT' else (P-q); P=q; d=max(d,0); s.ksw[id(k)]=d
                give(v,-d*(.55 if k['traded'] else 1))
                if k['tk'] and k['a'] is not None: give(k['a'],-d)
                elif k['a'] is not None:
                    dm=defaultdict(float)
                    for h in s.D:
                        if h['r']==n and h['v']==v and h['a'] is not None and not h['tk'] and h['t']<=t: dm[h['a']]+=h['dmg']
                    fl=[b for b in s.B if b['v']==v and not b['tk'] and b['a']!=k['a'] and b['t']<=t<=b['t']+b['dur']*TR and b['dur']>=1]; pot=d
                    if fl: give(fl[-1]['a'],d*.15); pot=d*.85
                    give(k['a'],pot*.6); tot=sum(dm.values()) or 1
                    if not dm: give(k['a'],pot*.4)
                    for p,x in dm.items(): give(p,pot*.4*x/tot)
            if r['reason']=='bomb_defused':
                df=next((b['p'] for b in s.BM if b['r']==n and b['e'] in('finish_defuse','defused') and b['p'] is not None),None)
                if df is not None: give(df,P*.6)
    def evid(s,evs,rn,kind,t,p=None):
        """把某一刻对应到时间线里的事件编号"""
        c=[e for e in evs[rn] if e['k']==kind and abs(e['t']-t)<=2 and (p is None or p in(e.get('a'),e.get('v')))]
        return c[0]['id'] if c else None
    def blunders(s,evs):
        L=[]
        def add(r,t,p,kind,sev,text,eid=None): L.append(dict(r=r,t=int(t),p=p,kind=kind,sev=sev,text=text,ev=eid,clock=s.clock(r,t)))
        nm=lambda p:'{%d}'%p
        for g in s.G:
            if g['type']!='flashbang' or g['early']: continue
            tm=[b for b in g['blind'] if b['tk'] and not b['me'] and b['dur']>=1.8]; en=[b for b in g['blind'] if not b['tk'] and b['dur']>=1.1]
            dead=[b for b in tm if any(k['v']==b['v'] and b['t']<=k['t']<=b['t']+b['dur']*TR and not k['suicide'] for k in s.K)]
            e=s.evid(evs,g['r'],'nade',g['t'],g['a'])
            if dead: add(g['r'],g['det'],g['a'],'闪白队友害死人',5,'闪光弹闪到%s，对方趁机把%s打死'%('、'.join('%s %.1f 秒'%(nm(b['v']),b['dur']) for b in tm),'、'.join(nm(b['v']) for b in dead)),e)
            elif len(tm)>=2 and len(tm)>len(en): add(g['r'],g['det'],g['a'],'一颗闪废掉自己人',3,'闪光弹闪到%s，只有效闪到 %d 名敌人'%('、'.join('%s %.1f 秒'%(nm(b['v']),b['dur']) for b in tm),len(en)),e)
            me=[b for b in g['blind'] if b['me'] and b['dur']>=1.5]
            if me and any(k['v']==g['a'] and me[0]['t']<=k['t']<=me[0]['t']+me[0]['dur']*TR and not k['suicide'] for k in s.K): add(g['r'],g['det'],g['a'],'自己闪瞎自己后被打死',5,'自己的闪光弹闪到自己 %.1f 秒，期间被击杀'%me[0]['dur'],e)
        for g in s.G:
            if g['type'] in('he','molotov') and g['tdmg']>=30 and not g['early']: add(g['r'],g['det'],g['a'],'道具炸队友',4 if g['tdmg']>=60 else 3,'%s对队友造成 %d 伤害'%('手雷' if g['type']=='he' else '燃烧弹',g['tdmg']),s.evid(evs,g['r'],'nade',g['t'],g['a']))
        for k in s.K:
            if k['tk'] and k['a'] is not None: add(k['r'],k['t'],k['a'],'击杀队友',5,'用 %s 打死了队友%s'%(N.weapon(k['w']),nm(k['v'])),s.evid(evs,k['r'],'kill',k['t'],k['v']))
        for d in s.DE:
            r=s.R[d['r']-1]; i=d['info']; v=d['v']; e=s.evid(evs,d['r'],'kill',d['t'],v); a,b=i['alive']; T0=d['tags']
            if d['t']>r['end']+TR and '被 C4 炸死' not in T0: continue
            pos=s.zh(i['pos'])
            if '摔死/自己炸死' in T0: add(d['r'],d['t'],v,'自己把自己弄死',4,'在%s非战斗死亡（%s）'%(pos,N.weapon(d['w'])),e); continue
            if '被 C4 炸死' in T0: add(d['r'],d['t'],v,'被 C4 炸死',3,'没跑出爆炸范围，死在%s，身上装备约 $%d'%(pos,int(s.A['equipment_value'][v,s.ix(d['t']-1)])),e); continue
            if '队友误杀' in T0: continue
            if a-b>=2 and not d['info']['traded'] and i['alone'] and d['a'] is not None: add(d['r'],d['t'],v,'多打少还单走送掉',4,'%d 打 %d 的优势下独自在%s被%s击杀，最近的队友在 %d 米外'%(a,b,pos,nm(d['a']),i['mate']),e)
            if '切着刀或道具' in T0 and i['weapon'] not in('c4',):
                add(d['r'],d['t'],v,'没拿枪被打死',3 if i['weapon'] in N.NADE_W|{'flashbang','smokegrenade'} else 4,'手里拿着%s，在%s被%s击杀'%(N.weapon(i['weapon']),pos,nm(d['a'])),e)
            if '换弹时被打' in T0: add(d['r'],d['t'],v,'换弹时被打死',2,'在%s换弹，被%s击杀'%(pos,nm(d['a'])),e)
            if '看到了没开枪' in T0 and (i.get('saw') or 0)>=700 and i['hp']>40: add(d['r'],d['t'],v,'看着敌人不开枪',3,'%s进入视野约 %.1f 秒，一枪没开就被击杀'%(nm(d['a']),min(i['saw'],2500)/1000),e)
            if (i.get('shots') or 0)>=8 and not i.get('hits') and (i['dist'] or 99)<=15: add(d['r'],d['t'],v,'近距离全打空',3,'距离 %d 米，对着敌人开了 %d 枪一发没中，被%s击杀'%(i['dist'],i['shots'],nm(d['a'])),e)
            if i['util_val']>=900 and a>=2: add(d['r'],d['t'],v,'带着一身道具死',2,'死时还有 $%d 的道具没用'%i['util_val'],e)
            if d['first'] and d['side']=='T' and s.A['has_bomb'][v,s.ix(d['t']-2)] and i['alone']: add(d['r'],d['t'],v,'带包单走首死',4,'背着 C4 第一个死在%s，最近的队友在 %d 米外'%(pos,i['mate']),e)
        # 队友就在身边被打死，自己没有任何反应
        for x in s.TR:
            if x['team'] or x['dist']>6: continue
            i=s.ix(x['t']); m=x['p']; dt=s.death.get((x['r'],m)); r=s.R[x['r']-1]
            if (dt and dt<=x['t']+320) or x['t']+200>r['end'] or s.A['is_blinded'][m,i] or s.A['health'][m,i]<50: continue
            if not any(x['t']-64<=q['t']<=x['t']+256 for q in s.shots_by.get(m,[])) and s.seen_before(x['r'],m,x['k'],x['t']+192,192,40)[0]>=20: add(x['r'],x['t'],m,'眼看队友死没补枪',3,'%s在 %d 米内被%s击杀，自己看得到凶手，4 秒内一枪没开'%(nm(x['dead']),max(1,x['dist']),nm(x['k'])),s.evid(evs,x['r'],'kill',x['t'],x['dead']))
        for r in s.R:
            for t in r['eco']['team']:
                for q in t['pl']:
                    if q['flag'] and ('单独起' in q['flag'] or '没买，' in q['flag']): add(r['n'],r['fe'],q['p'],'经济不跟队',3,q['flag'])
            if r['reason']=='target_bombed' and r['plant']:
                i=s.ix(r['end']-32); T_=[p for p in range(s.P) if s.pside(p,r)=='T' and s.alive[p,i]]; C_=[p for p in range(s.P) if s.pside(p,r)=='CT' and s.alive[p,i]]
                last=max((k['t'] for k in s.K if k['r']==r['n'] and s.pside(k['v'],r)=='T' and k['t']<=r['end']),default=None)
                if not T_ and C_ and last: add(r['n'],last,C_[0],'T 全灭了包还是炸了',3,'T 方全灭时离爆炸还有 %.0f 秒，CT 还有 %d 人，没拆成%s'%((r['end']-last)/TR,len(C_),'' if any(s.A['has_defuser'][p,s.ix(last)] for p in C_) else '，活着的人都没有钳子'))
        # 同一人同一刻只留最严重的一条
        L.sort(key=lambda x:(-x['sev'],x['t'])); out=[]
        for x in L:
            if any(y['p']==x['p'] and y['r']==x['r'] and abs(y['t']-x['t'])<=96 for y in out): continue
            out.append(x)
        out.sort(key=lambda x:x['t'])
        for i,x in enumerate(out): x['id']='B%d'%(i+1)
        return out
    def highlights(s,evs):
        L=[]
        for r in s.R:
            for p in range(s.P):
                ks=[k for k in s.K if k['r']==r['n'] and k['a']==p and not k['tk'] and k['t']<=r['end']]; cl=next((c for c in s.CL if c['r']==r['n'] and c['p']==p and c['win']),None); sw=s.swr.get((r['n'],p),0); won=r['winteam']==s.team[p]
                if len(ks)>=3 or (cl and cl['vs']>=2) or (sw>=.55 and won and ks):
                    tx=[]
                    if cl: tx.append('1 打 %d 残局获胜'%cl['vs'])
                    if ks: tx.append('%d 杀（%s）'%(len(ks),'、'.join(N.weapon(w) for w in dict.fromkeys(k['w'] for k in ks))))
                    tx.append('这回合%s'%('赢了' if won else '还是输了')); L.append(dict(r=r['n'],t=(ks[0]['t'] if ks else cl['t']),p=p,text='，'.join(tx),val=round(sw,2),n=len(ks),won=won,ev=[e for e in (s.evid(evs,r['n'],'kill',k['t'],p) for k in ks) if e],clock=s.clock(r['n'],ks[0]['t'] if ks else cl['t'])))
        L.sort(key=lambda x:-(x['val']+.25*(x['n']>=4)+.1*x['won'])); L=L[:14]; L.sort(key=lambda x:x['t'])
        for i,x in enumerate(L): x['id']='H%d'%(i+1)
        return L
    def roles(s):
        """按实际打法认职责（不是选手自己报的位置）。T 方和 CT 方分开，回合太少就不认。"""
        s.role={}; nm=s.plist; cen={}
        for site in('A','B'):
            if 'Bombsite'+site in nm:
                m=(s.placeA==nm.index('Bombsite'+site))&s.alive
                if m.sum()>200: cen[site]=np.array([float(np.median(s.A[c][m])) for c in 'xyz'])
        s.cen=cen
        for p in range(s.P):
            for sd in('T','CT'):
                rs=[r for r in s.R if s.pside(p,r)==sd and s.side[p,s.ix(r['fe']+16)]]; n=len(rs); q=dict(role=None,n=n,duty=[],why='')
                s.role[(p,sd)]=q
                if n<5: continue
                mates=[m for m in s.members[s.team[p]] if m!=p]; awpr=[r for r in rs if any(s.wlist[s.A['primary_weapon'][p,s.ix(r['fe']+t*64)]]=='awp' and s.alive[p,s.ix(r['fe']+t*64)] for t in(3,12))]
                rank=[]; far=cnt=0; za=zb=zm=0; spots=Counter()
                for r in rs:
                    fc={}
                    for m in s.members[s.team[p]]:
                        ts=[h['t'] for h in s.D if h['r']==r['n'] and not h['tk'] and h['a'] is not None and m in(h['a'],h['v']) and h['w'] in N.GUNS]
                        if ts: fc[m]=min(ts)
                    if p in fc: rank.append(sorted(fc,key=fc.get).index(p)+1)
                    lim=min(r['end'],r['plant'] or 10**9)
                    for t in range(15,75,5):
                        k=r['fe']+t*64; i=s.ix(k)
                        if k>=lim or not s.alive[p,i]: break
                        me=np.array([s.A[c][p,i] for c in 'xyz']); L=sorted(float(np.linalg.norm(me-np.array([s.A[c][m,i] for c in 'xyz'])))*UNIT_M for m in mates if s.alive[m,i])
                        if len(L)>=3: cnt+=1; far+=L[1]>22
                        if t<=45:
                            spots[s.zh(s.pplace(p,k))]+=1
                            if len(cen)==2:
                                a,b=(float(np.linalg.norm((me-cen[x])[:2])) for x in 'AB'); f=a/(a+b+1); za+=f<.4; zb+=f>.6; zm+=.4<=f<=.6
                q['rank']=round(statistics.mean(rank),2) if rank else None; q['far']=round(100*far/cnt) if cnt else 0; q['awp']=len(awpr); q['spots']=[[a,round(100*b/max(1,sum(spots.values())))] for a,b in spots.most_common(3)]; q['nade']=round(sum(1 for g in s.G if g['a']==p and s.pside(p,s.R[g['r']-1])==sd and not g['early'])/n,1); tot=za+zb+zm; q['zone']=[round(100*x/tot) if tot else 0 for x in(za,zb,zm)]
        for k in(0,1):
            for sd in('T','CT'):
                Q={p:s.role[(p,sd)] for p in s.members[k] if s.role[(p,sd)]['n']>=5}
                if not Q: continue
                mn=statistics.mean(q['nade'] for q in Q.values()); mfar=statistics.mean(q['far'] for q in Q.values())
                for p,q in Q.items():
                    sp='、'.join('%s %d%%'%tuple(x) for x in q['spots'][:2])
                    if q['awp']>=max(3,.35*q['n']): q['role']='狙击位'; q['why']='%d 个回合里 %d 个拿 AWP'%(q['n'],q['awp'])
                    elif sd=='T':
                        if q['far']>=50 and q['far']>=mfar+12: q['role']='潜伏位'; q['why']='%d%% 的时间离大部队 22 米以上，常在 %s'%(q['far'],sp)
                        elif q['rank'] and q['rank']<=2.5: q['role']='突破位'; q['why']='平均第 %.1f 个接敌，常走 %s'%(q['rank'],sp)
                        elif q['nade']>=max(1.5,1.35*mn): q['role']='道具位'; q['why']='每回合扔 %.1f 颗道具，全队平均 %.1f'%(q['nade'],mn)
                        else: q['role']='跟进补枪位'; q['why']='平均第 %s 个接敌，常走 %s'%(q['rank'],sp)
                    else:
                        a,b,m=q['zone']; q['role']='A 点防守' if a>=60 else 'B 点防守' if b>=60 else '中路/游走'; q['why']='开局 45 秒内常在 %s'%sp
                    s.duty(p,sd,q)
    def duty(s,p,sd,q):
        """按职责看该做的事做到没有。ok 为 None 表示只陈述。"""
        rs=[r for r in s.R if s.pside(p,r)==sd]; ns={r['n'] for r in rs}; D=q['duty']; ro=q['role']; add=lambda t,ok:D.append(dict(t=t,ok=ok))
        ks=[k for k in s.K if k['a']==p and not k['tk'] and k['r'] in ns]; de=[k for k in s.K if k['v']==p and k['r'] in ns and not k['suicide']]
        op=lambda key:sum(1 for r in rs for k in [next((k for k in s.K if k['r']==r['n'] and not k['suicide'] and not k['tk']),None)] if k and k[key]==p)
        fk,fd=op('a'),op('v')
        if ro=='突破位':
            add('首杀 %d 次，首死 %d 次'%(fk,fd),None if fk+fd<3 else fk>=fd)
            x=[k for k in de if any(m!=p and s.alive[m,s.ix(k['t'])] for m in s.members[s.team[p]])]; add('顶上去阵亡 %d 次，队友补掉 %d 次（这一项看的是队友跟没跟上）'%(len(x),sum(k['traded'] for k in x)),None)
        elif ro=='潜伏位':
            add('潜伏时首死 %d 次'%fd,fd<=.15*len(rs)); add('T 方拿到 %d 杀'%len(ks),len(ks)>=.5*len(rs))
        elif ro=='狙击位':
            a=[k for k in ks if k['w']=='awp']; add('拿 AWP %d 个回合，AWP 击杀 %d 个'%(q['awp'],len(a)),len(a)>=.7*q['awp']); add('首杀 %d 次，首死 %d 次'%(fk,fd),None if fk+fd<3 else fk>=fd)
        elif ro=='道具位':
            F=[g for g in s.G if g['a']==p and g['type']=='flashbang' and g['r'] in ns and not g['early']]; gd=sum(any(not b['tk'] and b['dur']>=1.1 for b in g['blind']) for g in F)
            if F: add('闪光 %d 颗，有效 %d 颗'%(len(F),gd),gd>=.35*len(F))
        elif ro=='跟进补枪位':
            x=[t for t in s.TR if t['p']==p and t['r'] in ns and t['dist']<=15]; add('队友死在 15 米内 %d 次，补掉 %d 次'%(len(x),sum(t['by_me'] for t in x)),None if len(x)<4 else sum(t['by_me'] for t in x)>=.25*len(x))
        if sd=='CT' and s.cen and ro!='狙击位':
            home={'A 点防守':'A','B 点防守':'B'}.get(ro)
            if home:
                at=[r for r in rs if r.get('asite')==home and r['eco'] and next((z['eq'] for t in r['eco']['team'] for z in t['pl'] if z['p']==p),0)>=2500]
                if at:
                    kk=[sum(k['r']==r['n'] for k in ks) for r in at]; dead0=[r['n'] for r,k in zip(at,kk) if k==0 and any(d['r']==r['n'] for d in de)]
                    add('有枪时对方打 %s 点 %d 个回合，拿到 %d 杀，其中 %d 个回合一个没换就死'%(home,len(at),sum(kk),len(dead0)),None if len(at)<4 else len(dead0)<=.4*len(at)); q['dead0']=dead0
            else:
                at=[r for r in rs if r['plant'] and r['site'] in s.cen]
                if at:
                    ok=0
                    for r in at:
                        for dt in(-5,0,5,10):
                            i=s.ix(r['plant']+dt*64)
                            if s.alive[p,i] and float(np.hypot(*(np.array([s.A['x'][p,i],s.A['y'][p,i]])-s.cen[r['site']][:2])))<1300: ok+=1; break
                    add('对方下包 %d 个回合，在下包后 10 秒内赶到附近 %d 次'%(len(at),ok),None if len(at)<3 else ok>=.6*len(at))
    def teamplay(s,PL,bl,evs):
        """团队贡献：补枪、卖队友、谁先接敌、闪光帮忙还是添乱、发枪、经济跟不跟队。只和同队的人比。"""
        TP={p:{} for p in range(s.P)}; own=defaultdict(set); give=Counter(); recv=Counter(); GN=N.RIFLE|N.SNIPER|N.SMG
        for x in s.d.item_events.sort('tick').iter_rows(named=True):
            w=N.wclean(x['item']); r=s.rnd(x['tick']); a=s.pi.get(x['steamid'])
            if w not in GN or not r or a is None or x['tick']>r['fe']+1300: continue
            if x['action']=='purchase': own[(r['n'],a)].add(w)
            elif x['action']=='pickup':
                o=s.pi.get(x['original_owner_steamid'])
                if o is not None and o!=a and s.team[o]==s.team[a] and w in own[(r['n'],o)] and (r['n'],o,a,w) not in own['done']: own['done'].add((r['n'],o,a,w)); give[o]+=1; recv[a]+=1
        for p in range(s.P):
            q=TP[p]; opp=0; bt=[]; tm=s.team[p]; n=max(1,PL[p]['basic']['rounds'])
            near=[x for x in s.TR if x['p']==p and x['dist']<=15]; q['near']=len(near); q['tr']=sum(x['by_me'] for x in near)
            for x in near:
                r=s.R[x['r']-1]; i=s.ix(x['t'])
                if s.A['is_blinded'][p,i] or x['t']>r['end']-64: continue
                opp+=1
                act=x['by_me'] or x['team'] or any(h['v']==p and x['t']-64<=h['t']<=x['t']+320 for h in s.D) or any(x['t']-128<=z['t']<=x['t']+320 for z in s.shots_by.get(p,[])) or any(g['a']==p and x['t']-64<=g['t']<=x['t']+320 for g in s.G) or s.death.get((x['r'],p),10**9)<=x['t']+320
                if not act: bt.append(dict(r=x['r'],t=x['t'],dead=x['dead'],k=x['k'],dist=x['dist'],ev=s.evid(evs,x['r'],'kill',x['t'],x['dead']),clock=s.clock(x['r'],x['t'])))
            q['bait_n']=opp; q['bait']=bt; fo=[]
            for r in s.R:
                fc={}
                for m in s.members[tm]:
                    ts=[h['t'] for h in s.D if h['r']==r['n'] and not h['tk'] and h['a'] is not None and m in(h['a'],h['v']) and h['w'] in N.GUNS and h['t']>=r['fe']]
                    if ts: fc[m]=min(ts)
                if p in fc and len(fc)>1: fo.append(sorted(fc,key=fc.get).index(p)/(len(fc)-1))
            q['front']=round(100*(1-statistics.mean(fo))) if fo else None      # 100=总是第一个接敌
            q['fl_en']=round(sum(b['dur'] for b in s.B if b['a']==p and not b['tk']),1); q['fl_tm']=round(sum(b['dur'] for b in s.B if b['a']==p and b['tk'] and not b['me']),1)
            q['fl_death']=sum(1 for b in bl if b['p']==p and b['kind']=='闪白队友害死人'); q['tdmg']=PL[p]['util']['tdmg']; q['tk']=sum(1 for k in s.K if k['tk'] and k['a']==p)
            q['give'],q['recv']=give[p],recv[p]; q['eco']=sum(1 for b in bl if b['p']==p and b['kind']=='经济不跟队')
            ks=[k for k in s.K if k['a']==p and not k['tk'] and k['t']<=s.R[k['r']-1]['end']]; q['lostk']=sum(s.R[k['r']-1]['winteam']!=tm for k in ks); q['kn']=len(ks)
            lost=[r for r in s.R if r['winteam']!=tm]; q['save']=sum(s.death.get((r['n'],p),10**9)>r['end'] for r in lost); q['lost']=len(lost)
            ds=[]
            for r in s.R:
                for t in range(int(r['fe']+15*TR),int(r['plant'] or r['end']),64):
                    i=s.ix(t)
                    if not s.alive[p,i]: break
                    if s.pside(p,r)!='T': break
                    L=[math.dist([s.A[c][p,i] for c in 'xyz'],[s.A[c][m,i] for c in 'xyz'])*UNIT_M for m in s.members[tm] if m!=p and s.alive[m,i]]
                    if L: ds.append(min(L))
            q['alone']=round(100*sum(x>25 for x in ds)/len(ds)) if ds else None
        for k in (0,1):
            g=[p for p in s.members[k] if PL[p]['basic']['rounds']>=max(3,len(s.R)//2)]
            if len(g)<3: continue
            sc=24/len(s.R); mean=lambda f:statistics.mean(f(TP[p]) for p in g)
            br=lambda q:(len(q['bait'])+1)/(q['bait_n']+4); lr=lambda q:(q['lostk']+1)/(q['kn']+3); tr=lambda q:(q['tr']+1)/(q['near']+8)
            mb,ml,mt=mean(br),mean(lr),mean(tr); mf=statistics.mean((TP[p]['front'] if TP[p]['front'] is not None else 50) for p in g); cl=lambda v,a:max(-a,min(a,v))
            for p in g:
                q=TP[p]; C=[]
                def c(key,v,t):
                    if abs(v)>=.12: C.append(dict(k=key,v=round(v,2),t=t))
                    return v
                fc=statistics.mean({'潜伏位':.3,'狙击位':.45}.get(s.role[(p,x)]['role'],1) for x in('T','CT')); ff=statistics.mean({'潜伏位':.2,'狙击位':.3,'道具位':.4,'跟进补枪位':.7,'A 点防守':.6,'B 点防守':.6}.get(s.role[(p,x)]['role'],1) for x in('T','CT')); w=lambda v,k:v*k if v<0 else v   # 潜伏、狙击等职责天然补枪少、接敌晚，扣分打折
                tot =c('bait',w(cl(-3.2*(br(q)-mb),1.0),fc),'队友死在 15 米内 %d 次，其中 %d 次没人补，自己没开枪、没扔道具、也没受伤'%(q['bait_n'],len(q['bait'])))
                tot+=c('trade',w(cl(3.0*(tr(q)-mt),.7),fc),'队友死在 15 米内 %d 次，自己补掉 %d 次'%(q['near'],q['tr']))
                tot+=c('front',w(cl(.022*((q['front'] if q['front'] is not None else 50)-mf),.6),ff),'接敌靠前程度 %s（100 表示每回合都最先交火，全队平均 %d）'%(q['front'],mf))
                tot+=c('flash',cl(sc*(.035*q['fl_en']-.055*q['fl_tm']-.35*q['fl_death']),1.0),'闪白敌人共 %.1f 秒，闪白队友共 %.1f 秒'%(q['fl_en'],q['fl_tm'])+('，其中 %d 次害死队友'%q['fl_death'] if q['fl_death'] else ''))
                tot+=c('gun',cl(sc*.14*(q['give']-q['recv']),.7),'给队友发枪 %d 把，收队友的枪 %d 把'%(q['give'],q['recv']))
                tot+=c('eco',cl(-.3*q['eco'],.6),'%d 次经济不跟队'%q['eco'])
                tot+=c('harm',cl(-(.006*q['tdmg']+.5*q['tk']),1.0),'误伤队友 %d 血'%q['tdmg']+('，打死队友 %d 次'%q['tk'] if q['tk'] else ''))
                tot+=c('pad',cl(-1.6*(lr(q)-ml),.5),'%d 个击杀里有 %d 个打在输掉的回合'%(q['kn'],q['lostk']))
                C.sort(key=lambda x:-abs(x['v'])); q['parts']=C; q['raw']=tot
            m=statistics.mean(TP[p]['raw'] for p in g)
            for p in g: TP[p]['score']=round(TP[p]['raw']-m,2)
        return TP
    def verdict(s,PL,bl,evs):
        """个人输出和团队贡献分开看。差距不够大就不硬贴标签。"""
        V=[]; s.roles(); TP=s.teamplay(PL,bl,evs)
        for k in (0,1):
            g=[p for p in s.members[k] if PL[p]['basic']['rounds']>=max(3,len(s.R)//2)]
            if len(g)<3: continue
            n=len(s.R); won=s.score[k]>s.score[1-k]; raw={p:float(s.swing[p])/n*24+2.2*((PL[p]['basic']['rating'] or 1)-1) for p in g}; m=statistics.mean(raw.values())
            O={p:raw[p]-m for p in g}; G={p:TP[p]['score'] for p in g}; sc={p:O[p]+G[p] for p in g}; o=sorted(g,key=lambda p:-sc[p]); role={p:[] for p in g}
            for p in g:
                if O[p]>=.7 and G[p]<=(-.9 if won else -.55): role[p].append('瘤子嫌疑')
                elif O[p]>=.7 and G[p]<=-.3: role[p].append('战绩好配合差')
                elif O[p]<=.1 and G[p]>=.55: role[p].append('苦力')
            c=[p for p in o if not role[p] or role[p]==['苦力']]; top=c[0] if c else None
            if top is not None and sc[top]>=.8 and O[top]>=.4: role[top].insert(0,'带飞' if won else '尽力局')
            c=[p for p in o[::-1] if not role[p]]
            if c and O[c[0]]<=-.4 and G[c[0]]<.35 and sc[c[0]]<=-1.0 and (len(c)<2 or sc[c[1]]-sc[c[0]]>=.2): role[c[0]].insert(0,'躺赢' if won else '背锅位')
            f=max(g,key=lambda p:PL[p]['util']['fl_en']+PL[p]['util']['fl_kill']); 
            if PL[f]['util']['fl_en']>=n*.4 and TP[f]['fl_tm']<TP[f]['fl_en']: role[f].append('道具担当')
            f=max(g,key=lambda p:PL[p]['basic']['ok']); 
            if PL[f]['basic']['ok']>=max(3,n*.15) and PL[f]['basic']['ok']>PL[f]['basic']['od']: role[f].append('突破手')
            f=max(g,key=lambda p:PL[p]['basic']['od']-PL[p]['basic']['ok'])
            if PL[f]['basic']['od']-PL[f]['basic']['ok']>=max(3,n*.12): role[f].append('首死专业户')
            for p in g:
                w=[x for x in s.CL if x['p']==p and x['win'] and x['vs']>=2]
                if w: role[p].append('残局先生')
            for rk,p in enumerate(o): V.append(dict(p=p,team=k,rank=rk+1,score=round(sc[p],2),out=round(O[p],2),tm=G[p],swing=round(float(s.swing[p]),2),nb=sum(b['p']==p for b in bl),roles=role[p],pos={sd:s.role[(p,sd)] for sd in('T','CT')},parts=TP[p]['parts'],tp={a:b for a,b in TP[p].items() if a not in('parts','raw','score')}))
        return V

    # ---------- 汇总 ----------
    def basic(s,p,side=None):
        f=lambda q: side is None or s.pside(p,s.R[q['r']-1])==side
        rs=[r for r in s.R if (side is None or s.pside(p,r)==side) and s.side[p,s.ix(r['fe']+16)]]; n=len(rs) or 1
        K=[k for k in s.K if k['a']==p and not k['tk'] and not k['suicide'] and f(k)]; De=[k for k in s.K if k['v']==p and f(k) and not(k['after'] and k['suicide'])]
        As=[k for k in s.K if k['ass']==p and s.team[k['v']]!=s.team[p] and f(k)]
        dmg=sum(h['dmg'] for h in s.D if h['a']==p and not h['tk'] and f(h)); ud=sum(h['dmg'] for h in s.D if h['a']==p and not h['tk'] and f(h) and h['w'] in N.NADE_W)
        kr=Counter(k['r'] for k in K); kast=0
        for r in rs:
            m=r['n']; dt=[k for k in s.K if k['v']==p and k['r']==m]
            if kr.get(m) or any(k['r']==m for k in As) or not dt or any(k['traded'] for k in dt): kast+=1
        ok=sum(1 for r in rs for k in [next((k for k in s.K if k['r']==r['n'] and not k['suicide'] and not k['tk']),None)] if k and k['a']==p); od=sum(1 for r in rs for k in [next((k for k in s.K if k['r']==r['n'] and not k['suicide'] and not k['tk']),None)] if k and k['v']==p)
        kpr,dpr,apr,adr,ka=len(K)/n,len(De)/n,len(As)/n,dmg/n,100*kast/n
        rat=0.0073*ka+0.3591*kpr-0.5329*dpr+0.2372*(2.13*kpr+0.42*apr-0.41)+0.0032*adr+0.1587
        tr=[x for x in s.TR if x['p']==p and f(x)]; td=[k for k in De if not k['suicide'] and not k['tk']]
        return dict(rounds=len(rs),k=len(K),d=len(De),a=len(As),hs=pct(sum(k['hs'] for k in K),len(K),0),adr=rd(adr),kast=rd(ka),rating=rd(rat,2),ok=ok,od=od,ud=ud,mk={str(i):sum(v==i for v in kr.values()) for i in(2,3,4,5)},
          tr_op=len(tr),tr_me=sum(x['by_me'] for x in tr),tr_team=sum(x['team'] for x in tr),traded=sum(k['traded'] for k in td),untraded=sum(not k['traded'] for k in td),dmg=dmg)
    def run(s):
        s.load(); cv=s.d.convars
        try: s.rtime=float(cv.get('mp_roundtime_defuse') or cv.get('mp_roundtime') or 1.92)*60
        except Exception: s.rtime=115.0
        s.events(); s.sight(); s.aim(); s.deaths(); s.situational(); s.tactics()
        s.pg(93,'生成报告'); out=s.output(); return out
    def output(s):
        st={r['steamid']:r for r in s.d.stats.iter_rows(named=True)}
        PL=[]
        for p in range(s.P):
            b=s.basic(p); x=st.get(s.ids[p])
            if x:   # 以 awpy 的标准战绩为准
                b.update(k=x['kills'],d=x['deaths']-s.postgame[p],a=x['assists'],kast=b['kast'] if s.postgame[p] else rd(x['kast']),hs=rd(x['headshot_pct'] or 0,0),rounds=x['rounds_played'],fa=x['flash_assists'])
            tags=Counter(e['tags'][0] for e in s.DE if e['v']==p)
            PL.append(dict(id=str(s.ids[p]),name=s.name[s.ids[p]],team=s.team[p],basic=b,sides={sd:dict(basic=s.basic(p,sd),aim=s.aim_stats(p,sd),util=s.util_stats(p,sd)) for sd in('T','CT')},aim=s.aim_stats(p),util=s.util_stats(p),
              death_tags=tags.most_common(),clutch=[dict(c) for c in s.CL if c['p']==p],eco_flags=[dict(r=e['r'],flag=q['flag']) for e in s.EC for tm in e['team'] for q in tm['pl'] if q['p']==p and q['flag']]))
        evs=s.timeline(); s.impact(); bl=s.blunders(evs); hl=s.highlights(evs); vd=s.verdict(PL,bl,evs)
        rounds=[]
        for r in s.R:
            rounds.append(dict(n=r['n'],fe=r['fe'],end=r['end'],off=r['off'],start=r['start'],win=r['win'],winteam=r['winteam'],side0=r['side0'],before=r['before'],after=r['after'],reason=N.REASON.get(r['reason'],r['reason']),
              plant=r['plant'],site=r['site'],label=r['label'],asite=r['asite'],ref=rd(r['ref'],0),pos=r['pos'],entry=r['entry'],contact=rd((r['contact']-r['fe'])/TR,0) if r['contact'] else None,exec_n=len(r['exec']),
              eco=[dict(side=t['side'],eq=t['eq'],buy=N.BUY.get(t['buy'],t['buy']),pl=[dict(q,w=N.weapon(q['w']) if q['w'] else '') for q in t['pl']]) for t in r['eco']['team']],ev=evs[r['n']]))
        De=[dict(t=e['t'],r=e['r'],v=e['v'],a=e['a'],w=N.weapon(e['w']),hs=e['hs'],tags=e['tags'],notes=e['notes'],side=e['side'],first=e['first'],clock=s.clock(e['r'],e['t']),
             pos=s.zh(e['info']['pos']),kpos=s.zh(e['info']['kpos']) if e['a'] is not None else '',info={k:v for k,v in e['info'].items() if k not in('pos','kpos','weapon')},myw=N.weapon(e['info']['weapon'])) for e in s.DE]
        Kl=[dict(t=k['t'],r=k['r'],a=k['a'],v=k['v'],ap=[rd(z,0) for z in k['apos']] if k['apos'][0] is not None else None,vp=[rd(z,0) for z in k['vpos']] if k['vpos'][0] is not None else None,w=N.weapon(k['w']),hs=k['hs'],tk=k['tk'],su=k['suicide']) for k in s.K]
        sig='|'.join([s.map]+sorted(str(i) for i in s.ids)+[f"{r['fe']-s.R[0]['fe']}:{r['end']-r['fe']}:{r['win']}" for r in s.R]); mid=hashlib.sha1(sig.encode()).hexdigest()[:14]
        import datetime
        src=s.d.header.get('server_name') or ''
        return dict(ver=VERSION,id=mid,map=s.map,mapzh=N.MAPS.get(s.map,s.map),server=src,score=s.score,ticks_rate=TR,rtime=s.rtime,players=PL,rounds=rounds,deaths=De,kills=Kl,trades=[dict(x) for x in s.TR],blunders=bl,highlights=hl,verdict=vd,rswing=[[r,p,round(v,3)] for (r,p),v in s.swr.items() if abs(v)>=.01],warn=s.warn,knife=bool(s.knife),
           gap=rd(100*s.gap,2),analyzed=datetime.datetime.now().isoformat(timespec='seconds'))

    # ---------- 时间线（给界面和 LLM 共用，每条有编号） ----------
    def timeline(s):
        out={}
        for r in s.R:
            n=r['n']; ev=[]
            for k in s.K:
                if k['r']!=n: continue
                ex=[x for x,c in(('爆头',k['hs']),('穿烟',k['smoke']),('穿墙',k['wall']),('盲狙',k['noscope']),('补枪',k['trade']),('误杀队友',k['tk'])) if c]
                ev.append(dict(t=k['t'],k='kill',a=k['a'],v=k['v'],ass=k['ass'],w=N.weapon(k['w']),ex=ex,ap=s.zh(s.pplace(k['a'],k['t'])) if k['a'] is not None else '',vp=s.zh(s.pplace(k['v'],k['t'])),after=k['after'],su=k['suicide']))
            for g in s.G:
                if g['r']!=n or g['late']: continue
                ev.append(dict(t=g['t'],k='nade',a=g['a'],type=g['type'],frm=s.zh(g['frm']),zone=s.zh(g['zone']),en=[[b['v'],rd(b['dur'])] for b in g['blind'] if not b['tk']],tm=[[b['v'],rd(b['dur'])] for b in g['blind'] if b['tk']],dmg=g['dmg'],tdmg=g['tdmg'],vict=g['vict'],hits=[[v,n] for v,n in g['hits'].items()]))
            for b in s.BM:
                if b['e']=='drop' and not any(k['r']==n and k['v']==b['p'] and abs(k['t']-b['t'])<=4 for k in s.K): continue
                if b['r']==n and b['e'] in('finish_plant','start_defuse','finish_defuse','defused','explode','exploded','drop') and r['fe']<=b['t']<=r['off']: ev.append(dict(t=b['t'],k='bomb',e=b['e'],a=b['p'],site=r['site'],zone=s.zh(s.pplace(b['p'],b['t'])) if b['p'] is not None else ''))
            # 没打死人的枪伤，按 攻击者->目标 5 秒内合并
            agg=[]
            for h in s.D:
                if h['r']!=n or h['a'] is None or h['tk'] or h['w'] not in N.GUNS: continue
                m=next((x for x in agg if x['a']==h['a'] and x['v']==h['v'] and h['t']-x['last']<=320),None)
                if m: m['dmg']+=h['dmg']; m['last']=h['t']; m['kill']|=h['post']==0
                else: agg.append(dict(t=h['t'],last=h['t'],k='hurt',a=h['a'],v=h['v'],w=N.weapon(h['w']),dmg=h['dmg'],kill=h['post']==0,hp=h['post']))
                (m or agg[-1])['hp']=h['post']
            ev+= [{k:v for k,v in x.items() if k not in('last','kill')} for x in agg if not x['kill'] and x['dmg']>=15]
            ev.sort(key=lambda e:e['t'])
            for i,e in enumerate(ev): e['id']=f'R{n}-{i+1}'; e['clock']=s.clock(n,e['t'])
            out[n]=ev
        return out

    # ---------- 2D 回放 ----------
    def replay(s,rn,step=8):
        r=s.R[rn-1]; t0=max(r['fe']-128,r['start']); t1=min(r['off'],r['end']+320); tk=list(range(t0,t1+1,step)); ii=np.array([s.ix(t) for t in tk]); fr=[]
        A=s.A
        for p in range(s.P):
            if not s.side[p,s.ix(r['fe']+16)]: fr.append(None); continue
            fl=(A['is_blinded'][p,ii]*1+A['is_scoped'][p,ii]*2+A['is_defusing'][p,ii]*4+A['has_bomb'][p,ii]*8+A['is_crouched'][p,ii]*16+A['has_defuser'][p,ii]*32+A['has_helmet'][p,ii]*64).astype(int)
            ut=(np.minimum(A['flashbangs'][p,ii],9)*1000+np.minimum(A['smoke_grenades'][p,ii],9)*100+np.minimum(A['he_grenades'][p,ii],9)*10+np.minimum(A['fire_grenades'][p,ii],9)).astype(int)
            fr.append(dict(x=A['x'][p,ii].round().astype(int).tolist(),y=A['y'][p,ii].round().astype(int).tolist(),z=A['z'][p,ii].round().astype(int).tolist(),a=A['yaw'][p,ii].round().astype(int).tolist(),h=(A['health'][p,ii]*s.alive[p,ii]).astype(int).tolist(),ar=A['armor'][p,ii].astype(int).tolist(),
              w=A['active_weapon'][p,ii].astype(int).tolist(),f=fl.tolist(),u=ut.tolist(),m=A['money'][p,ii].astype(int).tolist()))
        inr=lambda t:t0-64<=t<=t1
        return dict(n=rn,t0=t0,t1=t1,step=step,fr=fr,weapons=[N.weapon(w) if w else '' for w in s.wlist],
          nades=[dict(a=g['a'],type=g['type'],path=g['path'],det=g['det']) for g in s.G if g['r']==rn],smokes=[dict(t0=m['t0'],t1=m['t1'],p=[round(z) for z in m['p']],a=m['a']) for m in s.SM if inr(m['t0'])],
          fires=[dict(t0=m['t0'],t1=m['t1'],p=[round(z) for z in m['p']],a=m['a']) for m in s.FI if inr(m['t0'])],shots=[[q['t'],q['p'],int(q['hit']),round(q['spd']),int(q['still']),q['tgt'] if q['tgt'] is not None else -1,N.weapon(q['w'])] for q in s.S if q['r']==rn],see=[[e['p'],e['e'],e['t0'],e['t1'],round(e['ang'],1)] for e in s.EP if e['r']==rn],
          place=[[s.placeA[p,i].item() for i in ii[::4]] for p in range(s.P)],places=[s.zh(x) if x else '' for x in s.plist],
          bomb=[dict(t=b['t'],e=b['e'],p=b['p'],pos=[round(z) for z in b['pos']] if b['pos'][0] is not None else None) for b in s.BM if b['r']==rn])

if __name__=='__main__':
    import sys,time
    t=time.time(); e=Engine(sys.argv[1],lambda p,m:print(f'{time.time()-t:6.1f}s {p}% {m}',flush=True)); o=e.run(); print('total',time.time()-t, len(json.dumps(o,ensure_ascii=False))/1e6,'MB')
    json.dump(o,open(sys.argv[2],'w'),ensure_ascii=False)
