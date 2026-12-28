"""保存流程测试：不花钱、不联网。把 app 和 data/matches 复制到临时文件夹里跑，不碰正式的 data/ 和 config.json。
检查旧结果不会丢：重新分析失败、重新断案、文件损坏、重新解析同一场。需要 data/matches 里至少有一场比赛。"""
import sys, json, shutil, tempfile, time, types, os, asyncio
from pathlib import Path
SRC=Path(__file__).resolve().parent.parent; BAD=[]
def t(n,ok,got=''):
    print('OK  ' if ok else 'FAIL',n,'' if ok else got)
    if not ok: BAD.append(n)
def main():
    fs=[f for f in sorted((SRC/'data'/'matches').glob('*/analysis.json')) if 'verdict' in json.loads(f.read_text(encoding='utf-8'))]
    if not fs: print('data/matches 里没有比赛，没法测'); sys.exit(2)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        R=Path(d); shutil.copytree(SRC/'app',R/'app',ignore=shutil.ignore_patterns('__pycache__','radar')); mid=fs[0].parent.name; D=R/'data'/'matches'/mid
        shutil.copytree(fs[0].parent,D,ignore=shutil.ignore_patterns('ai_*','old_*')); sys.path.insert(0,str(R/'app')); run(R,D,mid)
    print('\n全部通过' if not BAD else f'\n{len(BAD)} 项不对：{BAD}'); sys.exit(bool(BAD))
def run(R,D,mid):
    import server, llm
    from starlette.testclient import TestClient
    m=json.loads((D/'analysis.json').read_text(encoding='utf-8')); pid=m['players'][0]['id']; F=D/f'ai_{pid}.json'; H=R/'data'/'homework.json'; S=dict(boom=False,n=0,tag='一'); rd=lambda:json.loads(F.read_text(encoding='utf-8'))
    async def fake(cfg,model,msgs,client,use):   # 假的模型：boom 时整场总结失败，回合照常
        u=msgs[-1]['content']
        if '"plays"' in u: return dict(headline='断案'+S['tag'],players=[])
        if '"t_plan"' in u: S['n']+=1; return dict(summary='回合'+S['tag'])
        if S['boom']: raise llm.LLMError('余额不足')
        return dict(headline='整场'+S['tag'],problems=[])
    llm.ask_json=fake; server.wj(server.CFG,dict(api_key='test',me=pid))
    with TestClient(server.app,base_url=f'http://127.0.0.1:{server.PORT}',headers={'X-CS2':'1'}) as c:
        def go(q=''):
            j=c.post(f'/api/match/{mid}/ai?player={pid}{q}').json()
            if 'id' not in j: return j
            while (x:=c.get('/api/job/'+j['id']).json())['state']=='run': time.sleep(.02)
            return x
        A=lambda:c.get(f'/api/match/{mid}/ai?player={pid}').json(); olds=lambda:sorted(D.glob('old_ai_*')); N=len(m['rounds'])
        go(); go('&kind=verdict'); t('第一次分析和断案能存下来',A()['match']['headline']=='整场一' and A()['verdict']['headline']=='断案一' and not olds())
        S.update(boom=True,tag='二',n=0); x=go('&redo=1'); a=A(); t('重新分析失败，旧结果还在',x['state']=='fail' and a['match']['headline']=='整场一' and all(r['summary']=='回合一' for r in a['rounds'].values()) and a['pending']==N,a.get('match'))
        S.update(boom=False,n=0); go('&redo=1'); a=A(); t('接着跑不重复花钱，成功后才替换',S['n']==0 and a['match']['headline']=='整场二' and a['rounds']['1']['summary']=='回合二' and not a['pending'] and 'next' not in rd(),S)
        t('替换前留了旧结果',len(olds())==1 and json.loads(olds()[0].read_text(encoding='utf-8'))['match']['headline']=='整场一')
        S['tag']='三'; go('&kind=verdict'); t('重新断案前留了旧结果',A()['verdict']['headline']=='断案三' and any(json.loads(o.read_text(encoding='utf-8'))['verdict']['headline']=='断案一' for o in olds()) and len(olds())==2,olds())
        st=rd(); st['rounds'].pop('1'); st['failed']=1; server.wj(F,st); S.update(boom=True); go(); t('补跑缺的回合时失败，旧总结还在',A()['match']['headline']=='整场二'); S.update(boom=False); go(); t('补跑成功',A()['match']['headline']=='整场三' and len(A()['rounds'])==N)
        good=F.read_bytes(); F.write_bytes(good[:-10]); b=F.read_bytes(); S['n']=0; r=[c.post(f'/api/match/{mid}/views',json=dict(player=pid,players={},note='x')),c.post(f'/api/match/{mid}/chat',json=dict(player=pid,q='问')),c.post(f'/api/match/{mid}/chat',json=dict(player=pid,clear=1)),c.post(f'/api/match/{mid}/ai?player={pid}')]
        t('AI 结果损坏时不保存、不花钱，并说明原因',F.read_bytes()==b and S['n']==0 and all(x.status_code==500 and '损坏' in x.json()['error'] for x in r) and '损坏' in A()['broken'],[(x.status_code,x.text[:60]) for x in r]); F.write_bytes(good)
        O=c.get('/api/homework').json()['options'][:3]; add=lambda o:c.post('/api/homework',json=dict(match=mid,metric=o['k'],param=o['p'])); [add(o) for o in O[:2]]; n=len(json.loads(H.read_text(encoding='utf-8'))[pid]); g=H.read_bytes(); H.write_bytes(g[:-8]); b=H.read_bytes(); r=[add(O[2]),c.get('/api/homework'),c.post(f'/api/match/{mid}/date',json=dict(t=1700000000))]
        t('作业文件损坏时不保存，并说明原因',n==2 and H.read_bytes()==b and all('损坏' in x.text for x in r) and json.loads((D/'analysis.json').read_text(encoding='utf-8'))['mtime']==m['mtime'],[x.text[:80] for x in r]); t('作业文件坏了，比赛页照样能看',c.get('/api/match/'+mid).status_code==200)
        H.write_bytes(g); t('修好后能接着加',add(O[2]).status_code==200 and len(json.loads(H.read_text(encoding='utf-8'))[pid])==3)
        P=server.PROF; P.write_text('{坏',encoding='utf-8'); t('职业参考文件损坏时不保存',c.post(f'/api/match/{mid}/pro',json=dict(on=True)).status_code==500 and P.read_text(encoding='utf-8')=='{坏'); P.unlink()
        g=server.CFG.read_bytes(); server.CFG.write_bytes(g[:-3]); t('设置文件损坏时不覆盖密钥',c.post('/api/config',json=dict(effort='low')).status_code==500 and server.CFG.read_bytes()==g[:-3]); server.CFG.write_bytes(g)
        t('比赛不存在时追问不崩溃',c.post('/api/match/00000000000000/chat',json=dict(player='1',q='x')).status_code==404)
        c.post(f'/api/match/{mid}/date',json=dict(t=1700000000))
    # 重新拖入同一场：真的 worker.main，解析引擎换成直接返回结果的假引擎
    class E:
        def __init__(s,*a): s.R=[]
        def run(s): return json.loads(json.dumps(m))
    sys.modules['analyzer']=types.SimpleNamespace(Engine=E); import worker
    f=R/'x.dem'; f.write_bytes(b'PBDEMS2\0'+b'0'*2000); os.utime(f,(1750000000,)*2); av=sys.argv; sys.argv=['worker',str(f),'x.dem']; g=lambda:json.loads((D/'analysis.json').read_text(encoding='utf-8'))['mtime']
    worker.main(); t('重新解析不冲掉改过的比赛时间',g()==1700000000,g()); (D/'analysis.json').unlink(); worker.main(); t('第一次解析用文件时间',g()==1750000000,g()); sys.argv=av
if __name__=='__main__': main()
