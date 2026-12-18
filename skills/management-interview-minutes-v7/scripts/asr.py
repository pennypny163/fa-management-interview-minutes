"""ASR sweep records and deterministic coverage checks. Does not recognize speech or decide semantics."""
import argparse
import csv
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

A_FILE='ASR_A.json'
C_FILE='ASR_C.json'
TYPES=('人名身份','公司及外部机构','内部组织及产品线','技术普通词','技术缩写及标准','型号及版本','数字及单位','普通词语义错位','其他')
STATUSES=('自动校词','待确认','用户确认校词','原转写可信','确认保留')
AUTO=('清晰原音','明确同场复述','唯一词形恢复','公开规范名+唯一语境')
HIGH=('人名身份','内部组织及产品线','型号及版本','数字及单位')
def require(x,msg):
    if not x:raise ValueError(msg)
def sha(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def load(f):
    require(f.is_file(),'缺记录 '+str(f))
    return json.loads(f.read_text(encoding='utf-8-sig'))
def write(f,data):
    f.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def raw_index(scene):
    d={}
    for f in sorted(scene.glob('原稿*.tsv')):
        with f.open(encoding='utf-8-sig',newline='') as fh:
            for row in csv.DictReader(fh,delimiter='\t'):
                rid=row['段号'];txt=row['原转写']
                require(rid and txt.strip() and rid not in d,'原稿索引段号重复、缺失或内容为空 '+rid)
                d[rid]=row
    require(d,'没有原稿索引，请先 project.py index')
    return d
def draft_parts(spec):
    d={}
    for i,k in enumerate(spec['keys'],1):d[f'HOME:{i}']=k['label']+'：'+k['text']
    for c in spec['sections']:
        for q in c['qa']:
            key=q['id']+':q'
            require(key not in d,'重复 Q 号 '+q['id'])
            d[key]=q['q']
            for i,a in enumerate(q['a'],1):d[q['id']+':a'+str(i)]=a
    return d
def blank_row(k,txt):
    # Prompts are not a list of errors; Chinese semantic scanning is still mandatory.
    prompts=re.findall(r'[A-Za-z][A-Za-z0-9./_+-]*|\d+(?:[.,]\d+)*[%％万亿千元年月日倍家人台件]*',txt)
    return {'id':k,'sha256':sha(txt),'提示词':list(dict.fromkeys(prompts)),'reviewed':None}
def rows_for(texts,old=()):
    before={r['id']:r for r in old}
    result=[]
    for k,txt in texts.items():
        b=blank_row(k,txt)
        if k in before and before[k].get('sha256')==b['sha256']:
            b['reviewed']=before[k].get('reviewed')
        result.append(b)
    return result
def seed_a(scene):
    f=scene/A_FILE;raw=raw_index(scene)
    require(not f.exists(),'A记录已存在；继续填写原文件，原稿变更需保留旧版并重新确认 A')
    write(f,{'version':1,'pass':'A','raw':rows_for({k:r['原转写'] for k,r in raw.items()}),'candidates':[]})
    print('已初始化 A 原稿扫查表',len(raw),'段。reviewed=null 表示未检查，不可批量标空。')
def checks_rows(rows,texts,expected,label):
    require(isinstance(rows,list),'缺'+label+'覆盖表')
    seen=set()
    for r in rows:
        k=r.get('id','')
        require(k in texts and k not in seen,label+'多余或重复位置 '+k)
        seen.add(k)
        require(r.get('sha256')==sha(texts[k]),label+'文本已变化，请刷新复核 '+k)
        v=r.get('reviewed')
        require(isinstance(v,list),label+'未逐段扫查 '+k)
        require(all(isinstance(x,str) for x in v) and len(v)==len(set(v)),label+'疑词编号重复或不合法 '+k)
        require(set(v)==expected.get(k,set()),label+'疑词清单与覆盖表不一致 '+k)
    require(seen==set(texts),label+'遗漏位置 '+','.join(sorted(set(texts)-seen)))
def literal_hits(word,text):
    # Do not match ASCII identifiers inside longer identifiers, but keep Chinese substrings.
    pat=re.escape(word)
    if re.fullmatch(r'[A-Za-z0-9_]+',word):
        pat=r'(?<![A-Za-z0-9_])'+pat+r'(?![A-Za-z0-9_])'
    return list(re.finditer(pat,text))
def verify_evidence(c,eid):
    v=c.get('verification')
    require(isinstance(v,dict),'缺主动检索记录 verification '+eid)
    route=v.get('route');result=v.get('result')
    require(route in ('public','local','private'),'检索路线不合法 '+eid)
    allowed={'public':('source_found','searched_no_unique','offline'),'local':('local_evidence',),'private':('internal_material',)}
    require(result in allowed[route],'检索路线与结果不一致 '+eid)
    require(isinstance(v.get('reason'),str) and v['reason'].strip(),'缺检索或消歧理由 '+eid)
    q=v.get('queries');sources=v.get('sources')
    require(isinstance(q,list) and all(isinstance(x,str) and x.strip() for x in q),'查询式须为数组 '+eid)
    require(isinstance(sources,list),'来源须为数组 '+eid)
    if route=='public' and result!='offline':
        require(q,'公开疑词必须记录实际检索式 '+eid)
    if result=='source_found':require(sources,'声称取得原文但无来源 '+eid)
    for src in sources:
        require(isinstance(src,dict) and all(isinstance(src.get(k),str) and src[k].strip() for k in ('url','issuer','title','date','locator','observed','tier')),'公开原文证据字段缺失 '+eid)
        require(re.match(r'^https?://[^\s/]+(?:/|$)',src['url']) and src['tier'] in ('primary','secondary'),'来源链接或等级不合法 '+eid)
    if c.get('status')=='自动校词':
        # Public spelling restoration is different from proving the statement.
        if c['basis']=='公开规范名+唯一语境':
            require(route=='public' and result=='source_found' and any(src['tier']=='primary' for src in sources),'公开规范名自动校词须有已查权威原文 '+eid)
            require(c['type'] not in ('人名身份','内部组织及产品线','数字及单位'),'不得仅凭公开名称确认身份/内部组织/实质数值 '+eid)
            if c['type']=='型号及版本':
                require(re.findall(r'\d+',c['original'])==re.findall(r'\d+',c['replacement']),'公开型号拼写校正不得改动数字序列 '+eid)
        if route=='public' and c['basis']=='唯一词形恢复':
            require(result=='source_found' and any(src['tier']=='primary' for src in sources),'公开疑词唯一词形恢复须取得权威原文；否则用明确原音/复述或留待核 '+eid)
    return v

def validate_candidates(items,raw,stage):
    require(isinstance(items,list),'缺疑词清单 candidates')
    byid={};occurrences=set();raw_refs=defaultdict(set)
    for c in items:
        eid=c.get('id','')
        require(re.fullmatch(r'E[0-9]+',eid) and eid not in byid,'疑词 E号缺失或重复 '+eid)
        require(c.get('found') in (('A',) if stage=='A' else ('A','C')),'发现阶段不合法 '+eid)
        rid=c.get('raw_id','');word=c.get('original','');n=c.get('occurrence')
        require(rid in raw and isinstance(word,str) and word.strip() and type(n)==int and n>=1,'缺原段、原词或第几次出现 '+eid)
        hits=literal_hits(word,raw[rid]['原转写'])
        require(n<=len(hits),'原词/出现次序无法命中原稿 '+eid)
        span=(rid,hits[n-1].start(),hits[n-1].end())
        require(span not in occurrences,'同一原词同一出现位置重复建 E号 '+eid)
        occurrences.add(span)
        require(c.get('type') in TYPES and c.get('priority') in ('P0','P1','P2'),'缺类型或影响级别 '+eid)
        require(isinstance(c.get('hypotheses'),list) and all(isinstance(t,str) and t.strip() for t in c['hypotheses']),'候选解释须为数组（无候选可空） '+eid)
        for k in ('support','counter','basis'):
            require(isinstance(c.get(k),str) and c[k].strip(),'必须写明证据、反证/边界与依据 '+eid+'/'+k)
        st=c.get('status');rep=c.get('replacement','')
        require(st in STATUSES,'处理状态不合法 '+eid)
        require(isinstance(rep,str),'replacement 须为文本 '+eid)
        if st in ('自动校词','用户确认校词'):
            require(rep.strip() and rep!=word and rep in c['hypotheses'],'校词须有明确候选写法且不同于原词 '+eid)
            if st=='自动校词':
                require(c['basis'] in AUTO,'不能把仅凭语境的强推测作为自动校词 '+eid)
                require(not(c['type'] in HIGH and c['basis']=='唯一词形恢复'),'身份/内部组织/型号/数字不得仅凭词形或常识改定 '+eid)
                require(len(c['hypotheses'])==1,'有多个仍可成立的候选不得自动改定 '+eid)
        else:require(not rep,'待确认/保留原词等状态不得带已采用替换文本 '+eid)
        if st in ('用户确认校词','确认保留'):
            require(c.get('decision_ref') and c.get('decision'),'用户裁决须有对应关次或 M号及实际回复 '+eid)
        if st=='待确认':
            require(re.fullmatch(r'M[0-9]+',c.get('m','')),'每处未决词须对应 M号 '+eid)
            require(isinstance(c.get('ask'),str) and c['ask'].strip(),'缺最小确认材料或问题 '+eid)
        verify_evidence(c,eid)
        byid[eid]=c;raw_refs[rid].add(eid)
    # Known suspicious strings: require a record for each same literal occurrence
    # (a longer recorded context may cover it). This is not fuzzy ASR detection.
    spans=defaultdict(list)
    for rid,start,end in occurrences:spans[rid].append((start,end))
    for word in {v['original'] for v in byid.values()}:
        for rid,r in raw.items():
            for hit in literal_hits(word,r['原转写']):
                require(any(a<=hit.start() and b>=hit.end() for a,b in spans[rid]),
                        '已知疑词有其他原稿出现位置未登记 '+word+' / '+rid)
    return byid,raw_refs
def check_a(scene):
    raw=raw_index(scene);a=load(scene/A_FILE)
    require(a.get('version')==1 and a.get('pass')=='A','ASR A文件版本错误')
    byid,refs=validate_candidates(a['candidates'],raw,'A')
    checks_rows(a['raw'],{k:r['原转写'] for k,r in raw.items()},refs,'A原稿')
    return a,sha(a),raw
def seed_c(scene,spec):
    a,fp,raw=check_a(scene);f=scene/C_FILE
    text=draft_parts(spec)
    if f.exists():
        c=load(f)
        require(c.get('a_sha256')==fp,'A底稿已变化，需先重新确认 A，再归档并重建 C')
        c['raw']=rows_for({k:r['原转写'] for k,r in raw.items()},c['raw'])
        c['draft']=rows_for(text,c['draft'])
    else:
        c={'version':1,'pass':'C','a_sha256':fp,'raw':rows_for({k:r['原转写'] for k,r in raw.items()}),'draft':rows_for(text),'candidates':a['candidates']}
        for row in c['candidates']:row['targets']=[]
    write(f,c)
    print('C 独立复核表',len(raw),'原段、',len(text),'成稿单位。新建或修改内容的 reviewed=null，需实际复核。')
def check_c(scene,spec,final=False,decisions=None):
    a,fp,raw=check_a(scene);c=load(scene/C_FILE)
    require(c.get('version')==1 and c.get('pass')=='C' and c.get('a_sha256')==fp,'C未绑定当前 A 原始扫查版本')
    if decisions is not None:
        require(any(r.get('场次')==spec['session'] and r.get('关次或M号')=='A' and r.get('用户原回复','').strip() and fp in r.get('版本与指纹','') for r in decisions),'决策表 A 关必须包含 ASR_A 的指纹及实际用户回复')
    byid,rawrefs=validate_candidates(c['candidates'],raw,'C')
    old={i['id']:i for i in a['candidates']}
    for eid,v in old.items():
        require(eid in byid and all(byid[eid].get(k)==v[k] for k in ('found','raw_id','original','occurrence')),'A疑词被删除或原始定位被改写 '+eid)
    require(all(k in old or v['found']=='C' for k,v in byid.items()),'C新增疑词必须标 found=C')
    checks_rows(c['raw'],{k:r['原转写'] for k,r in raw.items()},rawrefs,'C原稿')
    parts=draft_parts(spec)
    issues={m['id']:m for m in spec['memo']+spec['term_issues']}
    refs=defaultdict(set)
    for eid,v in byid.items():
        st=v['status'];word=v['original'];mid=v.get('m','');targets=v.get('targets')
        require(isinstance(targets,list),'C须填写成稿去向 targets '+eid)
        if not targets:
            require(isinstance(v.get('omit_reason'),str) and v['omit_reason'].strip(),'疑词被静默省略；写明为何不进正文 '+eid)
            # An unresolved source span in included material must not be silently deleted.
            if st=='待确认':
                require(raw[v['raw_id']].get('去向Q号或排除理由','').startswith(('排除:','排除：')) or v.get('decision_ref') and v.get('decision'),'含义未明的原词不能因精简而消失 '+eid)
        if st in ('用户确认校词','确认保留') or not targets and st=='待确认' and v.get('decision_ref'):
            if decisions is not None:
                require(any(r.get('场次')==spec['session'] and r.get('关次或M号')==v.get('decision_ref') and r.get('用户原回复','').strip() and v['decision'] in r.get('用户原回复','') for r in decisions),'ASR 裁决未对应真实决策记录 '+eid)
        if st=='待确认':
            require(not final,'净稿仍有未裁决疑词 '+eid)
        if st=='待确认' and targets:
            require(mid in issues and issues[mid]['status'] in ('待核','待回听','需材料','公开冲突','口径不明'),'保留疑词须对应未决 MEMO/术语行 '+eid)
        seen=set()
        for t in targets:
            k=t.get('part','');s=t.get('text','')
            require(k in parts and isinstance(s,str) and s.strip() and s in parts[k],'成稿锚点无命中 '+eid+'/'+k)
            k2=(k,s);require(k2 not in seen,'重复成稿锚点 '+eid);seen.add(k2)
            refs[k].add(eid)
            if st in ('自动校词','用户确认校词'):require(v['replacement'] in s,'校词未落实到成稿 '+eid+'/'+k)
            else:require(word in s,'原转写被静默替换 '+eid+'/'+k)
            if st=='待确认':
                require(not k.startswith('HOME:'),'未决词不得进入首页 '+eid)
                q=k.split(':')[0]
                require(any(anchor['q']==q and word in anchor['mark'] and literal_hits(anchor['mark'],parts[k]) for anchor in issues[mid].get('anchors',[])),'疑词有对应 M号但该处未高亮 '+eid+'/'+k)
        if st=='待确认':
            # Exact-word repeat in referenced takeaway: cannot declare it as settled simply by omitting the target.
            qids={t['part'].split(':')[0] for t in targets}
            for k in spec['keys']:
                require(not (qids.intersection(k['refs']) and word in k['label']+'：'+k['text']),'未决词进入相关首页要点 '+eid)
    # Exact-repeat reconciliation detects an overlooked copy of a known unresolved
    # term even when the model has (incorrectly) marked the paragraph reviewed=[].
    for word in {v['original'] for v in byid.values() if v['status']=='待确认'}:
        for part,text in parts.items():
            hits=literal_hits(word,text)
            if not hits:continue
            covered=[]
            for v in byid.values():
                if v['status'] not in ('待确认','原转写可信','确认保留'):continue
                for t in v.get('targets',[]):
                    if t['part']!=part or word not in t['text']:continue
                    if v['status']=='待确认':
                        if part.startswith('HOME:'):continue
                        q=part.split(':')[0]
                        # Check actual highlight anchor spans as well as target spans.
                        for anchor in issues[v['m']].get('anchors',[]):
                            if anchor['q']!=q or word not in anchor['mark']:continue
                            for a in literal_hits(anchor['mark'],text):
                                for b in re.finditer(re.escape(t['text']),text):
                                    lo=max(a.start(),b.start());hi=min(a.end(),b.end())
                                    if lo<hi:covered.append((lo,hi))
                    elif not part.startswith('HOME:') or v['status']=='原转写可信':
                        covered.extend((b.start(),b.end()) for b in re.finditer(re.escape(t['text']),text))
            for hit in hits:
                require(any(a<=hit.start() and b>=hit.end() for a,b in covered),
                        '已知未决词在成稿另有未处理出现处 '+word+' / '+part)
    checks_rows(c['draft'],parts,refs,'C成稿')
    return {'raw_count':len(raw),'draft_count':len(parts),'A_candidates':len(old),'C_new_candidates':len(byid)-len(old),'pending':sum(v['status']=='待确认' for v in byid.values()),'a_sha256':fp,'c_sha256':sha(c)}
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='cmd',required=True)
    for cmd in ('seed-a','check-a','seed-c','check-c'):
        a=sub.add_parser(cmd);a.add_argument('scene',type=Path)
        if cmd.endswith('-c'):a.add_argument('spec',type=Path)
    args=parser.parse_args()
    if args.cmd=='seed-a':seed_a(args.scene)
    elif args.cmd=='check-a':
        a,fp,raw=check_a(args.scene)
        print('A覆盖记录齐全:',len(raw),'段；疑词出现次数',len(a['candidates']),'；指纹',fp)
    elif args.cmd=='seed-c':seed_c(args.scene,load(args.spec))
    else:print(json.dumps(check_c(args.scene,load(args.spec)),ensure_ascii=False,indent=2))
if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,TypeError,IndexError) as e:sys.exit('ASR 检查未通过：'+str(e))
