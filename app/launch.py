"""首次运行：建独立环境、装依赖、下载地图素材；之后直接启动。只用标准库，由系统 Python 运行。"""
import sys, os, subprocess, hashlib, platform, shutil
from pathlib import Path
APP=Path(__file__).resolve().parent; ROOT=APP.parent; WIN=os.name=='nt'
for s in(sys.stdout,sys.stderr):
    try: s.reconfigure(encoding='utf-8',errors='replace')
    except Exception: pass
V=ROOT/('.venv-win' if WIN else '.venv-'+platform.system().lower()+'-'+platform.machine()); PY=V/('Scripts/python.exe' if WIN else 'bin/python'); REQ=APP/'requirements.txt'; STAMP=V/'.ok'
want=hashlib.sha1(REQ.read_bytes()).hexdigest()
def die(m): print('\n  '+m); sys.exit(1)
def run():
    if not(PY.exists() and STAMP.exists() and STAMP.read_text()==want):
        print('\n  第一次启动，正在安装依赖，大约需要几分钟，请不要关掉窗口…\n',flush=True)
        if V.exists() and not STAMP.exists(): shutil.rmtree(V,ignore_errors=True)
        if not PY.exists() and subprocess.run([sys.executable,'-m','venv',str(V)]).returncode: die('创建运行环境失败，请确认文件夹可以写入，或重新安装 Python')
        base=[str(PY),'-m','pip','install','--disable-pip-version-check','--timeout','20','-r',str(REQ)]
        if subprocess.run(base).returncode:
            print('\n  官方源下载失败，改用清华镜像重试…\n',flush=True)
            if subprocess.run(base+['-i','https://pypi.tuna.tsinghua.edu.cn/simple']).returncode: die('依赖没有装好，请检查网络后重新双击启动')
        STAMP.write_text(want)
    env={**os.environ,'PYTHONUTF8':'1'}
    import update
    if not update.ready():
        print('\n  正在从 GitHub 下载地图素材，约 50 MB，请稍等…\n',flush=True)
        if subprocess.run([str(PY),str(APP/'update.py'),'--first'],env=env,stderr=subprocess.DEVNULL).returncode: print('  地图素材没下载成功，2D 回放没有底图，预瞄等指标也算不了。\n  连得上 GitHub 之后重新启动，或到「设置」点「更新解析库和地图」，再把 demo 重新拖进来。\n',flush=True)
    try: sys.exit(subprocess.run([str(PY),str(APP/'server.py')],env=env).returncode)
    except KeyboardInterrupt: pass
if __name__=='__main__': run()
