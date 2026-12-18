"""Offline tests for V6 existing-document path, using only packaged fictional data."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from lxml import etree as E
import sys
sys.dont_write_bytecode=True
import minutes as m
import deliver as d

def reject(call, expected):
    try: call()
    except ValueError as e: assert expected in str(e), str(e)
    else: raise AssertionError('should reject: '+expected)

data=m.build(m.read(m.HERE/'assets/example.json'),False,[2,2,3,3])
before=d.inventory(data)
assert len(before['comments'])==3
assert len(before['highlights'])==3
assert [e['page'] for e in before['toc']]==['2','2','3','3']
reject(lambda:d.clean(data,{}),'精确覆盖')
decisions={c['id']:{'status':'迁移待核','destination':'虚构测试附录','reason':'测试，不代表真实处置'} for c in before['comments']}
clean=d.clean(data,decisions)
after=d.inventory(clean)
assert not after['comments'] and not after['comment_markers'] and not after['comment_parts']
assert after['highlights']==before['highlights']
assert after['external_hyperlinks']==before['external_hyperlinks']
assert after['bookmarks']==before['bookmarks']
assert [p['text'] for p in after['paragraphs']]==[p['text'] for p in before['paragraphs']]
reject(lambda:d.patch_toc(clean,[2]),'不匹配')
reject(lambda:d.patch_toc(clean,[2,3,2,4]),'单调')
patched=d.patch_toc(clean,[2,3,4,5])
assert [e['page'] for e in d.inventory(patched)['toc']]==['2','3','4','5']
rev=dict(data);r=d.root(rev,'word/document.xml')
p=r.find('.//'+d.W+'p')
E.SubElement(p,d.W+'ins')
rev['word/document.xml']=d.xml(r)
reject(lambda:d.clean(rev,decisions),'追踪修订')
with TemporaryDirectory() as td:
    root=Path(td)
    src=root/'source.docx';out=root/'deliver.docx'
    from zipfile import ZipFile
    with ZipFile(src,'w') as z:
        for n,b in data.items(): z.writestr(n,b)
    old=src.read_bytes()
    d.writezip(src,out,patched)
    assert src.read_bytes()==old
    assert not d.inventory(d.readzip(out))['comments']
    reject(lambda:d.writezip(src,src,patched),'不覆盖')
    reject(lambda:d.writezip(src,out,patched),'已存在')
print('V6 delivery regression checks passed.')
