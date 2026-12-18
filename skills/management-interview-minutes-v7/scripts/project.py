"""Project records, transcript index and optional coverage. Run outside the skill directory."""
from pathlib import Path
import sys,csv,re,json,argparse,hashlib
from zipfile import ZipFile
from lxml import etree as E
W='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
tables={
'来源':'S号|类型|发布方|题名|发布日期|事实适用期|原文链接或文件版本|页段定位|支持的最小事实|不能证明|检索日期|状态',
'情报':'F号|公司或人物或对标方|主体与层级|事实或明确归属的自述|时点与范围|S号及定位|证据等级|冲突与空白|复查日',
'人物':'人物ID|场次|称谓及别名|用户背景原话|口述职责及定位|公开职务及S号与日期|履历时间线|身份判断与依据|待核问题',
'术语':'T号|主类|行业与角色标签|标准名及全称|异写或误听|一句释义|本场指代|适用及排除条件|S号或原稿定位|能否替换|版本与日期',
'跨场':'指标键|场次及Q号|角色|原话|主体|产品版本|期间|地区|阶段|单位与分母|可比性|关联旧M号|证据增量|建议与责任人|批准记录',
'决策':'日期|场次|关次或M号|版本与指纹|选项|用户原回复|影响Q号|采用结果|前版与回退点',
'映射':'Q号|问句定位|答段序号|答句定位|说话人|保留的短引|修改前后与理由|T号|M号|复核结果',
'复核':'M号|Q号或首页|原稿定位|原话|类型|优先级|证据及边界|结论|拟处理|需用户确认的问题或材料|状态|裁决依据',
'提纲':'编号|原问及子项|适用|状态|Q号与原稿定位|已答部分|具体缺口|可查材料|下轮问谁|可直接发问的句子'}
def new(f,rows):
    with f.open('x',encoding='utf-8-sig',newline='') as out:
        csv.writer(out,delimiter='\t',lineterminator='\n').writerows(rows)
def init(folder,sid):
    if not re.fullmatch(r'[\w-]+',sid):sys.exit('场次请用字母、数字、中文、下划线或短横线')
    for i,(k,v) in enumerate(tables.items()):
        p=folder/('公司' if i<6 else sid)
        p.mkdir(parents=True,exist_ok=True)
        f=p/(k+'.tsv')
        if not f.exists():new(f,[v.split('|')])
    print('已保留同公司旧记录，新增缺失表头。')
def index(path,out,tag):
    if path.suffix.lower()=='.docx':
        with ZipFile(path) as z:
            b=E.fromstring(z.read('word/document.xml'),E.XMLParser(resolve_entities=False,no_network=True))
            lines=[''.join(t.text or '' for t in p.iter(W+'t')) for p in b.iter(W+'p')]
    else:lines=path.read_text(encoding='utf-8-sig').splitlines()
    rows=[['段号','原转写','数字与英文候选','说话人','去向Q号或排除理由']]
    for i,line in enumerate(lines,1):
        if not line.strip():continue
        candidate=re.findall(r'[a-zA-Z][\w./+-]*|[0-9]+(?:[.,:][0-9]+)*[%％万亿千元年月日倍家人台件]*|[零一二两三四五六七八九十百千万亿点]+[成倍万亿千元年月日家人台件%％]',line,flags=re.ASCII)
        rows.append([f'{tag}-{i:04}',line,' / '.join(candidate),'',''])
    new(out,rows)
    print(len(rows)-1,'段，源文件 SHA256',hashlib.sha256(path.read_bytes()).hexdigest())
def coverage(f):
    rows=list(csv.DictReader(f.open(encoding='utf-8-sig'),delimiter='\t'))
    ids=set();n=0;full=0;partial=0
    for r in rows:
        k=r['编号'].strip()
        if not k or k in ids:sys.exit('请检查重复或空编号 '+k)
        ids.add(k)
        if r['适用']=='否' and r['具体缺口']:continue
        s=r['状态']
        if r['适用']!='是' or s not in ('已答','部分','未答','拒答','待澄清'):sys.exit('未完成分类 '+k)
        if s!='未答' and not r['Q号与原稿定位']:sys.exit('缺少原话依据 '+k)
        if s!='已答' and not r['具体缺口']:sys.exit('未说明缺口 '+k)
        n+=1;full+=s=='已答';partial+=s=='部分'
        if s!='已答':print(k,s,r['具体缺口'],r['可查材料'],r['下轮问谁'],r['可直接发问的句子'])
    if not n:sys.exit('无适用题，不计算比例')
    print(f'完整回答 {full}/{n} = {full/n:.1%}，部分 {partial}，有实质回答 {(full+partial)/n:.1%}，排除 {len(rows)-n}。')
def compare(a,b):
    def body(f):
        with ZipFile(f) as z:root=E.fromstring(z.read('word/document.xml'),E.XMLParser(resolve_entities=False,no_network=True))
        lines=[]
        for p in root.find(W+'body').findall(W+'p'):
            s=''.join(t.text or '' for t in p.iter(W+'t')).strip()
            if re.match(r'^MEMO\s*内部备忘',s):break
            if s:lines.append(s)
        return lines
    import difflib
    diff=list(difflib.unified_diff(body(a),body(b),n=1,lineterm=''))
    print('\n'.join(diff) if diff else '首页及问答文字一致，不含目录域和批注。')
    if diff:sys.exit(1)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest='cmd',required=True)
    for k,params in [('init','folder session'),('index','file out tag'),('coverage','file'),('diff','old new')]:
        t=sub.add_parser(k)
        for param in params.split():t.add_argument(param,type=str if param in ('tag','session') else Path)
    args=vars(p.parse_args())
    fn={'init':init,'index':index,'coverage':coverage,'diff':compare}[args.pop('cmd')]
    fn(*args.values())

