"""界面冒烟测试：打开每个页面，检查脚本错误和手机宽度下的横向溢出，再把每场比赛导出一次 PDF。
需要 pip install playwright 和本机 Chrome，工具要先启动，并且至少解析过一场比赛。用法：python dev/ui_smoke.py [chrome 路径]"""
import asyncio, os, re, sys
from playwright.async_api import async_playwright
B=f"http://127.0.0.1:{os.environ.get('CS2_PORT','8730')}/"
async def main():
    async with async_playwright() as p:
        kw=dict(executable_path=sys.argv[1],args=['--no-sandbox']) if len(sys.argv)>1 else dict(channel='chrome'); b=await p.chromium.launch(**kw); g=await b.new_page(); err=[]
        g.on('pageerror',lambda e:err.append(str(e))); g.on('console',lambda m:err.append(m.text) if m.type=='error' else None); await g.goto(B)
        st=await g.evaluate("fetch('/api/state').then(r=>r.json())"); mid=st['matches'][0]['id']; bad=0
        for w,h in((1280,900),(420,850)):
            await g.set_viewport_size(dict(width=w,height=h))
            for t in ['','homework','trends','settings']+[f'm/{mid}/{x}/2' for x in('sum','ai','dec','pro','cred','round','aim','util','death','eco','play')]:
                await g.goto(B+'#/'+t); await g.wait_for_timeout(500); s=await g.evaluate('document.documentElement.scrollWidth')
                if s>w+1: print('溢出',w,t,s); bad+=1
        for x in st['matches'][:3]:   # 整场模式：每页都不能出现“你”和“本队”（AI 写的字不算，那部分由核对来标）；选了人就回到个人复盘
            a=await g.evaluate(f"fetch('/api/match/{x['id']}/ai?player=all').then(r=>r.json()).then(a=>!!(a.match||a.verdict))"); x['aiall']=a
            await g.goto(B+'#/m/'+x['id']); await g.wait_for_selector('#who'); await g.select_option('#who','-1')
            for w,h in((1280,900),(420,850)):
                await g.set_viewport_size(dict(width=w,height=h))
                for t in('sum','ai','dec','pro','cred','round','aim','util','death','eco','play'):
                    await g.click(f'[data-tab={t}]'); await g.wait_for_timeout(500); u=await g.evaluate("[$('#pane').innerText+$('.strip').getAttribute('aria-label')+[...document.querySelectorAll('#pane [data-tip],.strip [data-tip]')].map(e=>e.dataset.tip).join(),document.documentElement.scrollWidth]"); n=await g.evaluate("$('#who').value")
                    z=re.search(r'.{0,12}(你(?!们)|本队|undefined|NaN|\[object|null).{0,12}',u[0])
                    if n!='-1' or len(u[0])<80 or (z and not x.get('pro') and not(a and z[1] in('你','本队'))) or u[1]>w+1: print('整场模式不对',x['id'],w,t,n,z and z[0],u[1]); bad+=1
            await g.set_viewport_size(dict(width=1280,height=900)); await g.click('[data-tab=sum]'); await g.select_option('#who','0'); await g.wait_for_timeout(500)
            if '本队' not in await g.evaluate("$('#pane').innerText"): print('选人后没有回到个人复盘',x['id']); bad+=1
        for x in st['matches']:   # 打印页要没有报错、没有漏出 undefined，PDF 要能生成
            m=await g.evaluate(f"fetch('/api/match/{x['id']}').then(r=>r.json())")
            for q in {m['players'][0]['id'],m['players'][-1]['id'],st['config']['me']}&{q['id'] for q in m['players']}:
                await g.goto(f"{B}report?id={x['id']}&player={q}"); s=await g.evaluate("document.documentElement.dataset.ready?document.body.innerText:''")
                if not s or any(z in s for z in('undefined','NaN','[object')): print('打印页不对',x['id'],q); bad+=1
                await g.goto(f"{B}report?id={x['id']}&player={q}&unset=1"); u=await g.evaluate("[...document.querySelectorAll('h2.part')].map(e=>e.innerText).join()+(/你(?!们)|本队|undefined|NaN/.test(document.body.innerText.replace(/怎么看这份报告[^]*/,''))?'漏了':'')")
                if ('漏了' in u and not x.get('aiall')) or not all(z in u for z in('胜负原因','两队对比','逐回合摘要')) or ('战术问题和改法' in u)==('两队最该改的问题' in u): print('没选人时内容不对',x['id'],q); bad+=1
                r=await g.evaluate(f"fetch('/api/match/{x['id']}/pdf?player={q}',{{method:'POST',headers:{{'X-CS2':'1'}}}}).then(async r=>[r.status,(await r.text()).slice(0,60)])")
                if r[0]!=200 or not r[1].startswith('%PDF'): print('PDF 没生成',x['id'],q,r); bad+=1
        print(err or '没有脚本错误'); await b.close(); sys.exit(bool(err or bad))
asyncio.run(main())
