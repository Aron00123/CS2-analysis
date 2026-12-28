"""独立进程里解析 demo：解压 -> 分析 -> 写入 data/matches/<id>/。逐行输出 JSON 进度。"""
import sys, json, gzip, bz2, zipfile, os, tempfile, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
def say(**k): print(json.dumps(k,ensure_ascii=False),flush=True)
def unpack(src,tmp):
    with open(src,'rb') as f: head=f.read(8)
    if head.startswith(b'PBDEMS2'): return src
    if head.startswith(b'HL2DEMO'): raise ValueError('这是 CS:GO 的老 demo，本工具只支持 CS2')
    out=Path(tmp)/'match.dem'; say(p=2,m='解压录像')
    if head[:3]==b'BZh': fh=bz2.open(src,'rb')
    elif head[:2]==b'\x1f\x8b': fh=gzip.open(src,'rb')
    elif head[:4]==b'\x28\xb5\x2f\xfd':
        import zstandard; fh=zstandard.ZstdDecompressor().stream_reader(open(src,'rb'),read_across_frames=True)
    elif head[:2]==b'PK':
        z=zipfile.ZipFile(src); n=[i for i in z.infolist() if i.filename.lower().endswith('.dem')]
        if not n: raise ValueError('压缩包里没有 .dem 文件')
        fh=z.open(max(n,key=lambda i:i.file_size))
    elif head[:4]==b'Rar!': raise ValueError('暂不支持 .rar，请先解压出 .dem 再放进来')
    elif head[:2]==b'7z': raise ValueError('暂不支持 .7z，请先解压出 .dem 再放进来')
    else: raise ValueError('不是 CS2 demo 文件，或者文件没下载完整')
    try:
        with fh, open(out,'wb') as o: shutil.copyfileobj(fh,o,1<<20)
    except EOFError: raise ValueError('压缩包不完整，可能没下载完，请重新下载')
    with open(out,'rb') as f:
        h=f.read(8)
        if h.startswith(b'HL2DEMO'): raise ValueError('这是 CS:GO 的老 demo，本工具只支持 CS2')
        if not h.startswith(b'PBDEMS2'): raise ValueError('解压出来的不是 CS2 demo')
    return out
def main():
    src,label=sys.argv[1],sys.argv[2]
    with tempfile.TemporaryDirectory(dir=ROOT/'data') as tmp:
        dem=unpack(src,tmp)
        from analyzer import Engine
        e=Engine(dem,lambda p,m:say(p=p,m=m)); o=e.run(); o['file']=label
        st=Path(src).stat(); o['mtime']=int(st.st_mtime)
        d=ROOT/'data'/'matches'/o['id']; (d/'replay').mkdir(parents=True,exist_ok=True)
        say(p=96,m='保存 2D 回放')
        for r in e.R:
            with gzip.open(d/'replay'/f"{r['n']}.json.gz",'wt',encoding='utf-8',compresslevel=5) as f: json.dump(e.replay(r['n']),f,separators=(',',':'))
        f=d/'analysis.json'
        if f.exists():   # 同一场重新解析：比赛时间沿用原来的，可能是手动改过的，作业也按它排序
            try: o['mtime']=json.loads(f.read_text(encoding='utf-8')).get('mtime') or o['mtime']
            except (ValueError,OSError,AttributeError): pass
        t=d/'analysis.tmp'; t.write_text(json.dumps(o,ensure_ascii=False,separators=(',',':')),encoding='utf-8'); os.replace(t,d/'analysis.json')
        say(p=100,m='完成',id=o['id'])
        del e
if __name__=='__main__':
    for x in (sys.stdout,sys.stderr):
        try: x.reconfigure(encoding='utf-8')
        except Exception: pass
    try: main()
    except Exception as ex:
        import traceback; (ROOT/'data').mkdir(exist_ok=True); (ROOT/'data'/'last_error.log').write_text(traceback.format_exc(),encoding='utf-8')
        m=str(ex) if isinstance(ex,ValueError) else f'解析失败（{type(ex).__name__}：{ex}）。可能是录像损坏，或者 CS2 刚更新、解析库还没跟上'
        say(error=m); sys.exit(1)
