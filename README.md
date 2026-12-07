# Trader Archives · 交易员推文自动归档站

把指定交易员的公开推文抓下来，去重、语义分区、分级、抽取核心观点，生成一套可检索的静态知识库。

全流程零第三方依赖，只用 Python 标准库；产物是纯静态文件，可直接扔 GitHub Pages。

## 快速开始

```bash
cd trader-archives
python run.py --clean          # 跑完整条流水线
python run.py --serve          # 起本地预览 http://127.0.0.1:8000
```

首次运行读取 `inbox/` 里的示例数据（3 位虚构作者、50 条推文），用来验证链路是否通。

## 四步流水线

| 步骤 | 命令 | 输入 → 输出 |
|---|---|---|
| 1 采集 | `python -m pipeline.collect` | `inbox/*.jsonl` → `data/<slug>/raw.json` |
| 2 分析 | `python -m pipeline.analyze` | `raw.json` → `archive.json` + 三份 CSV + RAG 索引 |
| 3 构建 | `python -m pipeline.build` | `archive.json` → `build/` 静态站 |
| 一键 | `python run.py` | 以上全部 |

## 接入真实数据

### 方式 A：第三方抓取 API（最省事）

```bash
export TWITTERAPI_IO_KEY=你的key       # Windows PowerShell: $env:TWITTERAPI_IO_KEY="..."
python -m pipeline.collect --source twitterapi --author 你的slug
```

首次拉取后会把结果缓存到 `inbox/<slug>.jsonl`，后续可离线重跑分析，不重复花钱。

### 方式 B：X 官方 API v2

```bash
export X_BEARER_TOKEN=你的token
python -m pipeline.collect --source xapi --author 你的slug
```

官方是**按返回资源数**计费（$0.005/条），所以适配器默认 `max_results=100` 拉满页，
并带 `exclude=retweets` 省掉转推的额外费用。官方对同一 UTC 日内重复读取同一条推文不重复计费。

### 方式 C：本地文件导入

把你的数据导出成 `inbox/<slug>.jsonl`，每行一条，只需这几个字段（其余可选）：

```json
{"id":"123","created_at":"2026-11-28T09:12:00Z","text":"推文正文","likes":120,"retweets":30,"replies":8,"quotes":4}
```

也支持 `.json`（数组，或 `{"tweets": [...]}`）和 `.csv`。

## 配置

全部在 `config.json`：

- **`authors`** —— 要收录的作者，`slug` 决定目录名，`handle` 用于生成原文链接
- **`sections`** —— 板块分类体系。每个板块给一组 `keywords`，命中即归入该板块
- **`grading`** —— 分级参数。分数 = 互动分位 ×45 + 内容厚度 ×30 + 主题聚焦 ×25
- **`collect`** —— 抓取来源、分页上限、最短字数过滤

### 分级会自动校准

互动量用**作者自身语料内的分位**换算，不用绝对值。所以一个大号和一个新号跑同一套阈值都能分出层次，不用为每个账号手调。再叠加配额硬约束（S 最多 15%、A 最多 35%），保证 S 级是真稀有的。

### 改分类体系

`config.json` 的 `sections` 里加减板块、调整关键词即可，改完重跑 `analyze` + `build`，不用改代码。关键词打分按词长加权，长词（`资金费率`）比短词（`仓位`）权重高，避免宽泛词霸榜。

## 产物结构

```
build/
├── index.html              总站：统计头部 + 作者卡 + 板块总览 + 检索入口
├── search.html             跨作者检索：首屏 20 条预渲染，不预载全量索引
├── search-index.json       跨作者检索索引（用户真正搜索时才下载）
├── llms.txt                站点总索引，供 AI Agent 直取
├── DATASET_MANIFEST.json   全站数据湖清单
├── build-report.json       每次构建的统计快照
└── <slug>/
    ├── index.html          作者站：观点模型 + 分类归档（首屏数据全内联）
    ├── profile.html        人物志长文（有 content/profiles/<slug>.md 才产出）
    ├── list-index.json     元数据索引（已内联进 index.html，仅作兜底）
    ├── ex/<n>.json         摘要分块，翻页取后续块
    ├── search-text.json    检索正文，首次输入关键词才拉
    ├── data/*.json         全文分片，按板块切，展开时才拉
    ├── llms.txt            该作者的 AI 取数入口（字段、板块、核心观点）
    ├── DATASET_MANIFEST.json
    ├── <slug>_tweets.csv   全量归档
    ├── <slug>_featured.csv S/A 级精选
    └── <slug>_mental_models.csv 核心观点
```

没有 `assets/` 目录：样式与脚本都内联进各自的 HTML，全站首屏统一 1 个请求。

`data/<slug>/` 下另有全量 CSV 和 `ai_rag_index.json`，可另作 AI 检索语料。

## 给 AI Agent 用

每个作者目录都有 `llms.txt`，遵循 llmstxt.org 约定 —— 模型抓取时不用解析 HTML 就知道有哪些文件、字段含义、板块划分和核心观点。总站根目录也有一份，列出全部作者。

接 Claude / Cursor / 任何支持 llms.txt 的工具时，直接指向：

```
https://你的域名/llms.txt
https://你的域名/<slug>/llms.txt
```

## 跨作者检索

总站的检索框会把查询带到 `search.html`，在一次搜索里命中全部作者的推文，结果按分级排序，可按作者和等级叠加筛选。也支持直接带参数访问：

```
search.html?q=资金费率
```

索引只存摘要和检索用小写文本，不含全文。索引在根目录生成一份合并版 `search-index.json`（所有作者合在一起），`search.html` 直接拉它，作者名冗余进每条记录，前端不用回查。

## 首页统计头部

首页顶部是一块聚合看板，数据全部来自 `archive.json`，不额外读文件：

- **主数字** —— 全站归档条数（带千分位，`2,880` 比 `2.9K` 更能看出规模）
- **时间跨度** —— 全部作者里最早与最晚的推文日期
- **KPI 行** —— 收录作者 / S 级精选 / 核心观点 / 主题板块 / 已归档字数
- **分级构成** —— S/A/B/C 堆叠条 + 图例（条数与占比）。用堆叠而不是柱状，因为四项之和就是总量，堆叠能同时读出占比和绝对值
- **逐年归档量** —— 柱状图，只画有数据的年份

聚合逻辑集中在 `build.py` 的 `site_totals()`，`llms.txt` 也复用同一份口径，避免两处各算一遍算出不同的数。

一个容易踩的坑：年份柱直接给 flex 子项写百分比高度会被 `flex-shrink` 压扁，导致 1637 条和 729 条的柱高比例失真（实测跑成 50:33 而不是 100:45）。所以柱子在独立的 `.ytrack` 轨道里定位，`tools/audit_layout.js` 会量实际像素高来防回归。

## 人物志（作者长文）

每位作者可以配一篇长文画像，覆盖**故事 / 性格 / 经历 / 交易策略**四块。原文是 Markdown，放在：

```
content/profiles/<slug>.md
```

构建时自动渲染成 `build/<slug>/profile.html`，并在三处挂入口：首页作者卡底部、作者页顶部按钮、`llms.txt`。

设计取舍：

- **用 Markdown 而不是直接写 HTML**。这类文字以后大概率要改（改数字、补一段、删掉不准确的说法），Markdown 改起来不用碰模板，GitHub 上还能直接看 diff。
- **渲染器自己写**（`pipeline/md.py`，约 130 行）。为了一个静态站装一个 markdown 依赖不值得，而且第三方库的输出会带一堆用不上的标签属性。转换前先整体转义 HTML，产出的标签只可能来自渲染器本身，文章里写什么都不会注入脚本。
- **缺文章不影响构建**。没有 md 就不产出 `profile.html`，入口也不显示——新增作者可以先上数据，文章慢慢补。
- **引文必须可溯源**。两篇现有文章里每个数字和原话都标了日期，读者能按日期回作者页检索原文。`content/profiles/*.md` 里凡证据不足的地方直接写"证据不足"，不做补全。

CI 会对每篇 md 检查是否真的产出了对应页面，并 grep 页面里有没有残留的 `**`（渲染漏转义的症状）。

## 体积与请求数优化

参考站把推文全文内联进 HTML，单页能到 800 KB。这里按「首屏 / 翻页 / 展开 / 检索」四层切分，实测 2861 条真实数据：

| 文件 | 原始 | gzip | 何时加载 |
|---|---|---|---|
| `thankucrypto/index.html` | 226 KB | **89 KB** | 首屏（唯一的首屏请求） |
| `list-index.json` | 150 KB | 58 KB | 不再需要，仅作内联失败兜底 |
| `ex/<n>.json` | 每块 ~42 KB | ~18 KB | 翻页取后续块（第 0 块已内联） |
| `search-text.json` | 1020 KB | 456 KB | 用户首次输入关键词时 |
| `data/*.json`（分片） | 每片 ≤88 KB | ~40 KB | 点「展开全文」时按板块拉 |
| `search-index.json` | 1944 KB | ~560 KB | 只有跨作者检索页加载 |

关键取舍：

- **首屏合并成一个请求**。这是个反直觉但实测有效的决定。从国内直连 GitHub Pages 采样同一个 150 KB 文件，5 次耗时分别是 1.95s / 2.4s / 2.6s / 3.1s / **45.0s** —— 中位数 2.6s，但长尾能到 45s，抖动来自整条链路而不只是握手。这种情况下，串行 4 次往返（HTML → CSS/JS → `list-index.json` → `ex/0.json`）等于抽四次签，每次都有概率撞上慢连接。合并后 gzip 从 87.3 KB 变成 88.8 KB（只多 1.5 KB，合并后共享字典效率略降），但往返次数从 4 降到 1。用 CDP 实测确认首屏网络请求数为 **1**。
- **摘要索引里不放检索正文**。首版把正文前 300 字塞进列表索引，单条 232 字节，`list-index.json` 1.7 MB；拆出去后降到 150 KB。检索正文只在用户真正要搜时才下载。
- **元数据列式存储**。字段名只写一次，`rows` 是纯值数组，前端按下标取值；`list-index.json` 从 758 KB 降到 150 KB。
- **板块用数字下标**。`up:06_mindset_and_copytrading` 这种长 key 每条重复一次要 30 字节，换成 `s: 1` + 一份 labels 数组，省 50 KB。
- **日期压成 `20250612`**，省 2 字节/条，前端再格式化。
- **检索正文保留 300 字前缀**。试过降到 150 字（省一半），但关键词「资金费率」的命中数从 14 掉到 13，相关度断言也从 12/12 掉到 1/12 —— 因为关键词常出现在后半段。已回退，代价是 `search-text.json` 大一倍，但它只在用户真正搜索时才下载。
- **全文按板块分片**，单片目标 90 KB，展开时只拉命中那一片并缓存。

结果：全站每个页面首屏都是 **1 个请求**。线上实测（国内直连 GitHub Pages）：

| 页面 | 首屏请求数 | gzip | 首屏渲染耗时 |
|---|---|---|---|
| `index.html` | 1 | 6 KB | 562 ms |
| `thankucrypto/index.html` | 1 | 89 KB | 430 ms |
| `thankucrypto/profile.html` | 1 | 13 KB | — |
| `dotyyds1234/profile.html` | 1 | 10 KB | — |
| `search.html` | 1 | 10 KB | 444 ms |
| `search.html?q=止损` | 2 | 10 KB + 索引 | 880 ms |

对比优化前：作者页 5 个请求 / 首屏约 17 s。

## 部署到 GitHub Pages

1. 建仓库并推上去
2. Settings → Pages → Source 选 **GitHub Actions**
3. 需要定时抓取就在 Settings → Secrets 加 `TWITTERAPI_IO_KEY`

`.github/workflows/deploy.yml` 已配好：push 触发、每天定时重建、无 key 时自动回退到本地文件。

> 没有 key 也能部署，只是内容不会自动更新。

## 自检工具

```bash
# 起 headless Chrome 用于自动化验证
"C:/Program Files/Google/Chrome/Application/chrome.exe" --headless=new \
  --remote-debugging-port=9333 --user-data-dir=/tmp/cdp about:blank &

python run.py --serve --port 8777          # 另开一个终端
python -m http.server 8788 --directory build &
node tools/verify_ui.js                    # 作者站：筛选/检索/展开/分页
node tools/verify_search.js                # 总站：跨作者检索
node tools/verify_layout.js                # 溢出/重叠/亮暗主题
node tools/verify_profile.js               # 人物志链路：入口→页面→返回
node tools/audit_layout.js                 # 量盒模型：裁切/越界/塌陷/行高
node tools/shoot.js                        # 截图到 /tmp/shots，配合人工核对
python tools/check_normalize.py            # 两种 API 的字段映射
```

`verify_*.js` 需要 `npm install ws`。

## 注意

- 抓取和再分发他人内容涉及版权与平台条款，公开发布前请自行确认合规
- 站内所有内容版权归原作者，站点仅作个人研究归档
- 分级是启发式规则，不是质量判断，只用于排序辅助
