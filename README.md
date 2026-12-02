# openbook-exam-skill

**喂给 Agent 一本教材 PDF 或一份课件 PPT（也可两者一起喂），自动预测开卷考试题目并标注出处，再生成极简的「知识点 + 书底页码」速查目录。**

Feed an agent a textbook PDF, lecture slides (PPTX), or both. It predicts likely open-book exam questions with exact source pages, then builds a minimal “knowledge point + printed page number” index you can flip through in seconds.

开卷考试最怕两件事：题目出在哪一页记不清，以及临场翻书翻错页。这套 skill 把备考流程写成 Agent 可执行的规则，并附带三个脚本：抽课件、抽教材（含扫描版 OCR 和书底页码校准），以及把结果渲染成白底黑字的 A4 PDF。

## 核心亮点

- **单喂或混喂**：只给 PPT、只给教材，或两者一起给，都能走完整流程。
- **扫描版自动 OCR**：没有文本层的教材会调用 `rapidocr-onnxruntime` 或 `tesseract`（未安装时给出明确安装提示）。
- **默认校准书底印刷页码**：自动估算 `pdf_page - book_page` 偏移，避免把 PDF 页码当成书底页码（这是最常见的翻错页原因）。需要时也可手动 `--offset N`。
- **极简白底黑字版式**：答题单严格「题目 + 答案 + 出处」；考点目录严格「章 → 知识点 + 书底页码」，点线引导、页码右对齐。没有封面，没有装饰。

## 仓库结构

```text
openbook-exam-skill/
├── SKILL.md                      # Agent 工作流（5 步规则 + 脚本用法）
├── README.md
├── LICENSE                       # MIT
├── requirements.txt
├── examples/
│   ├── sample_answers.json       # 答题单输入示例
│   └── sample_index.json         # 考点目录输入示例
└── scripts/
    ├── extract_ppt.py            # 按页提取 PPTX 文本
    ├── extract_pdf.py            # 提取教材文本并校准书底页码
    └── render_pdf.py             # 渲染极简 A4 PDF
```

## 安装

### 1. 给 Agent 用（推荐）

把本仓库放到对应 Agent 的 skills 目录，或在配置里指向 `SKILL.md`：

| Agent | 建议位置 |
| --- | --- |
| Cursor | `.cursor/skills/openbook-exam-prep/SKILL.md` |
| Claude Code | `.claude/skills/openbook-exam-prep/SKILL.md` |
| Codex | 按 Codex skills 目录惯例放入 `SKILL.md` |
| Grok Bot 及其他兼容 Agent | 同样以 `SKILL.md` 作为技能入口 |

安装后，直接把教材或课件发给 Agent，并说明这是开卷考试备考即可。

### 2. 脚本依赖

```bash
pip install python-pptx weasyprint
```

教材提取还需要 [Poppler](https://poppler.freedesktop.org/)（`pdfinfo`、`pdftotext`、`pdftoppm`）：

```bash
# Debian / Ubuntu
sudo apt install poppler-utils

# macOS
brew install poppler
```

扫描版 OCR 按需安装其一：

```bash
pip install rapidocr-onnxruntime
# 或
sudo apt install tesseract-ocr tesseract-ocr-chi-sim   # Debian / Ubuntu
brew install tesseract tesseract-lang                  # macOS
```

渲染中文 PDF 时，脚本会按以下字体栈回退：`Noto Sans CJK SC` → `PingFang SC` → `Microsoft YaHei`。Linux 建议安装 `fonts-noto-cjk`。

## 脚本用法

```bash
# 提取课件（JSON，1 起算的页码；可标记案例 / 思考题页）
python3 scripts/extract_ppt.py slides.pptx -o slides.json --flag-questions

# 提取教材（JSONL：每页含 pdf_page、book_page、text）
python3 scripts/extract_pdf.py textbook.pdf -o textbook.jsonl
python3 scripts/extract_pdf.py textbook.pdf -o textbook.jsonl --offset 9   # 手动指定偏移

# 渲染答题单 / 考点目录
python3 scripts/render_pdf.py --mode answers -i examples/sample_answers.json -o /tmp/answers.pdf
python3 scripts/render_pdf.py --mode index   -i examples/sample_index.json   -o /tmp/index.pdf
```

更完整的参数说明见 `python3 scripts/<script>.py --help`，以及 `SKILL.md` 中的「Helper Scripts」一节。

## 使用示例

把课件或教材发给 Agent 之后，可以这样说：

> 「这是《组织行为学》教材和课件，下周开卷考试，帮我预测最可能出的大题，并标出在 PPT / 教材的哪一页。」

> 「按你预测的题目出一份答题单 PDF，只要题目 + 答案 + 出处，页码用书底印刷页码。」

> 「再给教材做一份开卷考点目录，每行只留知识点 + 书底页码，控制在几页以内。」

Agent 会先在对话里列出预测题，确认后再生成两份极简 PDF。若书底页码和 PDF 页码不一致，目录默认使用书底印刷页码。

## 设计原则

- **忠实原文**：不编造页码、公式、法条或教材中不存在的结论。
- **先结论，后依据**：答案第一句直接给结论，再跟 2–3 条理由。
- **页码只写一种**：默认书底印刷页码，避免同一行混排两种页码把人看晕。

## License

[MIT](LICENSE) © 2026 zhaomosheng2005
