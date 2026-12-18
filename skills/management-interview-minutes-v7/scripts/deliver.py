"""Audit and finalize an existing DOCX, not a substitute for editorial/visual review.
Python 3.9+, lxml. All reports and inputs stay within the project."""
import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
from zipfile import ZipFile
from lxml import etree as E

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
C = "{http://schemas.openxmlformats.org/package/2006/content-types}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
PARSER = E.XMLParser(resolve_entities=False, no_network=True)
REV = {"ins", "del", "moveFrom", "moveTo", "moveFromRangeStart", "moveFromRangeEnd",
       "moveToRangeStart", "moveToRangeEnd", "rPrChange", "pPrChange", "tblPrChange",
       "trPrChange", "tcPrChange", "sectPrChange", "numberingChange", "cellIns", "cellDel",
       "cellMerge"}
COMMENT_TAGS = {W + x for x in ("commentRangeStart", "commentRangeEnd", "commentReference")}
COMMENT_PART_RE = re.compile(r"^word/(?:comments(?:Extended|Extensible|Ids)?|people)\.xml$", re.I)
COMMENT_REL = {"comments", "commentsextended", "commentsextensible", "commentsids", "people"}
NUMBER = re.compile(r"(?<![A-Za-z0-9])(?:\d+(?:[.,]\d+)*(?:\s*[%％]|\s*(?:万元|亿元|万|亿|人|家|年|月|日|T(?:OPS)?|nm|MHz|GHz))?|(?:[一二三四五六七八九十百千万亿零两〇]+)(?:年|月|日|人|家|万|亿|%))", re.I)


def require(cond, msg):
    if not cond:
        raise ValueError(msg)


def readzip(path):
    with ZipFile(path) as z:
        require(z.testzip() is None, "DOCX zip 校验失败")
        require(len(z.namelist()) == len(set(z.namelist())), "DOCX 有重复 ZIP 条目")
        return {i.filename: z.read(i) for i in z.infolist()}


def root(data, name):
    return E.fromstring(data[name], parser=PARSER)


def xml(r):
    return E.tostring(r, encoding="UTF-8", xml_declaration=True, standalone=True)


def text(p):
    return "".join(x.text or "" for x in p.iter(W + "t"))


def text_parts(data):
    """Main body, headers, footers, note stories; excludes comment content."""
    return [n for n in data if re.fullmatch(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml", n)]


def revision_count(data):
    return sum(1 for name in text_parts(data) for node in root(data, name).iter()
               if isinstance(node.tag, str) and node.tag.startswith(W) and E.QName(node).localname in REV)


def fields(p):
    """Return (instruction, cached text nodes), including nested complex fields."""
    stack=[]; result=[]
    for e in p.iter():
        if e.tag == W + "fldChar":
            kind = e.get(W + "fldCharType")
            if kind == "begin": stack.append({"instr": [], "texts": [], "sep": False})
            elif kind == "separate" and stack: stack[-1]["sep"] = True
            elif kind == "end" and stack:
                f=stack.pop(); result.append(("".join(f["instr"]), f["texts"]))
        elif e.tag == W + "instrText" and stack and not stack[-1]["sep"]:
            stack[-1]["instr"].append(e.text or "")
        elif e.tag == W + "t":
            for f in stack:
                if f["sep"]: f["texts"].append(e)
    for f in p.iter(W + "fldSimple"):
        result.append((f.get(W+"instr", ""), list(f.iter(W+"t"))))
    return result


def toc_fields(r):
    # Restrict to content controls that contain a native TOC instruction.
    result=[]
    for sdt in r.iter(W + "sdt"):
        if not any(re.search(r"\bTOC\b", instr.text or "") for instr in sdt.iter(W+"instrText")):
            continue
        for p in sdt.iter(W+"p"):
            for instr, nodes in fields(p):
                if re.search(r"\bPAGEREF\b", instr):
                    result.append((instr, nodes, text(p)))
    return result


def inventory(data):
    r = root(data, "word/document.xml"); body=r.find(W+"body")
    paras = []
    for i,p in enumerate(body.findall(W+"p"),1):
        sty=p.find(W+"pPr/"+W+"pStyle")
        n=p.find(W+"pPr/"+W+"numPr")
        paras.append({"index":i,"text":text(p),"style":sty.get(W+"val") if sty is not None else "",
                      "numbered":n is not None,"numbers":NUMBER.findall(text(p)),
                      "highlights":[text(run) for run in p.iter(W+"r") if run.find(W+"rPr/"+W+"highlight") is not None],
                      "comment_ids":[c.get(W+"id") for c in p.iter(W+"commentRangeStart")]})
    comments=[]
    for name in data:
        if re.fullmatch(r"word/comments\.xml", name, re.I):
            for c in root(data,name).iter(W+"comment"):
                cid=c.get(W+"id")
                comments.append({"id":cid,"text":text(c),"body_paragraphs":[p["index"] for p in paras if cid in p["comment_ids"]]})
    relationships=[]
    for name in data:
        if name.startswith("word/") and name.endswith(".rels"):
            for rel in root(data,name):
                if rel.get("TargetMode")=="External" and rel.get("Type","").endswith("/hyperlink"):
                    relationships.append(rel.get("Target"))
    highlighted=[]
    for name in text_parts(data):
        for i,p in enumerate(root(data,name).iter(W+"p"),1):
            for run in p.iter(W+"r"):
                hl=run.find(W+"rPr/"+W+"highlight")
                if hl is not None and hl.get(W+"val") not in ("none",None):
                    highlighted.append({"story":name,"paragraph":i,"value":hl.get(W+"val"),"text":text(run)})
    return {"paragraphs":paras,"table_count":len(body.findall(W+"tbl")),
            "numbered_count":sum(p["numbered"] for p in paras),"comments":comments,
            "comment_markers":sum(1 for name in text_parts(data) for e in root(data,name).iter() if e.tag in COMMENT_TAGS),
            "comment_parts":[n for n in data if COMMENT_PART_RE.match(n)],
            "highlights":highlighted,"revision_count":revision_count(data),
            "external_hyperlinks":sorted(set(relationships)),
            "bookmarks":[b.get(W+"name") for b in r.iter(W+"bookmarkStart")],
            "toc":[{"instruction":i.strip(),"page":"".join(n.text or "" for n in ns),"entry":t} for i,ns,t in toc_fields(r)]}


def writezip(src, out, data):
    require(Path(src).resolve()!=Path(out).resolve(), "必须另存，不覆盖原件")
    require(not Path(out).exists(), "输出已存在，请用新文件名")
    from zipfile import ZIP_DEFLATED
    with ZipFile(out,"x",compression=ZIP_DEFLATED) as z:
        for n,b in data.items(): z.writestr(n,b)
    readzip(out)


def report(path, content):
    Path(path).write_text(json.dumps(content,ensure_ascii=False,indent=2),encoding="utf-8")


def clean(data, dispositions):
    """Remove reviewed comment markup only; preserve text, highlighter and other relationships."""
    require(not revision_count(data), "检测到追踪修订，先人工逐项裁决，未自动接受/拒绝")
    before=inventory(data)
    ids={str(c["id"]) for c in before["comments"]}
    require(isinstance(dispositions,dict) and set(dispositions)==ids, "批注处置清单必须精确覆盖全部批注 ID")
    for cid,item in dispositions.items():
        require(isinstance(item,dict) and item.get("status") in {"已落实","迁移待核","非实质"}
                and str(item.get("destination","")).strip() and str(item.get("reason","")).strip(),
                "批注 "+cid+" 缺处置状态、实际去向或依据")
    out=dict(data); deleted=set()
    # Delete comments only, not arbitrary content. Detect actual relationship targets too.
    for n in list(out):
        if COMMENT_PART_RE.match(n): deleted.add(n)
        if n.startswith("word/") and n.endswith(".rels"):
            rt=root(out,n); changed=False
            for rel in list(rt):
                kind=rel.get("Type","").split("/")[-1].lower()
                if kind in COMMENT_REL and rel.get("TargetMode")!="External":
                    parent=posixpath.dirname(posixpath.dirname(n))
                    dest=posixpath.normpath(posixpath.join(parent, rel.get("Target","")))
                    require(dest.startswith("word/"), "异常批注关系目标")
                    deleted.add(dest); rt.remove(rel); changed=True
            if changed: out[n]=xml(rt)
    for n in text_parts(out):
        rr=root(out,n); changed=False
        for e in list(rr.iter()):
            if e.tag in COMMENT_TAGS:
                e.getparent().remove(e); changed=True
        if changed:out[n]=xml(rr)
    for n in list(deleted):
        out.pop(n,None)
        out.pop(posixpath.join(posixpath.dirname(n),"_rels",posixpath.basename(n)+".rels"),None)
    if "[Content_Types].xml" in out:
        rt=root(out,"[Content_Types].xml")
        for v in list(rt):
            if v.tag==C+"Override" and v.get("PartName","").lstrip("/") in deleted:rt.remove(v)
        out["[Content_Types].xml"]=xml(rt)
    after=inventory(out)
    require(not after["comment_markers"] and not after["comment_parts"] and not after["comments"],"批注未清理干净")
    require([p["text"] for p in before["paragraphs"]]==[p["text"] for p in after["paragraphs"]],
            "清理意外改变正文文本")
    require(before["highlights"]==after["highlights"], "清理意外改变高亮")
    require(before["external_hyperlinks"]==after["external_hyperlinks"], "清理意外改变超链接")
    return out


def patch_toc(data,pages):
    rr=root(data,"word/document.xml")
    fields0=toc_fields(rr)
    require(fields0 and len(fields0)==len(pages),"现有原生目录 PAGEREF 数与页码不匹配，需用 Word 更新")
    require(all(p>0 for p in pages) and pages==sorted(pages),"页码须为实际正整数且单调不减")
    for (_,nodes,_),page in zip(fields0,pages):
        require(nodes and re.fullmatch(r"\s*\d+\s*","".join(n.text or "" for n in nodes)),
                "目录没有可更新的数字缓存，需用 Word 更新")
        nodes[0].text=str(page)
        for n in nodes[1:]:n.text=""
    out=dict(data);out["word/document.xml"]=xml(rr)
    require([x["page"] for x in inventory(out)["toc"]]==[str(p) for p in pages],"更新目录失败")
    return out


def compare(a,b):
    x,y=inventory(a),inventory(b)
    def nums(v):return Counter(n for p in v["paragraphs"] for n in p["numbers"])
    old,new=nums(x),nums(y)
    return {"before":x,"after":y,
            "paragraph_count_delta":len(y["paragraphs"])-len(x["paragraphs"]),
            "table_count_delta":y["table_count"]-x["table_count"],
            "numbered_count_delta":y["numbered_count"]-x["numbered_count"],
            "numeric_tokens_removed":dict(old-new),"numeric_tokens_added":dict(new-old),
            "hyperlinks_removed":sorted(set(x["external_hyperlinks"])-set(y["external_hyperlinks"])),
            "hyperlinks_added":sorted(set(y["external_hyperlinks"])-set(x["external_hyperlinks"])),
            "bookmarks_removed":sorted(set(x["bookmarks"])-set(y["bookmarks"])),
            "note":"差异仅供人工逐问核对，章节编号/目录/字号等结构变化可能产生数字差异；不代表事实遗漏或证据核实。未验证语义、证据真伪、原音、版式。"}

def main():
    ap=argparse.ArgumentParser(description=__doc__);cmd=ap.add_subparsers(dest="cmd",required=True)
    p=cmd.add_parser("inventory");p.add_argument("input");p.add_argument("--report",required=True)
    p=cmd.add_parser("compare");p.add_argument("input");p.add_argument("output");p.add_argument("--report",required=True)
    p=cmd.add_parser("clean");p.add_argument("input");p.add_argument("output");p.add_argument("--dispositions",required=True)
    p=cmd.add_parser("toc");p.add_argument("input");p.add_argument("output");p.add_argument("--pages",required=True)
    args=ap.parse_args();data=readzip(args.input)
    if args.cmd=="inventory":
        result=inventory(data);report(args.report,result)
        print("段落",len(result["paragraphs"]),"表格",result["table_count"],"批注",len(result["comments"]),"修订",result["revision_count"])
    elif args.cmd=="compare":
        result=compare(data,readzip(args.output));report(args.report,result)
        print(result["note"])
    elif args.cmd=="clean":
        result=clean(data,json.loads(Path(args.dispositions).read_text(encoding="utf-8-sig")))
        writezip(args.input,args.output,result);print("批注已清理；待核高亮及正文文本保留。")
    elif args.cmd=="toc":
        result=patch_toc(data,[int(i) for i in args.pages.split(",")])
        writezip(args.input,args.output,result);print("目录缓存已更新；仍须再次渲染核对。")


if __name__=="__main__":
    main()
