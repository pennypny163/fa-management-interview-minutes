"""Build a local, self-contained, confidential project search page."""
from pathlib import Path
import sys,json
root=Path(sys.argv[1])
def read(name):return json.loads((root/name).read_text())
rows=read('全文索引.json')
for r in read('术语主表.json'):
    rows.append(['项目术语集',r['category'],r['id'],r['name']+' '+r.get('scope','')+'　'+r['meaning']+'　'+r['source']+'　'+' / '.join(r.get('also',[]))])
if (root/'访前手册/校词检索索引.json').exists():
    for i,j,a,b,c,e in read('访前手册/校词检索索引.json'):rows.append(['访前手册','术语表',str(i)+'-'+str(j),a+' '+b+'　'+c+'　'+e])
html="""<!doctype html><html lang="zh-CN"><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>管访项目检索</title><style>body{margin:auto;max-width:950px;padding:24px;background:#f5f6f4;color:#142d35;font:16px/1.7 system-ui}input,select,button{font:inherit;padding:8px;border:1px solid #9eb5b1;border-radius:5px;background:white;max-width:100%;margin:3px}button{cursor:pointer}article{background:white;margin:12px 0;padding:16px;border-left:3px solid #23685c}small{color:#25675d}p{margin:5px 0 14px}a{color:#165a54}h1{margin-bottom:0}</style><small>内部资料　仅限项目组</small><h1>管访项目检索</h1><p>按场次对照原话、型号与手册。段号含表格，引用前请打开原件核对上下文。</p><input id="q" placeholder="输入术语、型号或姓名"><select id="sel"><option value="">全部资料</option></select><div id="tags"></div><p id="count"></p><main></main><script>
const rows=DATA, q=document.querySelector('input'),sel=document.querySelector('select'),main=document.querySelector('main'),norm=x=>x.normalize('NFKC').toLowerCase().replace(/\\s/g,'')
for(const f of new Set(rows.map(r=>r[0])))sel.add(new Option(f.replace(/^.*高管访谈_/,'').replace('.docx',''),f))
function run(){main.replaceChildren();let n=norm(q.value),a=rows.filter(r=>(!sel.value||sel.value===r[0])&&(!n||norm(r[3]).includes(n)));document.querySelector('#count').textContent=a.length+' 条记录 · '+new Set(a.map(r=>r[0])).size+' 份资料';for(let [f,t,i,v] of a){let el=document.createElement('article'),l=document.createElement(f.endsWith('.docx')?'a':'small');if(l.tagName==='A')l.href='历次纪要/'+encodeURIComponent(f);l.textContent=f+'　'+t+'　#'+i;el.append(l,document.createElement('br'),document.createTextNode(v));main.append(el)}}
for(let [x,n] of Object.entries(Object.fromEntries(rows.filter(r=>r[0]==='项目术语集').slice(0,6).map(r=>r[3].split(' ')[0]).filter(x=>rows.some(r=>norm(r[3]).includes(norm(x)))).map(x=>[x,x])))){let b=document.createElement('button');b.textContent=x;b.onclick=()=>{q.value=x;sel.value='';run()};document.querySelector('#tags').append(b)}
q.oninput=sel.onchange=run;q.value=document.querySelector('button')?.textContent||'';run()</script></html>"""
(root/'项目检索.html').write_text(html.replace('DATA',json.dumps(rows,ensure_ascii=False).replace('<',r'\u003c')),encoding='utf8')
