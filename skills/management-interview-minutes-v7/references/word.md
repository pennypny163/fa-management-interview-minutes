# 固定 Word 输出与运行

交付时以 [项目操作及交付规则](portfolio.md) 为准。以下复核、来源、校词、建议及未决术语清单均先存底稿，只有符合筛选条件的对照和新增两列术语进入 Word。

使用 Python 3.9+ 和 lxml。从技能根目录调用下列命令，实际项目请把“../项目”改成公司独立路径，不向技能目录写任何业务数据。表格是 UTF-8 TSV，作为纯文本导入，保留原话。脚本不联网。网页核实、逐句忠实度、证据是否足以消歧、用户是否真实确认需要执行者负责。

## 准备

```sh
python3 scripts/project.py init ../项目 A01
python3 scripts/project.py index ../逐字稿.docx ../项目/A01/原稿.tsv 上
python3 scripts/project.py coverage ../项目/A01/提纲.tsv
```

init 遇到同公司只补缺失表格。index 支持 DOCX 主文档与 UTF-8 文本，按原始段号或行号输出候选词和数字，不能保证识别全部中文数字。录音、文本框、图片、修订、双栏或合并单元格需人工检查阅读顺序。每份转写分开编号。coverage 只在填好可选提纲表后运行。

## 填写数据

复制 assets/example.json 到项目目录并替换全部示例值。用 UTF-8 标准 JSON。schema_version 必须为 5。演示数据的 demo 为 true，真实项目移除该字段。session 是项目场次文件夹名，不可另用称谓。不得挪用示例确认记录或演示值。

- session、base、brief_ok、sample_ok 填场次、已冻结底稿版本、A 和 B 的真实确认记录位置。company、person、role、date、topic 为抬头信息，缺项写“待确认”，不猜。keys 的 label 不带冒号，refs 指向稳定 Q 号。
- sections 按章写 title 和 qa。每个问题只有 id、loc、q、a 四项必填。loc 含文件代号和真实起止位置，a 为逐段字符串数组。问题不手打编号。段落间不要插入空行或标记符。映射表保留每段定位。
- review 的 fidelity、facts、terms、numbers、cross 逐项填复核发现和范围，conclusion 用一段话概括核查结果。memo、sources、terms 没有项目时用空数组。
- research_state 必填：已取得公开原文 / 已检索未取得 / 无法联网 / 用户限定范围 / 虚构演示（仅样稿）；source_note 说明实查范围和缺口。sources 每项含 sid（持久 S 号）、label（发布方、题名、日期）、locator（原文页/段）、url（已打开的原文直链）；所有真实来源在公司/来源.tsv 有同一链接、S号和定位。
- memo 只用于有交易/尽调影响的事实问题（P0/P1），term_issues 用于纯术语未决（通常 P2）。两者共用 M 编号；q 和 original 是代表性的真实章问号和原文短句；priority、title、status、fact、action、sources（来源顺序号数组，从1起）必填；risk 可选；anchors 数组每项包含 q 与 mark（完整、精确的字面子串）。同一词在同一问的所有命中都高亮，跨问列多个 anchors；若仅个别出现有歧义，mark 扩充到最短可区分的上下文。所有锚点共用 ask（批注问题），不同疑点不能锚点重叠。原文短摘录不得移植到其他问题，更不能杜撰。
- 未决状态必须有 anchors 与 ask；已裁决状态必须有 decision 且 anchors 为空。公开冲突/已核须有实际来源；仅有内证不等于公开验证。已证实的纯词形修正单列入映射及公司术语表，若需释义放 terms，不列 memo 或 term_issues。未决术语可经用户明确决定保留原音，记录 decision 后用“保留口述”状态，不再高亮。
- quality_exceptions 为对象：处理脚本提示后仍需保存的详细信息，按 Q 号、M号、HOME、MEMO 写具体理由；用户确认首页必须跨页时以 HOME_PAGES 记录决定。它不是放任冗长的开关。
附录只放单场新增释义，terms 每行两个字符串，依次是术语及全称、释义。未决缩写留底稿。

## 出稿和签发

```sh
python3 scripts/minutes.py ../项目/A01/v1.json ../项目/A01/校页.docx --project ../项目 --proof
python3 scripts/minutes.py ../项目/A01/v1.json ../项目/A01/核阅.docx --project ../项目 --pages 2,2,3,3
python3 scripts/minutes.py ../项目/A01/v1.json ../项目/A01/核阅.docx --project ../项目 --pages 2,2,3,3 --inspect
python3 scripts/project.py diff ../项目/A01/核阅.docx ../项目/A01/复核后.docx
```

正式项目必须先将真实记录写入公司和场次目录：来源、情报、人物、术语、决策（A/B真实用户回复，关次填A、B，并填版本）、本场原稿*.tsv（每段写说话人和去向，Q号或“排除：原因”/“待确认：原因”）、映射.tsv（每个答段填对应Q号、答段序号1起、真实原段号、说话人、短引及实际复核结果）、复核.tsv（每个疑点及真实定位、状态；无疑点仍写检查记录）。签发时决策表 C 记录必须绑定当前 SHA256。原稿文件多份请 index 为原稿_上.tsv、原稿_下.tsv 等，使用不重复的段号代号。脚本校验基本记录完整性和引用关系，不能判断真伪。样稿 demo 不需要 --project。

V5 必须先完成 [ASR 双轮扫查](asr.md)：原稿索引后 seed-a / check-a（A 审阅前），A 关真实决策记录必须包含 check-a 指纹；初稿后 seed-c / check-c（C 审阅前）。ASR_A.json 与 ASR_C.json 保存于本场目录，正式 Word 的 --project 检查会自动重验二者和当前 spec 对应关系。样稿 demo 仅用于版式，不替代实际扫查。

先渲染校页文件，读取各章、MEMO、附录的实际页码再生成核阅版。示例页码只适用于示例。目录为真实 TOC、书签、跳转域和 PAGEREF，第一次生成使用横线占位，禁止把校页件作为交付件。刷新目录并逐页检查字体、列表、分页、表格、页脚、跳转与高亮。若首页溢出，优先收短要点，不挪动版式。更换设备或字体后复核页码。inspect 用于生成后、办公软件重存前逐组件核对，不用于判断重存后的等价性。diff 只核本模板正文和首页可见文字，不校验批注、表格或格式。

将 C 关批准的最终数据指纹与回复另存 approval.json，字段为 session、sha256、user_reply、when。记录由执行者据实填写，脚本只核对字段及内容指纹，无法鉴别授权真伪。新版本改变内容则重新呈现。签发使用以下命令。

```sh
python3 scripts/minutes.py ../项目/A01/确认.json ../项目/A01/内部净稿.docx --project ../项目 --pages 2,2,3,3 --approval ../项目/A01/approval.json
```

所有文件另存，命名建议为“公司_高管访谈_姓名_日期_版本_核阅或内部净稿”。净稿仍含内部 MEMO 与附录。只追加文末时保留旧正文、样式、关系与批注，使用原数据追加后比对。无原数据时在原 DOCX 的副本中仅移植新表、所需关系与目录字段，并对正文逐段比对，不得整篇重写。此脚本仅负责按数据重新生成，本身不修改旧 DOCX。

## 版式约束

assets/layout.xml 是唯一版式源。A4，上下 1191、左右 1304、页眉页脚 567，单位 twip。标题楷体 11 磅居中加粗。标题下保留空段和英文日期、受访人、主题栏。Key Takeaways 使用原生 Wingdings 箭头、加粗短标签和普通正文。Detailed Notes 下是一级目录。章标题黑体 12 磅，按 1. 自动递增。问句楷体 11 磅加粗，章内从 (1) 重排，段前 9 磅、段后 4 磅、悬挂 425 twip。回答楷体 11 磅，首行 420 twip，段前 0、段后 4 磅。问答行距均为 1.4 倍。正文与 MEMO 各另起页，其他章节随文流排。页脚为居中“第 X 页”。备忘表列宽 920/8380，附录 1739/4011/3550。保留母版表宽和边框。审阅标记仅应用在待判断处。

## 已有 Word 措辞审阅

面向 mentor/MT 的措辞复核须在原 DOCX 副本中使用 [原生 Word 修订规范](redlining.md)，保留修订及批注，不交由重新生成或清理脚本处理。验收需能拒绝本轮新增修订以还原基线，接受后与建议一致；脚本/渲染不等同于 Word 交互测试。

## 已有 Word 精修路径（V6）

新建流程的 schema_version=5、minutes.py 和母版全部兼容保留。已有核阅稿应读 [交付精修](delivery.md)，在原 DOCX 副本中编辑而非强制抽取成 schema。使用 scripts/deliver.py inventory / compare / clean / toc 记录批注和结构变化、迁移清理批注及刷新原生目录的可更新数字缓存。保留原有黄标、链接、书签、格式；实际渲染前后、问题序列/表格比较及证据裁决仍由操作者完成。不要用 --approval 绕过未决事实。
