"""本地服务，只监听 127.0.0.1。"""
import subprocess, os, sys, json, gzip, asyncio, uuid, time, shutil, threading, webbrowser, socket, re
from pathlib import Path
from starlette.applications import Starlette
from starlette.responses import JSONResponse, FileResponse, Response, StreamingResponse
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles
import uvicorn
import llm, metrics, decide, pro, pdf, team, where
ROOT=Path(__file__).resolve().parent.parent; APP=ROOT/'app'; DATA=ROOT/'data'; MAT=DATA/'matches'; INBOX=ROOT/'demo放这里'; UP=DATA/'upload'
for d in (MAT,INBOX,UP): d.mkdir(parents=True,exist_ok=True)
CFG=ROOT/'config.json'; JOBS={}; PORT=int(os.environ.get('CS2_PORT','8730')); PARSE=asyncio.Semaphore(1); TASKS=set()
def rj(p,d=None):
    try: return json.loads(Path(p).read_text(encoding='utf-8'))
    except Exception: return d
class BadFile(Exception): pass
def rw(p):
    """改之前先读。没有这个文件就当空的；有却读不出来就报错，不能当成空的往回存，那样会清掉旧内容"""
    p=Path(p)
    for k in range(4):   # Windows 上杀毒软件会短暂占用文件，等一下再读
        try: o=json.loads(p.read_text(encoding='utf-8'))
        except FileNotFoundError: return {}
        except ValueError: break
        except OSError: time.sleep(.05*(k+1)); continue
        if isinstance(o,dict): return o
        break
    raise BadFile(f'{p.name} 读不出来，可能损坏了。为了不清掉旧内容，这次没有保存。文件在 {p.parent}，想重新开始就先把它改名')
def broken(p):
    try: rw(p); return None
    except BadFile as e: return str(e)
def wj(p,o):
    p=Path(p); t=p.with_suffix('.tmp')
    with open(t,'w',encoding='utf-8') as h: h.write(json.dumps(o,ensure_ascii=False)); h.flush(); os.fsync(h.fileno())   # 先真正写进硬盘再替换，断电也不会剩半个文件
    os.replace(t,p)
def keep(f):
    """新结果要替换旧结果时，先留一份旧的"""
    f=Path(f); t=int(time.time())
    while (o:=f.with_name(f'old_{f.stem}_{t}.json')).exists(): t+=1
    shutil.copy2(f,o)
def cfg(): return {**llm.DEFAULT,'me':'',**(rj(CFG,{}) or {})}
def ok(o,s=200): return JSONResponse(o,s)
def bad(m,s=400): return JSONResponse({'error':m},s)
def mdir(i): 
    if not re.fullmatch(r'[0-9a-f]{14}',i): raise ValueError
    return MAT/i
def reps(i):
    """按回合号取回放，没有或读不出来就是 None"""
    d=mdir(i)/'replay'
    def rd(n):
        try: return json.loads(gzip.decompress((d/f'{n}.json.gz').read_bytes()))
        except (OSError,EOFError,ValueError): return None
    return rd
def getm(i):
    """读一场比赛，旧版本缺的能从回放补就补上。只在内存里补，要写回 analysis.json 的地方别用它"""
    return where.upgrade(rj(mdir(i)/'analysis.json'),reps(i))
def bg(c): t=asyncio.create_task(c); TASKS.add(t); t.add_done_callback(TASKS.discard); return t
def pickai(m,pid): return -1 if pid=='all' else pick(m,pid)   # 整场 AI 分析用 all，存成 ai_all.json，和个人的互不影响
def pick(m,pid): return next((i for i,p in enumerate(m['players']) if p['id']==str(pid)),None)

def summary(m):
    c=cfg(); i=pick(m,c['me']); s=dict(id=m['id'],map=m['map'],mapzh=m['mapzh'],score=m['score'],file=m.get('file'),mtime=m.get('mtime'),analyzed=m['analyzed'],rounds=len(m['rounds']),me=None)
    if i is not None:
        p=m['players'][i]; t=p['team']; s['me']=dict(k=p['basic']['k'],d=p['basic']['d'],a=p['basic']['a'],adr=p['basic']['adr'],rating=p['basic']['rating'],score=m['score'] if t==0 else m['score'][::-1])
    s['ai']=any(b'"match"' in f.read_bytes() or b'"verdict"' in f.read_bytes() for f in (MAT/m['id']).glob('ai_*.json')); return s
PROF=DATA/'pro.json'   # 标成「职业参考」的比赛 id。只放标记，不动比赛记录
def proids(): return set((rj(PROF,{}) or {}).get('ids',[]))
def matches(pros=False):
    """默认不含职业参考，它们不进趋势、作业和「你是谁」"""
    o=[]; P=proids()
    for f in MAT.glob('*/analysis.json'):
        if not pros and f.parent.name in P: continue
        m=where.upgrade(rj(f))
        if m: o.append(m)
    return sorted(o,key=lambda m:-(m.get('mtime') or 0))

async def state(q):
    c=cfg(); key=c.pop('api_key'); c['has_key']=bool(key); c['key_tail']=key[-4:] if len(key)>8 else ''
    ms=await asyncio.to_thread(matches,True); P=proids(); cnt={}
    for m in ms:
        if m['id'] in P: continue
        for p in m['players']: cnt.setdefault(p['id'],[p['name'],0])[1]+=1
    files=[dict(name=f.name,size=f.stat().st_size) for f in sorted(INBOX.iterdir(),key=lambda f:-f.stat().st_mtime) if f.is_file() and re.search(r'\.(dem|bz2|gz|zst|zip)$',f.name,re.I)]
    known={m.get('file') for m in ms}
    return ok(dict(awpy=awpyver(),pdf=bool(pdf.find()),config=c,matches=[dict(summary(m),pro=m['id'] in P) for m in ms],inbox=[f for f in files if f['name'] not in known],inbox_path=str(INBOX),people=sorted([dict(id=k,name=v[0],n=v[1]) for k,v in cnt.items() if v[1]>1],key=lambda x:-x['n'])[:12],jobs={k:v for k,v in JOBS.items() if v['state']=='run'}))
async def parse(jid,path,label,tmp):
    j=JOBS[jid]
    try:
        async with PARSE:
            env={**os.environ,'PYTHONIOENCODING':'utf-8','PYTHONUTF8':'1'}
            def work():
                p=subprocess.Popen([sys.executable,str(APP/'worker.py'),str(path),label],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=env,cwd=str(APP),encoding='utf-8',errors='replace')
                for ln in p.stdout:
                    try: o=json.loads(ln)
                    except Exception: continue
                    if 'error' in o: j.update(state='fail',msg=o['error']); continue
                    if o.get('id'): j['match']=o['id']
                    j.update(p=o['p'],msg=o['m'])
                p.wait()
            await asyncio.to_thread(work)
            if j['state']=='run': j.update(state='done') if j.get('match') else j.update(state='fail',msg='解析进程意外退出，可能是内存不足')
    except Exception as e: j.update(state='fail',msg=f'解析失败：{e}')
    finally:
        if tmp: Path(path).unlink(missing_ok=True)
def newjob(kind,name): 
    i=uuid.uuid4().hex[:10]; JOBS[i]=dict(id=i,kind=kind,name=name,state='run',p=0,msg='排队中'); return i
async def upload(q):
    name=Path(q.query_params.get('name','match.dem')).name[:150]; f=UP/(uuid.uuid4().hex+'.bin'); n=0
    try:
        with open(f,'wb') as o:
            async for c in q.stream(): o.write(c); n+=len(c)
    except Exception: f.unlink(missing_ok=True); return bad('文件没有传完，请再试一次')
    if n<1000: f.unlink(missing_ok=True); return bad('文件是空的')
    mt=q.query_params.get('mtime')
    if mt and mt.isdigit(): os.utime(f,(int(mt)/1000,)*2)
    i=newjob('parse',name); bg(parse(i,f,name,True)); return ok(JOBS[i])
async def imp(q):
    n=Path((await q.json())['name']).name; f=INBOX/n
    if not f.is_file(): return bad('文件夹里没有这个文件')
    i=newjob('parse',n); bg(parse(i,f,n,False)); return ok(JOBS[i])
async def job(q): 
    j=JOBS.get(q.path_params['id']); return ok(j) if j else bad('任务不存在',404)
async def match(q):
    i=q.path_params['id']; d=mdir(i)
    if q.method=='DELETE': shutil.rmtree(d,ignore_errors=True); return ok({})
    m=getm(i)
    if not m: return bad('找不到这场比赛',404)
    me=cfg()['me']; i=pick(m,me) if me else None
    if i is not None: m['homework']=hwdone(m,i)
    return ok(m)
SAMP={}
def prosamples(i,me=None):
    d=mdir(i); f=d/'analysis.json'; k=(i,me); v=f.stat().st_mtime_ns
    if SAMP.get(k,(0,))[0]!=v:
        m=rj(f)
        def load(n): p=d/'replay'/f'{n}.json.gz'; return json.loads(gzip.decompress(p.read_bytes())) if p.exists() else None
        SAMP[k]=(v,pro.samples(m,load,None if me is None else [me]))
    return SAMP[k][1]
async def setpro(q):
    i=q.path_params['id']; b=await q.json()
    if not (mdir(i)/'analysis.json').exists(): return bad('找不到这场比赛',404)
    P=set(rw(PROF).get('ids',[])); P.add(i) if b.get('on') else P.discard(i); wj(PROF,dict(ids=sorted(P))); return ok(dict(on=i in P))
def versus(m,me):
    i=m['id']; ms=[x for x in matches(True) if x['id'] in proids() and x['id']!=i and x['map']==m['map']]
    return dict(isPro=i in proids(),pros=[dict(id=x['id'],file=x.get('file'),score=x['score']) for x in ms],groups=pro.compare(prosamples(i,me),[s for x in ms for s in prosamples(x['id'])]) if ms else [])
async def comparison(q):
    i=q.path_params['id']; m=getm(i)
    if not m: return bad('找不到这场比赛',404)
    me=pick(m,q.query_params.get('player') or cfg()['me'])
    if me is None: return bad('先选出你是谁')
    return ok(await asyncio.to_thread(versus,m,me))
async def setdate(q):
    f=mdir(q.path_params['id'])/'analysis.json'; m=rj(f); t=int((await q.json()).get('t') or 0)
    if not m: return bad('找不到这场比赛',404)
    if not 1690000000<t<time.time()+86400: return bad('这个时间不对')
    H=rw(HWF); m['mtime']=t; wj(f,m)
    for L in H.values():
        for h in L:
            if h['match']==m['id']: h['mtime']=t
    wj(HWF,H); return ok({})
async def replay(q):
    f=mdir(q.path_params['id'])/'replay'/f"{int(q.path_params['n'])}.json.gz"
    return Response(f.read_bytes(),media_type='application/json',headers={'Content-Encoding':'gzip','Cache-Control':'no-store'}) if f.exists() else bad('没有这一回合的回放',404)
async def config(q):
    b=await q.json(); c=rw(CFG)
    for k in('base_url','model_round','model_match','effort','me','style'):
        if k in b: c[k]=str(b[k]).strip()
    if 'anon' in b: c['anon']=bool(b['anon'])
    if b.get('api_key'): c['api_key']=str(b['api_key']).strip()
    if b.get('clear_key'): c['api_key']=''
    u=c.get('base_url',llm.DEFAULT['base_url'])
    if not re.match(r'https://|http://(127\.0\.0\.1|localhost)[:/]',u): return bad('接口地址要以 https:// 开头')
    wj(CFG,c)
    try: os.chmod(CFG,0o600)
    except Exception: pass
    return ok({})
async def cfgtest(q):
    c=cfg()
    if not c['api_key']: return bad('还没有填 API 密钥')
    try: await llm.test(c); return ok({'ok':True})
    except llm.LLMError as e: return bad(str(e))
def aifile(mid,pid): 
    if not re.fullmatch(r'\d{1,20}|all',str(pid)): raise ValueError
    return mdir(mid)/f'ai_{pid}.json'
async def ai(q):
    mid=q.path_params['id']; pid=q.query_params.get('player',''); m=getm(mid); i=pickai(m,pid) if m else None
    if i is None: return bad('找不到这名玩家',404)
    f=aifile(mid,pid); st=(rj(f) or {}) if q.method=='GET' else rw(f)
    if q.method=='GET':
        run=next((j for j in JOBS.values() if j['kind']=='ai' and j.get('key')==(mid,pid) and j['state']=='run'),None)
        return ok(dict(present(m,i,st),job={k:v for k,v in run.items() if k!='key'} if run else None,chat=[dict(role=h['role'],text=h['text'],bad=h.get('bad')) for h in st.get('chat',[])],views=st.get('views') or {},broken=broken(f),pending=len((st.get('next') or {}).get('rounds') or {})))
    c=cfg()
    if not c['api_key']: return bad('还没有填 API 密钥，请先到「设置」里填写')
    if any(j['kind']=='ai' and j.get('key')==(mid,pid) and j['state']=='run' for j in JOBS.values()): return bad('正在分析中')
    if i<0 and not whole(m): return bad('这场是旧版本解析的，请把 demo 重新拖进来一次')
    kind=q.query_params.get('kind','match')
    if kind=='verdict':
        if not (m.get('verdict') and 'tp' in m['verdict'][0]): return bad('这场是旧版本解析的，请把 demo 重新拖进来一次')
    elif q.query_params.get('redo'):
        # 新结果先放在 next 里，全部跑完才替换旧的；上次没跑完、模型也没换，就接着跑
        n=st.get('next') or {}; md=[c['model_round'],c['model_match']]; st=dict(rounds=n.get('rounds') or {}) if n.get('models')==md else {}
    redo=kind!='verdict' and bool(q.query_params.get('redo')); jid=newjob('ai',m['mapzh']); JOBS[jid].update(key=(mid,pid),sub=kind); j=JOBS[jid]
    async def go():
        pr=lambda p,t:j.update(p=p,msg=t); own=('verdict',) if kind=='verdict' else ('rounds','match','failed','at','models'); st['usage']={}; last={}; had=st.get(own[0] if kind=='verdict' else 'match')
        def save():   # 只写回自己负责的部分，避免覆盖分析期间新增的追问和单次分析
            dk=rw(f); new='verdict' if kind=='verdict' else 'match'
            if redo and not st.get('match'): dk['next']=dict(rounds=st.get('rounds') or {},models=md)
            else:
                if dk.get(new) and st.get(new) is not had: keep(f)   # 只有新结果到手才替换
                for k in own:
                    if k in st: dk[k]=st[k]
                if redo: dk.pop('next',None)
            u=dk.setdefault('usage',{})
            for k,v in st['usage'].items(): u[k]=True if k=='unknown' else u.get(k,0)+v-last.get(k,0); last[k]=v
            wj(f,dk)
        try:
            if kind=='verdict': await llm.run_verdict(c,m,i,st,save,pr,(rj(f) or {}).get('views'),reps(mid))
            else: await llm.run_match(c,m,i,st,save,pr,'' if i<0 else hwtext(m,i),reps(mid))
            j.update(state='done',p=100,msg='完成')
        except llm.LLMError as e: j.update(state='fail',msg=str(e))
        except BadFile as e: j.update(state='fail',msg=str(e))
        except Exception as e: j.update(state='fail',msg=f'分析出错：{type(e).__name__} {e}')
    bg(go()); return ok({k:v for k,v in j.items() if k!='key'})
def present(m,i,st): return llm.present(m,i,st,cfg().get('anon',True))
OPL=asyncio.Lock()
HWF=DATA/'homework.json'
def hwload(pid,strict=False): return (rw(HWF) if strict else rj(HWF,{}) or {}).get(str(pid),[])   # 作业页和保存用 strict，读不出来就报错
def hwsave(pid,L): a=rw(HWF); a[str(pid)]=L; wj(HWF,a)
def hwcheck(pid,L,ms=None):
    """每条作业在布置之后的比赛里做得怎样；连续 2 场达标算毕业"""
    ms=sorted(ms if ms is not None else matches(),key=lambda m:m.get('mtime') or 0); out=[]
    for h in L:
        x=dict(h,log=[])
        for m in ms:
            i=pick(m,pid)
            if i is None or m['id']==h['match'] or (m.get('mtime') or 0)<=(h.get('mtime') or 0): continue
            r=metrics.judge(h,m,i)
            if r: x['log'].append(dict(r,match=m['id'],map=m['mapzh'],mtime=m.get('mtime')))
        x['done']=len(x['log'])>=2 and all(z['ok'] for z in x['log'][-2:]); out.append(x)
    return out
def hwdone(m,i):
    """这场之前布置的作业，在这场做得怎样"""
    return [dict(h,**r) for h in hwload(m['players'][i]['id']) if h['match']!=m['id'] and (h.get('mtime') or 0)<(m.get('mtime') or 0) for r in [metrics.judge(h,m,i)] if r]
def hwtext(m,i):
    """这场之前布置、这场能检验的作业，写给教练看"""
    L=[]
    for h in hwload(m['players'][i]['id']):
        if h['match']==m['id'] or (h.get('mtime') or 0)>=(m.get('mtime') or 0): continue
        r=metrics.judge(h,m,i)
        if r: L.append(f"- {h['label']}：布置时 {h['base']}{h['unit']}，目标{'不超过' if h['low'] else '至少'} {h['target']}{h['unit']}，这场 {r['v']}{h['unit']}，{'达标' if r['ok'] else '有进步但没达标' if r['better'] else '没进步'}"+(f"。当时的问题：{h['why']}" if h.get('why') else ''))
    return '\n'.join(L)
async def homework(q):
    if q.method=='GET':
        pid=q.query_params.get('player') or cfg()['me']; ms=await asyncio.to_thread(matches); mine=[m for m in ms if pick(m,pid) is not None]; sg=[]; op=[]
        if mine: m=mine[0]; i=pick(m,pid); sg=metrics.suggest(m,i); op=metrics.options(m,i)
        return ok(dict(items=hwcheck(pid,hwload(pid,True),ms),suggest=sg,options=op,last=summary(mine[0]) if mine else None,n=len(mine)))
    b=await q.json(); pid=str(b.get('player') or cfg()['me']); L=hwload(pid,True)
    if not re.fullmatch(r'\d{1,20}',pid): return bad('先选出你是谁')
    if b.get('remove'): hwsave(pid,[h for h in L if h['id']!=b['remove']]); return ok({})
    m=getm(str(b.get('match',''))); i=pick(m,pid) if m else None
    if i is None: return bad('找不到这场比赛')
    h=metrics.clean(m,i,str(b.get('metric','')),str(b.get('param') or ''),b.get('target'))
    if not h: return bad('这一项在这场比赛里没法当作业')
    same=[x for x in L if x['metric']==h['metric'] and x.get('param')==h['param'] and x.get('map','')==h['map']]
    if not same and len(L)>=5: return bad('作业最多 5 条，先完成或移除几条。一次盯太多反而改不掉')
    L=[x for x in L if x not in same]; L.append(dict(h,id=uuid.uuid4().hex[:8],match=m['id'],mtime=m.get('mtime') or 0,created=time.time(),why=str(b.get('why') or '')[:200])); hwsave(pid,L); return ok(L[-1])
async def views(q):
    mid=q.path_params['id']; b=await q.json(); pid=str(b.get('player','')); f=aifile(mid,pid); ids={p['id'] for p in (getm(mid) or {'players':[]})['players']}
    if pid not in ids: return bad('找不到这名玩家',404)
    pl={k:dict(tag=str(v.get('tag',''))[:10],note=str(v.get('note',''))[:300]) for k,v in (b.get('players') or {}).items() if k in ids and isinstance(v,dict) and (v.get('tag') or v.get('note'))}
    async with OPL: st=rw(f); st['views']=dict(players=pl,note=str(b.get('note',''))[:1000]); wj(f,st)
    return ok({})
async def op(q):
    mid=q.path_params['id']; b=await q.json(); pid=str(b.get('player','')); m=getm(mid); i=pickai(m,pid) if m else None; c=cfg()
    if i is None: return bad('找不到这名玩家',404)
    p,rn,t=int(b['p']),int(b['r']),int(b['t']); rf=mdir(mid)/'replay'/f'{rn}.json.gz'
    if not(0<=p<len(m['players'])) or not rf.exists(): return bad('找不到这个时刻',404)
    f=aifile(mid,pid); key=f'{rn}-{t//32}-{p}'; st=rw(f)
    if key in st.get('ops',{}) and not b.get('redo'): return ok(present(m,i,{'ops':{key:st['ops'][key]}})['ops'][key])
    if not c['api_key']: return bad('还没有填 API 密钥，请先到「设置」里填写')
    rep=json.loads(gzip.decompress(rf.read_bytes()))
    if 'see' not in rep: return bad('这场是旧版本解析的，请把 demo 重新拖进来一次')
    if rep['fr'][p] is None: return bad('这名玩家这回合不在场')
    tmp={}
    try: o=await llm.run_op(c,m,i,tmp,rep,min(rep['t1'],max(rep['t0'],t)),p)
    except llm.LLMError as e: return bad(str(e))
    async with OPL:
        st=rw(f); st.setdefault('ops',{})[key]=o; u=st.setdefault('usage',{})
        for k,v in tmp.get('usage',{}).items(): u[k]=(u.get(k,0)+v) if k!='unknown' else True
        wj(f,st)
    return ok(present(m,i,{'ops':{key:o}})['ops'][key])
DEC={}
def decset(mid,pid,m,i,st):
    """这场的题目。答过题就用存下来的那一份，免得以后换了挑法对不上"""
    d=mdir(mid)/'replay'; rd=lambda n:json.loads(gzip.decompress((d/f'{n}.json.gz').read_bytes())) if (d/f'{n}.json.gz').exists() else None
    if st.get('list'): return st['list'],rd
    k=(mid,pid,(mdir(mid)/'analysis.json').stat().st_mtime)
    if k not in DEC: DEC[k]=decide.pick(m,i,rd)
    return DEC[k],rd
def decfull(m,i,st,rd,x):
    """一道题：没答过只有题面，答过才带揭晓和讲解"""
    rep=rd(x['r']); a=(st.get('ans') or {}).get(x['id']); o=decide.ask(m,rep,i,x)
    if a:
        z=llm.Book(m,i); w=json.loads(json.dumps(a.get('ai'))) if a.get('ai') else None
        if w: z.doubts(w); z.foresight(w,o)   # 旧讲解也补查一遍
        o['answer']=dict(choice=a.get('choice'),text=a.get('text'),ai=z.names(w) if w else None); o['reveal']=decide.reveal(m,rep,i,x)
    return o
DRUN=set()   # 正在讲解的题，免得重复花钱
async def decisions(q):
    mid=q.path_params['id']; b=await q.json() if q.method=='POST' else {}; pid=str(b.get('player') or q.query_params.get('player','')); m=getm(mid); i=pick(m,pid) if m else None; c=cfg()
    if i is None: return bad('找不到这名玩家',404)
    f=aifile(mid,pid); st=((rj(f) or {}) if q.method=='GET' else rw(f)).get('decide') or {}; L,rd=await asyncio.to_thread(decset,mid,pid,m,i,st)
    full=lambda x:decfull(m,i,st,rd,x)
    if q.method=='GET': return ok(dict(items=await asyncio.to_thread(lambda:[full(x) for x in L])))
    x=next((x for x in L if x['id']==b.get('id')),None)
    if not x: return bad('找不到这道题',404)
    qs=decide.ask(m,rd(x['r']),i,x); had=(st.get('ans') or {}).get(x['id'])
    if b.get('ai'):   # 请 AI 讲解，要先答过
        if not had: return bad('先回答，再看讲解')
        if had.get('ai') and not b.get('redo'): return ok(full(x))
        if not c['api_key']: return bad('还没有填 API 密钥，请先到「设置」里填写')
        tmp={}; dk=(mid,pid,x['id'])
        if dk in DRUN: return bad('这道题正在讲解，请稍等')
        DRUN.add(dk)
        try: new=dict(had,ai=await llm.run_decide(c,m,i,tmp,qs,had,decide.reveal(m,rd(x['r']),i,x)))
        except llm.LLMError as e: return bad(str(e))
        finally: DRUN.discard(dk)
    else:
        if had: return bad('这道题已经答过了')
        ch=str(b.get('choice') or ''); tx=str(b.get('text') or '').strip()[:300]; tmp={}
        if ch not in {o['k'] for o in qs['options']} and not tx: return bad('先选一个，或者写一句你的想法')
        new=dict(choice=ch,text=tx,at=time.time())
    async with OPL:
        dk=rw(f); d=dk.setdefault('decide',{}); d.setdefault('list',L); d.setdefault('ans',{})[x['id']]=new; u=dk.setdefault('usage',{})
        for k,v in tmp.get('usage',{}).items(): u[k]=(u.get(k,0)+v) if k!='unknown' else True
        wj(f,dk); st=d
    return ok(full(x))
def whole(m):
    """整场分析。旧版本解析的比赛可能缺字段，缺了就返回 None，页面会写明"""
    try: return team.analyze(m)
    except (KeyError,TypeError,IndexError): return None
async def teamview(q):
    m=getm(q.path_params['id'])
    return ok(dict(team=await asyncio.to_thread(whole,m))) if m else bad('找不到这场比赛',404)
def reportdata(mid,pid,unset=False):
    """导出用的全部内容，只读不写。没答的决策题不放，免得剧透；玩家写的对队友的看法也不放，免得发给别人时尴尬"""
    m=getm(mid); i=pick(m,pid) if m else None
    if i is None: return None
    M=(rj(APP/'static'/'map_data.json',{}) or {}).get(m['map'])
    if unset:   # 没选复盘对象：不带任何人的个人内容，只带整场的 AI 分析（做过才有）
        a=present(m,-1,rj(aifile(mid,'all')) or {}); [a.pop(k,None) for k in('usage','models')]; return dict(m=m,me=i,ai=a,map=M,team=whole(m),at=int(time.time()))
    raw=rj(aifile(mid,pid)) or {}; a=present(m,i,raw); a.pop('usage',None); a.pop('models',None)
    if a.get('verdict'): a['verdict'].pop('views',None)
    vw=raw.get('views') or {}; a['views']=bool(vw.get('players') or vw.get('note')); st=raw.get('decide') or {}; dec=None
    if st.get('ans') and st.get('list'):
        rd=decset(mid,pid,m,i,st)[1]; L=[x for x in st['list'] if x['id'] in st['ans'] and rd(x['r'])]; dec=dict(items=[decfull(m,i,st,rd,x) for x in L],left=len(st['list'])-len(L))
    v=versus(m,i); m['homework']=hwdone(m,i)
    return dict(m=m,me=i,ai=a,dec=dec,suggest=metrics.suggest(m,i),pro=dict(n=len(v['pros']),groups=[{k:x for k,x in g.items() if k not in('you','pro')} for g in v['groups']]),map=M,at=int(time.time()))
async def report(q):
    """打印页。数据直接写进页面，浏览器载入完就能打印，不用等接口"""
    d=await asyncio.to_thread(reportdata,q.query_params.get('id',''),q.query_params.get('player',''),bool(q.query_params.get('unset')))
    if not d: return bad('找不到这场比赛或这名玩家',404)
    j=json.dumps(d,ensure_ascii=False).replace('<','\\u003c')   # 昵称里有 </script> 也不会跑出去
    return Response((APP/'static'/'report.html').read_text(encoding='utf-8').replace('__DATA__',j),media_type='text/html',headers={'Cache-Control':'no-store'})
PDFL=asyncio.Lock()
async def topdf(q):
    mid=q.path_params['id']; pid=q.query_params.get('player',''); m=getm(mid)
    if not m or pick(m,pid) is None: return bad('找不到这场比赛或这名玩家',404)
    try:
        async with PDFL: b=await asyncio.to_thread(pdf.make,f'http://127.0.0.1:{PORT}/report?id={mid}&player={pid}'+('&unset=1' if q.query_params.get('unset') else ''))
    except pdf.PDFError as e: return bad(str(e),500)
    return Response(b,media_type='application/pdf',headers={'Cache-Control':'no-store'})
async def chat(q):
    mid=q.path_params['id']; b=await q.json(); pid=b.get('player',''); m=getm(mid); i=pickai(m,pid) if m else None; c=cfg()
    if i is None: return bad('找不到这名玩家',404)
    f=aifile(mid,pid)
    if b.get('clear'): st=rw(f); st['chat']=[]; wj(f,st); return ok({})
    if not c['api_key']: return bad('还没有填 API 密钥，请先到「设置」里填写')
    text=str(b.get('q','')).strip()[:2000]
    if not text: return bad('请输入问题')
    rw(f)   # 存不了就先别花钱
    async def gen():
        st=rj(f) or {}; use={}
        try:
            async for x in llm.chat(c,m,i,st,st.get('chat',[]),text,use,reps(mid)):
                if x.get('done'):
                    st=rw(f); H=st.setdefault('chat',[]); H.append(dict(role='user',raw=x['rawq'],text=text)); H.append(dict(role='assistant',raw=x['raw'],text=x['text'],bad=x['bad'])); u=st.setdefault('usage',{})
                    for k,v in use.items(): u[k]=(u.get(k,0)+v) if k!='unknown' else True
                    wj(f,st); yield 'data: '+json.dumps(dict(done=True,text=x['text'],bad=x['bad']),ensure_ascii=False)+'\n\n'
                else: yield 'data: '+json.dumps(x,ensure_ascii=False)+'\n\n'
        except (llm.LLMError,BadFile) as e: yield 'data: '+json.dumps(dict(error=str(e)),ensure_ascii=False)+'\n\n'
    return StreamingResponse(gen(),media_type='text/event-stream',headers={'Cache-Control':'no-store'})
def rows(pid):
    o=[]
    for m in reversed(matches()):
        i=pick(m,pid)
        if i is None: continue
        p=m['players'][i]; b,a,u=p['basic'],p['aim'],p['util']; t=p['team']; sc=m['score'] if t==0 else m['score'][::-1]
        o.append(dict(id=m['id'],map=m['mapzh'],mtime=m.get('mtime'),score=sc,win=sc[0]>sc[1],draw=sc[0]==sc[1],rounds=len(m['rounds']),k=b['k'],d=b['d'],adr=b['adr'],kast=b['kast'],rating=b['rating'],first_kill=b['ok'],first_death=b['od'],eng_acc=a['eng_acc'],first_acc=a['first_acc'],stop_ok=a['stop_ok'],cross=a['cross'],react=a['react'],ttd=a['ttd'],head_rate=a['head_rate'],
          flash_rate=u['fl_rate'],unused_avg=u['unused_avg'],util_dmg=round(b['ud']/max(1,b['rounds']),1),traded=b['traded'],untraded=b['untraded'],t_adr=p['sides']['T']['basic']['adr'],ct_adr=p['sides']['CT']['basic']['adr'],death_tags=p['death_tags'],
          spots=[[d['side'],d['pos']] for d in m['deaths'] if d['v']==i]))
    return o
async def trends(q):
    pid=q.query_params.get('player') or cfg()['me']; r=await asyncio.to_thread(rows,pid); f=DATA/f'trend_{re.sub(chr(92)+"D","",pid)}.json'
    if q.method=='GET': return ok(dict(rows=r,ai=rj(f)))
    c=cfg()
    if not c['api_key']: return bad('还没有填 API 密钥，请先到「设置」里填写')
    if len(r)<2: return bad('至少要两场比赛')
    use={}
    try: o=await llm.trend(c,[{k:v for k,v in x.items() if k not in('id','mtime','spots')} for x in r[-20:]],use)
    except llm.LLMError as e: return bad(str(e))
    o['usage']=use; o['n']=len(r); wj(f,o); return ok(o)
def awpyver():
    try:
        import importlib.metadata as im; return im.version('awpy')
    except Exception: return '未知'
async def update(q):
    def go():
        try: r=subprocess.run([sys.executable,str(APP/'update.py')],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=1500,env={**os.environ,'PYTHONUTF8':'1'})
        except subprocess.TimeoutExpired: return None
        return (r.stdout.strip().splitlines() or [''])[-1]
    m=await asyncio.to_thread(go)
    return ok({'msg':m}) if m else bad('更新失败，请检查网络后重试')
async def index(q): return FileResponse(APP/'static'/'index.html',headers={'Cache-Control':'no-store'})
async def ping(q): return ok({'app':'cs2-review'})

class Guard:
    """只接受本机页面的请求，挡住其他网站借浏览器访问本地服务"""
    def __init__(s,app): s.app=app
    async def __call__(s,scope,rx,tx):
        if scope['type']=='http':
            h={k.decode().lower():v.decode('latin1') for k,v in scope['headers']}; good={f'127.0.0.1:{PORT}',f'localhost:{PORT}'}; og=h.get('origin')
            if h.get('host') not in good or (og and og.split('://')[-1] not in good) or (scope['method'] not in('GET','HEAD') and h.get('x-cs2')!='1'): return await bad('拒绝访问',403)(scope,rx,tx)
        await s.app(scope,rx,tx)
async def onerr(q,e): return bad('请求有误',400)
async def onbad(q,e): return bad(str(e),500)
R=[Route('/',index),Route('/api/ping',ping),Route('/report',report),Route('/api/match/{id}/pdf',topdf,methods=['POST']),Route('/api/match/{id}/team',teamview),Route('/api/update',update,methods=['POST']),Route('/api/state',state),Route('/api/upload',upload,methods=['POST']),Route('/api/import',imp,methods=['POST']),Route('/api/job/{id}',job),Route('/api/match/{id}',match,methods=['GET','DELETE']),Route('/api/match/{id}/replay/{n:int}',replay),
 Route('/api/match/{id}/ai',ai,methods=['GET','POST']),Route('/api/match/{id}/chat',chat,methods=['POST']),Route('/api/match/{id}/op',op,methods=['POST']),Route('/api/match/{id}/decide',decisions,methods=['GET','POST']),Route('/api/match/{id}/pro',setpro,methods=['POST']),Route('/api/match/{id}/compare',comparison),Route('/api/homework',homework,methods=['GET','POST']),Route('/api/match/{id}/date',setdate,methods=['POST']),Route('/api/match/{id}/views',views,methods=['POST']),Route('/api/config',config,methods=['POST']),Route('/api/config/test',cfgtest,methods=['POST']),Route('/api/trends',trends,methods=['GET','POST']),Mount('/static',StaticFiles(directory=APP/'static'))]
app=Guard(Starlette(routes=R,exception_handlers={ValueError:onerr,json.JSONDecodeError:onerr,BadFile:onbad}))
def main():
    global PORT
    import urllib.request
    for p in range(PORT,PORT+20):
        s=socket.socket()
        if os.name!='nt': s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)   # 刚关掉又重启时沿用原端口
        try: s.bind(('127.0.0.1',p)); s.close(); PORT=p; break
        except OSError:
            s.close()
            try:
                if b'cs2-review' in urllib.request.urlopen(f'http://127.0.0.1:{p}/api/ping',timeout=2).read(): print('工具已经在运行，直接打开页面'); webbrowser.open(f'http://127.0.0.1:{p}/'); return
            except Exception: pass
    for f in UP.glob('*.bin'): f.unlink(missing_ok=True)
    u=f'http://127.0.0.1:{PORT}/'; print(f'\n  CS2 复盘已启动：{u}\n  用完关掉这个窗口就行\n',flush=True)
    if not os.environ.get('CS2_NO_BROWSER'): threading.Timer(1.2,lambda:webbrowser.open(u)).start()
    uvicorn.run(app,host='127.0.0.1',port=PORT,log_level='warning')
if __name__=='__main__': main()
