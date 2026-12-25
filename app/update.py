"""更新解析库和地图数据。最后一行输出给界面看。加 --first 只补齐地图素材，第一次启动时由 launch.py 调用。
雷达图、地图模型和点位来自 CS2 游戏文件，版权归 Valve，所以不放进代码仓库，由每个人自己从 awpy-data 下载。"""
import os, sys, subprocess, shutil, json, socket
from pathlib import Path
APP=Path(__file__).resolve().parent; ROOT=APP.parent; os.environ['AWPY_DATA_DIR']=str(ROOT/'mapdata')
MIRROR=['-i','https://pypi.tuna.tsinghua.edu.cn/simple']
def pip(*a):
    for x in ([],MIRROR):
        if subprocess.run([sys.executable,'-m','pip','install','--disable-pip-version-check','--timeout','20',*x,*a],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0: return True
    return False
def latest(D):
    try: return D.latest_version()
    except Exception:   # GitHub 接口有每小时次数限制，超了就从发布页的跳转地址里取版本号
        import urllib.request
        with urllib.request.urlopen(f'https://github.com/{D.DATA_REPO}/releases/latest') as r: v=r.url.rstrip('/').split('/')[-1]
        if not v.isdigit(): raise
        return v
def ready():
    """界面和分析要用的地图素材是否齐全"""
    return (APP/'static'/'map_data.json').is_file() and (APP/'maps'/'callouts.json').is_file() and any((APP/'static'/'radar').glob('*.png')) and any((ROOT/'mapdata').glob('*/geometry/*.mesh'))
def maps(version=None):
    from awpy import data as D
    socket.setdefaulttimeout(60); v=str(version or latest(D)); have=(ROOT/'mapdata'/v/'geometry').is_dir() and ready()
    if have: return False
    d=ROOT/'mapdata'/v
    try:
        for n in('manifest.json','map_data.json','callouts.json'): D._ensure_json(v,n)
        for k in('radar','geometry'): D._ensure_zip(v,k)
    except BaseException: shutil.rmtree(d,ignore_errors=True); raise
    for p in(APP/'static'/'radar',APP/'maps'): p.mkdir(parents=True,exist_ok=True)
    for f in (d/'radars').glob('*.png'): shutil.copy(f,APP/'static'/'radar'/f.name)
    shutil.copy(d/'map_data.json',APP/'static'/'map_data.json'); shutil.copy(d/'callouts.json',APP/'maps'/'callouts.json'); return True
if __name__=='__main__':
    try: sys.stdout.reconfigure(encoding='utf-8')
    except Exception: pass
    if '--first' in sys.argv: ready() or maps(); sys.exit(not ready())
    a=pip('-U','awpy')
    p=subprocess.run([sys.executable,'-c','import sys;sys.path.insert(0,sys.argv[1]);import update;print(update.maps())',str(APP)],capture_output=True,text=True)
    m='地图已更新' if 'True' in p.stdout else '地图已是最新' if p.returncode==0 else '地图没更新成（连不上 GitHub）'
    print(('解析库已是最新' if a else '解析库没更新成（网络问题）')+'，'+m)
