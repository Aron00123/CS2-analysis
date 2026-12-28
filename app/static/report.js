/* 打印页：把一场比赛的精华排成一份能存成 PDF 的报告。数字和标记全部沿用页面那一套函数（app.js），这里只挑内容和排版 */
(async()=>{const D=JSON.parse($('#data').textContent),m=D.m,me=D.me,p=m.players[me],my=p.team,A=D.ai,M=A.match,V=A.verdict,arr=v=>Array.isArray(v)?v:[];
 cur={id:m.id,m,me};ST={config:{me:p.id}};MD={[m.map]:D.map};
 const s=my===0?m.score:[...m.score].reverse(),res=s[0]>s[1]?'胜':s[0]<s[1]?'负':'平',day=t=>new Date(t*1000).toLocaleDateString('zh-CN',{year:'numeric',month:'long',day:'numeric'}),b=p.basic,a=p.aim,u=p.util,P=i=>esc(m.players[i].name),out=[],left=[];
 document.title=pdfName(m,me,s,res);
 const part=(t,h,small='')=>{if(h)out.push(`<h2 class="part">${t}${small?`<small>${small}</small>`:''}</h2>${h}`)},sec=(t,h)=>h?`<div class="sec"><h2>${t}</h2>${h}</div>`:'',weak=x=>x?.check==='weak'?`<span class="weak">依据不足，${esc(x.check_note||'')}</span>`:'',ev=x=>arr(x?.evidence).map(chip).join('')+weak(x);

 const done=()=>{document.documentElement.dataset.ready=1;if(new URLSearchParams(location.search).get('print'))addEventListener('load',()=>setTimeout(print,200))};
 /* 没选复盘对象：页面会默认拿 Rating 最高的人顶上，但那不是用户，所以只讲整场，不出现“你”和“本队” */
 if(new URLSearchParams(location.search).get('unset')){cur.me=-1;cur.whole=true;const nrW=Object.keys(A.rounds||{}).length;const w=m.score[0]===m.score[1]?'打平':`${TN[m.score[0]>m.score[1]?0:1]}获胜`,Z=D.team;document.title=pdfName(m,null);
  out.push(`<h1>${esc(m.mapzh)}　A 队 ${m.score[0]}:${m.score[1]} B 队</h1><p class="mut">${w}${m.mtime?`　比赛日期：${day(m.mtime)}`:''}　导出日期：${day(D.at)}</p>${m.warn.map(x=>`<p class="warn">${esc(x)}</p>`).join('')}<div style="margin-top:10px">${strip(m,0,0,TN)}</div>`);
  if(M)out.push(`<p class="lead">${esc(M.headline)}</p><p>${esc(M.overall)}</p>${nb(M)}<p class="sm mut">这段和标着「AI」的部分由 AI 写，数字由程序算。${A.checks.ok} 条结论引用的事件和人物在录像里对得上${A.checks.weak?`，${A.checks.weak} 条对不上（已标出）`:''}${A.checks.num?`；${A.checks.num} 处数字或说法存疑（已标出）`:''}。程序查不了判断对不对，还要看回放。${A.failed?`有 ${A.failed} 个回合没分析成功。`:''}</p>`);
  if(M)part('比赛走势',wArr(M.phases).map(x=>find(x)).join(''),'AI');
  if(Z){part('胜负原因',wWhy(Z),'程序计算，只列两队差得明显的，按差距大小排');
   part('两队对比',`<div class="sec keep">${wWins(Z)}</div><div class="sec keep">${wPlay(Z)}</div>`);
   if(M){part('两队最该改的问题',[0,1].map(q=>`<div class="sec"><h2>${TN[q]}</h2>${wTeamAI(M,q)}</div>`).join(''),'AI，附录像依据');
    part('两队打法',`<div class="g2">${wSideAI(M,0)}</div><div class="g2">${wSideAI(M,1)}</div><div class="g2">${aiBlock('经济',M.economy)}${aiBlock('道具',M.utility)}</div><div class="g2">${[0,1].map(q=>sec(`${TN[q]}：保留什么，先练什么`,wGood(M,q))).join('')}</div>`,'AI')}
   part(M?'程序挑出的问题':'战术问题和改法',[0,1].map(q=>`<div class="sec"><h2>${TN[q]}</h2>${wPoints(Z,q)}</div>`).join(''),'程序按规则挑的，阈值是经验值');
   part('关键回合',wTurn(m,Z)+(M?sec('AI 认为的关键回合',wKeyAI(m,M)):''),'人数落后还赢下的回合，胜率是粗略推算')}
  else out.push(`<p class="note">${W_OLD}</p>`);
  part('两队都倒在哪',`<div class="maps">${await wMaps(m)}</div>${Z?wSpots(Z):''}`,'黄点是当 T 时，蓝点是当 CT 时');
  const du=wDuty(m);
  part('选手',[0,1].map(k=>`<div class="sec keep">${board(m,-1,k,TN[k])}</div>`).join('')+(du?`<div class="sec keep"><h2>实际职责</h2>${du}<p class="sm mut">按实际走位和接敌顺序认的，不是队里商量的分工。</p></div>`:'')+sec('高光时刻',wHigh(m)));
  if(V){const ai=Object.fromEntries(arr(V.players).map(x=>[x.p,x]));part('10 个人的功过',`${V.headline?`<p class="lead">${esc(V.headline)}</p>`:''}${[0,1].map(q=>`<div class="sec"><h2>${TN[q]}</h2>${m.verdict.filter(v=>v.team===q&&ai[v.p]).map(v=>{const x=ai[v.p];return`<div class="play"><h3>${P(v.p)}${x.title?`　<span class="mut">「${esc(x.title)}」</span>`:''}</h3><p>${esc(x.text)} ${arr(x.evidence).length?ev(x):''}</p>${nb(x)}</div>`}).join('')}</div>`).join('')}`,'AI')}
  part('逐回合摘要',m.rounds.map(r=>{const x=A.rounds?.[r.n];return`<div class="rd"><div><b>${rsN(r.n)}</b> <b>${TN[r.winteam]}赢</b><br><span class="mut sm">${r.after?r.after.join(':'):''}</span></div><div><p>${wRound(m,Z,r)}</p>${x?.summary?`<p><b>AI：</b>${esc(x.summary)}</p>${nb(x)}${SIDE2.map((k,q)=>wArr(x[k]).filter(z=>z.text).map(z=>`<p><span class="mut">${TN[q]}：</span>${esc(z.text)}${z.better?` <span class="mut">更好的选择：</span>${esc(z.better)}`:''} ${ev(z)}${nb(z)}</p>`).join('')).join('')}`:''}</div></div>`}).join(''));
  part('怎么看这份报告','<ul><li>还没选复盘对象，所以这份只讲整场，不评价某一个人该怎么改。在比赛页右上角选好人再导出，会多出个人数据、最该改的问题、关键决策和每一次死亡。</li><li>'+(M||V||nrW?'数字由程序从录像里算，标着「AI」的部分是 AI 的解读。标着「依据不足」「数字存疑」或「说法存疑」的地方别太当真，没标的也只说明出处对得上。':'数字和结论都由程序按规则算，没有用 AI。在「AI 复盘」里做完整场复盘再导出，会多出走势、两队打法和训练建议。')+'Rating、胜率、打法标签和职责是推算的，有误差。一场比赛样本有限，百分比只能说明这一场。</li><li>录像里看不到报点、指挥和临场沟通，所以报告里不评价这些。</li><li>A 队、B 队只是为了区分两边，比分带上排是 A 队。</li><li>比赛日期默认取自 demo 文件时间，不准的话可以在比赛页改。</li></ul>');
  app.innerHTML=out.join('');return done()}

 /* 开头 */
 const nr=Object.keys(A.rounds||{}).length;
 out.push(`<h1>${esc(m.mapzh)}　<span class="${res==='胜'?'win':res==='负'?'loss':''}">${res} ${s[0]}:${s[1]}</span></h1><p class="mut">复盘对象：<b>${P(me)}</b>（文中的“你”）${m.mtime?`　比赛日期：${day(m.mtime)}`:''}　导出日期：${day(D.at)}</p>${m.warn.map(w=>`<p class="warn">${esc(w)}</p>`).join('')}<div style="margin-top:10px">${strip(m,my,0)}</div>
 <div class="kv"><div><b>${b.k}/${b.d}/${b.a}</b><span>击杀/死亡/助攻</span></div><div><b>${b.adr}</b><span>每回合伤害 ADR</span></div><div><b>${b.kast}%</b><span>有贡献的回合 KAST</span></div><div><b>${b.rating}</b><span>Rating 估算</span></div><div><b>${b.ok} / ${b.od}</b><span>首杀 / 首死</span></div><div><b>${b.traded} / ${b.traded+b.untraded}</b><span>阵亡后被队友补掉</span></div><div><b>${p.clutch.filter(c=>c.win).length} / ${p.clutch.length}</b><span>残局获胜</span></div></div>
 ${M?`<p class="lead">${esc(M.headline)}</p><p>${esc(M.overall)}</p>${nb(M)}<p class="sm mut">这段和后面的点评由 AI 写，数字由程序算。${A.checks.ok} 条结论引用的事件和人物在录像里对得上${A.checks.weak?`，${A.checks.weak} 条对不上（已标出）`:''}${A.checks.num?`；${A.checks.num} 处数字或说法存疑（已标出）`:''}。程序查不了判断对不对，还要看回放。${A.failed?`有 ${A.failed} 个回合没分析成功。`:''}</p>`:`<p class="note">这场${nr?'的 AI 复盘还没做完，只有部分回合的分析':'还没有 AI 复盘，下面都是程序算出来的内容'}。做完 AI 复盘再导出，会多出问题分析、战术规律和训练建议。</p>`}`);

 /* 问题和作业 */
 const hw=m.homework||[],goal=h=>`${h.low?'不超过':'至少'} ${h.target}${h.unit}`;
 part('最该改的问题',M?arr(M.problems).map(x=>probHtml(x)).join(''):D.suggest.map(x=>`<div class="hwr"><b>${esc(x.label)}</b><span>现在 ${x.base}${x.unit}，建议目标${goal(x)}</span></div>`).join(''),M?'':'程序按数据挑的');
 if(hw.length||M?.followup)part('上次作业',hw.map(h=>`<div class="hwr"><b class="${h.ok?'win':h.better?'warn':'loss'}">${h.ok?'达标':h.better?'有进步':'没改'}</b><span>${esc(h.label)}：布置时 ${h.base}${h.unit}，这场 <b>${h.v}${h.unit}</b>，目标${goal(h)}</span></div>`).join('')+(M?.followup?`<p>${esc(M.followup)}</p>`:''));
 if(M)part('打法、对手和优势',`<div class="g2">${aiBlock('本队 T 方',M.our_t)}${aiBlock('本队 CT 方',M.our_ct)}</div>${sec('对手的习惯',arr(M.enemy).map(x=>find(x,x.counter?`<br><span class="mut">怎么针对：</span>${esc(x.counter)}`:'')).join(''))}${sec('你的优势',arr(M.strengths).map(x=>find(x)).join(''))}${aiBlock('枪法',M.aim)}${aiBlock('道具',M.utility)}${aiBlock('经济',M.economy)}`);

 /* 关键决策：只有答过的题，没答的放进来就剧透了 */
 if(D.dec?.items.length)part('关键决策',D.dec.items.map(q=>`<div class="dq"><div class="top"><div>${decMap(m,q,300)}<p class="sm mut">空心圈是敌人当时真正的位置，灰圈是烟，橙圈是火。</p></div><div>${decFacts(m,q,me)}${q.sight?'':'<p class="sm mut">这张图判断不了视线，所以没有列出看见的敌人。</p>'}<p><b>你的回答：</b>${esc(optOf(q,q.answer.choice)||'')}${q.answer.text?`${q.answer.choice?'。':''}${esc(q.answer.text)}`:''}</p></div></div><h3>实际发生了什么</h3>${decTruth(m,q,me)}${q.answer.ai?`<h3>怎么打更好</h3>${decAI(q)}`:''}</div>`).join(''),'胜率和视线是推算的');
 if(!D.dec)left.push('关键决策：还没有答过题');else if(D.dec.left)left.push(`关键决策里还没答的 ${D.dec.left} 题：放进来会剧透`);

 /* 数据 */
 const spot={},De=m.deaths.filter(d=>d.v===me),K=m.kills.filter(k=>k.a===me&&!k.tk&&!k.su&&k.ap),Vk=m.kills.filter(k=>k.v===me&&k.vp);De.forEach(d=>{const k=d.side+' 方 '+d.pos;spot[k]=(spot[k]||0)+1});
 const vd=m.verdict?.find(v=>v.p===me);
 part('你的数据',`<div class="sec keep"><h2>和全场 10 人比</h2>${Object.keys(METRIC).map(k=>dist(m,me,k,q=>q.aim[k])).join('')}<p class="sm mut" style="margin-top:4px">越靠右越好，紫点是你。预瞄样本 ${a.cross_n} 次，反应样本 ${a.react_n} 次，都是按地图模型逐帧推算的，样本少于 10 次只能参考。</p><p>看见凶手，却没开枪就阵亡：${noFireText(noFire(m,me),b.d)}<span class="mut sm">预瞄和反应不含这些。</span></p></div>
 <div class="sec keep"><h2>T 方和 CT 方</h2><table><tr><th class="l">阵营</th><th>回合</th><th>击杀/死亡</th><th>ADR</th><th>KAST</th><th>急停合格</th><th>预瞄偏差</th><th>有效闪光</th><th>每次死亡剩余道具</th></tr>${['T','CT'].map(k=>{const x=p.sides[k];return`<tr><td class="l">${k}</td><td>${x.basic.rounds}</td><td>${x.basic.k}/${x.basic.d}</td><td>${x.basic.adr}</td><td>${x.basic.kast}%</td><td>${n1(x.aim.stop_ok,'%')}</td><td>${n1(x.aim.cross,'°')}</td><td>${x.util.fl_good}/${x.util.flash}</td><td>$${x.util.unused_avg}</td></tr>`}).join('')}</table></div>
 <div class="sec keep"><h2>道具</h2><p>扔了 ${u.flash} 颗闪光，${u.fl_good} 颗有效（闪白敌人 1.1 秒以上），闪白敌人 ${u.fl_en} 人次、队友 ${u.fl_tm} 人次。手雷 ${u.he} 颗，平均伤害 ${u.he_avg}；燃烧弹 ${u.fire} 颗，平均伤害 ${u.fire_avg}。${u.unused_n?`<span class="warn">${u.deaths} 次死亡里有 ${u.unused_n} 次，身上还剩 $500 以上的道具没用。</span>`:''}</p></div>
 ${vd?.pos?`<div class="sec"><h2>这场的职责</h2>${['T','CT'].map(k=>posHtml(k,vd.pos[k])).join('')}<p class="sm mut">按实际走位和接敌顺序认的，不是你们商量的分工。</p></div>`:''}${p.eco_flags?.length?sec('买枪上值得留意的回合',`<p>${p.eco_flags.map(f=>`第 ${f.r} 回合${esc(f.flag)}`).join('；')}。</p>`):''}`);
 if(De.length)part('你的每一次死亡',`<div class="g2"><div class="sec"><h2>主要死因</h2>${bars(p.death_tags.map(([k,n])=>[k,n,n+' 次']),1)}</div><div class="sec"><h2>死得最多的点位</h2>${bars(Object.entries(spot).sort((x,y)=>y[1]-x[1]).slice(0,6).map(([k,n])=>[k,n,n+' 次']),1)}</div></div><p>你附近有队友阵亡 ${b.tr_op} 次，5 秒内你补掉 ${b.tr_me} 次，全队补掉 ${b.tr_team} 次。你阵亡后被补 ${b.traded} 次，没人补 ${b.untraded} 次。</p>
 <div class="maps" style="margin:10px 0 14px">${await mapPts(m,Vk.map(k=>({p:k.vp,go:'',tip:''})),'你死在哪','#ff7a6d')}${await mapPts(m,K.map(k=>({p:k.ap,go:'',tip:''})),'你击杀时站在哪','#5fd08a')}</div>
 <table><thead><tr><th class="l">回合</th><th class="l">时间</th><th class="l">位置</th><th class="l">被谁击杀</th><th class="l">原因</th><th class="l">细节</th></tr></thead>${De.map(d=>{const i=d.info,x=[];if(i.hp<100)x.push(`交火时 ${i.hp} 血`);if(i.shots!=null)x.push(i.shots?`开 ${i.shots} 枪中 ${i.hits}`:'没开枪');if(i.dist)x.push(`距离 ${i.dist} 米`);x.push(`${i.alive[0]} 打 ${i.alive[1]}`);return`<tr><td class="l">${d.r} <span class="mut sm">${d.side}</span></td><td class="l">${esc(d.clock)}</td><td class="l">${esc(d.pos)}</td><td class="l wrap">${d.a==null?'':P(d.a)+' '}<span class="mut sm">${esc(d.w)}${d.hs?' 爆头':''}</span></td><td class="l wrap">${d.tags.map((t,j)=>`<span class="tag ${j?'':'k'}">${esc(t)}</span>`).join('')}${d.first?'<span class="tag">本回合首死</span>':''}</td><td class="l wrap sm mut">${[...x,...d.notes].map(esc).join('，')}</td></tr>`}).join('')}</table>`,'死因由固定规则判断，加粗框的是主因');

 /* 功过、下饭、高光：只放本队 */
 if(m.verdict?.[0]?.tp){const by=(L,k)=>Object.fromEntries(arr(L).map(x=>[x[k],x])),ai=by(V?.players,'p'),pl=by(V?.plays,'b'),ht=by(V?.highlights,'h'),sg=v=>(v>0?'+':'')+v,mx=Math.max(1.5,...m.verdict.flatMap(v=>[Math.abs(v.out),Math.abs(v.tm)])),bar=(v,t)=>`<div class="two"><span class="sm mut">${t}</span><div class="sw2"><i class="${v>=0?'up':'dn'}" style="width:${48*Math.min(1,Math.abs(v)/mx)}%"></i></div><span class="sm">${sg(v)}</span></div>`;
  const B=m.blunders.filter(x=>m.players[x.p].team===my),bl=(V?B.filter(x=>pl[x.id]).sort((x,y)=>pl[y.id].level-pl[x.id].level):B.sort((x,y)=>y.sev-x.sev||x.t-y.t)).slice(0,8),H=m.highlights.filter(h=>m.players[h.p].team===my).sort((x,y)=>(!!ht[y.id]-!!ht[x.id])||y.val-x.val).slice(0,6);
  part('本队功过',`${V?.headline?`<p class="lead">${esc(V.headline)}</p>`:''}${m.verdict.filter(v=>v.team===my).map(v=>{const x=ai[v.p];return`<div class="vd"><div class="who"><b>${P(v.p)}</b>${v.p===me?' <span class="mut sm">你</span>':''}${x?.title?`<br><span class="mut">「${esc(x.title)}」</span>`:''}</div><div>${bar(v.out,'输出')}${bar(v.tm,'团队')}</div><div class="t">${v.pos?['T','CT'].map(k=>v.pos[k]?.role?`<span class="tag">${k} ${esc(v.pos[k].role)}</span>`:'').join(''):''}${v.roles.map(q=>`<span class="role">${q==='战绩好配合差'?'战绩好，配合差':esc(q)}</span>`).join('')}${x?.text?`<div style="margin-top:3px">${esc(x.text)} ${arr(x.evidence).map(chip).join('')}${arr(x.evidence).length?weak(x):''}${nb(x)}</div>`:''}</div></div>`}).join('')}<p class="sm mut">0 是队内平均，按规则推算，阈值是经验值。报点和指挥录像里看不到，不参与评分。</p>
  ${sec('下饭操作',bl.map(z=>{const x=pl[z.id];return`<div class="play"><h3>${x?.title?esc(x.title):esc(z.kind)}${x?` <span class="lv">下饭指数 ${x.level}/5</span>`:''}</h3><p><b>${P(z.p)}</b>，第 ${z.r} 回合 ${esc(z.clock)}：${fillN(m,z.text)}。</p>${x?.roast?`<p>${esc(x.roast)}</p>`:''}${x?.right?`<p><span class="mut">正确做法：</span>${esc(x.right)}</p>`:''}${x?nb(x):''}</div>`}).join('')+(bl.length&&!V?'<p class="sm mut">程序按规则挑的候选，还没结合前后情况，可能有冤枉的。</p>':''))}
  ${sec('高光时刻',H.map(h=>`<div class="play"><h3>${ht[h.id]?.title?esc(ht[h.id].title):P(h.p)}</h3><p><b>${P(h.p)}</b>，第 ${h.r} 回合：${esc(h.text)}。</p>${ht[h.id]?.text?`<p>${esc(ht[h.id].text)}</p>${nb(ht[h.id])}`:''}</div>`).join(''))}`);
  if(B.length>bl.length)left.push(`另外 ${B.length-bl.length} 条下饭操作候选${V?'（AI 觉得情有可原、不值一提，或排在后面）':''}`)}
 else left.push('本队功过和下饭操作：这场是旧版本解析的，重新拖入 demo 才有');

 /* 单独分析过的操作 */
 part('你让 AI 单独分析过的操作',Object.values(A.ops||{}).filter(o=>o?.what&&m.players[o.p]).sort((x,y)=>x.r-y.r||x.t-y.t).map(o=>`<div class="play"><h3>${P(o.p)}，第 ${o.r} 回合：${esc(o.verdict)}</h3><p><b>${esc(o.key)}</b></p><p>${esc(o.what)}</p>${arr(o.better).length?`<p><span class="mut">更好的选择：</span></p><ul>${o.better.map(x=>`<li>${esc(x.text)}</li>`).join('')}</ul>`:''}${o.unknown?`<p class="sm mut">录像里看不出来：${esc(o.unknown)}</p>`:''}<div>${ev(o)}</div>${nb(o)}</div>`).join(''));

 /* 对照职业：样本够的才放 */
 const G=D.pro.groups.filter(g=>!g.few&&g.rows.length);
 part('和职业选手比开局',G.map(g=>`<div class="sec keep"><h2>${g.side} ${esc(g.place)}</h2><p class="sm mut">你 ${g.ny} 回合，职业 ${g.np} 回合。${g.buy?`只比${esc(g.buy)}`:esc(g.loose)}。</p><table><tr><th class="l">项目</th><th>你</th><th>职业</th><th>职业常见范围</th><th class="l"></th></tr>${g.rows.map(r=>`<tr><td class="l">${esc(r.name)}</td><td>${r.you.mid}${r.unit}</td><td>${r.pro.mid}${r.unit}</td><td>${r.pro.lo} 到 ${r.pro.hi}${r.unit}</td><td class="l">${r.diff?`比职业常见范围${r.diff>0?'高':'低'}`:''}</td></tr>`).join('')}</table></div>`).join(''),'数字是中位数，不一样不等于错');
 const few=D.pro.groups.length-G.length;if(D.pro.n&&few)left.push(`对照职业里的 ${few} 组：相似回合少于 5 个，下不了结论`);

 part('全场战绩',`<div class="sec keep">${board(m,me,my)}</div><div class="sec keep">${board(m,me,1-my)}</div>`);

 /* 逐回合：最长，放最后 */
 const kr=Object.fromEntries(arr(M?.key_rounds).map(x=>[+x.round,x]));
 part('逐回合摘要',m.rounds.map(r=>{const x=A.rounds?.[r.n],e=r.eco[my],f=r.eco[1-my],w=r.winteam===my,k=kr[r.n],eco=`${e.side} ${esc(e.buy)} 对 ${esc(f.buy)}`;return`<div class="rd"><div><b>第 ${r.n} 回合</b> <b class="${w?'win':'loss'}">${w?'赢':'输'}</b>${x?`<br><span class="mut sm">${eco}<br>${esc(r.reason)}</span>`:''}</div><div>${x?`<p>${esc(x.summary)}</p>${nb(x)}`:`<p>${esc(r.reason)}。<span class="mut">${eco}。</span>T 方打法：${esc(r.label)}${r.contact!=null?`，开局 ${r.contact} 秒后首次交火`:''}。</p>`}${r.wiped?`<p>${wipedText(m,r.wiped)}</p>`:''}${k?`<p><b>关键回合：</b>${esc(k.text)} ${ev(k)}${nb(k)}</p>`:''}${arr(x?.fix).filter(z=>z?.text).map(z=>`<p><span class="loss">可以改：</span>${esc(z.text)}${z.better?` <span class="mut">更好的选择：</span>${esc(z.better)}`:''} ${ev(z)}${nb(z)}</p>`).join('')}${arr(x?.good).filter(z=>z?.text).map(z=>`<p><span class="win">做得好：</span>${esc(z.text)} ${ev(z)}${nb(z)}</p>`).join('')}</div></div>`}).join(''));

 left.push('2D 回放、每颗道具的明细、完整时间线、每回合装备和追问记录：在工具里看');if(A.views)left.push('你写的对队友的看法，以及 AI 对它的回应：只留在工具里');
 part('怎么看这份报告',`<ul><li>数字都由程序从录像里算，AI 只负责解读。Rating、胜率、预瞄偏差、反应时间、死因和职责是推算的，有误差。</li><li>标着「依据不足」「数字存疑」或「说法存疑」的地方，是程序觉得和录像对不上，别太当真。没标的也只说明出处对得上，判断对不对要看回放。</li><li>「▸ 第 5 回合 1:23 击杀」这样的小字是依据，可以到工具的 2D 回放里找到那一刻。</li><li>比赛日期默认取自 demo 文件时间，不准的话可以在比赛页改。</li></ul><h3>没有收进来的</h3><ul>${left.map(x=>`<li>${esc(x)}</li>`).join('')}</ul>`);
 app.innerHTML=out.join('');done();
})().catch(e=>{app.innerHTML=`<h1>报告没有生成</h1><p>${esc(e.message)}</p>`;document.documentElement.dataset.fail=1});
