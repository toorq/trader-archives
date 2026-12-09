# 白毛股神交易系统拆解：把 AI 产业链当一张待找缺口的产能表

> 本文基于 @aleabitoreddit 自 2025 年 11 月至 2026 年 12 月的 **1,688 条**公开原创推文整理。原文以英文为主，块引用保留英文原话，中文译文为本文所加。每条规则后的推文 ID 可在本站归档中逐条复核，`verify_systems.py` 会校验每个 ID 确实属于本人。
>

**先给结论。** 他的系统不是一套交易规则，而是一套**信息发现流程**：先锁定正在形成的产业瓶颈，然后沿供应链去找那个「只有两三家能做、且市场还没算过产能」的环节，用方向性做多持有到营收拐点兑现。整套系统里没有止损价位、没有仓位上限、没有杠杆倍数——**它的风险控制完全建立在「基本面没变就不算错」这一个主观判断上。**

这也是它的致命处：2026 年 7 月他单月回撤 49.4%，同时年内收益仍有 3,612%。

---

## 一、市场：他只做一类东西

### 1.1 AI 基础设施建设周期里的上游供应环节

他的狩猎范围窄得惊人。归档里 741 条推文落在「产业链与标的研究」这一块，占本人推文的 44%。他不做宏观对冲、不做加密、不做外汇，偶尔提到加密也只是顺带。

> From substrates, lasers, actuators, memory, power to some of the most niche parts of upstream supply chains.

（译文：从衬底、激光器、执行器、存储、电力，到上游供应链里最冷门的一些部件。2026-08-11，♥2,983）

### 1.2 他不追最下游的热门股

这一点是他和大多数 AI 概念投资者的根本区别。他不买英伟达，他买英伟达必须向其采购的那家公司。

> After looking at TPU BOM to Maia BOM, it looks like future ASICs + GPUs + hyperscaler deployments are heavily reliant on photonics.

（译文：在研究了 TPU 的物料清单到 Maia 的物料清单之后，看起来未来的 ASIC、GPU 和超大规模厂商部署都高度依赖光子学。2025-12-26，♥4,014）

**「BOM」是他整个方法的入口。** 他读的是物料清单，不是财报，也不是 K 线。

---

## 二、优势来源：他能比市场早看到采购行为

### 2.1 优势不是预测能力，是观察位置

他自己对优势的解释很清楚：英伟达的采购行为是公开的，但市场只读财报不读采购。

> I feel like AI investing is simpler than what people expect. Because $NVDA + Jensen literally tells everyone what's coming. But somehow. Almost every. single. time. Markets dismiss it until it actually happens?

（译文：我觉得 AI 投资比人们想的简单。因为 $NVDA 和黄仁勋基本上直接告诉每个人接下来会发生什么。但不知怎的，几乎每一次，市场都要等到事情真的发生了才认。2026-08-16，♥6,510）

> I think I'm putting my money on Jensen/Nvidia as the leading indicator.

（译文：我想我把钱押在黄仁勋／英伟达作为领先指标上。2026-08-16，♥6,510）

**这条优势的本质是时间差，而不是信息优势。** 采购行为公开、产能锁定公开、LTAs 公开——但市场要等两年后营收体现才认。他赚的是这两年。

### 2.2 优势需要技术背景

他不止一次把研究质量归因于技术背景，同时拒绝把这当权威：

> Quality of research is "high" because I have a technical background. And I genuinely do this as a hobby researching supply chain ideas.

（译文：研究的「高质量」是因为我有技术背景。而且我确实是把这个当爱好来做，研究供应链的想法。2026-06-09，♥4,575）

> It's the same reason I don't cite my background in RISC-V to publishing papers in AI Labs when I post a thesis: They're based on the core idea. Not authority.

（译文：和我发论点时不引用自己在 RISC-V 的背景、不发 AI 实验室论文是同一个道理：它们是基于核心想法，而不是权威。2026-03-28，♥411）

**这里有一个他自己没解决的张力：他用技术背景解释研究质量，又说读者不该看背景只看想法。但一个没有技术背景的读者，无法判断他对 InP 衬底工艺层级的判断是否正确。**

---

## 三、入场：三条可复现的筛选动作

### 3.1 动作一：找「少数玩家 + 卡住全链」

他给的最完整的入场论证是 InP 衬底那条。逻辑链是这样的：

> If either $AXTI or $SMTOY stop supplying materials, the entire future AI buidlout gets crippled. It's even crazier that a $700m company could become the the center of it all.

（译文：如果 $AXTI 或 $SMTOY 任一家停止供应材料，整个未来的 AI 建设都会被废掉。更疯狂的是，一家 7 亿美元的公司可能成为这一切的中心。2025-12-26，♥4,014）

判据是三个条件同时成立：**玩家极少（两家占 60-70%+）、下游无法替代（所有光模块都要用）、上游公司本身极小（7 亿美元市值 vs 下游万亿级需求）。** 第三个条件是他最看重的——小市值公司卡住大产业链，才可能出现数量级的价格重估。

### 3.2 动作二：从生活观察倒推产业关系

树莓派那个案例是这条动作的完整演示。他不是从报告里看到机会，是从朋友买东西发现的：

> 1. Nobody really thought of Raspberry Pis for AI growth. Mainly people bought one or two just for class + education + hobbyist.
> 2. After OpenClaw, just noticed all my friends and people just buying Apple Mac Minis / RPIs for AI applications.

（译文：1. 没人真的认为树莓派和 AI 增长有关。大多数人只是买一两个用于上课、教育、业余爱好。2. OpenClaw 之后，我注意到我所有朋友和身边的人都在买 Mac Mini / 树莓派来跑 AI 应用。2026-06-07，♥3,101）

然后他做了两次验证：

> 3. Found validation of that trend online with lot of people sharing video tutorials on AI orchestration with RPI.
> 4. AI was their ideal perfect growth vector, did some modeling, and thought it was compelling.

（译文：3. 在网上找到了这个趋势的验证，很多人在分享用树莓派做 AI 编排的视频教程。4. AI 是它们理想的增长向量，做了一些建模，觉得很有吸引力。2026-06-07，♥3,101）

**注意第 4 步的「建模」——他不是凭感觉买。生活观察只是提出假设，营收预测才是买入依据。** 这个案例最后的结果他自己报了：

> Earnings comes out and I was right.

（译文：财报出来，我猜对了。2026-06-07，♥3,101）

### 3.3 动作三：不要对每个新闻周期的新「瓶颈」追高

这一条是他系统里最反直觉的部分，也是本文认为最值得单独标出来的一条：

> Not the best idea to feel FOMO about the new "bottleneck" in every news cycle.

（译文：对每个新闻周期里出现的新「瓶颈」感到 FOMO，不是个好主意。2026-04-23，♥2,763）

他在同一条里列了这个「瓶颈接力」是怎么换的：GPU → 存储 → 电力 → EML → 存储 → GPU → 光模块 → 先进封装 → 变压器 → CPU。然后给出了结论：

> Most of these span multi-years. If $LITE is sold out into 2028 and it's H1 2026. Hyperscalers are buying out anything $AAOI can make. It's probably good idea to just be patient with your existing positions.

（译文：这些大多跨越好几年。如果 $LITE 到 2028 年的产能已经卖完，而现在是 2026 上半年。超大规模厂商在买断 $AAOI 能生产的一切。那大概是个好主意：对既有仓位保持耐心。2026-04-23，♥2,763）

**「瓶颈轮动」这个说法容易被误读成频繁换仓。他的真实做法正相反：因为产能锁定是跨年的，所以一旦买入就该拿着，不要追下一个新闻热点。** 这一条和第二节的「轮动」不矛盾——轮动指的是找下一个方向，不是卖出手里的。

---

## 四、仓位与杠杆：这是全篇最薄弱的一环

### 4.1 归档里只有一句杠杆自述

> My portfolio is mainly AI chokepoints and bottlenecks. In the memory, photonics, robotics, and upstream semis, (on margin) which all tend to be higher beta than others. But reduced leverage recently from the crash.

（译文：我的组合主要是 AI 卡点与瓶颈。在存储、光子学、机器人、上游半导体（用保证金），这些波动率都比其他高。但崩盘后我最近降低了杠杆。2026-07-17，♥8,262）

**这是他全部 1,688 条推文中唯一一次提到杠杆。** 没有倍数、没有维持率、没有仓位百分比。

### 4.2 分散度的说明：沿供应链铺开，而非单票

他不是单票重仓。从持仓清单看，他是**同一主题下沿供应链多点布局**：

> Memory - Samsung, Sk Hynix, $SNDK, $MU, $SIMO
> Photonics - $LITE, $COHR, $AAOI, $AXTI, (maybe Yamamura too, but not to the same degree).
> Power/Grid - $XLU.
> Advanced Packaging Capex - $AMKR, $ONTO, $CAMT, $KLIC, and $FORM.

（译文：存储——三星、SK 海力士、$SNDK、$MU、$SIMO。光子学——$LITE、$COHR、$AAOI、$AXTI（可能还有山村，但程度不同）。电力／电网——$XLU。先进封装资本开支——$AMKR、$ONTO、$CAMT、$KLIC、$FORM。2026-02-24，♥3,797）

**这个结构决定了它的风险性质：不是单票风险，是主题风险。** 十个标的分属四个环节，但它们共同依赖同一个前提——AI 资本开支持续。所以当 7 月 AI 板块整体崩盘时，分散毫无用处。

### 4.3 他标注风险等级，但不给量化标准

> And I post risk-levels / conviction-levels with them too (risky ones obviously have more downside). I have skin in the game compared to others that just post hot takes.

（译文：而且我也会附上风险等级／信心等级（高风险的显然下行空间更大）。与那些只发热门观点的人相比，我是有切身利益的。2026-03-26，♥878）

**「风险等级」是定性的。归档里找不到任何一条推文把风险等级换算成仓位比例。**

---

## 五、出场：他没有出场规则

这一节是本文的核心判断，需要把证据摆清楚。

### 5.1 他唯一的卖出依据是「基本面是否变化」

> Probably doesn't have anything to do with individual fundamentals. Indiscriminate selloffs from things like cascading margin liquidations, usually provide compelling opportunities if the underlying improves.

（译文：那大概和个股基本面无关。像连锁保证金清算这样的无差别抛售，如果底层在改善，通常提供有吸引力的机会。2026-07-07，♥4,997）

**这句话反过来读就是他的出场规则：只有基本面恶化才卖。** 价格跌不是理由，跌多少都不是理由。

### 5.2 他明确拒绝用时间做止损

> Especially considering a lot of retail view things on a week to week basis: no, my thesis isn't wrong yet if I project revenue inflection in H2 2027 and it's 2026 now.

（译文：特别是考虑到很多散户按周看问题：不，我的论点还没错，如果我预测营收拐点在 2027 下半年，而现在是 2026 年。2026-07-17，♥8,262）

**这句话是他整个风险控制的定义，也是它最大的漏洞：** 只要「拐点在明年」，任何回撤都可以被解释成「还没到验证的时候」。这个论证在时间上不可证伪。

### 5.3 他唯一说过的「会止损」

在无人机亏损那条里他说过一句：

> That being said, I do know how to cut losses.

（译文：话虽如此，我确实知道怎么止损。2026-03-26，♥878）

**归档里没有第二条推文解释他具体怎么止损。** 这是一个孤立的断言，没有方法，没有案例，没有可复现的规则。

### 5.4 他给过一条时间尺度参考

唯一接近「时间纪律」的表述来自光子学那条：

> Just a general rule of thumb in general if your name isnt space or quantum, markets are forward looking round 8 months. That revenue ramp inflection point is coming, more of a matter of when, waiting for it, and embracing volatility in the meantime.

（译文：一个通用的经验法则是，如果你的名字不是太空或量子，市场大约会提前 8 个月定价。那个营收爬坡的拐点正在到来，问题只是什么时候，等着它，在此期间拥抱波动。2026-06-01，♥2,909）

**「提前 8 个月定价」这条规则是可以用的。** 但它同时意味着：如果拐点在 2027 下半年，那么 2026 年底到 2027 年初才是市场开始定价的时点，之前的所有波动都只是噪音。这解释了他在 7 月回撤 49.4% 仍然不动的原因。

---

## 六、资金管理：公开的只有原则，没有数字

### 6.1 只公布百分比

> I don't post dollar amounts because they don't matter. What matters is return %.

（译文：我不公布美元金额，因为那无关紧要。重要的是收益率。2026-05-23，♥4,911）

### 6.2 他给出的理由值得认真对待

这个选择不是遮掩，他解释得很完整：

> I've said this before as well to any small X content creator who gets made fun of because of a $5K port or $25K port. They should be listened to as well for their ideas, not how much money they have.

（译文：我以前也对任何因为只有 5 千或 2 万 5 千美元组合而被嘲笑的小型 X 内容创作者说过这一点。他们的想法也应该被听见，而不是他们有多少钱。2026-03-28，♥411）

### 6.3 但这条原则有一个无法回避的后果

**没有金额，就没有任何人能验证他的真实规模，也没有任何人能验证收益率的计算方式。** 一个 1 万美元账户和一个 1 亿美元账户都可以报「年内 3,840%」，前者只需要一次成功的主题押注，后者需要一整套可复制的流程。

### 6.4 他的自我披露标准

他承诺的透明度是可验证的：

> I will always disclose positions if I have them or if I don't.

（译文：我会始终披露我是否有持仓、或是否有财务利益。2026-06-09，♥4,575）

**这条在归档里基本做到了——本文引用的多条推文里他都明确说自己有没有持仓（比如那条寿司店推文直接写「Don't have any open positions」）。这是他的可信度里最扎实的一块。**

---

## 七、失效条件：他自己列过

### 7.1 前提一：AI 资本开支不中断

> I assign essentially 0% probability that Anthropic or OpenAI will slow down frontier development in any meaningful way. And that majority of the "regulation" they try making is regulatory capture to slow down competition.

（译文：我认为 Anthropic 或 OpenAI 会有意义地放缓前沿开发的概率基本为 0%。而他们试图制定的大部分「监管」是监管俘获，用来减缓竞争。2026-09-13，♥3,839）

**这是他整个组合的宏观地基。如果 AI 资本开支因为政策、因为 ROI 质疑、因为融资环境而中断，他所有标的的「产能售罄」都会瞬间失效——因为售罄是建立在需求持续的前提上的。**

### 7.2 前提二：产能锁定是真的

他的多头论证大量依赖「产能售罄」这个事实：

> SK Hynix, $MU , and Samsung have sold out of 2027 capacity for DRAM/HBM. $SNDK, Samsung, Micron current annual NAND capacity has been sold out, with Kioxia and SK Hynix expected to finalize allocations by August 2026. - Customers are being allocated only 60–70% of the volumes they initially requested

（译文：SK 海力士、$MU、三星的 2027 年 DRAM/HBM 产能已经全部售罄。$SNDK、三星、美光当前的年度 NAND 产能也已售罄，Kioxia 和 SK 海力士预计在 2026 年 8 月前敲定分配。客户只能拿到他们最初申请量的 60-70%。2026-08-04，♥3,518）

> Hard to see those memory "oversupply" claims in early-mid 2027 when they're all sold out of capacity already.

（译文：在它们产能已经全部售罄的情况下，很难想象 2027 年上半年会出现存储「供过于求」的说法。2026-08-04，♥3,518）

**这条论证的失效条件很明确：如果产能锁定被取消，或者新增产能提前释放，整个逻辑就断了。** 他自己列的失效信号是「中国玩家（CXMT/YMTC）扩产」——他在别处提到过这个反方论点，但判断它无法改变供需。

### 7.3 前提三：他猜的那层分包关系是对的

这是最容易被忽略的失效条件，而他自己吃过亏。无人机板块的判断错误就是这么来的：

> The main catalyst I've identified around that sector was the Venezuela invasion's usage of hidden drone + edge defense contracts/subcontractors. And I expected there to be follow-up funding into the sector.

（译文：我识别出的那个板块的主要催化剂是委内瑞拉入侵中使用隐藏无人机 + 边缘防务合同／分包商。我预期会有后续资金进入这个板块。2026-03-26，♥878）

> Unfortunately, the War in Iran focused around larger defense contractors like L3 Harris, $NOC and private companies like Anduril, and some energy directed suppliers like $LASR. So there weren't many tailwind recoveries for drone companies.

（译文：不幸的是，伊朗战争集中在 L3 哈里斯、$NOC 这样的大型防务承包商和 Anduril 这样的私营公司，以及一些能源定向供应商如 $LASR。所以无人机公司没有多少顺风复苏。2026-03-26，♥878）

**他判断对了「无人机被大量使用」，判断错了「谁拿到订单」。** 这是他的方法内生的风险——链条越长，中间任何一层的分包关系判断错，整条推演都会偏。

### 7.4 他自己的失效表述

最坦诚的一句来自方法论自述的结尾：

> Of course, much of what I'm doing is just high conviction inference based on unconnected parts. Could always be wrong.

（译文：当然，我做的很多事情只是基于不相关部分的高信心推断。永远可能是错的。2026-06-07，♥3,101）

---

## 八、矛盾与不可自证之处

**第一，他说「知道怎么止损」，但归档里没有任何止损方法。** 这句话出现在无人机亏损的复盘里，前后文都在讲他不删帖、留着亏损记录。真正的止损规则（触发条件、执行方式、是否机械执行）一次都没写过。

**第二，「基本面没变就不算错」这条规则在实践中无法区分「坚持」和「死扛」。** 因为「基本面」的判断权在他自己手里，而他又明确说拐点在 2027 下半年。这意味着在 2027 下半年之前，他的体系里不存在任何可以触发卖出的条件——除了他自己改口。

**第三，用保证金 + 无止损 + 高 beta 集中，这三件事同时成立时，风险是指数级的。** 7 月 -49.4% 的回撤已经证明了这一点。他自己承认「崩盘后降低了杠杆」，但降杠杆是在回撤之后发生的——这不是风控，是受伤后的补救。

**第四，收益率无法交叉验证。** 见第六节。他在 2026-05-23 同一天报了两个数：YTD 3,840.39% 和两年 22,561.99%。这两个数在 5 月到 8 月之间从 3,840% 掉到 2,411%，他解释为 7 月崩盘。数字走势大致自洽，但没有第三方托管可以核对。

**第五，他的「不追新闻周期」和「在瓶颈之间轮动」在字面上是冲突的。** 前者说要耐心持有、不要 FOMO；后者说要在瓶颈之间轮动。本文的判断是：他说的「轮动」是指研究与观察的注意力，不是指仓位。但这只是本文的解读，**归档里没有一条推文明确区分这两件事。**

**第六，他对「吹票」影响的回避。** 他 6 月点名 A 股后相关个股涨停是公开事实，他的回应是「我只是发布研究，没有持仓」。这个回应在事实层面可能成立，但**一个百万粉丝账号的「方向性做多」论证和一个普通人的研究，在市场影响上是两件不同的事，这一点他没有正面处理。**

---

## 九、可执行清单

### 可以直接学的（有原话支撑）

1. **读物料清单，不读 K 线。** 依据：TPU BOM 到 Maia BOM 的推演（2025-12-26）。
2. **判断瓶颈用三个条件：玩家少、下游不可替代、上游公司市值小。** 依据：InP 衬底论证的三要素（2025-12-26）。
3. **把下游大厂的采购和产能锁定当领先指标。** 依据：英伟达买断 EML 与激光器产能（2026-08-16）。
4. **生活观察可以提假设，但买入必须过营收建模这一关。** 依据：树莓派案例的四步（2026-06-07）。
5. **别追每个新闻周期的新瓶颈，产能锁定是跨年的。** 依据：他自己列的瓶颈接力清单（2026-04-23）。
6. **市场大约提前 8 个月定价，别在定价窗口之前被波动洗掉。** 依据：他自己的经验法则（2026-06-01）。
7. **始终披露有没有持仓。** 依据：他的明确承诺（2026-06-09）。

### 不能学的（他做了但本文不建议）

1. **用保证金集中持有高 beta 主题。** 他因此单月回撤 49.4%，且没给杠杆上限。
2. **用「拐点在明年」解释回撤。** 这个论证不可证伪，等于没有时间止损。
3. **只公布百分比、不公布规模。** 对读者而言，这让所有战绩都无法验证。
4. **照抄标的。** 他的标的是分包关系推演的结果，链条错了全错，他自己在无人机板块上就错过。

---

## 十、引用来源

| 日期 | 点赞 | 推文 ID | 用于 |
|---|---|---|---|
| 2025-12-26 | 4,014 | 2004569946492453003 | 市场 / BOM 推演 / 三条件 |
| 2026-02-24 | 3,797 | 2026341976942195152 | 仓位清单 / 轮动一课 |
| 2026-03-26 | 878 | 2037061185263329434 | 风险等级 / 止损断言 / 无人机亏损 |
| 2026-03-28 | 411 | 2037735842316419375 | 不公布金额 / 不引用背景 |
| 2026-04-23 | 2,763 | 2047426124586893566 | 不要追新闻周期 |
| 2026-05-23 | 4,911 | 2058230354063102028 | 只公布百分比 |
| 2026-06-01 | 2,909 | 2061498698098708676 | 提前 8 个月定价 |
| 2026-06-07 | 3,101 | 2063465386960736396 | 树莓派四步 / 永远可能错 |
| 2026-06-09 | 4,575 | 2064265545529307560 | 技术背景 / 披露持仓承诺 |
| 2026-07-07 | 4,997 | 2074494514061017508 | 基本面止损 |
| 2026-07-17 | 8,262 | 2078150537074373117 | 保证金 / 降杠杆 / 拐点论证 |
| 2026-08-04 | 3,518 | 2084468063228060092 | 产能售罄 |
| 2026-08-11 | 2,983 | 2087030220213870632 | 狩猎范围 |
| 2026-08-16 | 6,510 | 2088947694886920409 | 英伟达当领先指标 |
| 2026-09-13 | 3,839 | 2099229447304122410 | AI 不减速前提 |
