# Ansem 交易系统拆解：把「时间尺度」当成唯一参数

> 本文基于 @blknoiz06 自 2018 年 1 月至 2026 年 12 月的 **2,641 条**公开原创推文整理，主体集中在 2025 年 5 月之后。原文为英文，块引用保留英文原话，中文译文为本文所加。每条规则后的推文 ID 可在本站归档中逐条复核，`verify_systems.py` 会校验每个 ID 确实属于本人。

**先给结论。** 他有两层东西，一层是可抄的，一层是不可抄的，而多数人抄错了那一层。

**可抄的那层是一套三档结构**：七成底仓不动、三成机动仓赌高弹性、失效条件写成周线收盘价。这三件事都能写下来、能执行、能复核。

**不可抄的那层是他的时间尺度**。他从 2021 年到 2026 年反复在讲同一件事——**别用短周期毁掉长周期**，而这句话之所以在他身上成立，是因为他确实扛过了五年里每一轮 70% 的回撤。**这一层抄不了，只能自己熬。**

**这套系统的致命处在仓位管理之外**：他没有仓位上限，没有杠杆倍数，也没有任何用波动率或 ATR 定义的止损。他唯一的风险控制是「七成底仓不动」和「周线失效条件」这两条结构性约定。**遇到他自己产品被黑这类事件时，这套系统的保护是零**——2026 年 11 月 24 日，他的钱包就是这样丢的。

---

## 一、市场：他做的是「注意力定价」

### 1.1 他的主战场是链上，不是主流币

归档 2,641 条里，「链上与一级」581 条，是最大的实义板块（另有 1,629 条随笔碎片）。他的仓位重心在链上资产、Solana 生态、MemeFi、创作者代币，而不是 BTC/ETH 的方向性交易。

> we are in the very early stages of a bull market for crypto, the way you win at this stage of the game is by finding good asymmetric spots and holding through short term volatility

（译文：我们正处在加密牛市的极早期，在这个阶段赢的方法是找到好的非对称机会，并扛住短期波动。（2026-09-02，♥5,787））

### 1.2 他不做「预测价格」，做「判断叙事位置」

他极少给目标价。归档里唯一一次完整的三要素报价见 4.4 节。他绝大多数时候在做的事是：判断某个叙事处在周期的哪个位置，然后决定用哪一档仓位参与。

> i have a thesis that buybacks don't actually work
>
> hyperliquid makes $800M annualized revenue
> pump fun makes $440M annualized revenue
>
> $HYPE trades at $65B FDV while $PUMP trades at $1.4B FDV

（译文：我有一个论点：回购其实不起作用。Hyperliquid 年化收入 8 亿美元，Pump.fun 年化收入 4.4 亿美元。$HYPE 的完全稀释估值是 650 亿美元，而 $PUMP 只有 14 亿美元。（2026-07-16，♥3,886））

**这条推文的原文在「both teams do regularly recurring buybacks with portions of their profits from the」处中断，所以本文只引用到上面完整的三段。** 但从已完整呈现的部分看，他的论证结构是「同等收入 → 估值差 46 倍 → 回购救不了估值差」。**这是估值比较，不是价格预测。**

### 1.3 他抓的是「机制创新」，不是「概念热度」

这是他与多数链上喊单者最不同的地方。同一个赛道，别人讲叙事，他讲钱怎么流。2026 年 10 月他连写数条推文拆解一个永续合约平台的机制：

> high leverage perps are crypto's most profitable product to date, demand for speculation is not going to go away
>
> ability to open/close synthetic 1000x positions w/ no market impact is a novel mechanism, paired w/ the house-trader relationship where trader losses fund the onchain LP

（译文：高杠杆合约是加密迄今为止最赚钱的产品，投机需求不会消失。能开平合成 1000 倍仓位而不产生市场冲击，是一种新机制；再配上「庄家—交易者」关系——交易者的亏损为链上 LP 提供资金——这个结构才成立。（2026-10-19，♥1,330））

**「trader losses fund the onchain LP」这半句是他判断的核心。** 他不是在说这个项目会涨，他是在说这个项目的收入来源与所有竞品不同——**竞品靠成交量抽成，它直接货币化交易者的亏损。** 这才是他会下注的理由。

### 1.4 他押的是「资金上链」这条长坡

> stablecoins, RWAs and tokenized assets are bringing new liquidity into crypto, and that creates a much bigger opportunity for developers to build around speculation
>
> that's why i keep coming back to MemeFi

（译文：稳定币、RWA 和代币化资产正在把新的流动性带进加密，这给围绕投机做开发的团队创造了更大的机会。这就是为什么我一直回到 MemeFi 这个话题。（2026-10-09，♥1,278））

**注意他的因果：不是「Meme 会涨」，是「流动性上链 → 开发者有更大空间 → MemeFi 是承接点」。** 他所有板块判断都遵循这个三层结构：宏观资金流 → 基础设施变化 → 具体标的。

---

## 二、优势来源：他赌的是「比别人早，且扛得住早」

### 2.1 优势不是信息差，是持有期差

他对自己优势的解释，从头到尾都不是「我知道别人不知道的事」：

> we are in the first decade of an entirely new asset class that has onboarded approximately .01% of the population onchain & you're getting liquidated trading the 5 minute chart because you're trying to make it in one month, focus

（译文：我们正处在一个全新资产类别的第一个十年，链上用户大约只占人口的 0.01%，而你因为想在一个月内成功，在五分钟图上被爆仓。专注点。（2021-09-09，♥3,270））

**注意这条的日期：2021 年 9 月。** 这是他账号还很小的时期，而五年后他给出的答案没有变：

> i think one of the most important skills as an investor is being able to zoom out

（译文：我认为作为投资者最重要的技能之一，是能够拉远看。（2026-12-06，♥298））

### 2.2 这个优势的代价是可量化的

「早」不是免费的。他自己算过这笔账：

> if something runs 100x in a short period, a 70% pullback comes with the territory
>
> if you're hunting 100x to 1000x returns, you need the conviction and sizing to survive aggressive drawdowns without getting shaken out of the entire trend

（译文：如果某个东西在短期内涨了 100 倍，70% 的回撤就是必然的代价。如果你在猎取 100 倍到 1000 倍的回报，你需要相应的信念和仓位规模，才能在剧烈回撤中存活下来、不被整段趋势甩下车。（2026-09-11，♥1,761））

**「conviction and sizing」——他把这两件事并列，而不是只说信念。** 这是本段最重要的一句：**光有信念扛不住 70% 回撤，必须有仓位结构配合。**

### 2.3 他承认这个优势有一个心理代价

2026 年 10 月他难得地写了自己早年的状态，这段话是理解他「为什么现在强调拉长尺度」的直接原因：

> i spent a lot of 2020 and 2021 glued to the charts, constantly feeling like i was going to miss something if i logged off
>
> over time, i've learned that trading 24/7 can become a trap, even when you're making money
>
> having a life outside of trading is important bc knowing when to switch off is just as valuable as knowing when to trade

（译文：2020 和 2021 年我有大量时间黏在图表上，总觉得一关电脑就会错过什么。时间久了我才明白，全天候交易会变成一个陷阱——即使你正在赚钱。交易之外要有生活，因为「知道什么时候关掉」和「知道什么时候交易」一样值钱。（2026-10-16，♥1,897））

**「even when you're making money」是这句话的关键。** 他说的不是亏钱才痛苦，是赚钱的时候也停不下来——**这才是他后来那套「拉长尺度」的真正动因，不是策略优化，是自我约束。**

### 2.4 他为什么要公开写这些

> i keep sharing my trades and thoughts on ct because i know how much it helped me when i was starting out
>
> back in 2017, there were traders who had already made it but still chose to share their knowledge and help others learn
>
> the criticism comes with being public, but i've never felt that was a good enough reason to stop sharing what i've learned

（译文：我一直在这个圈子里分享我的交易和想法，因为我知道在我起步时这些内容帮了我多少。2017 年有一些已经做成的人，仍然选择分享自己的知识、帮别人学习。公开分享会招来批评，但我从不觉得这是足够好的理由，让我停止分享学到的东西。（2026-10-16，♥5,404））

**这条 5,404 赞，是他所有「方法论类」推文里互动最高的一条。** 它说明一件事：读者真正买单的不是他的点位，是他愿意长期公开这件事本身。

---

## 三、入场：他有一套非常具体的「回调买点」

### 3.1 主升浪里的 20-30% 回调

这是他给出的最具体的一条入场规则，而且他明确反对「涨了才追」：

> when a coin is uptrending & leading the market at the beginning of a multi-year bull trend, you buy when it pulls back 20-30% after going up 5x, not post screenshots on twitter

（译文：当一个币在多年牛市初期处于上升趋势并领涨市场时，你要在它涨了 5 倍之后回调 20-30% 时买入，而不是在推特上发截图。（2026-10-03，♥2,360））

**这条规则有两个参数：涨幅前置条件（5 倍）与回撤幅度（20-30%）。** 缺了「5 倍」这个前置条件，「回调 20-30% 就买」会变成一个在震荡市里不断被打的坏规则。

### 3.2 不在区间中段开仓

> one of the biggest lessons i've learned trading ranges is to stop forcing trades in the middle
>
> i prefer waiting for price to reach the range highs or lows, where the reaction gives me a much clearer setup
>
> sometimes the best trade is simply waiting for a better entry

（译文：我在交易区间时学到的最重要的一课之一是：不要在区间中段强行开仓。我倾向于等价格走到区间高点或低点，那里的反应能给我清晰得多的结构。有时候最好的交易就是等一个更好的入场。（2026-10-29，♥480））

### 3.3 提前标记价位，而不是临场决定

> some of the hardest trades to execute are the ones you planned weeks in advance
>
> that's why i like setting alerts and marking important levels before the market reaches them
>
> doing the work beforehand helps me stay prepared when volatility picks up

（译文：最难执行的交易，往往是几周前就计划好的那些。这就是为什么我喜欢设提醒、在市场到达前标好关键价位。事前做功课，能让我在波动加剧时保持准备。（2026-10-30，♥313））

**3.2 和 3.3 合起来是一条完整流程：先划区间边界 → 提前设提醒 → 只在边界处反应。** 这套流程的核心是**把决策从盘中挪到盘前**，因为他自己承认盘中信念会被考验。

---

## 四、仓位与杠杆：70/30 是他唯一给出数字的规则

### 4.1 杠铃结构：七成不动，三成去赌

> i like the idea of running a barbell strategy in crypto, keeping most of your capital in high-conviction assets while allocating a smaller portion to higher-risk opportunities
>
> a 70/30 split is a reasonable framework for how i think about it
>
> the speculative side gives you room to trade memes, perps and emerging onchain trends without putting your entire portfolio at risk
>
> the goal is to compound gains from those opportunities into longer-term positions while keeping your overall exposure manageable

（译文：我喜欢在加密里跑杠铃策略，把大部分资金放在高确信度的资产上，小部分配给高风险机会。70/30 的分法对我来说是个合理的框架。投机那一侧让你有空间去交易 meme、合约和新兴链上趋势，而不用把整个组合押进去。目标是把那些机会上的收益滚进更长期的仓位，同时让整体敞口保持可控。（2026-10-21，♥775））

### 4.2 顺序不能颠倒

**这四段里真正的规则是第三、四段，不是「70/30」这个数字。** 投机仓的功能是「提供一个不用碰主仓的理由」，产出物是**滚回主仓的利润**，不是留在投机仓里的本金。

> we are entering the greatest bull market crypto has ever seen, your only job is to remain steadfast in your conviction and appropriately size your portfolio into a diversified set of bets

（译文：我们正在进入加密有史以来最大的牛市，你唯一的工作就是坚守你的信念，并把仓位适当地分配到一组分散的押注上。（2026-09-16，♥3,297））

**「appropriately size」加「diversified set of bets」——他要的不是重仓单一标的，是规模合适的一组押注。** 这与他「不设单仓上限」的印象相反。

### 4.3 他不给杠杆倍数

归档里搜不到任何杠杆倍数、保证金比例、单标的上限。他提到杠杆时都是否定语气：

> recommend not trying to knife catch on leverage, unnecessary and will get you blown up way more times than the hero long you want from the bottom

（译文：建议不要用杠杆去接飞刀，没必要，它让你爆仓的次数会远远多于你在底部想要的那种英雄式做多。（2026-11-13，♥678））

### 4.4 唯一一次完整报价

> long $BTC
>
> entry: $82k
> stop: $74.6k
> target: ATHs

（译文：做多 $BTC。入场 8.2 万美元，止损 7.46 万美元，目标历史新高。（2026-10-09，♥8,783））

**风险 7,400 美元，上行按当时约 10 万美元 ATH 计约 18,000 美元，风险回报比约 2.4:1。** 这是全归档唯一一条可计算的完整交易计划，也是他点赞最高的交易帖。**它证明他不是不会写这种格式，只是极少写。**

---

## 五、出场：三种不同的出口，别混为一谈

先把三种出口列清楚，因为它们的判断依据完全不同，混用就会两头挨打：

| 出口类型 | 触发依据 | 可执行动作 | 常见误用 |
| --- | --- | --- | --- |
| 结构性失效 | 周线收盘价突破预设位 | 认错、平仓、重估 | 用盘中插针代替收盘价 |
| 主动止盈 | 价格行为与论点是否变化 | 分批减、不一次清 | 盯浮盈做决策 |
| 结构性减仓 | 整体敞口与宏观环境 | 在反弹里降风险 | 死等绝对顶部 |

### 5.1 结构性失效（周线收盘）

> said my invalidation for being bearish was bitcoin weekly close > $120k & solana weekly close > $250
>
> looks like was wrong on temporary bearishness of crypto

（译文：我说过，我看空的失效条件是比特币周线收盘站上 12 万美元、Solana 周线收盘站上 250 美元。看起来我对加密的临时看空判断错了。（2025-10-06，♥1,806））

**这是全套系统里最可复制的一条：失效条件用收盘价、写在下单前、触发即认。** 用收盘价而非盘中价，是为了过滤插针。

### 5.2 主动止盈（对抗「盯浮盈」）

> issue with being too early in bull markets is pnl watching
>
> if you start trading your pnl instead of making decisions based off price action & your fundamental thesis you always end up taking profits too early

（译文：在牛市里太早进场的问题在于盯浮盈。如果你开始交易你的浮盈，而不是根据价格行为和你的基本面论点做决定，你最终总是会止盈得太早。（2026-09-20，♥3,547））

### 5.3 结构性减仓（不等崩，等反弹）

他的第三种出口不是「卖在顶部」，是**在反弹里减**：

> still think we bounce from here but believe better play is looking to derisk into that bounce rather than being a hero here

（译文：我依然认为我们会从这里反弹，但更好的打法是趁那次反弹降低风险，而不是在这里当英雄。（2026-11-20，♥500））

**三种出口对应三种不同的判断依据：逻辑失效、浮盈干扰、风险敞口过高。** 多数人只用第二种，而第二种恰是他在 5.2 节点名反对的那个。

---

## 六、资金管理：他把「不作保证」当成一种义务

### 6.1 出事时先说「不能保证安全」

> i cannot confidently say funds on @BullpenFi are safe, so until i can confidently say so would withdraw your funds there

（译文：我不能有把握地说 @BullpenFi 上的资金是安全的，所以在我能这么说之前，请把资金提走。（2026-11-25，♥3,224））

### 6.2 划清边界：哪些安全、哪些不安全

> the 49% of the $ANSEM supply held in a multisig with @BitGo is safe and unmoved, only my solana wallet that i imported from pump to bullpen & the solana wallet that was already on bullpen was compromised

（译文：$ANSEM 总量的 49% 存在 @BitGo 的多签里，安全、未被动过；被攻破的只有我从 pump 导入到 bullpen 的 Solana 钱包，以及本来就在 bullpen 上的那个 Solana 钱包。（2026-11-25，♥3,224））

### 6.3 事后修复：把金库搬进第三方多签

> Moving forward - The entire $ANSEM treasury, as well as its token operational flows, will be fully secured by @BitGo’s multi-sig cold storage custody solution

（译文：往后，$ANSEM 的全部金库，以及它的代币运营资金流，都将由 @BitGo 的多签冷存储托管方案全面保障。（2026-12-04，♥486））

**这三条构成一个完整的危机资金管理流程：先说不能保证 → 划清敞口边界 → 迁到第三方多签。** 它不属于「交易系统」，属于「托管系统」，但对他这种自建产品的人来说，两者边界本来就不清。

---

## 七、失效条件：这套系统在什么情况下会崩

**第一，叙事位置判断错误时就崩。** 他的入场依赖「多年牛市初期」这个前提（见 3.1）。如果实际处在震荡市或熊市，那么「涨 5 倍后回调 20-30% 买入」会变成连续接跌。

> a combination of macro headwinds and technical weakness is what made me bearish on crypto
>
> with BTC, ETH and SOL trading near range highs, my expectation was that a move back inside the range would lead to a retest of the lows

（译文：宏观逆风与技术面走弱的组合让我看空加密。当 BTC、ETH 和 SOL 都交易在区间高点附近时，我的预期是跌回区间内部会导致对低点的重新测试。（2026-12-04，♥285））

**第二，70/30 在极端行情下会失真。** 三成投机仓遇到「100 倍涨完 70% 回撤」时，剩下的 30% 可能直接腰斩；而七成底仓若同时缩水，整体回撤并不像「三成」听起来那么可控。

**第三，也是最关键的一条：这套系统对「非市场风险」毫无防御。** 2026 年 11 月 24 日他丢钱的直接原因不是判断错误，是产品安全漏洞：

> i have the most hardware security precautions on all of my accounts & the prod bullpen 2fa login was bypassed because of a lack of security issue with old legacy accounts that have a staging version, which is same issue all of the 19 accounts that were also compromised had

（译文：我所有账号都做了最高等级的硬件安全措施，但生产环境 bullpen 的 2FA 登录被绕过了，原因是带预发布版本的旧版账号存在安全缺陷，另外那 19 个同样被攻破的账号都是同一个问题。（2026-11-25，♥3,224））

**任何交易系统都不管私钥。这句话值得单独写一行。**

---

## 八、一句话总结

**他的系统只有一条真正的规则：把时间尺度拉长，然后用结构（70/30）把「拿得住」变成可执行的动作。** 其余所有内容——20-30% 回调买、区间边界等提醒、周线失效条件——都是这条规则的下游。

**而这套系统最大的漏洞在它之外：他把金库和私钥放在自己做的产品里，而那个产品的 2FA 是能绕过的。**
