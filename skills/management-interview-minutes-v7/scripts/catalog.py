"""Project glossary, views and literal search across the approved document folder."""
from pathlib import Path
import json,hashlib,re,unicodedata,sys,os
from zipfile import ZipFile
from lxml import etree as E
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
def norm(x):return re.sub(r'\s+','',unicodedata.normalize('NFKC',x)).casefold()
def key(r):return tuple(norm(r.get(k,'')) for k in ['name','scope'])
def merge(old,rows):
    m={key(r):r for r in old}
    if len(m)!=len(old):raise ValueError('主表有重复键')
    added=[]; conflicts=[]
    for r in rows:
        if not all(isinstance(r.get(k),str) and r[k].strip() for k in ('name','meaning','source','category')):raise ValueError('缺名称、释义、来源或分类')
        k=key(r)
        if k in m:
            if norm(m[k]['meaning'])!=norm(r['meaning']):conflicts.append([m[k],r]);continue
            refs=m[k].setdefault('also',[])
            if r['source'] not in refs+[m[k]['source']]:refs.append(r['source'])
        else:
            r=dict(r,id='T%04d'%(1+max([int(x['id'][1:]) for x in m.values()] or [0])))
            m[k]=r;added.append(r)
    return list(m.values()),added,conflicts
def save(f,v):
    tmp=f.with_suffix('.tmp');tmp.write_text(json.dumps(v,ensure_ascii=False,indent=1),encoding='utf8');os.replace(tmp,f)
def export(rows,path):
    from docx import Document
    from docx.shared import Pt,Mm,RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    d=Document();s=d.sections[0];s.page_width=Mm(210);s.page_height=Mm(297);s.left_margin=s.right_margin=Mm(20);s.top_margin=s.bottom_margin=Mm(19)
    def run(p,t,size=10,b=False):
        r=p.add_run(t);r.font.name='Songti SC';r.font.size=Pt(size);r.bold=b;r._r.rPr.rFonts.set(qn('w:eastAsia'),'Songti SC');r.font.color.rgb=RGBColor.from_string('123E49' if b else '20282C')
        p.paragraph_format.space_after=Pt(4);p.paragraph_format.space_before=Pt(4);p.paragraph_format.line_spacing=1.16
    run(d.add_paragraph(),path.stem.replace('_',' · '),18,True)
    run(d.add_paragraph(),'内部参考　依据项目材料整理，具体指代以各场访谈为准。型号、职责及业务状态须结合原始资料核实。')
    for cat in dict.fromkeys(x['category'] for x in rows):
        p=d.add_paragraph();run(p,cat,13,True);p.paragraph_format.keep_with_next=True
        t=d.add_table(rows=0,cols=2);t.autofit=False;t.style='Table Grid'
        for col,w in zip(t.columns,[55,115]):col.width=Mm(w)
        for i,vals in enumerate([('术语及全称','释义')]+[(r['name']+('（'+r['scope']+'）' if r.get('scope') else ''),r['meaning']) for r in rows if r['category']==cat]):
            row=t.add_row();pr=row._tr.get_or_add_trPr();pr.append(OxmlElement('w:cantSplit'))
            if not i:pr.append(OxmlElement('w:tblHeader'))
            for j,c in enumerate(row.cells):
                c.width=Mm([55,115][j]);run(c.paragraphs[0],vals[j],10,not i)
                if not i:
                    sh=OxmlElement('w:shd');sh.set(qn('w:fill'),'E2EDEE');c._tc.get_or_add_tcPr().append(sh)
        t.rows[0].cells[0].paragraphs[0].paragraph_format.keep_with_next=True
    p=s.footer.paragraphs[0];p.alignment=1
    e=OxmlElement('w:fldSimple');e.set(qn('w:instr'),'PAGE');p._p.append(e)
    d.save(path)
def index(root):
    results=[];index=[]
    for f in sorted((root/'历次纪要').glob('*.docx')):
        if f.name.startswith(('~','.~')):continue
        with ZipFile(f) as z:r=E.fromstring(z.read('word/document.xml'),E.XMLParser(resolve_entities=False,no_network=True))
        part='首页';n=0
        for i,p in enumerate(r.find(W+'body').iter(W+'p'),1):
            text=''.join(v.text or '' for v in p.iter(W+'t')).strip()
            if not text or any(a.tag==W+'sdt' for a in p.iterancestors()):continue
            if text.startswith('MEMO'):part='MEMO'
            elif text.startswith('附录'):part='附录'
            elif part=='首页' and ('Detailed Notes' in text or text.endswith('？')):part='正文'
            index.append([f.name,part,i,text]);n+=1
        results.append([f.name,hashlib.sha256(f.read_bytes()).hexdigest(),n])
    if not results:raise ValueError('历次纪要为空')
    save(root/'全文索引.json',index);save(root/'版本清单.json',results)
    print(len(results),'份文档',len(index),'个文本位置')
if __name__=='__main__':
    op=sys.argv[1];root=Path(sys.argv[2]);root.mkdir(parents=True,exist_ok=True)
    db=root/'术语主表.json'
    if op=='index':index(root)
    elif op=='find':
        for row in json.loads((root/'全文索引.json').read_text()):
            if norm(sys.argv[3]) in norm(row[-1]):print(*row,sep=' | ')
    elif op=='merge':
        old=json.loads(db.read_text()) if db.exists() else []
        rows=json.loads(Path(sys.argv[3]).read_text())
        allrows,new,conflict=merge(old,rows)
        out=root/'增量记录'/sys.argv[4];out.mkdir(parents=True,exist_ok=False)
        save(out/'合并前.json',old);save(out/'新增.json',new);save(out/'分歧.json',conflict);save(db,allrows)
        print('累计',len(allrows),'新增',len(new),'待裁决',len(conflict))
    elif op=='export':export(json.loads(db.read_text()),Path(sys.argv[3]))
    else:raise SystemExit('index | find | merge | export')
