# 模拟 OpenAI 兼容接口（127.0.0.1:8899），不花钱测完整流程。故意混入编造的依据、错误编号和错误选手，检查核对逻辑。
# 用法：python dev/mock_llm.py，然后把工具「设置」里的接口地址改成 http://127.0.0.1:8899，密钥随便填（含 bad 模拟密钥错误，含 poor 模拟余额不足）
import json,re,asyncio
from starlette.applications import Starlette
from starlette.responses import JSONResponse,StreamingResponse
from starlette.routing import Route
import uvicorn
N=[0]
async def cc(q):
    b=await q.json(); N[0]+=1; key=q.headers.get('authorization','')
    if 'bad' in key: return JSONResponse({'error':{'message':'Authentication Fails'}},401)
    if 'poor' in key: return JSONResponse({'error':{'message':'Insufficient Balance'}},402)
    u=b['messages'][-1]['content']; al='\n'.join(m['content'] for m in b['messages']); open(__import__('os').path.join(__import__('tempfile').gettempdir(),'last_prompt.txt'),'w',encoding='utf-8').write(al)
    us=dict(prompt_tokens=len(al)//2,completion_tokens=900,prompt_cache_hit_tokens=100,prompt_cache_miss_tokens=len(al)//2-100)
    if b.get('stream'):
        async def g():
            yield 'data: '+json.dumps({'choices':[{'delta':{'reasoning_content':'想'}}]})+'\n\n'
            for x in ['P1 在第 5 回合','的问题是**没有等队友**，见 [R5-28]，','另外 [R99-1] 也能看出来。<img src=x onerror=alert(1)>']: await asyncio.sleep(.1); yield 'data: '+json.dumps({'choices':[{'delta':{'content':x}}]})+'\n\n'
            yield 'data: '+json.dumps({'choices':[{'delta':{},'finish_reason':'stop'}],'usage':us})+'\n\ndata: [DONE]\n\n'
        return StreamingResponse(g(),media_type='text/event-stream')
    if N[0]==3: return JSONResponse({'error':{'message':'busy'}},503)
    kills=re.findall(r'\[(R\d+-\d+)\] \S+(?: \d+ 秒)? (P\d+)（[^）]*）用 .*? 击杀 (P\d+)',u)
    if '下面这几条没通过' in u:   # 核对出错让它改一次：写错击杀对象的改对，其余嘴硬不改
        f=[(n,json.loads(x)) for n,x in re.findall(r'^\[(\d+)\] 原文：(\{.*\})$',u,re.M)]; o=dict(fixes=[dict(id=n,new=x) for n,x in f]+[dict(id='99',new=dict(text='编的'))])
        for z in o['fixes']:
            k=z['new'].get('nums') or [{}]
            if k[0].get('value')=='P99': y=re.search(r'\['+k[0]['ev']+r'\] .*?击杀 (P\d+)',al)[1]; z['new'].update(text=f"{k[0]['who']} 击杀 {y}",nums=[dict(k[0],value=y)])
    elif '最后检查一遍上面这份总结里的建议' in u:   # 建议互相矛盾：第一条换掉改法，后面几条故意写坏
        f=[(n,json.loads(x)) for n,x in re.findall(r'^\[(\d+)\] [^：]*：(\{.*\})$',u,re.M)]; n,x=next((n,x) for n,x in f if 'fix' in x); o=dict(fixes=[dict(id=n,why='标题说没人补，改法却是退',new=dict(fix='第二个人贴近，第一个人倒下就立刻补枪',detail='不该被改')),dict(id='99',why='x',new=dict(fix='编的')),dict(id=f[-1][0],new=dict(advice='没写原因'))])
    elif '每个人的功过' in u:
        bs=re.findall(r'\[(B\d+)\] R(\d+) .*? (P\d+)（(?:我方|A 队|B 队)）',u); hs=re.findall(r'\[(H\d+)\]',u); ev=re.findall(r'\[(R\d+-\d+)\] \S+ (P4)',u); vw=re.findall(r'- (P\d+)：玩家认为',u)
        o=dict(headline='一人战绩亮眼，团队各打各的',players=[dict(p=f'P{i}',title='测试称号',text=f'P{i} 这场有起有落',evidence=[]) for i in range(1,7)]+[dict(p='P99',title='x',text='y')],views=[{'p':p,'verdict':'部分站得住','for':'队友死在附近 19 次里有 6 次他没有动作','against':'补枪成功 5 次，全队最多','evidence':[ev[0][0]] if ev else []} for p in vw]+[{'p':'P2','verdict':'站得住','for':'用户没提过，应丢弃'}],
          plays=[dict(b=bs[0][0],level=9,title='闪光弹敌我不分',roast='这颗闪把自己人安排得明明白白',right='先报闪再扔')]+[dict(b='B999',level=5,title='编的')],cleared=[dict(b=x[0],why='刚打完一波，换弹正常') for x in bs[5:9]],highlights=[dict(h=hs[0],title='三连发',text='补枪节奏很好')])
    elif '这是一道决策题' in u or '上面是一道决策题' in u:
        ks=re.findall(r'(\w+)=',u.split('选项：')[1].split('\n')[0]); ev=re.findall(r'\[(R\d+-\d+)\]',u); o=dict(best=ks[0],why=['人数占优，不用急'],options=[dict(k=k,verdict='合理' if k==ks[0] else '有风险',text='看队友位置') for k in ks]+[dict(k='编的',verdict='合理',text='x')],yours='想法可以',how='退到包点，等队友',unknown='对方有没有狙',evidence=ev[-1:]+['R99-9'])
    elif '这次操作，输出 json' in u:
        ev=re.findall(r'\[(R\d+-\d+)\]',u); o=dict(what='P1 切刀赶路时撞上架枪的对手，没来得及切枪',verdict='下饭',key='危险区域掏刀',why=['拿着刀进入对手视野','移动速度 250，没有停'],better=[dict(text='过匪坡前先切枪',gain='至少能对上一枪')],unknown='有没有队友报点',evidence=ev[-1:])
    elif '整场两队复盘' in u:
        a,c=kills[0],kills[-1]; T=dict(re.findall(r'(P\d+)：([AB]) 队',u)); f=dict(text=f'{a[1]} 在这里拿到击杀',advice='前两个人一起过',evidence=[a[0],c[0]]); pr=dict(title='第一波接触没人补',type='配合',detail=f'{a[2]} 和 {c[2]} 倒下后没有人跟上',fix='第二个人贴近到能补枪的距离',drill='五人在本地图练 A 点进攻 10 次',evidence=[a[0],c[0]])
        o=dict(headline='A 队开局占优，B 队后程追回',overall='上半场两队各有来回，下半场 B 队守住了关键回合。命中率 98.7% 是编的。',phases=[f],a=dict(t=f,ct=f,problems=[pr],strengths=[f],practice='先练两人一组过香蕉道'),b=dict(t=f,ct=f,problems=[dict(title='只有一个回合',detail=f'{a[2]} 倒得太早',fix='x',drill='y',evidence=[a[0]])],strengths=[],practice='先练回防'),economy=f,utility=dict(f,text='你扔的闪光太早'),key_rounds=[dict(round=1,text=f'第 1 回合 {T.get(a[2],"A")} 队的 {a[2]} 先倒下',evidence=[a[0]]),dict(round=2,text='第 2 回合 A 队赢下，第 2 回合 B 队赢下',evidence=[next(k[0] for k in kills if k[0].startswith('R2-'))])])
    elif '中立教练' in u:
        k=kills[0] if kills else ('R1-1','P1','P2'); f=dict(text=f'{k[1]} 先开枪拿到人数优势',better='',evidence=[k[0]]); o=dict(summary='第一枪丢人后被逐个击破',t_plan='慢打后提速',ct_plan='两人守 B',turning=dict(text=f'{k[1]} 击杀 {k[2]}',evidence=[k[0]]),a=[f],b=[dict(text=f'{k[2]} 命中率 98.7%',better='等队友到位再拉',evidence=[k[0]])])
    elif '整场深度复盘' in u:
        a,c=kills[0],kills[-1]; f=dict(text=f'{a[1]} 在这里拿到击杀',advice='多用双人配合',evidence=[a[0],c[0]])
        o=dict(followup='上次的作业：香蕉道死亡达标了，P1 没有再单走' if '# 上次布置的作业' in u else '',headline='CT 方守不住 B 点，T 方节奏偏慢',overall='上半场守 B 时多次单人面对两到三人，下半场进攻靠个人突破。',problems=[dict(title='守 B 时站位重复',detail=f'{a[1]} 多次在同一位置接敌',fix='第一枪后换位',drill='创意工坊预瞄图每天 10 分钟',evidence=[a[0]],type='配合',goal='香蕉道死亡降下来',metric='spot_deaths',param=(re.findall(r'spot_deaths｜参数 (\S+ .*?)：',u) or [''])[0],target=99),dict(title='编造的依据',metric='瞎编的指标',target=1,detail='P1 这条不存在',fix='x',drill='y',evidence=['R40-3']),dict(title='人对不上',detail='P4 在这里失误',fix='x',drill='y',evidence=[next(k[0] for k in kills if 'P4' not in k[1:])])],strengths=[f],our_t=f,our_ct=f,enemy=[dict(text='对手喜欢慢打 B',counter='留一颗烟',evidence=[c[0]])],aim=dict(text='急停合格',advice='保持'),utility=dict(text='闪光偏少',advice='多要闪'),economy=dict(text='正常',advice='无'),key_rounds=[dict(round=5,text='长枪局丢掉')])
    elif 'focus' in u and '一周' in u: o=dict(summary='样本少',improving=['ADR 提高'],worse=['道具没用完'],focus=[dict(title='急停',why='70%',plan='每天 15 分钟'),dict(title='闪光',why='低',plan='每天 10 分钟')])
    else:
        k=kills[0] if kills else ('R1-1','P1','P2'); o=dict(summary='第一枪丢人后被逐个击破',t_plan='慢打后提速',ct_plan='两人守 B',turning=dict(text=f'{k[1]} 击杀 {k[2]}',evidence=[k[0]]),good=[dict(text=f"{k[1]} 击杀 P99",nums=[dict(who=k[1],item='击杀了谁',value='P99',ev=k[0])],evidence=[k[0]])] if kills else [],fix=[dict(text='回防太晚',better='听到第一颗烟就动',evidence=[k[0]])],team=[dict(text=f'{k[1]} 爆头率 98.7%，全靠他',better='',evidence=[k[0]])])
    return JSONResponse({'choices':[{'message':{'content':json.dumps(o,ensure_ascii=False)},'finish_reason':'stop'}],'usage':us})
uvicorn.run(Starlette(routes=[Route('/chat/completions',cc,methods=['POST'])]),host='127.0.0.1',port=8899,log_level='error')
