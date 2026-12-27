"""启动冒烟测试：像第一次双击那样运行 app/launch.py，等服务起来，检查接口、页面和地图素材。
用法：python dev/smoke_start.py。会真的装依赖、下载地图素材（只有第一次），不碰 data/ 里已有的比赛。"""
import json, os, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT/'app')); PORT='8797'; B=f'http://127.0.0.1:{PORT}'
def get(p,**h):
    with urllib.request.urlopen(urllib.request.Request(B+p,headers=h),timeout=10) as r: return r.read()
def main():
    p=subprocess.Popen([sys.executable,str(ROOT/'app'/'launch.py')],env={**os.environ,'CS2_PORT':PORT,'CS2_NO_BROWSER':'1','PYTHONUTF8':'1'}); bad=[]
    def t(n,ok): print('OK  ' if ok else 'FAIL',n,flush=True); ok or bad.append(n)
    try:
        for _ in range(900):
            if p.poll() is not None: print('FAIL 启动程序自己退出了',p.returncode); sys.exit(1)
            try: get('/api/ping'); break
            except (urllib.error.URLError,OSError): time.sleep(1)
        else: print('FAIL 15 分钟还没启动'); sys.exit(1)
        t('服务已启动',b'cs2-review' in get('/api/ping')); s=json.loads(get('/api/state')); t('能读状态，解析库已装好','matches' in s and s['awpy']!='未知')
        for f in('/','/static/app.js','/static/glass.js','/static/replay.js','/static/style.css','/static/report.html','/static/report.js','/static/report.css'): t('页面文件 '+f,len(get(f))>100)
        t('地图素材齐全','de_mirage' in json.loads(get('/static/map_data.json')) and get('/static/radar/de_mirage.png')[:4]==b'\x89PNG' and any((ROOT/'mapdata').glob('*/geometry/de_mirage.mesh')))
        try: get('/api/state',Origin='https://example.com'); t('拒绝其他网站访问',False)
        except urllib.error.HTTPError as e: t('拒绝其他网站访问',e.code==403)
        import pdf   # 导出 PDF 靠本机浏览器，没装就跳过。这里没有比赛，只存首页，看这台电脑的浏览器能不能用
        if pdf.find(): t('能用本机浏览器存 PDF',pdf.make(B+'/').startswith(b'%PDF'))
        else: print('跳过 没有 Chrome 或 Edge，PDF 没测',flush=True)
    finally:
        if os.name=='nt': subprocess.run(['taskkill','/F','/T','/PID',str(p.pid)],capture_output=True)
        else: subprocess.run(['pkill','-P',str(p.pid)]); p.terminate()
        p.wait()
    sys.exit(bool(bad))
if __name__=='__main__': main()
