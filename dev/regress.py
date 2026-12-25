"""数据准确度回归：用公开 demo 对照第三方网站的战绩。
用法（在工具自己的 .venv 里运行）：python dev/regress.py [demo 所在文件夹]
demo 不随工具附带，到 https://github.com/pnxenopoulos/awpy-fixtures 的 releases 下载，文件名保持不变。没有的会跳过。"""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent; sys.path.insert(0,str(ROOT/'app'))
GT={ # 文件名: (比分, {选手: (击杀, 死亡, ADR, KAST)})，None 表示对照源没有
 'valve-de_mirage-472514809.dem':({13,0},{'bargota22':(4,13,None,23.1),'organner.pl free trial':(27,0,183.2,None)}),
 'faceit-de_mirage-6de46e85.dem':({16,14},{'babaya0310':(21,25,82.8,70.0),'cntoz':(19,19,63.9,None)}),
 'hltv-de_inferno-2395492.dem':({13,10},{'dgt':(20,7,84.7,95.7),'Jame':(12,12,52.7,None)})}
def main():
    from analyzer import Engine
    d=Path(sys.argv[1] if len(sys.argv)>1 else '.'); bad=0; done=0
    for f,(score,ps) in GT.items():
        if not (d/f).exists(): print('跳过',f); continue
        done+=1; o=Engine(d/f).run(); ok=set(o['score'])==score; print('OK  ' if ok else 'FAIL',f,o['score']); bad+=not ok
        for n,(k,de,adr,ka) in ps.items():
            b=next(p for p in o['players'] if p['name']==n)['basic']; got=(b['k'],b['d'],b['adr'],b['kast']); good=all(w is None or abs(w-g)<.15 for w,g in zip((k,de,adr,ka),got)); bad+=not good; print('  OK  ' if good else '  FAIL',n,got)
    if not done: print('一场都没测：文件夹里没有对照用的 demo'); sys.exit(2)
    print(f'测了 {done}/{len(GT)} 场，'+'全部通过' if not bad else f'{bad} 项不对'); sys.exit(bool(bad))
if __name__=='__main__': main()
