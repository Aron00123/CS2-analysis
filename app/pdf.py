"""导出 PDF：借用电脑上已有的 Chrome、Edge 等浏览器，在后台打开打印页，存成 PDF 再关掉。
这样排版和网页共用一套样式，中文直接用系统字体，不用多装依赖。只用标准库。"""
import os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
class PDFError(Exception): pass
MAC=['Google Chrome','Microsoft Edge','Chromium','Brave Browser']
WIN=[r'Google\Chrome\Application\chrome.exe',r'Microsoft\Edge\Application\msedge.exe',r'BraveSoftware\Brave-Browser\Application\brave.exe']
def find():
    """能用的浏览器路径，没有就返回 None。Safari 和 Firefox 不能在后台直接存 PDF"""
    if sys.platform=='darwin': c=[Path(b)/f'{n}.app/Contents/MacOS/{n}' for n in MAC for b in('/Applications',Path.home()/'Applications')]
    elif os.name=='nt': c=[Path(os.environ[b])/n for n in WIN for b in('PROGRAMFILES','PROGRAMFILES(X86)','LOCALAPPDATA') if os.environ.get(b)]
    else: c=[Path(p) for n in('google-chrome','chromium','chromium-browser','microsoft-edge') for p in [shutil.which(n)] if p]
    return next((str(p) for p in c if p.is_file()),None)
def whole(f):
    """文件是不是写完了：PDF 结尾有 %%EOF"""
    try:
        with open(f,'rb') as h: h.seek(0,2); n=h.tell(); h.seek(max(0,n-64)); return n>1000 and b'%%EOF' in h.read()
    except OSError: return False
def make(url,timeout=90):
    """打开 url，返回 PDF 内容。用临时的浏览器资料夹，不碰你平时用的浏览器和登录状态"""
    exe=find()
    if not exe: raise PDFError('没有找到 Chrome 或 Edge')
    with tempfile.TemporaryDirectory(prefix='cs2pdf-',ignore_cleanup_errors=True) as d:
        out=Path(d)/'out.pdf'; end=time.time()+timeout
        a=[exe,'--headless','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-extensions','--disable-background-networking','--disable-sync','--mute-audio','--no-pdf-header-footer','--generate-pdf-document-outline',f'--user-data-dir={Path(d)/"profile"}',f'--print-to-pdf={out}',url]
        try: p=subprocess.Popen(a,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        except OSError as e: raise PDFError(f'浏览器打不开（{type(e).__name__}）')
        try:
            # 有的版本存完文件不会自己退出，所以看文件，不只看进程
            while time.time()<end and p.poll() is None and not whole(out): time.sleep(.2)
        finally:
            if p.poll() is None:
                p.terminate()
                try: p.wait(10)
                except subprocess.TimeoutExpired: p.kill(); p.wait()
        if not whole(out): raise PDFError('浏览器没能生成 PDF')
        return out.read_bytes()
