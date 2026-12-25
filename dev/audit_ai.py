"""检查真实的 AI 输出（data/matches/*/ai_*.json）：依据、数字、空话、职责说法。只读，不改任何文件，也不碰 config.json。
用法（在工具自己的 .venv 里运行）：python dev/audit_ai.py [data/matches 的路径]
列出来的是“值得人看一眼的地方”，不等于一定错。"""
import sys, json, re, copy
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT/'app'))
import llm
EMPTY=re.compile(r'提高枪法|提升枪法|加强(?:沟通|配合|练习|意识)|多(?:沟通|练习|练枪|注意)|注意(?:站位|配合|走位|时机)|提升意识|保持(?:冷静|专注|稳定)|合理(?:使用|利用|分配)|更加?谨慎')
ROLE=('突破位','潜伏位','狙击位','道具位','跟进补枪位')
def walk(x,path=''):
    if isinstance(x,dict):
        yield path,x
        for k,v in x.items(): yield from walk(v,f'{path}.{k}' if path else k)
    elif isinstance(x,list):
        for i,v in enumerate(x): yield from walk(v,f'{path}[{i}]')
def audit(m,me,st):
    """返回 [(类别, 位置, 说明)]"""
    bk=llm.Book(m,me); L=[]; R={v['p']:{(q or {}).get('role') for q in (v.get('pos') or {}).values()} for v in m.get('verdict') or []}
    full=bk.head()+'\n'+bk.me_stats()+'\n'+bk.duties()+'\n'.join(bk.round(r) for r in m['rounds'])
    parts=[(f'第 {n} 回合',copy.deepcopy(o),int(n),bk.head()+bk.duties()+bk.round(m['rounds'][int(n)-1])) for n,o in (st.get('rounds') or {}).items()]
    if st.get('match'): parts.append(('整场',copy.deepcopy(st['match']),None,full+'\n'.join(str(x['v']) for x in llm.MT.options(m,me))))
    if st.get('verdict') and m.get('verdict'): parts.append(('功过',copy.deepcopy(st['verdict']),None,llm.verdict_text(bk)))
    for name,o,rn,facts in parts:
        bk.check(o,rn,facts)
        if name=='功过': bk.judge(o)
        for p,x in walk(o):
            w=f'{name} {p}'.strip()
            if x.get('check')=='weak': L.append(('依据',w,x['check_note']))
            if x.get('num_note'): L.append(('数字',w,x['num_note']))
            if x.get('fact_note'): L.append(('说法',w,x['fact_note']))
            for k,t in x.items():
                if not isinstance(t,str) or k in('num_note','fact_note','check_note'): continue
                for z in EMPTY.findall(t): L.append(('空话',f'{w}.{k}',f'「{z}」：{t[:60]}'))
                for c,z in re.findall(r'(P(?:10|[1-9])(?!\d)|你)[^，。；P你]{0,8}?('+'|'.join(ROLE)+')',t):
                    i=me if c=='你' else bk.idx.get(c); r=R.get(i,set())-{None}
                    if r and z not in r: L.append(('职责',f'{w}.{k}',f"说 {c} 是{z}，程序认的是{'、'.join(sorted(r))}"))
    return L
def main():
    d=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'data'/'matches'; n=0
    for f in sorted(d.glob('*/ai_*.json')):
        m=json.loads((f.parent/'analysis.json').read_text(encoding='utf-8')); st=json.loads(f.read_text(encoding='utf-8')); me=next((i for i,p in enumerate(m['players']) if p['id']==f.stem[3:]),None)
        if me is None or not any(st.get(k) for k in('rounds','match','verdict')): continue
        n+=1; L=audit(m,me,st); print(f"\n{f.parent.name}/{f.name}（{m['mapzh']}）：{len(L)} 处")
        for k in('依据','数字','说法','空话','职责'):
            x=[z for z in L if z[0]==k]; print(f'  {k} {len(x)} 处'); [print(f'    {a}：{b}') for _,a,b in x[:15]]
            if len(x)>15: print(f'    另有 {len(x)-15} 处')
    if not n: print('还没有 AI 输出。先在工具里对一场比赛点「开始复盘」。')
if __name__=='__main__': main()
