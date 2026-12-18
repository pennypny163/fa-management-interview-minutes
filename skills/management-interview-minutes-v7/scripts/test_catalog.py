from copy import deepcopy
import minutes as m,catalog,handbook,tempfile
from pathlib import Path
from lxml import etree as E
d=m.read(m.HERE/'assets/example.json')
for memo in [False,True]:
 for terms in [False,True]:
    x=deepcopy(d);x['memo'][0]['publish']=memo
    if not terms:x['terms']=[]
    doc=E.fromstring(m.build(x,False,[2]*(2+memo+terms))['word/document.xml'])
    assert len(doc.findall('.//'+m.W+'bookmarkStart'))==2+memo+terms
    ts=doc.findall('.//'+m.W+'tbl')
    assert len(ts)==memo+terms
    if terms:assert all(len(r.findall(m.W+'tc'))==2 for r in ts[-1].findall(m.W+'tr'))
x=deepcopy(d);x['memo'][0]['evidence_type']='公开原文'
try:m.build(x,False,[])
except ValueError as e:assert '缺公开来源' in str(e)
else:raise AssertionError()
v=dict(name='AC',scope='甲',meaning='甲部门',category='组织',source='场一')
a,b,c=catalog.merge([], [v]);assert len(b)==1
a,b,c=catalog.merge(a,[dict(v,name='ＡＣ'),dict(v,meaning='冲突'),dict(v,scope='乙')]);assert len(a)==2 and len(b)==len(c)==1
with tempfile.TemporaryDirectory() as t:
    data=dict(company='虚构示例',as_of='演示',sources={'S1':dict(issuer='演示',title='示例',date='未定',locator='首段',url='https://example.invalid')},sections={'技术与标准':[dict(term='演示',alias='AC',meaning='示例',question='测试？',refs=['S1'])]},gaps={k:'演示未覆盖' for k in '公司与资本 人物与治理 业务与行业 产品与型号 竞争与生态 关键数字 易混概念 竞品对标'.split()})
    handbook.render(data,Path(t)/'demo.docx')
print('V7 tests passed')
