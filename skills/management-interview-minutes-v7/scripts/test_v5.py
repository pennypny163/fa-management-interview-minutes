"""Offline regression tests using fictional content only; run with Python 3.9+ and lxml."""
import sys
sys.dont_write_bytecode=True
import tempfile, csv
from copy import deepcopy
from pathlib import Path
import minutes as m
import project as p
import asr
from lxml import etree as E

d=m.read(m.HERE/'assets/example.json')
assert not m.quality(d)
pack=m.build(d,False,[2,2,3,3])
doc=E.fromstring(pack['word/document.xml'])
comments=E.fromstring(pack['word/comments.xml'])
texts=[''.join(c.itertext()) for c in comments]
# One canonical term, two different questions. Fact problem remains one card.
assert sum(t.startswith('M01｜') for t in texts)==2
assert sum(t.startswith('M02｜') for t in texts)==1
assert len(doc.findall('.//'+m.W+'highlight'))==3
assert len(doc.findall('.//'+m.W+'commentRangeStart'))==len(comments)
assert '1. 上月门店续费率' in ''.join(doc.itertext())
assert '② 报表名称' not in ''.join(doc.itertext())
assert 'M01｜报表名称｜待回听' not in ''.join(doc.itertext())
assert pack['word/styles.xml']==m.xml(m.take('styles'))
def reject(fn, expected):
    try:fn()
    except ValueError as e:assert expected in str(e),str(e)
    else:raise AssertionError('should reject: '+expected)
x=deepcopy(d); x['term_issues'][0]['anchors']=[]
reject(lambda:m.check(x,False),'缺高亮')
x=deepcopy(d); x['memo'][0]['status']='公开冲突'
reject(lambda:m.check(x,False),'缺公开原文')
x=deepcopy(d); x['memo'][0]['priority']='P2'
reject(lambda:m.check(x,False),'不进事实 MEMO')
x=deepcopy(d); x['sections'][0]['qa'][0]['a']=['示例文字'*60]
assert 'Q01' in m.quality(x)
x=deepcopy(d); x['sections'][1]['qa'][0]['a'][1]='瑞单表和瑞单表都要看。'
pack2=m.build(x,False,[2,2,3,3])
assert len(E.fromstring(pack2['word/comments.xml']))==4
x=deepcopy(d); x['term_issues'][0]['anchors'].append({'q':'Q05','mark':'不存在'})
reject(lambda:m.check(x,False),'无命中')
# Project gate: an empty project cannot pass. Synthetic, deliberately not live user approvals.
with tempfile.TemporaryDirectory() as td:
    root=Path(td);x=deepcopy(d);x['session']='A01';p.init(root,'A01')
    reject(lambda:m.project_gate(x,root,False),'原稿索引为空')
    def rows(path, data):
        with path.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=data[0].keys(),delimiter='\t');w.writeheader();w.writerows(data)
    original=[];mapping=[];lookup={}
    n=0
    for c in x['sections']:
        for q in c['qa']:
            for i,a in enumerate(q['a'],1):
                n+=1;rid=f'A-{n:04}'
                lookup[(q['id'],i)]=rid
                raw_text=a.replace('培训','陪训',1) if q['id']=='Q01' else a.replace('记不准','记不砖') if q['id']=='Q04' and i==1 else a
                original.append({'段号':rid,'原转写':raw_text,'说话人':'虚构受访人','去向Q号或排除理由':q['id']})
                mapping.append({'Q号':q['id'],'答段序号':str(i),'答句定位':rid,'说话人':'虚构受访人','保留的短引':a[:10],'复核结果':'虚构测试'})
    rows(root/'A01/原稿.tsv',original)
    reject(lambda:m.project_gate(x,root,False),'缺答段映射')
    rows(root/'A01/映射.tsv',mapping)
    rows(root/'A01/复核.tsv',[{'M号':i['id'],'原稿定位':'A-0001','状态':i['status']} for i in m.issues(x)])
    rows(root/'公司/决策.tsv',[{'场次':'A01','关次或M号':k,'用户原回复':'虚构测试，非真实授权','版本与指纹':'测试'} for k in ('A','B')])
    for f in ('人物','情报','术语'):rows(root/'公司'/f'{f}.tsv',[{'类型':'虚构测试'}])
    reject(lambda:m.project_gate(x,root,False),'缺记录')
    scene=root/'A01'
    asr.seed_a(scene)
    reject(lambda:asr.check_a(scene),'未逐段扫查')
    aa=asr.load(scene/asr.A_FILE)
    def e(eid,q,i,word,st='待确认',found='A'):
        return {'id':eid,'found':found,'raw_id':lookup[(q,i)],'original':word,'occurrence':1,'type':'技术普通词','priority':'P2',
                'hypotheses':['培训'] if st=='自动校词' else ['可能是内部报表名'],
                'support':'虚构示例上下文及同场用词','counter':'虚构：无其他对应词形' if st=='自动校词' else '未取得正式表名',
                'basis':'唯一词形恢复' if st=='自动校词' else '语境线索不足',
                'status':st,'replacement':'培训' if st=='自动校词' else '', 'm':'M01' if st=='待确认' else '',
                'ask':'请给报表表头' if st=='待确认' else '', 'decision_ref':'','decision':'','targets':[],'omit_reason':'',
                'verification':{'route':'private' if st=='待确认' else 'local','result':'internal_material' if st=='待确认' else 'local_evidence','queries':[],'sources':[],'reason':'虚构测试的上下文或内部材料'}}
    def cover(rows,items,field='raw'):
        for r in rows:
            if field=='raw':r['reviewed']=[v['id'] for v in items if v['raw_id']==r['id']]
            else:r['reviewed']=[v['id'] for v in items if any(t['part']==r['id'] for t in v['targets'])]
    aa['candidates']=[e('E001','Q04',2,'瑞单表'),e('E003','Q01',1,'陪训','自动校词')]
    cover(aa['raw'],aa['candidates'])
    asr.write(scene/asr.A_FILE,aa)
    reject(lambda:asr.check_a(scene),'其他原稿出现位置未登记')
    aa['candidates'].append(e('E002','Q05',1,'瑞单表'))
    cover(aa['raw'],aa['candidates'])
    asr.write(scene/asr.A_FILE,aa)
    _,fp,_=asr.check_a(scene)
    # Public lookup path uses a fictional source object; no real interview data.
    public=deepcopy(aa['candidates'][1])
    public.update(type='型号及版本',original='ZX35',replacement='ZX-35',hypotheses=['ZX-35'],basis='公开规范名+唯一语境',
        verification={'route':'public','result':'source_found','queries':['虚构 ZX35 公共规格'],'sources':[{'url':'https://example.invalid/fictional','issuer':'虚构发布方','title':'虚构规格','date':'未标注','locator':'型号条目','observed':'虚构名称 ZX-35；不证明实际使用','tier':'primary'}],'reason':'虚构同段和规范名唯一匹配'})
    asr.verify_evidence(public,'E900')
    bad_public=deepcopy(public);bad_public['replacement']='ZX-53'
    reject(lambda:asr.verify_evidence(bad_public,'E900'),'不得改动数字')
    bad_public=deepcopy(public);bad_public['verification']['sources']=[]
    reject(lambda:asr.verify_evidence(bad_public,'E900'),'无来源')
    bad_public=deepcopy(public);bad_public['type']='内部组织及产品线'
    reject(lambda:asr.verify_evidence(bad_public,'E900'),'不得仅凭公开')
    bad_public=deepcopy(public);bad_public['verification']['queries']=[]
    reject(lambda:asr.verify_evidence(bad_public,'E900'),'实际检索式')
    # An automatic correction is not permitted just because a plausible internal title exists.
    bad=deepcopy(aa);bad['candidates'][1]['type']='内部组织及产品线'
    asr.write(scene/asr.A_FILE,bad)
    reject(lambda:asr.check_a(scene),'不得仅凭')
    bad=deepcopy(aa);bad['candidates'][0]['occurrence']=2
    asr.write(scene/asr.A_FILE,bad)
    reject(lambda:asr.check_a(scene),'无法命中')
    asr.write(scene/asr.A_FILE,aa)
    asr.seed_c(scene,x)
    reject(lambda:asr.check_c(scene,x),'未逐段扫查')
    cc=asr.load(scene/asr.C_FILE)
    extra=e('E004','Q04',1,'记不砖','自动校词',found='C')
    extra['verification']={'route':'local','result':'local_evidence','queries':[],'sources':[],'reason':'虚构明显普通词误转'}
    extra.update({'hypotheses':['记不准'],'replacement':'记不准','type':'普通词语义错位','support':'虚构上下句表示不知道具体日期'})
    cc['candidates'].append(extra)
    for item in cc['candidates']:
        target={'E001':'Q04:a2','E002':'Q05:a1','E003':'Q01:a1','E004':'Q04:a1'}[item['id']]
        item['targets']=[{'part':target,'text':item['replacement'] or item['original']}]
    cover(cc['raw'],cc['candidates']);cover(cc['draft'],cc['candidates'],'draft')
    asr.write(scene/asr.C_FILE,cc)
    result=asr.check_c(scene,x)
    assert result['pending']==2 and result['C_new_candidates']==1
    # Removing a reviewed candidate or its highlight must block delivery.
    bad=deepcopy(cc);bad['candidates']=[v for v in bad['candidates'] if v['id']!='E003'];asr.write(scene/asr.C_FILE,bad)
    reject(lambda:asr.check_c(scene,x),'A疑词被删除')
    bad=deepcopy(cc);bad['candidates'][0]['targets']=[]
    asr.write(scene/asr.C_FILE,bad)
    reject(lambda:asr.check_c(scene,x),'疑词被静默省略')
    asr.write(scene/asr.C_FILE,cc)
    badspec=deepcopy(x);badspec['term_issues'][0]['anchors']=[{'q':'Q05','mark':'瑞单表'}]
    reject(lambda:asr.check_c(scene,badspec),'该处未高亮')
    # A known unresolved string copied into a different answer must not slip through
    # even if the new draft row was (incorrectly) marked as reviewed=[].
    leaked=deepcopy(x);leaked['sections'][0]['qa'][0]['a'].append('另看瑞单表。')
    asr.seed_c(scene,leaked)
    revised=asr.load(scene/asr.C_FILE)
    cover(revised['draft'],revised['candidates'],'draft')
    asr.write(scene/asr.C_FILE,revised)
    reject(lambda:asr.check_c(scene,leaked),'成稿另有未处理出现处')
    asr.write(scene/asr.C_FILE,cc)
    badspec=deepcopy(x);badspec['keys'][0]['text']+='补充新句'
    reject(lambda:asr.check_c(scene,badspec),'文本已变化')
    reject(lambda:m.project_gate(x,root,False),'A 关必须包含 ASR_A')
    rows(root/'公司/决策.tsv',[{'场次':'A01','关次或M号':k,'用户原回复':'虚构测试，非真实授权','版本与指纹':fp if k=='A' else '测试'} for k in ('A','B')])
    m.project_gate(x,root,False)
    asr.seed_c(scene,badspec)
    reject(lambda:asr.check_c(scene,badspec),'未逐段扫查')
print('V5 offline regression checks passed.')
