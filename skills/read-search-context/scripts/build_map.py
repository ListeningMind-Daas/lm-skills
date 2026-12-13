#!/usr/bin/env python3
"""경로 맵 (이 스킬 고유 스크립트) — 다음 검색 구조를 눌러 보는 단독 HTML. API 호출 없음 · 외부 자원 없음.

맵에는 해석 문장을 새로 쓰지 않는다 — 집계 결과(경로 수 · 흐름 수 · 검색량)와, 조립이 낸 할 일(`out/todo.json` · 제목 · 검색어 · 담당)만 보여 준다.
시드를 가운데 두고 왼쪽은 앞 검색, 오른쪽은 뒤 검색이다. 단계마다 상위 세 개를 먼저 보여 주고 나머지는 펼친다 [가정].
«질문 만들기»는 고른 경로의 데이터와 질문을 한 덩어리로 복사할 뿐 AI 를 부르지 않는다 — 어느 AI 플랫폼에서든 대화창에 붙여 넣어 쓴다.

    python3 scripts/build_map.py --run <실행 폴더> -o <실행 폴더>/context_map.html --embed <실행 폴더>/report.html

`--embed` 는 렌더된 리포트의 맵 자리(`data-slot="context-map"`)에 같은 맵을 넣는다(iframe srcdoc · 외부 자원 없음). 다시 돌려도 한 번만 들어간다.
"""
import argparse, csv, html, json, pathlib, re, sys

CSS = """
:root{--bg:#f6f7f9;--panel:#fff;--fg:#1d2330;--mute:#5d6676;--line:#e3e6eb;--pri:#2f5bd3;--hot:#c2410c;--ours:#15803d;--comp:#a21caf;
--sans:"Pretendard","Noto Sans KR",system-ui,-apple-system,"Segoe UI",sans-serif;color-scheme:light}
@media (prefers-color-scheme:dark){:root{--bg:#14171c;--panel:#1c2027;--fg:#e6e9ee;--mute:#9aa3b2;--line:#2c323c;--pri:#7f9cff;--hot:#fb923c;--ours:#4ade80;--comp:#e879f9;color-scheme:dark}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.6 var(--sans)}
.wrap{max-width:1280px;margin:0 auto;padding:20px 16px 40px;display:flex;flex-direction:column;gap:12px}
h1{font-size:20px;margin:0}.mute{color:var(--mute);font-size:12.5px}
.box{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.bound{border-left:4px solid var(--hot)}
.bar{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.bar input{flex:1;min-width:160px;font:13px var(--sans);background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:6px 10px}
button{font:600 12.5px var(--sans);border:1px solid var(--line);background:var(--panel);color:var(--fg);border-radius:6px;padding:5px 10px;cursor:pointer}
button:hover{border-color:var(--pri)}
.list{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:4px;max-height:180px;overflow:auto;margin-top:8px}
.list[hidden]{display:none}.list button{display:flex;justify-content:space-between;gap:6px;font-weight:400;text-align:left}
.list span:last-child{color:var(--mute);font-variant-numeric:tabular-nums}
.stage{height:min(70vh,560px);cursor:grab;touch-action:none;user-select:none}.stage svg{width:100%;height:100%;display:block}
.lk{fill:none;stroke:var(--pri);stroke-opacity:.35}.lk.on{stroke:var(--hot);stroke-opacity:1}
.nd{cursor:pointer}.nd circle{fill:var(--panel);stroke:var(--pri);stroke-width:1.5}.nd text{font:12px var(--sans);fill:var(--fg)}
.nd.seed circle{fill:var(--pri)}.nd.seed text{font-weight:700;font-size:13px}
.nd.more text{fill:var(--pri);font-weight:700;text-decoration:underline}.nd.more circle{fill:var(--pri)}
.nd.on circle{fill:var(--hot);stroke:var(--hot)}.nd.on text{fill:var(--hot);font-weight:700}.nd.same circle{stroke:var(--hot);stroke-width:3}
.nd.ours circle{stroke:var(--ours);stroke-width:3}.nd.comp circle{stroke:var(--comp);stroke-width:3}
.dim .lk:not(.on){stroke-opacity:.1}.dim .nd:not(.on):not(.same):not(.seed){opacity:.35}
.crumb{display:flex;flex-wrap:wrap;gap:4px;align-items:center}.crumb span{background:var(--bg);border:1px solid var(--line);border-radius:4px;padding:1px 7px}
.crumb span.cur{background:var(--pri);border-color:var(--pri);color:var(--panel);font-weight:700}.crumb i{font-style:normal;color:var(--mute)}
table{border-collapse:collapse;font-size:13px;margin-top:8px}th,td{border-bottom:1px solid var(--line);padding:4px 10px;text-align:left}td.n{text-align:right;font-variant-numeric:tabular-nums}
.todo{margin:8px 0 0;padding-left:18px}.todo li{margin:2px 0}.todo b{color:var(--ours)}
textarea{width:100%;min-height:150px;font:12px/1.5 ui-monospace,Menlo,monospace;background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:8px}
.ask{display:flex;gap:6px;margin-top:8px}.ask input{flex:1;font:13px var(--sans);background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:6px 10px}
body.embed .wrap{padding:0;max-width:none}body.embed{background:transparent}body.embed .bound,body.embed .hint,body.embed .foot{display:none}
.tag{font-size:11px;border-radius:4px;padding:0 6px;border:1px solid var(--line);margin-left:4px}.tag.ours{color:var(--ours);border-color:var(--ours)}.tag.comp{color:var(--comp);border-color:var(--comp)}
"""

JS = r"""
(function(){
var D=JSON.parse(document.getElementById('d').textContent),svg=document.getElementById('map'),vp=document.getElementById('vp'),
    stage=svg.parentNode,panel=document.getElementById('sel'),KEEP=D.keep,DX=170,RH=26,open={},sel=null,view={k:1,x:0,y:0};
function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function kids(id){var p=id.split('.'),n={c:D.tree[p[0]]};for(var i=1;i<p.length;i++)n=n.c[+p[i]];return n}
function shown(id,depth){var all=kids(id).c||[],n=open[id]?all.length:Math.min(all.length,KEEP),out=[];
  for(var i=0;i<n;i++){var cid=id+'.'+i;out.push({id:cid,node:all[i],depth:depth,kids:shown(cid,depth+1)})}
  if(all.length>KEEP)out.push({more:open[id]?0:all.length-n,parent:id,depth:depth,kids:[]});return out}
function place(items,row){items.forEach(function(t){if(t.kids.length){place(t.kids,row);t.y=(t.kids[0].y+t.kids[t.kids.length-1].y)/2}else t.y=row.v++})}
function chain(id){var p=id.split('.'),out=[];for(var i=2;i<=p.length;i++)out.push(p.slice(0,i).join('.'));return out}
function pathOf(id){var labs=chain(id).map(function(c){return kids(c).label});return id.charAt(1)==='r'?labs.reverse().concat([D.seed]):[D.seed].concat(labs)}
function draw(){var L=shown('pre',1),R=shown('post',1),a={v:0},b={v:0};place(L,a);place(R,b);
  var rows=Math.max(a.v,b.v,1),H=rows*RH,cy=H/2,oL=(rows-a.v)*RH/2,oR=(rows-b.v)*RH/2,tot=Math.max(1,D.total),on={},same=sel?kids(sel).k:null,links=[],nodes=[];
  if(sel)chain(sel).forEach(function(c){on[c]=1});
  function xy(t,sg,off){return[sg*t.depth*DX,off+t.y*RH+RH/2]}
  function walk(items,sg,off,from){items.forEach(function(t){var p=xy(t,sg,off),mx=(from[0]+p[0])/2,w=t.node?1+6*t.node.n/tot:1,hot=t.node&&on[t.id];
    links.push('<path class="lk'+(hot?' on':'')+'" d="M'+from[0]+','+from[1]+'C'+mx+','+from[1]+' '+mx+','+p[1]+' '+p[0]+','+p[1]+'" stroke-width="'+w.toFixed(1)+'"/>');
    var tx=p[0]+(sg>0?8:-8),anc=sg>0?'start':'end';
    if(!t.node){nodes.push('<g class="nd more" data-more="'+t.parent+'"><circle cx="'+p[0]+'" cy="'+p[1]+'" r="3"/><text x="'+tx+'" y="'+(p[1]+4)+'" text-anchor="'+anc+'">'+(t.more?'+'+t.more+'개 더':'접기')+'</text></g>');return}
    var m=D.kw[t.node.k]||{},cls='nd'+(hot?' on':'')+(same&&t.node.k===same&&!hot?' same':'')+(m.b==='ours'?' ours':m.b==='competitor'?' comp':''),lab=t.node.label;
    nodes.push('<g class="'+cls+'" data-id="'+t.id+'"><title>'+esc(lab)+' · 경로 '+t.node.n+' · 흐름 '+t.node.s+'</title><circle cx="'+p[0]+'" cy="'+p[1]+'" r="4"/><text x="'+tx+'" y="'+(p[1]+4)+'" text-anchor="'+anc+'">'+esc(lab.length>16?lab.slice(0,15)+'…':lab)+'</text></g>');
    walk(t.kids,sg,off,p)})}
  walk(L,-1,oL,[0,cy]);walk(R,1,oR,[0,cy]);
  nodes.push('<g class="nd seed"><circle cx="0" cy="'+cy+'" r="7"/><text x="0" y="'+(cy-12)+'" text-anchor="middle">'+esc(D.seed)+'</text></g>');
  vp.innerHTML=links.join('')+nodes.join('');svg.classList.toggle('dim',!!sel);
  try{var bb=vp.getBBox(),m=16;svg.setAttribute('viewBox',(bb.x-m)+' '+(bb.y-m)+' '+(bb.width+2*m)+' '+(bb.height+2*m))}catch(_){}}
function vol(k){var m=D.kw[k];return m&&m.v!==null&&m.v!==undefined?Number(m.v).toLocaleString():'없음'}
function info(){if(!sel){panel.innerHTML='<span class="mute">맵에서 검색어를 누르면 분석 키워드부터 그 검색어까지의 경로가 여기에 나옵니다.</span>';return}
  var n=kids(sel),p=pathOf(sel),ks=chain(sel).map(function(c){return kids(c)});
  var h='<div class="crumb">'+p.map(function(x){return '<span'+(x===n.label?' class="cur"':'')+'>'+esc(x)+'</span>'}).join('<i>›</i>')+'</div>';
  h+='<p class="mute">이 지점을 지나는 경로 '+n.n+' / '+D.total+' · 서로 다른 흐름 '+n.s+(n.s===1&&n.n>1?' · 흐름이 하나라 «가장 흔한»으로 읽지 않습니다':'')+'</p>';
  h+='<table><tr><th>검색어</th><th>경로 수</th><th>흐름 수</th><th>월 검색량(건)</th><th>묶인 표기</th></tr>'+ks.map(function(x){var m=D.kw[x.k]||{};
    return '<tr><td>'+esc(x.label)+(m.b==='ours'?'<span class="tag ours">우리</span>':m.b==='competitor'?'<span class="tag comp">경쟁</span>':'')+'</td><td class="n">'+x.n+'</td><td class="n">'+x.s+'</td><td class="n">'+vol(x.k)+'</td><td>'+esc(m.var||'')+'</td></tr>'}).join('')+'</table>';
  var keys={};ks.forEach(function(x){keys[x.k]=1});var td=(D.todo||[]).filter(function(a){return a.keys.some(function(k){return keys[k]})});
  h+=td.length?'<div class="mute" style="margin-top:8px">이 경로에 해당하는 할 일</div><ul class="todo">'+td.map(function(a){return '<li><b>'+esc(a.id)+'</b> '+esc(a.title)+' <span class="mute">· '+esc(a.owner_role)+' · '+esc(a.keywords.join(' · '))+'</span></li>'}).join('')+'</ul>'
    :'<p class="mute">이 경로에 해당하는 할 일은 없습니다.</p>';
  h+='<div class="ask"><input id="ask" type="text" placeholder="이 경로에 대해 물을 것 (예: 이 다음 검색에 무엇을 내야 하나?)" aria-label="질문"><button id="mk" type="button">질문 만들기</button></div><div id="out"></div>';
  panel.innerHTML=h+'<p><button id="clr">선택 해제</button></p>'}
function prompt_of(){var n=kids(sel),p=pathOf(sel),ks=chain(sel).map(function(c){return kids(c)}),q=(document.getElementById('ask').value||'').trim()||'이 경로의 검색 목적과 할 일을 정리해 주세요.';
  var L=['아래 «검색 맥락» 경로 데이터만 근거로 답해 주세요. 데이터에 없는 수치 · 원인은 지어내지 말고 «데이터로 알 수 없다»고 답해 주세요.',
    '경로는 집계된 검색 순서이며 한 사람의 여정이 아닙니다. 구매 · 전환은 이 데이터로 답할 수 없습니다.','',
    '분석 키워드: '+D.seed+' · 국가 '+D.gl+' · 조회일 '+D.day+' · 받은 경로 '+D.total+'개'+(D.trunc?' (요청한 수와 같아 전체 경로가 아님)':''),
    '고른 경로: '+p.join(' › '),'이 지점을 지나는 경로 '+n.n+'개 · 서로 다른 흐름 '+n.s+'개','',
    '검색어별 (경로 수 · 흐름 수 · 월 검색량):'];
  ks.forEach(function(x){L.push('- '+x.label+': 경로 '+x.n+' · 흐름 '+x.s+' · 검색량 '+(vol(x.k)==='없음'?'값 없음':vol(x.k)+'건'))});
  var nx=(n.c||[]).slice(0,5);if(nx.length){L.push('','이 검색어 다음에 오는 검색:');nx.forEach(function(c){L.push('- '+c.label+': 경로 '+c.n+' · 흐름 '+c.s)})}
  var td=(D.todo||[]).filter(function(a){return a.keys.some(function(k){return ks.some(function(x){return x.k===k})})});
  if(td.length){L.push('','리포트의 할 일 중 이 경로에 해당하는 것:');td.forEach(function(a){L.push('- '+a.id+' '+a.title+' ('+a.owner_role+')')})}
  L.push('','질문: '+q);return L.join('\n')}
function copy(t){var o=document.getElementById('out');o.innerHTML='<textarea readonly aria-label="복사할 질문"></textarea><p class="mute" id="cs"></p>';var ta=o.querySelector('textarea');ta.value=t;ta.focus();ta.select();
  var cs=document.getElementById('cs'),done=function(){cs.textContent='복사했습니다. 지금 쓰는 AI 대화창(ChatGPT · Claude · Gemini 등)에 붙여 넣습니다.'},fail=function(){cs.textContent='자동 복사가 막혔습니다. 위 글을 선택해 직접 복사합니다(Ctrl/⌘+C).'};
  try{if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(t).then(done,function(){try{document.execCommand('copy')?done():fail()}catch(_){fail()}});else document.execCommand('copy')?done():fail()}catch(_){fail()}}
function pick(id){sel=id;draw();info()}
function apply(){vp.setAttribute('transform','translate('+view.x+','+view.y+') scale('+view.k+')')}
function pt(e){var p=svg.createSVGPoint();p.x=e.clientX;p.y=e.clientY;return p.matrixTransform(svg.getScreenCTM().inverse())}
svg.addEventListener('wheel',function(e){e.preventDefault();var p=pt(e),k=Math.min(8,Math.max(.3,view.k*Math.exp(-e.deltaY*.0015)));view.x=p.x-(p.x-view.x)*k/view.k;view.y=p.y-(p.y-view.y)*k/view.k;view.k=k;apply()},{passive:false});
var drag=null,moved=false;
svg.addEventListener('pointerdown',function(e){drag={p:pt(e),x:view.x,y:view.y,cx:e.clientX,cy:e.clientY};moved=false});
svg.addEventListener('pointermove',function(e){if(!drag)return;if(!moved&&Math.abs(e.clientX-drag.cx)+Math.abs(e.clientY-drag.cy)<6)return;moved=true;var p=pt(e);view.x=drag.x+(p.x-drag.p.x);view.y=drag.y+(p.y-drag.p.y);apply()});
['pointerup','pointercancel','pointerleave'].forEach(function(n){svg.addEventListener(n,function(){drag=null})});
svg.addEventListener('click',function(e){if(moved){moved=false;return}var t=e.target.closest('.nd');if(!t)return;
  var m=t.getAttribute('data-more'),id=t.getAttribute('data-id');if(m){if(open[m])delete open[m];else open[m]=1;draw();return}if(id)pick(id)});
panel.addEventListener('click',function(e){if(e.target.id==='clr'){sel=null;draw();info()}if(e.target.id==='mk')copy(prompt_of())});
panel.addEventListener('keydown',function(e){if(e.target.id==='ask'&&e.key==='Enter')copy(prompt_of())});
document.getElementById('fit').addEventListener('click',function(){view={k:1,x:0,y:0};apply()});
var q=document.getElementById('q'),list=document.getElementById('list'),index={};
['pre','post'].forEach(function(s){(function scan(id,depth){(kids(id).c||[]).forEach(function(c,i){var cid=id+'.'+i;if(!index[c.k]||depth<index[c.k].d)index[c.k]={id:cid,d:depth,label:c.label};scan(cid,depth+1)})})(s,1)});
function find(){var f=q.value.replace(/\s+/g,'').toLowerCase(),ks=Object.keys(index).filter(function(k){return !f||k.indexOf(f)>=0||index[k].label.replace(/\s+/g,'').toLowerCase().indexOf(f)>=0});
  ks.sort(function(a,b){return ((D.kw[b]||{}).v||0)-((D.kw[a]||{}).v||0)});
  list.innerHTML=ks.slice(0,200).map(function(k){return '<button data-k="'+esc(k)+'"><span>'+esc(index[k].label)+'</span><span>'+vol(k)+'</span></button>'}).join('');list.hidden=false}
q.addEventListener('input',find);document.getElementById('all').addEventListener('click',function(){if(list.hidden)find();else list.hidden=true});
list.addEventListener('click',function(e){var b=e.target.closest('[data-k]');if(!b)return;var id=index[b.getAttribute('data-k')].id,p=id.split('.');
  for(var i=1;i<p.length;i++)if(+p[i]>=KEEP)open[p.slice(0,i).join('.')]=1;list.hidden=true;pick(id)});
function nk(t){return String(t||'').replace(/\s+/g,'').toLowerCase()}
addEventListener('message',function(e){var m=e.data;if(!m||m.type!=='rr-keyword')return;var f=nk(m.kw),k=null;
  (D.todo||[]).forEach(function(a){a.keywords.forEach(function(w,i){if(!k&&nk(w)===f)k=a.keys[i]})});
  if(!k)Object.keys(index).some(function(x){if(x===f||nk(index[x].label)===f){k=x;return true}});
  if(!k||!index[k])return;var id=index[k].id,p=id.split('.');for(var i=1;i<p.length;i++)if(+p[i]>=KEEP)open[p.slice(0,i).join('.')]=1;pick(id)});
draw();info();
if(document.body.classList.contains('embed')){var fe=null;try{fe=window.frameElement}catch(_){}
  if(fe){var fit=function(){fe.style.height=(document.documentElement.scrollHeight+4)+'px'};fit();if(window.ResizeObserver)new ResizeObserver(fit).observe(document.body)}}
})();
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--embed", help="렌더된 report.html — 맵 자리에 같은 맵을 넣는다")
    a = ap.parse_args()
    run = pathlib.Path(a.run)
    j = lambda p: json.loads((run / p).read_text(encoding="utf-8"))
    tree, s, req = j("out/context_tree.json"), j("out/context_summary.json"), j("request.json")
    kw = {}
    for n in csv.DictReader(open(run / "out/context_nodes.csv", encoding="utf-8-sig")):
        kw[n["canonical"]] = {"v": int(n["volume_avg"]) if n["volume_avg"] else None, "b": n["brand"],
                              "var": n["variants"] if " | " in n["variants"] else ""}
    tf = run / "out/todo.json"
    todo = json.loads(tf.read_text(encoding="utf-8")) if tf.is_file() else []
    data = {"seed": tree["seed"], "tree": {"pre": tree["pre"], "post": tree["post"]}, "kw": kw, "total": s["seed_paths"], "keep": 3,
            "todo": todo, "gl": req.get("gl"), "day": req.get("queried_at"), "trunc": bool(s.get("truncated"))}
    e = html.escape
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    bound =(f"분석 키워드를 지나는 경로 중 받은 {s['returned_paths']}개(요청 {s.get('requested_limit') or '?'}개 · 현재 시점)를 그렸습니다. "
             + ("조회 표본 경로 수가 조회 한도와 같아 표본 밖 경로는 미확인입니다. " if s.get("truncated") else "")
             + "경로는 집계된 검색 순서이며 한 사람의 여정이 아닙니다. 선 굵기는 경로 수이고 사람 수가 아닙니다.")
    def page_of(embed):
      return (f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>경로 맵: {e(tree["seed"])}</title><style>{CSS}</style></head><body{" class=embed" if embed else ""}><div class="wrap">'
            + ("" if embed else f'<div><div class="mute">read-search-context · {e(str(req.get("gl")))} · 조회일 {e(str(req.get("queried_at")))}</div><h1>경로 맵: {e(tree["seed"])}</h1></div>')
            + f'<div class="box bound">{e(bound)}</div>'
            f'<div class="box"><div class="bar"><input id="q" type="search" placeholder="검색어 찾기" aria-label="검색어 찾기" autocomplete="off">'
            f'<button id="all" type="button">목록</button><button id="fit" type="button">맞춤</button>'
            f'<span class="mute hint">왼쪽은 앞 검색 · 오른쪽은 뒤 검색 · 네 걸음까지 · 단계마다 경로 수가 많은 세 개 먼저 [가정] · 휠로 확대, 끌어서 이동</span></div>'
            f'<div class="list" id="list" hidden></div></div>'
            f'<div class="box stage"><svg id="map" role="img" aria-label="경로 맵" preserveAspectRatio="xMidYMid meet"><g id="vp"></g></svg></div>'
            f'<div class="box" id="sel"></div>'
            f'<p class="mute foot">검색량 «없음»은 값이 돌아오지 않은 검색어입니다(0 이 아닙니다) [데이터 공백].{"" if embed else " 해석은 리포트(report.html)에 있습니다."}</p></div>'
            f'<script type="application/json" id="d">{blob}</script><script>{JS}</script></body></html>')
    pathlib.Path(a.out).write_text(page_of(False), encoding="utf-8")
    print(f"경로 맵 → {a.out} · 검색어 묶음 {len(kw)}개 · 할 일 {len(todo)}개" + ("" if todo else " (out/todo.json 없음 — assemble 뒤에 돌리면 할 일이 붙는다)"))
    if a.embed:
        rp = pathlib.Path(a.embed)
        doc = rp.read_text(encoding="utf-8")
        frame = (f'<div class="rsc-map" data-map="context-map" id="context-map" data-kw-target><iframe title="경로 맵: {e(tree["seed"])}" srcdoc="{html.escape(page_of(True), quote=True)}" '
                 f'allow="clipboard-write" loading="lazy" style="width:100%;height:960px;border:0;display:block"></iframe></div>')
        doc, k = re.subn(r'<div class="rsc-map" data-map="context-map"[^>]*>.*?</iframe></div>', lambda m: frame, doc, count=1, flags=re.S)
        if not k:
            doc, k = re.subn(r'<p class="prose"><span data-slot="context-map">.*?</span></p>', lambda m: frame, doc, count=1, flags=re.S)
            if not k:
                print(f"✗ {rp} 에 맵 자리(data-slot=\"context-map\")가 없다 — build_report.py assemble → render_report.py 를 먼저 돌린다", file=sys.stderr)
                return 1
        rp.write_text(doc, encoding="utf-8")
        print(f"리포트에 맵을 넣었다 → {rp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
