"""Render researched rows to a pre-interview reference, not an automatic web crawler."""
import sys,json
from pathlib import Path
from docx import Document
from docx.shared import Mm,Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from urllib.parse import urlsplit
def render(data,out):
    d=Document();s=d.sections[0];s.page_width=Mm(210);s.page_height=Mm(297);s.left_margin=s.right_margin=Mm(17)
    def put(p,txt,sz=10,b=False):
        r=p.add_run(txt);r.font.name='Songti SC';r.font.size=Pt(sz);r.bold=b;r._r.rPr.rFonts.set(qn('w:eastAsia'),'Songti SC')
        p.paragraph_format.space_after=Pt(4);p.paragraph_format.space_before=Pt(4)
    put(d.add_paragraph(),data['company']+'｜访谈专用术语手册',19,True)
    put(d.add_paragraph(),'公开资料截至 '+data['as_of']+'　内部参考')
    src=data['sources'];used=[]
    for group in ['公司与资本','人物与治理','业务与行业','技术与标准','产品与型号','竞争与生态','关键数字','易混概念','竞品对标']:
        rows=data['sections'].get(group,[])
        if not rows:
            if group not in data.get('gaps',{}):raise ValueError('缺章节或范围说明 '+group)
            continue
        h=d.add_heading(level=1);put(h,group,14,True)
        t=d.add_table(rows=0,cols=4);t.style='Table Grid';t.autofit=False
        widths=[32,30,64,50]
        for col,w in zip(t.columns,widths):col.width=Mm(w)
        for i,x in enumerate([None]+rows):
            if i:
                ids=x['refs']
                if not ids or not all(j in src for j in ids):raise ValueError('缺证据 '+x['term'])
                used.extend(ids)
                vals=[x['term'],x['alias'],x['meaning']+' '+' '.join('['+j+']' for j in ids),x['question']]
            else:vals=['术语或对象','英文或别称','释义与适用范围','访谈提示']
            r=t.add_row()
            if not i:r._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
            for c,w,v in zip(r.cells,widths,vals):
                c.width=Mm(w);put(c.paragraphs[0],v,10,not i)
    if not used:raise ValueError('未取得证据')
    for k,v in data.get('gaps',{}).items():put(d.add_paragraph(),k+'　'+v)
    put(d.add_heading(level=1),'资料来源',14,True)
    for j in dict.fromkeys(used):
        x=src[j];u=urlsplit(x['url'])
        if u.scheme not in ('https','http') or not u.hostname:raise ValueError('需公开原文链接')
        p=d.add_paragraph();put(p,'['+j+'] '+'｜'.join(x[k] for k in ['issuer','title','date','locator'])+'　')
        link=OxmlElement('w:hyperlink');link.set(qn('r:id'),p.part.relate_to(x['url'],RT.HYPERLINK,is_external=True));r=p.add_run('原文');r.underline=True;link.append(r._r);p._p.append(link)
    if Path(out).exists():raise FileExistsError(out)
    d.save(out)
if __name__=='__main__':render(json.loads(Path(sys.argv[1]).read_text()),sys.argv[2])
