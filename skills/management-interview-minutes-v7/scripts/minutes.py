"""Build an internal Word review or approved copy from UTF-8 JSON. Python 3.9+, lxml."""
import sys, json, re, hashlib, argparse, csv
import asr
from copy import deepcopy as copy
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from urllib.parse import urlsplit
from lxml import etree as E

HERE=Path(__file__).resolve().parents[1]
layout=E.parse(str(HERE/'assets/layout.xml'),E.XMLParser(resolve_entities=False,no_network=True)).getroot()
W='{'+layout.nsmap['w']+'}'
R='{'+layout.nsmap['r']+'}'
REL='http://schemas.openxmlformats.org/package/2006/relationships'
CT='http://schemas.openxmlformats.org/package/2006/content-types'
def take(key): return copy(layout.find(key)[0])
def elem(p,tag,**attr):return E.SubElement(p,W+tag,{W+k:str(v) for k,v in attr.items()})
def val(p,name):return p.find('.//'+W+name).get(W+'val')
def txt(r,v):
    t=r.find(W+'t')
    t.set('{http://www.w3.org/XML/1998/namespace}space','preserve')
    t.text=v
def put(p,*fields):
    for r,s in zip(p.findall(W+'r'),fields):txt(r,s)
    return p
def xml(p):
    p.attrib.pop('{http://schemas.openxmlformats.org/markup-compatibility/2006}Ignorable',None)
    if p.tag.startswith('{'):E.cleanup_namespaces(p)
    return E.tostring(p,encoding='utf-8',xml_declaration=True,standalone=True)
def require(x,msg):
    if not x:raise ValueError(msg)
def need(o,*keys):
    for k in keys:require(isinstance(o.get(k),str) and o[k].strip(),'缺少文本 '+k)
def digest(o):
    return hashlib.sha256(json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def read(f):return json.loads(Path(f).read_text(encoding='utf-8-sig'))
OPEN=('待核','待回听','需材料','公开冲突','口径不明')
CLOSED=('已核','已确认','保留口述','已确认保留差异')
def issues(d):
    return d['memo']+d['term_issues']
def marks(d):
    for m in issues(d):
        for a in m.get('anchors',[]):
            yield dict(m,q=a['q'],mark=a['mark'])
def quality(d):
    warnings={}
    def add(key,message):warnings.setdefault(key,[]).append(message)
    for c in d['sections']:
        for q in c['qa']:
            n=q['id']
            if len(q['q'])>40:add(n,'问句超过40字符，检查能否拆问或去铺垫')
            if sum(map(len,q['a']))>500:add(n,'单问回答超过500字符，检查是否混合多问')
            for j,a in enumerate(q['a'],1):
                if len(a)>180:add(n,f'第{j}段超过180字符，检查分段和删赘')
                if re.search(r'(其实其实|然后然后|就是就是|对对对|差不多[，、, ]*差不多)',a):add(n,f'第{j}段疑有重复口头词')
                if re.match(r'^(追问|补问|提问者|采访者|Q[：:])',a):add(n,'答案疑混入提问，应拆成独立问句')
                if re.match(r'^(受访者|受访人|该高管)(表示|认为|介绍|提到|指出)',a):add(n,'答案疑变成采访报道，检查是否仍为第一人称')
    if len(d['keys'])>6 or sum(len(k['label'])+len(k['text']) for k in d['keys'])>430:
        add('HOME','首页要点偏长，优先压缩重复信息及背景，确保目录在首页')
    for m in issues(d):
        if len(m['original'])>100:add(m['id'],'核阅摘录超过100字符，宜只摘最短证据句')
        if len(m['fact'])+len(m['action'])+len(m.get('risk',''))>260:
            add(m['id'],'核阅解释偏长，删重复正文、泛泛风险及背景')
    if len(d['memo'])>max(8,sum(len(c['qa']) for c in d['sections'])//2):
        add('MEMO','事实备忘密度异常，重新归并重复事实/同词及移出纯术语')
    return warnings
def project_gate(d,root,final):
    # The gate checks completeness and referential integrity, not truth or authorship.
    def table(folder,name,required=True):
        f=folder/(name+'.tsv')
        require(f.is_file() or not required,'缺项目记录 '+str(f))
        if not f.is_file():return []
        with f.open(encoding='utf-8-sig',newline='') as fh:return list(csv.DictReader(fh,delimiter='\t'))
    require(re.fullmatch(r'[\w-]+',d['session']),'session 必须与场次文件夹一致')
    company=root/'公司';scene=root/d['session']
    raw=[]
    for f in scene.glob('原稿*.tsv'):
        raw+=table(scene,f.stem)
    require(raw,'原稿索引为空，请 index 原逐字稿')
    ids=[r['段号'] for r in raw]
    require(len(set(ids))==len(ids),'原稿段号重复，请分文件使用不同代号')
    qids={q['id'] for c in d['sections'] for q in c['qa']}
    for r in raw:
        dst=r.get('去向Q号或排除理由','').strip()
        require(r.get('说话人','').strip() and dst,'原段未完成角色/去向 '+r['段号'])
        if dst.startswith(('排除:','排除：','待确认:','待确认：')):
            require(len(dst)>4,'需明确理由 '+r['段号'])
            if final:require(not dst.startswith('待确认'),'仍有未决原段 '+r['段号'])
        else:
            links=set(re.findall(r'Q[0-9]+',dst))
            require(links and links<=qids,'未知原段去向 '+r['段号'])
    mapping=table(scene,'映射')
    for c in d['sections']:
        for q in c['qa']:
            for i in range(1,len(q['a'])+1):
                matched=[r for r in mapping if r.get('Q号')==q['id'] and r.get('答段序号')==str(i)]
                require(matched,'缺答段映射 '+q['id']+'/'+str(i))
                for r in matched:
                    require(all(r.get(k,'').strip() for k in ('答句定位','说话人','保留的短引','复核结果')),'映射记录不全 '+q['id'])
                    require(any(re.search(r'(?<![\w-])'+re.escape(x)+r'(?![0-9])',r['答句定位']) for x in ids),'映射未引用真实原段 '+q['id'])
    ledger=table(scene,'复核')
    require(ledger,'复核记录为空，需保存实际过稿结果')
    for m in issues(d):
        require(any(r.get('M号')==m['id'] and r.get('原稿定位','').strip() and r.get('状态','').strip() for r in ledger),'复核表缺疑点 '+m['id'])
    decisions=table(company,'决策')
    for k in ('A','B'):
        require(any(r.get('场次')==d['session'] and r.get('关次或M号')==k and r.get('用户原回复','').strip() and r.get('版本与指纹','').strip() for r in decisions),'未记录关次 '+k+' 的真实回复、版本')
    require(table(company,'人物'),'人物卡为空')
    intel=table(company,'情报');terms=table(company,'术语');src=table(company,'来源')
    require(intel and (terms or (root/'项目资料库'/'术语主表.json').is_file()),'情报或术语表为空；未查到也应记录缺口及原因')
    for source in d['sources']:
        require(any(source['url']==r.get('原文链接或文件版本','').strip() and r.get('S号','').strip()==source['sid'] and r.get('页段定位','').strip() for r in src),'Word 来源未入可追溯底稿 '+source['url'])
    if d.get('delta_id'):
        require(re.fullmatch(r'[\w-]+',d['delta_id']),'增量批次格式错误')
        delta=read(root/'项目资料库'/'增量记录'/d['delta_id']/'新增.json')
        allowed={(r['name']+('（'+r['scope']+'）' if r.get('scope') else ''),r['meaning']) for r in delta}
        require(all(tuple(g[:2]) in allowed for g in d['terms']),'附录含非本批新增词义')
    elif (root/'项目资料库'/'术语主表.json').exists() and d['terms']:
        require(d.get('full_glossary_reason'),'请指定 delta_id 或记录独立全量附录要求')
    print('ASR 复核覆盖：' ,json.dumps(asr.check_c(scene,d,final,decisions),ensure_ascii=False))
    if final:
        require(any(r.get('场次')==d['session'] and r.get('关次或M号')=='C' and r.get('用户原回复','').strip() and digest(d) in r.get('版本与指纹','') for r in decisions),'缺当前版本 C 关确认记录')
def check(d,final):
    need(d,'company','person','date','topic','role','session','base','brief_ok','sample_ok','conclusion','research_state','source_note')
    require(d.get('schema_version')==5,'完整新建流程使用兼容 V5 的 schema_version=5 和本包 example.json')
    require(d['research_state'] in ('已取得公开原文','已检索未取得','无法联网','用户限定范围','虚构演示'),'明确本次实际研究状态')
    require(d['research_state']!='虚构演示' or d.get('demo'),'正式项目不能用演示状态')
    require(d['research_state']!='已取得公开原文' or d['sources'],'已取得公开原文必须列出实际来源')
    require(not d['sources'] or d['research_state']!='已检索未取得','来源状态与实际证据不一致')
    require(isinstance(d.get('term_issues'),list),'须有 term_issues 数组')
    require(d['sections'] and d['keys'],'缺少章节或要点')
    qs={}
    for i,c in enumerate(d['sections'],1):
        need(c,'title')
        require(c['qa'],'空章')
        for j,q in enumerate(c['qa'],1):
            need(q,'id','q','loc')
            require(q['id'] not in qs and re.fullmatch('Q[0-9]+',q['id']),'问题 ID 缺失或重复')
            require(q['a'] and isinstance(q['a'],list) and all(isinstance(a,str) and a.strip() for a in q['a']),'回答应为分段数组')
            require(not re.match(r'^(Q\d+|[(（]\d+[)）])',q['q']),'问题由模板编号')
            qs[q['id']]=(f'第{i}章（{j}）',q)
    for k in d['keys']:
        need(k,'label','text')
        require(k['refs'] and set(k['refs'])<=qs.keys(),'摘要缺少有效问题')
    for s in d['sources']:
        need(s,'label','url','sid','locator')
        require(re.fullmatch(r'S[0-9]+',s['sid']),'来源需持久 S 号')
        u=urlsplit(s['url'])
        require(u.scheme in ('https','http') and u.netloc and not u.username and not re.search(r'\s',s['url']),'来源链接无效')
    for g in d['terms']:
        require(isinstance(g,list) and len(g) in (2,3) and all(isinstance(v,str) and v.strip() for v in g),'术语需两列，兼容旧三列输入')
    require(len({s['sid'] for s in d['sources']})==len(d['sources']),'来源 S 号重复')
    seen=set()
    for m in issues(d):
        need(m,'id','title','status','original','fact','action','q','priority')
        require(m['priority'] in ('P0','P1','P2'),'请标明优先级')
        require(m not in d['memo'] or m['priority'] in ('P0','P1'),'纯低优先级疑点不进事实 MEMO')
        require(re.fullmatch('M[0-9]+',m['id']) and m['id'] not in seen and m['q'] in qs,'疑点编号重复或问题不存在')
        seen.add(m['id'])
        q=qs[m['q']][1]
        require(any(m['original'] in a for a in q['a']+[q['q']]),'摘录须逐字取自对应问答 '+m['id'])
        require(all(isinstance(a,int) and 1<=a<=len(d['sources']) for a in m['sources']),'无效来源编号')
        require(m['sources'] or m['status'] not in ('已核','公开冲突'),'缺公开原文')
        anchors=m.get('anchors',[])
        require(m['status'] in OPEN+CLOSED,'请使用规定的核阅状态 '+m['id'])
        require(m['status'] not in OPEN or anchors,'未决项缺高亮 '+m['id'])
        require(m['status'] not in CLOSED or not anchors,'已裁决项仍有高亮 '+m['id'])
        if m['status'] in CLOSED:need(m,'decision')
        if anchors:need(m,'ask')
        seen_anchors=set()
        for a in anchors:
            need(a,'q','mark')
            require(a['q'] in qs,'锚点 Q 号无效 '+m['id'])
            q0=qs[a['q']][1]
            require(any(asr.literal_hits(a['mark'],part) for part in q0['a']+[q0['q']]),'高亮在指定问答无命中 '+m['id'])
            key=(a['q'],a['mark'])
            require(key not in seen_anchors,'重复锚点 '+m['id'])
            seen_anchors.add(key)
        if m in d['term_issues']:require(m['status'] in OPEN or m['status']=='保留口述','已确认的纯拼写移入校词记录，不进附录疑点 '+m['id'])
        if final:require(m['status'] in CLOSED and not anchors,'尚未裁决 '+m['id'])
    for k in ('fidelity','facts','terms','numbers','cross'):need(d['review'],k)
    if final:
        require(not any(re.search(r'〔未辨清〕|🟨|【待核】|待确认|待回听',part) for _,q in qs.values() for part in [q['q']]+q['a']),'问答仍有未决标记')
        require(not d.get('demo') and not any('待确认' in d[k] for k in ('date','role','person','company')),'样稿或身份未核')
    return qs

def build(d,final,pages):
    qs=check(d,final)
    doc=E.Element(W+'document',nsmap=layout.nsmap)
    body=elem(doc,'body')
    comments=E.Element(W+'comments',nsmap={'w':layout.nsmap['w']})
    rel=E.Element('Relationships',nsmap={None:REL})
    def link(num,kind,url,external=False):
        a=E.SubElement(rel,'Relationship',Id='rId'+str(num),Type=R[1:-1]+'/'+kind,Target=url)
        if external:a.set('TargetMode','External')
    def append(p):body.append(p);return p
    def line(k,*s):return append(put(take(k),*s))
    def rich(p,marks):
        r=p.find(W+'r')
        raw=r.findtext(W+'t')
        hits=sorted([(hit.start(),m['mark'],m) for m in marks for hit in asr.literal_hits(m['mark'],raw)],key=lambda t:t[0])
        if not hits:return
        p.remove(r)
        def span(v):
            a=copy(r)
            txt(a,v)
            p.append(a)
            return a
        cursor=0
        for pos,word,m in hits:
            require(pos>=cursor,'同一处高亮重叠，请合并疑点')
            if pos>cursor:span(raw[cursor:pos])
            n=str(len(comments))
            elem(p,'commentRangeStart',id=n)
            a=span(word)
            pr=a.find(W+'rPr')
            hl=elem(pr,'highlight',val='yellow')
            for v in list(pr):
                if E.QName(v).localname in ('u','lang','vertAlign','shd'):
                    v.addprevious(hl);break
            elem(p,'commentRangeEnd',id=n)
            elem(elem(p,'r'),'commentReference',id=n)
            c=elem(comments,'comment',id=n,author='核阅',initials='FA')
            elem(elem(elem(c,'p'),'r'),'t').text=f"{m['id']}｜{m['status']}｜{qs[m['q']][1]['loc']}\n{m['ask']}"
            cursor=pos+len(word)
        if cursor<len(raw):span(raw[cursor:])
    line('title',d['company']+'-高管访谈-'+d['person'])
    line('rule')
    for k,field in [('date','Date：'+d['date']),('person','Interviewee：'+d['person']+'，'+d['role']),('topic','Topic：'+d['topic'])]:
        a=line(k,field)
        if '待确认' in field:elem(a.find(W+'r/'+W+'rPr'),'highlight',val='yellow')
    line('keys','Key Takeaways')
    for a in d['keys']:line('key',a['label']+'：',a['text'])
    line('space');line('space2');line('detail','Detailed Notes')
    memo='MEMO内部备忘：纪要事实核查'
    app='附录：术语释义'
    cards=[]
    for x in d['memo']:
        if not x.get('publish'):continue
        require(x.get('evidence_type') in ('公开原文','内部原件','跨场对照','原文复算','原文冲突'),'缺可核对证据类型')
        need(x,'locator','finding')
        if x['evidence_type']=='公开原文':require(x['sources'],'缺公开来源')
        require(not re.search('AI已|已标黄|建议核实|暂无信源|已修改|已统一|已修正',x['finding']),'处理日志或无依据建议不能进入 MEMO')
        cards.append(x)
    used=sorted(set(i for x in cards for i in x['sources']))
    seq={n:i for i,n in enumerate(used,1)}
    terms=d['terms']
    heads=[c['title'] for c in d['sections']]+([memo] if cards else [])+([app] if terms else [])
    require(not pages or len(pages)==len(heads) and all(n>0 for n in pages) and sorted(pages)==pages,'目录页码与章节不符')
    def book(i):return '_TocFA'+str(i+1)
    toc=append(take('toc'))
    ct=toc.find(W+'sdtContent')
    first,more=ct[1:3]
    ct.remove(first);ct.remove(more)
    for i,h in enumerate(heads):
        p=copy(first if i==0 else more)
        for f in p.iter(W+'instrText'):f.text=f.text.replace('_TocSlot',book(i))
        if not i:p.find('.//'+W+'fldChar').set(W+'dirty','true')
        a,b=list(p.iter(W+'t'))
        a.text=(str(i+1)+'. ' if i<len(d['sections']) else '')+h
        b.text=str(pages[i]) if pages else '—'
        ct.insert(i+1,p)
    def header(i,k):
        p=line(k,heads[i])
        a=elem(p,'bookmarkStart',id=i,name=book(i))
        p.insert(1,a)
        elem(p,'bookmarkEnd',id=i)
    line('cut')
    nums=take('numbering')
    for i,c in enumerate(d['sections']):
        header(i,'chapter')
        if i:
            num=copy(nums.findall(W+'num')[-1]);num.set(W+'numId',str(9+i))
            for v in num.findall(W+'lvlOverride'):num.remove(v)
            elem(elem(num,'lvlOverride',ilvl=0),'startOverride',val=1)
            nums.append(num)
        for q in c['qa']:
            active=[m for m in marks(d) if m['q']==q['id']]
            p=line('ask',q['q'])
            p.find('.//'+W+'numId').set(W+'val',str(9+i))
            rich(p,active)
            for a in q['a']:rich(line('answer',a),active)
    if cards:line('cut2');header(len(d['sections']),'memo')
    def fill(row,fields):
        for cell,v in zip(row.findall(W+'tc'),fields):
            ps=cell.findall(W+'p')
            for p in ps:cell.remove(p)
            for i,s in enumerate(v.split('\n')):cell.append(put(copy(ps[min(i,len(ps)-1)]),s))
    for j,m in enumerate(cards):
        rows=append(take('card')).findall(W+'tr')
        fill(rows[0],[str(j+1)+'. '+m['title']])
        fill(rows[1],['原文',qs[m['q']][0]+'　'+m['original']])
        fill(rows[2],['对照',m['finding']+'（'+m['locator']+'）'+''.join('['+str(seq[i])+']' for i in m['sources'])])
        for idx,k,label in [(3,'impact','影响'),(4,'resolution','处理')]:
            if m.get(k):fill(rows[idx],[label,m[k]])
            else:rows[idx].getparent().remove(rows[idx])
        line('gap')
    if used:line('sub','来源')
    for ix in used:
        i=seq[ix];s=d['sources'][ix-1]
        p=line('source',f"[{i}] {s['label']}｜{s['locator']}",'查看来源')
        link(50+i,'hyperlink',s['url'],True)
        a=E.SubElement(p,W+'hyperlink',{R+'id':'rId'+str(50+i)})
        a.append(p.findall(W+'r')[-1])
    if terms:
        line('space3');header(len(heads)-1,'appendix')
        t=append(take('terms'));head,row=t.findall(W+'tr')
        grid=t.find(W+'tblGrid');grid.remove(grid[-1])
        for e,w in zip(grid,['3100','6200']):e.set(W+'w',w)
        for tr in (head,row):
            tr.remove(tr.findall(W+'tc')[-1])
            for tc,w in zip(tr.findall(W+'tc'),['3100','6200']):
                tc.find(W+'tcPr/'+W+'tcW').set(W+'w',w)
        fill(head,['术语及全称','释义']);t.remove(row)
        for g in terms:
            r=copy(row);fill(r,g[:2]);t.append(r)
    line('end');append(take('sect'))
    types=E.Element('Types',nsmap={None:CT})
    E.SubElement(types,'Default',Extension='rels',ContentType='application/vnd.openxmlformats-package.relationships+xml')
    E.SubElement(types,'Default',Extension='xml',ContentType='application/xml')
    pack={}
    def part(k,a,kind):
        pack['word/'+k+'.xml']=xml(a)
        E.SubElement(types,'Override',PartName='/word/'+k+'.xml',ContentType='application/vnd.openxmlformats-officedocument.wordprocessingml.'+kind+'+xml')
    part('document',doc,'document.main')
    for i,k in enumerate(('styles','settings','numbering','header1','footer1','comments'),2):
        if k=='comments' and not len(comments):continue
        kind=k.rstrip('1')
        link(i,kind,k+'.xml')
        part(k,nums if k=='numbering' else comments if k=='comments' else take(k),kind)
    pack['[Content_Types].xml']=xml(types)
    pack['word/_rels/document.xml.rels']=xml(rel)
    pack['_rels/.rels']=f'<Relationships xmlns="{REL}"><Relationship Id="rId1" Type="{R[1:-1]}/officeDocument" Target="word/document.xml"/></Relationships>'.encode()
    return pack


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('spec');parser.add_argument('out')
    parser.add_argument('--pages',help='按渲染结果填写各章及实际存在的 MEMO 和附录页码')
    parser.add_argument('--proof',action='store_true',help='仅校页，不能交付')
    parser.add_argument('--project',type=Path,help='正式项目公司根目录，含公司和场次记录')
    parser.add_argument('--approval',help='与已核阅数据绑定的确认记录。提供时生成内部净稿')
    parser.add_argument('--inspect',action='store_true',help='对照数据与模板检查现有文件')
    a=parser.parse_args()
    d=read(a.spec)
    pages=list(map(int,a.pages.split(','))) if a.pages else []
    require(bool(pages)!=a.proof,'必须指定 --proof 或实际校页后的 --pages（只能二选一）')
    require(not (a.approval and a.proof),'校页件不能签发')
    check(d,bool(a.approval))
    if not d.get('demo'):
        require(a.project is not None,'正式出稿必须指定 --project 以核验底稿和记录')
        project_gate(d,a.project,bool(a.approval))
    warnings=quality(d)
    if warnings:
        print('密度与精简检查（不是内容安全阈值）：')
        for k,v in warnings.items():print(k,'；'.join(v))
    exceptions=d.get('quality_exceptions',{})
    if not a.proof:
        require(all(isinstance(exceptions.get(k),str) and exceptions[k].strip() for k in warnings),'存在未经处理的精简提示；先修改或逐项记录必须保留的具体理由')
        require(pages[0]==2 or isinstance(exceptions.get('HOME_PAGES'),str) and exceptions['HOME_PAGES'].strip(),'正文未从第2页开始，先压缩首页；必要时记录用户认可的特殊分页')
    code=digest(d)
    if a.approval:
        ok=read(a.approval)
        need(ok,'user_reply','when')
        require(ok.get('sha256')==code and ok.get('session')==d['session'] and pages,'请对当前版本重新确认，并填写目录页码')
    pack=build(d,bool(a.approval),pages)
    out=Path(a.out)
    require(out.suffix.lower()=='.docx','请指定 .docx')
    require(not a.proof or '校页' in out.stem or 'proof' in out.stem.lower(),'校页件文件名必须含校页或 proof')
    if not a.inspect:
        with ZipFile(out,'x',ZIP_DEFLATED) as z:
            for k,v in pack.items():z.writestr(k,v)
    with ZipFile(out) as z:
        require(sorted(z.namelist())==sorted(pack),'包内组件偏离模板')
        for k,data in pack.items():
            require(z.read(k)==data,'文件已变动，需核对 '+k)
            E.fromstring(data)
    print('模板与数据一致。内容指纹',code)
    if not pages:print('目录待渲染核页，不能签发。')
    print('内部净稿' if a.approval else '核阅稿',len(check(d,False)),'问，',len(d['memo']),'条事实备忘，',len(d['term_issues']),'条术语待核')
if __name__=='__main__':
    try:main()
    except (KeyError,ValueError,IndexError,TypeError,FileExistsError) as e:sys.exit('未完成，请检查输入或改用新文件名。'+str(e))

