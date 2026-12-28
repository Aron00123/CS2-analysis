"""检查真实的 AI 输出（data/matches/*/ai_*.json）：依据、数字、空话、职责说法。只读，不改任何文件，也不碰 config.json。
用法（在工具自己的 .venv 里运行）：python dev/audit_ai.py [data/matches 的路径]
列出来的是“值得人看一眼的地方”，不等于一定错。"""
import sys, json, re, copy, gzip
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT/'app'))
import llm, decide
EMPTY=re.compile(r'提高枪法|提升枪法|加强(?:沟通|配合|练习|意识)|多(?:沟通|练习|练枪|注意)|注意(?:站位|配合|走位|时机)|提升意识|保持(?:冷静|专注|稳定)|合理(?:使用|利用|分配)|更加?谨慎')
ROLE=('突破位','潜伏位','狙击位','道具位','跟进补枪位')
def walk(x,path=''):
    if isinstance(x,dict):
        yield path,x
        for k,v in x.items():
            if k not in('was','nums'): yield from walk(v,f'{path}.{k}' if path else k)
    elif isinstance(x,list):
        for i,v in enumerate(x): yield from walk(v,f'{path}[{i}]')
def audit(m,me,st,folder=None):
    """返回 [(类别, 位置, 说明)]"""
    rd=lambda n:json.loads(gzip.decompress((folder/'replay'/f'{n}.json.gz').read_bytes())) if folder and (folder/'replay'/f'{n}.json.gz').exists() else None
    bk=llm.Book(m,me,rd=rd if folder else None); L=[]; R={v['p']:{(q or {}).get('role') for q in (v.get('pos') or {}).values()} for v in m.get('verdict') or []}
    full=bk.head()+'\n'+bk.me_stats()+'\n'+bk.duties()+'\n'.join(bk.round(r) for r in m['rounds'])
    parts=[(f'第 {n} 回合',copy.deepcopy(o),int(n),bk.head()+bk.duties()+bk.round(m['rounds'][int(n)-1])) for n,o in (st.get('rounds') or {}).items()]
    if st.get('match'): parts.append(('整场',copy.deepcopy(st['match']),None,full+'\n'.join(str(x['v']) for x in ([] if me<0 else llm.MT.options(m,me)))))
    if st.get('verdict') and m.get('verdict'): parts.append(('功过',copy.deepcopy(st['verdict']),None,llm.verdict_text(bk)))
    Q={x['id']:x for x in (st.get('decide') or {}).get('list') or []}; dq={}
    for i,a in ((st.get('decide') or {}).get('ans') or {}).items():   # 决策题讲解
        if i not in Q or not a.get('ai') or not folder: continue
        rep=json.loads(gzip.decompress((folder/'replay'/f"{Q[i]['r']}.json.gz").read_bytes())); q=decide.ask(m,rep,me,Q[i]); w=f"决策题 第 {q['r']} 回合"; dq[w]=q
        parts.append((w,copy.deepcopy(a['ai']),q['r'],bk.duties(bk.side(m['rounds'][q['r']-1]))+llm.decide_text(bk,q,a,decide.reveal(m,rep,me,Q[i]))))
    for name,o,rn,facts in parts:
        bk.check(o,rn,facts)
        if name=='功过': bk.judge(o)
        if name in dq: bk.foresight(o,dq[name])
        for p,x in walk(o):
            w=f'{name} {p}'.strip()
            if x.get('check')=='weak': L.append(('依据',w,x['check_note']))
            if x.get('claim_note'): L.append(('数字',w,x['claim_note']))
            if x.get('num_note'): L.append(('数字',w,x['num_note']))
            if x.get('fact_note'): L.append(('说法',w,x['fact_note']))
            for k,t in x.items():
                if not isinstance(t,str) or k in('num_note','fact_note','check_note'): continue
                for z in EMPTY.findall(t): L.append(('空话',f'{w}.{k}',f'「{z}」：{t[:60]}'))
                for c,z in re.findall(r'((?<![A-Za-z])P(?:10|[1-9])(?!\d)|你)[^，。；P你]{0,8}?('+'|'.join(ROLE)+')',t):
                    i=me if c=='你' else bk.idx.get(c); r=R.get(i,set())-{None}
                    if r and z not in r: L.append(('职责',f'{w}.{k}',f"说 {c} 是{z}，程序认的是{'、'.join(sorted(r))}"))
    return L
def main():
    d=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'data'/'matches'; n=0
    for f in sorted(d.glob('*/ai_*.json')):
        m=json.loads((f.parent/'analysis.json').read_text(encoding='utf-8')); st=json.loads(f.read_text(encoding='utf-8')); me=-1 if f.stem=='ai_all' else next((i for i,p in enumerate(m['players']) if p['id']==f.stem[3:]),None)
        if me is None or not any(st.get(k) for k in('rounds','match','verdict','decide')): continue
        n+=1; L=audit(m,me,st,f.parent); print(f"\n{f.parent.name}/{f.name}（{m['mapzh']}）：{len(L)} 处")
        for k in('依据','数字','说法','空话','职责'):
            x=[z for z in L if z[0]==k]; print(f'  {k} {len(x)} 处'); [print(f'    {a}：{b}') for _,a,b in x[:15]]
            if len(x)>15: print(f'    另有 {len(x)-15} 处')
    if not n: print('还没有 AI 输出。先在工具里对一场比赛点「开始复盘」。')
if __name__=='__main__': main()
