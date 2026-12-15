# Trader Archives · 交易员推文自动归档站

把指定交易员的公开推文抓下来，去重、语义分区、分级、抽取核心观点，生成一套可检索的静态知识库。

全流程零第三方依赖，只用 Python 标准库；产物是纯静态文件，可直接扔 GitHub Pages。

## 快速开始

```bash
cd trader-archives
python run.py --clean          # 跑完整条流水线
python run.py --serve          # 起本地预览 http://127.0.0.1:8000
```

不配 API key 也能跑通全链路：采集层会读 `inbox/` 里已有的归档（当前两位作者共 3412 条），用来验证分析和构建是否正常。

## 四步流水线

| 步骤 | 命令 | 输入 → 输出 |
|---|---|---|
| 1 采集 | `python -m pipeline.collect` | `inbox/*.jsonl` → `data/<slug>/raw.json` |
| 2 分析 | `python -m pipeline.analyze` | `raw.json` → `archive.json` + 三份 CSV + RAG 索引 |
| 3 构建 | `python -m pipeline.build` | `archive.json` → `build/` 静态站 |
| 一键 | `python run.py` | 以上全部 |

## 接入真实数据

`config.json` 里 `collect.source` 当前是 **`twitterapi`**。采集层的行为是「有 key 就走 API，没有就回退本地文件」，所以不配 key 也能构建，只是内容不更新。

### 方式 A：twitterapi.io（当前默认）

```bash
export TWITTERAPI_IO_KEY=你的key       # Windows PowerShell: $env:TWITTERAPI_IO_KEY="..."
python -m pipeline.collect                  # 增量，碰到已归档的推就停
python -m pipeline.collect --author thankucrypto
python -m pipeline.collect --full           # 全量重抓（换账号或怀疑断档时才用）
```

首次拉取后会把结果缓存到 `inbox/<slug>.jsonl`，后续可离线重跑分析，不重复花钱。

### 方式 B：X 官方 API v2

```bash
export X_BEARER_TOKEN=你的token
python -m pipeline.collect --source xapi --author 你的slug
```

官方是**按返回资源数**计费，所以适配器默认 `max_results=100` 拉满页，并带 `exclude=retweets` 省掉转推的额外费用。官方对同一 UTC 日内重复读取同一条推文不重复计费。

### 成本对照

X 在 2025 年把 API 从订阅制改成按量计费，两者差了一个数量级，这也是当前选 twitterapi.io 的原因：

| | 单价 | 拉满 3393 条 | 每日增量（约 20 条） | 备注 |
|---|---|---|---|---|
| twitterapi.io | **$0.00015/条** | 约 $0.51 | 约 $0.003 | 按**返回**条数计费，单次最低 15 credits |
| X 官方 v2 | $0.005/条 | 约 $17 | 约 $0.10 | 贵 33 倍；上限 300 万 Post reads/月 |

按每日增量算，twitterapi.io 一年大约 $1，属于可以忽略的量级。真正的成本风险在**重复全量重抓** —— 这正是下面增量机制要解决的事。

### 方式 C：本地文件导入

把你的数据导出成 `inbox/<slug>.jsonl`，每行一条，只需这几个字段（其余可选）：

```json
{"id":"123","created_at":"2026-11-28T09:12:00Z","text":"推文正文","likes":120,"retweets":30,"replies":8,"quotes":4}
```

也支持 `.json`（数组，或 `{"tweets": [...]}`）和 `.csv`。

### 方式 D：浏览器登录态抓取（免费）

不需要 API key、不按条计费，用你自己的 X 账号登录态去抓。适合**只盯少数几个账号**的场景。

**一次性准备**

```bash
npm install ws                 # 只有一个依赖
node tools/xlogin.js           # 弹出浏览器窗口，人工登录一次
```

登录态存在 `.xprofile/` 目录里（已加入 `.gitignore`，**里面有 auth_token，等于账号密码，绝不要提交**）。之后每次抓取都复用这个 profile，X 自己刷新 cookie，不会因为手抄的字符串过期而失败。

**抓取**

```bash
node tools/browser_collect.js --handle thankUcrypto              # 默认目标 2000 条
node tools/browser_collect.js --handle thankUcrypto --target 500 # 只抓最近 500 条
node tools/xlogin.js --check                                     # 随时查登录态
python -m pipeline.collect --source browser                      # 或让流水线直接用这条路
```

抓到的原始文件是 `inbox/<slug>_browser.jsonl`，会自动归一化后合并进 `inbox/<slug>.jsonl`，和 API 路径共用同一套去重逻辑。实测 500 条目标抓到 482 条可用推文，耗时约 3 分钟。

**为什么这样设计（三个被实测否掉的方案）**

一开始想的是「拦截一次请求，复用它的参数在页面里 fetch 翻页」，但实测直接 403。原因有两个：

1. X 的时间线接口改名了。作者主页现在是 `UserOriginalsTimeline`，不是老的 `UserTweets`——按老名字匹配会一条都抓不到。
2. 即使名字对了，X 还有 `x-client-transaction-id` 头，由浏览器 JS 动态计算、**一次性有效**。复用同一个值重放请求会 403，不是限流而是拒绝。

再试「监听 `Network.responseReceived` 再 `getResponseBody`」，6 次里只有 1 次能拿到 body——X 的响应是流式的，`getResponseBody` 与缓冲区释放有竞争，大部分取到空串。

最终方案：

- **用 `Fetch` 域在 Response 阶段暂停**，完整取出 body 再放行。实测 6/6 全部拿到，因为暂停发生在缓冲区释放之前。
- **翻页交给浏览器自己**：滚动到底，页面自然发出下一个请求，transaction-id 由浏览器自己算。全程不构造任何请求，所以不存在「参数对不上」的问题。
- 响应体可能是 base64（200KB 以上的基本都是），用「是否以 `{` 开头」判断，不是猜长度。

代价是慢（每次滚动等 2-4 秒渲染），换来的是零成本且无维护负担。

**代价（必须知道）**

- **用的是你的账号**。翻页过猛会触发限流，反复触发可能被临时锁定
- **违反 X 服务条款**。个人归档风险可控，别拿这个做公开分发
- 选择器和 GraphQL 结构会变，坏了要修（这是免费方案的固有成本）
- 未登录时时间线**完全不加载**，脚本会明确报「未登录」并按 exit 3 退出，不会静默写空文件
- 如果某天突然抓不到东西，先看输出里有没有「全程没观察到时间线接口请求」。那说明 X 又改了接口名，改 `browser_collect.js` 里的正则即可（`UserTweets|UserOriginalsTimeline|UserMedia`）

如果这些代价对你不划算，用方式 A 一年约 $1。两条路可以并存：日常用 API，偶尔用浏览器把某个人的历史补全。

## 代理

本机访问 X 相关域名（`x.com` / `twitter.com` / `twitterapi.io` / `t.co`）必须走本地代理，配置在 `config.json`：

```json
"collect": {
  "proxy": "http://127.0.0.1:7890",
  "proxy_hosts": ["twitter.com", "x.com", "twitterapi.io", "t.co"]
}
```

采集层按**目标域名**决定是否代理，域名不在 `proxy_hosts` 里就直连 —— 这样只在必须绕的时候才绕，国内可直连的源不会白白多一跳。

### 一个必须知道的坑：环境变量会被改写成死代理

`export https_proxy=http://127.0.0.1:7890` 在本机的 shell 里**不可靠**：外层工具层会把 `HTTPS_PROXY` / `HTTP_PROXY` 覆盖成随机端口的地址（实测见过 `63774`、`62151`、`62583`），看起来像在走代理，实际上是连到一个没人监听的端口。

典型症状：

```
# 走环境变量：TCP 连上了，然后卡死
$ curl -sS https://api.x.com/2/
curl: (35) schannel: failed to receive handshake, SSL/TLS connection failed

# 显式指定 -x：一次就通
$ curl -x http://127.0.0.1:7890 -sS -o /dev/null -w "%{http_code} %{time_total}s\n" https://www.google.com
200 0.827s
```

所以本项目**不读环境变量里的代理**：

```python
# pipeline/collect.py
def _opener(url: str, cfg: dict):
    proxy = _proxy_for(url, cfg)          # 从 config.json 读，不看 env
    handler = (urllib.request.ProxyHandler({"http": proxy, "https": proxy})
               if proxy else urllib.request.ProxyHandler({}))   # 空 dict = 强制直连
    return urllib.request.build_opener(handler)
```

`ProxyHandler({})` 是必须的。不给 handler 时 urllib 会自动读 `HTTPS_PROXY`，于是本可直连的请求反而被塞进死代理。

排除代理配置后，直连失败的形态是 TCP 能建立但 TLS 被 reset —— `Connecting to 104.21.26.244:443` 之后 `Recv failure: Connection was reset`。这是 SNI 层阻断，不是网络不通，换代理即可。

判断「代理通了没有」有个便宜的办法：请求 `https://api.x.com/2/`，返回 **404 就是好消息** —— 说明 TLS 握手成功、请求到达了 Twitter 的服务器，只是根路径没有 GET 路由。

CI 上反而要把代理关掉：

```yaml
env:
  COLLECT_PROXY: ""     # runner 在海外，不需要代理
```

`COLLECT_PROXY` 环境变量优先级高于 `config.json`，只为这一种场景存在 —— 不必为了 CI 去改配置文件再改回来。

## 增量同步

日常抓取是**增量**的：翻页时碰到已归档的推文 id 就停。这既省时间也省钱（按返回条数计费），通常翻 1-2 页就完事。

```
data/<slug>/sync-state.json    {"user_id": "...", "last_sync": "...", "count": 3393}
```

单独放一个文件而不是塞进 `inbox/`，是因为 `inbox/` 是数据、这个是同步元信息 —— 回滚数据时不该连带把游标弄乱。缓存 `user_id` 还能省掉每次用 `userName` 解析的开销，账号改名也不受影响。

### 合并策略

`inbox/<slug>.jsonl` 是**合并写入**，不是覆盖：

- 以 `id` 为键，新推插入、旧推保留，按时间倒序落盘
- 已经存在的记录只更新非空字段，互动量（阅读数会涨）能被刷新
- **`upstream` 字段永远不覆盖**。这个字段是分析层/数据集给的人工分类（如 `06_mindset_and_copytrading`），重抓推文时拿不到，一旦被空值覆盖，整个板块分类会整片丢失
- 0 条返回时不清空文件
- 临时文件 + `Path.replace()` 原子写入，中途失败不会留下半个文件

`raw.json` 每次从合并后的 `inbox` 重建全量，不直接写本次新抓的条目。否则增量模式下分析层拿到的语料会突然从 3393 条缩到个位数。

这套逻辑有 9 个回归测试，CI 里会跑：

```bash
python tools/test_collect.py
```

其中最关键的一条是「已有 100 条、只来 3 条新推，合并后必须是 103 条」—— 最初的实现用 `"w"` 模式覆盖，这里会变成 3 条，也就是每次抓取都把历史冲掉。

## 配置

全部在 `config.json`：

- **`authors`** —— 要收录的作者，`slug` 决定目录名，`handle` 用于生成原文链接
- **`sections`** —— 板块分类体系。每个板块给一组 `keywords`，命中即归入该板块
- **`grading`** —— 分级参数。分数 = 互动分位 ×45 + 内容厚度 ×30 + 主题聚焦 ×25
- **`collect`** —— 抓取来源、分页上限、最短字数过滤、代理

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
    ├── system.html         交易系统长文（有 content/systems/<slug>.md 才产出）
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

## 左侧栏与巨鳄名册

宽屏（≥1024px）下的导航全部集中在左侧固定栏里，由 `build.py` 的 `_rail()` 生成，经 `shell()` 注入——首页、检索页、作者页、人物志、系统文五个渲染入口共用一个外壳，所以导航只在这里写一遍。

结构是两级：

```
01  全部巨鳄        12        ← 回总站
    ├ allincrypto 熬鹰资本  3,060
    ├ 憨巴龙王              1,842
    └ …（12 位，限高滚动）
02  跨作者检索
03  llms.txt
♥   请作者喝杯咖啡            ← 二维码
```

要点：

- **名册是「全部巨鳄」的下级，不是另起一项**。读者在任何一页都能横向换人看，不必先回首页再点一次。
- **当前页面对应的巨鳄高亮**（金色竖条 + `aria-current="page"`），并且会被自动滚进可视区——短屏下名册只显示得下 4~8 行，排位靠后的作者否则看不到自己的高亮。
- **限高滚动而不是折叠**。折叠要多点一次才能选人，与「直接在侧栏选人」的目的相反；高度由 flex 分配（见「注意」一节），不写死像素。
- **窄屏（<1024px）侧栏整体收起**，导航退化为顶栏，捐助回落页脚 `<details>`。同一屏不会出现两个二维码。

`node tools/verify_rail.js` 覆盖 20 项：名册位置与 DOM 顺序、唯一高亮、人物志/系统文的高亮继承、首页与检索页无高亮、限高滚动、二维码仍在首屏、长名字不换行、点击真的换人、窄屏收起。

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

每位作者可以配两份长文，用途不同，入口并排摆放：

| 长文 | 回答的问题 | 原文 | 产出 |
|---|---|---|---|
| 人物志 | 他是谁：故事 / 性格 / 经历 | `content/profiles/<slug>.md` | `build/<slug>/profile.html` |
| 交易系统 | 他实际怎么下单：市场 / 优势 / 入场 / 仓位 / 出场 / 资金 / 失效条件 | `content/systems/<slug>.md` | `build/<slug>/system.html` |

两者共用同一套加载与渲染（`pipeline/profile.py` 里的 `Kind` 描述差异点），在三处挂入口：首页作者卡底部、作者页顶部按钮行、`llms.txt`。两份长文的页脚还互相跳转——读者从「人物志」进来时，不该错过「交易系统」。

写作纪律：交易系统长文里每一条规则都必须能在归档里找到原话，且原文里没有说的部分不许替他补全。`content/systems/` 下三篇都设了「矛盾与不可自证之处」一节，把自述前后不一致的地方列出来，不做调和。

设计取舍：

- **用 Markdown 而不是直接写 HTML**。这类文字以后大概率要改（改数字、补一段、删掉不准确的说法），Markdown 改起来不用碰模板，GitHub 上还能直接看 diff。
- **渲染器自己写**（`pipeline/md.py`，约 130 行）。为了一个静态站装一个 markdown 依赖不值得，而且第三方库的输出会带一堆用不上的标签属性。转换前先整体转义 HTML，产出的标签只可能来自渲染器本身，文章里写什么都不会注入脚本。
- **缺文章不影响构建**。没有 md 就不产出对应页面，入口也不显示——新增作者可以先上数据，文章慢慢补。
- **引文必须可溯源**。八篇长文里每个数字和原话都标了日期，读者能按日期回作者页检索原文。凡证据不足的地方直接写「证据不足」，不做补全。
- **英文作者用原文做块引用，译文放正文**。`aleabitoreddit` 以英文发帖，第一版把中文译文写进 `>` 块引用，校验立刻炸出 46 处未匹配——块引用的定义就是逐字来自归档，译文再准也不是原文。现在的体例是：块引用保留英文原话，紧跟一行「（译文：……日期，♥N）」。这样读者既能看到原话，也能核对日期。
- **表格要能渲染**。渲染器最初只支持段落/标题/引用/列表，人物志里的经历表因此被当成普通段落吐在页面上（`| 阶段 | 时间 |...` 原样显示）。现已补上管道表格，容器 `.tbl` 负责窄屏横向滚动——5 列表格直接压扁会把每列挤成一列字。
- **作者数不要写死在断言里**。`verify_profile.js` 原来断言「首页 6 个长文入口」「3 张卡都有交易系统」，第 4 位作者进来后立刻误报。现在从 `.author-card` 实际数量推导，加作者不用改校验。
- **卡片跨行也要等高**。`.author-grid` 加 `grid-auto-rows: 1fr`。默认每个隐式行按自身内容定高，作者数为偶数时第二行（多一句交易系统摘要）会比第一行高 69px，看起来像排版坏了。
- **侧栏用弹性分配，不写死名册高度**。名册第一次实现是 `max-height:344px`，在 900px 高的视口下总和 1003px，把 332px 的捐助卡整块推出屏幕——而「捐助必须一眼看见」正是上一轮把它从页脚搬进侧栏的全部理由。改成 `.rail-in{height:100%}` + `.railauth{flex:1 1 auto}` 后，名册吸收剩余高度、短屏自动收缩并滚动，1440×900 / 1280×800 下捐助卡都完整落在首屏。**原则：固定开销（品牌标、栏底）`flex:none`，可伸缩内容（名册）`flex:1 1 auto`，冲突时让可选项让步。**
- **当前项高亮要自己滚进可视区**。名册限高后只显示得下 4~8 行，排在第 9 位之后的作者进页面时高亮落在滚动区外，侧栏看着像「没标出我在哪」。`_rail()` 输出一小段内联脚本，把 `.railauth a.cur` 居中滚入（`scrollIntoView` 在这里不合适，它会连带滚动整个侧栏）。

CI 会对每篇 md 检查是否真的产出了对应页面，并 grep 页面里有没有残留的 `**`（渲染漏转义的症状）。

长文的引文校验有三轨，缺一轨都会漏：

```bash
python tools/verify_profile_quotes.py --kind all   # ① 块引用逐字 + ② 日期♥配对
python tools/verify_profile_inline.py --kind all   # ③ 正文内嵌引号
node   tools/verify_system_page.js                 # 页面链路、表格渲染、互跳
```

第三轨最关键也最容易被忽略：写作时最常犯的错是把原文拆碎重拼再套一对引号放进正文句子里，这种既不是块引用也没有日期，前两轨都抓不到。约定是**半角双引号只用于逐字原话**，转述与自造概念一律用中文引号——否则校验会被大量假阴性稀释。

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
| `thankucrypto/system.html` | 1 | 16 KB | — |
| `aleabitoreddit/index.html` | 1 | 61 KB | — |
| `aleabitoreddit/profile.html` | 1 | 22 KB | — |
| `aleabitoreddit/system.html` | 1 | 17 KB | — |
| `search.html` | 1 | 10 KB | 444 ms |
| `search.html?q=止损` | 2 | 10 KB + 索引 | 880 ms |

对比优化前：作者页 5 个请求 / 首屏约 17 s。

## SEO

**不懂 SEO 也能用**：一条命令跑完体检 + 构建 + 30 项校验。

```bash
python tools/seo_all.py           # 体检 → 构建 → 校验
python tools/seo_all.py --push    # 全部通过后顺便推 IndexNow
python tools/seo_all.py --skip-build   # 只看现有产物
```

它会在最后告诉你还剩哪两件人工才能做的事（Search Console 提交、外链）。

`pipeline/seo.py` 是唯一的 SEO 出口：canonical、OG、JSON-LD、sitemap、robots、RSS 全部由它从 `(config, 页面类型, 实体)` 推导，四个渲染入口只传参不拼字符串。散在各处各写一遍的话，改一次站名就会有三处对不上，搜索引擎会把它们当成不同站点各自稀释权重。

| 产出 | 说明 |
|---|---|
| `canonical` | 绝对 URL。相对 canonical 在 `/trader-archives/` 这种子路径部署下会解析错，等于自造重复内容 |
| `og:*` / `twitter:*` | 分享卡片。`og:image` 指向 `assets/og-cover.png`（1200×630），缺图时卡片退化成纯文字 |
| JSON-LD | 首页 `WebSite`+`Organization`+`CollectionPage`、作者页 `ProfilePage`+`Person`、长文 `Article`、全站 `BreadcrumbList` |
| `sitemap.xml` | 37 条（首页+12 作者页+24 长文页）。检索页刻意不收录 |
| `feed.xml` | RSS 2.0，24 篇长文按时间倒序。自动发现通道，聚合器与 AI 管道会定期来拉 |
| `robots.txt` | 允许抓取，显式放行 GPTBot/ClaudeBot/PerplexityBot；屏蔽 CSV 与索引 JSON |
| `<meta name="keywords">` | 按作者名与高频主题生成，覆盖读者真正会搜的长尾词 |

几个容易踩但致命的点，代码里都有注释：

- **JSON-LD 缺 `@context` 会被整段丢弃**。页面看着有结构化数据，Google 一行都不认。
- **noindex 页不能进 sitemap**。检索页是参数组合命中的薄页面，标了 `noindex,follow`，同时从 sitemap 剔除；否则 Search Console 报「Submitted URL marked noindex」。
- **`Article.publisher` 只能是 `Organization` 或 `Person`**。塞一个 `WebSite` 进去会被判类型无效，连带整条 Article 的富媒体展示资格作废。而 `publisher` 用 `@id` 引用 `Organization` 时，那个节点必须**在同一页**出现，否则是悬空引用。
- **`Article` 缺 `datePublished` / `image` 就拿不到图文并排的展示位**。日期要用材料本身的时效（作者最后一条推文），不是构建时间——用构建时间等于每次重建都谎报「刚刚更新」。
- **RSS 的 `pubDate` 必须是 RFC 822**（`Wed, 09 Dec 2026 00:00:00 +0000`）。写成 ISO 会被一部分聚合器当成无效日期，整条丢弃。
- **`Person.sameAs` 指向外部主页**（X 账号），搜索引擎才能确认「这页讲的是那个真实存在的人」，否则实体识别糊成一团。

改站名只需改 `config.json` 的 `site.title`，全站 title / OG / JSON-LD / sitemap / robots / feed 会一起跟上。

OG 卡片用无头 Chrome 渲染（`python -m pipeline.og_image`），需要 Chrome 已在 9333 端口开着。产物入库，CI 不现场渲染。

### 标题的两个坑

- **首页 `<title>` 必须有关键词**，不能只写站名。「鳄池 CROCPIT」10 个字、零关键词，而首页是全站权重最高的页面，用户搜的是「交易员推文」「交易系统拆解」，不会搜一个刚上线、零搜索量的新站名。所以 `config.json` 里有 `title_seo`，首页用它；侧栏和页头仍显示纯品牌名。
- **`<title>` 与 `og:title` 刻意不同**。`<title>` 要短（作者页/长文页本身已 30~40 字，再追加站名会超过 SERP 约 40 字的宽度，被截成「…」把关键词切掉）；`og:title` 空间宽裕才带站名。别「顺手统一」这两者 —— 试过一次，14 个页面标题顶到 41~49 字，`verify_seo` 立刻全红。
- **站名判断用 `in` 而不是 `endswith`**。首页标题形如「鳄池 CROCPIT｜…」，站名在开头，用 `endswith` 会判定「不含站名」而再追加一次，分享卡片上出现「… · 鳄池 CROCPIT · 鳄池 CROCPIT」。

### 主动提交：IndexNow

`canonical` / `sitemap` / `robots` 全都对，不等于会被收录 —— 这些只是**声明**，发现是排期行为。本站上线后相当一段时间用 `site:` 查 Google 和 Bing 都是零结果，就是这个原因。

`<key>.txt` 由构建产出到站点根目录（key 在 `config.json` 的 `site.indexnow_key`），deploy 阶段部署完成后再 POST 一批 URL 到 `api.indexnow.org`：**IndexNow 是即时通道**，推完几分钟内就抓，不用等自然爬取排期两个月。

```bash
python tools/indexnow_push.py --dry-run   # 看请求体
INDEXNOW_PROXY=http://127.0.0.1:7890 python tools/indexnow_push.py
```

返回码：`200` 全部接收、`202` 收下但密钥待校验（说明密钥文件还没上线，等部署完再推）、`403` 密钥校验失败。

**Google 不支持 IndexNow**，那份必须去 [Search Console](https://search.google.com/search-console) 手动提交 sitemap，两件事不能混为一谈。当前覆盖的是 Bing / Yandex / Seznam / Naver。

`tools/indexnow_push.py` 的代理从 `INDEXNOW_PROXY` 环境变量读、默认关闭：本机要走代理，GitHub runner 在境外直连即可。写死成 `127.0.0.1:7890` 会让 CI 那一步连接被拒，而它是 `continue-on-error`，会静默失败没人发现。

## 部署到 GitHub Pages

1. 建仓库并推上去
2. Settings → Pages → Source 选 **GitHub Actions**
3. 需要定时抓取就在 Settings → Secrets 加 `TWITTERAPI_IO_KEY`

`.github/workflows/deploy.yml` 已配好：push 触发、每天 09:17 UTC 定时重建、无 key 时自动回退到本地文件。CI 里会跑采集回归测试、产物完整性检查、人物志渲染检查，以及首屏请求数的门禁（页面里残留 `assets/` 引用会直接判失败）。

> 没有 key 也能部署，只是内容不会自动更新。runner 在海外，`COLLECT_PROXY` 已显式置空。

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
node tools/verify_redesign.js              # 改版：侧栏几何/渐变渲染/跑马灯/二维码可见性
node tools/verify_rail.js                  # 侧栏巨鳄名册：位置/高亮/限高/换人跳转
node tools/verify_donate.js                # 捐助：宽屏在侧栏、窄屏回页脚、扫码可用
python tools/seo_all.py                  # SEO 一键：体检+构建+30 项校验（推荐）
node tools/verify_seo.js                   # SEO：canonical/JSON-LD@context/sitemap 全可达
python tools/indexnow_push.py              # 推 IndexNow（Bing/Yandex 即时抓取）
node tools/audit_mood.js                   # 氛围量盒：分区亮度与金色占比
node tools/ascii_shot.js <png> [cols]      # 截图转 ASCII，无 GUI 时看版面
node tools/verify_profile.js               # 人物志链路：入口→页面→返回
node tools/verify_system_page.js           # 交易系统长文：入口并排→页面→互跳
node tools/audit_layout.js                 # 量盒模型：裁切/越界/塌陷/行高
node tools/shoot.js                        # 截图到 /tmp/shots，配合人工核对
python tools/test_collect.py               # 采集层回归：增量合并/去重/原子写/代理判定
node tools/test_browser_collect.js         # 浏览器采集解析层：挖推文/取游标/字段映射
python tools/check_normalize.py            # 两种 API 的字段映射
```

`verify_*.js` 需要 `npm install ws`。

`test_collect.py` 是零依赖的 `unittest`，CI 也会跑。它覆盖的每一条都对应真实踩过的坑，改采集层之前先跑一遍。

## 注意

- 抓取和再分发他人内容涉及版权与平台条款，公开发布前请自行确认合规
- 站内所有内容版权归原作者，站点仅作个人研究归档
- 分级是启发式规则，不是质量判断，只用于排序辅助
