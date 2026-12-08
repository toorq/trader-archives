#!/usr/bin/env node
/*
 * 用浏览器登录态抓取 X 推文。
 *
 * ── 为什么是这个方案（三个被实测否掉的替代方案）────────────────────────
 *
 * ① 读 cookie 字符串自己拼请求 → 不支持。
 *    X 的 GraphQL 除了 auth_token / ct0 两个 cookie，还要 x-csrf-token 头、
 *    固定 bearer、以及可能每次轮换的 queryId + features 组合。
 *
 * ② 拦截一次请求，然后复用它的参数在页面里 fetch 翻页 → 403 失败。
 *    X 有 x-client-transaction-id 头，由浏览器 JS 动态计算、一次性有效。
 *    实测复用同一个值重放，直接 403（body 为空），不是限流而是拒绝。
 *
 * ③ 只听 Network.responseReceived + getResponseBody → 只有 1/6 能拿到。
 *    X 的响应是流式的，getResponseBody 与缓冲区释放有竞争，大部分取到空串。
 *
 * 所以最终方案是：
 *   用 Fetch 域在 Response 阶段暂停，完整取出 body 再放行（实测 6/6 全拿到），
 *   翻页则交给浏览器自己 —— 滚动到底，页面自然发下一个请求，
 *   transaction-id 由浏览器自己算，我们全程不构造任何请求。
 *
 * ── 代价 ────────────────────────────────────────────────────────────
 *   速度比 API 慢（每次滚动要等 2-4 秒渲染），且用的是你的账号。
 *   好处是零成本，适合只盯少数几个账号。
 *
 * 用法：
 *   node tools/browser_collect.js --handle thankUcrypto
 *   node tools/browser_collect.js --handle thankUcrypto --target 2000 --out inbox/tc.jsonl
 *   node tools/browser_collect.js --handle thankUcrypto --stop-at 1899301797225025701
 */

const http = require('http');
const fs = require('fs');
const path = require('path');

// ws 只在真正连浏览器时才需要。延迟加载是为了让 test_browser_collect.js
// 能在没装 node_modules 的环境里 require 本文件（CI 就是这种情况）——
// 顶层 require 会让纯函数单测因为缺依赖而直接崩掉。
let WebSocket = null;
function loadWs() {
  if (WebSocket) return WebSocket;
  try {
    WebSocket = require('ws');
    return WebSocket;
  } catch {
    console.error('缺少依赖 ws，请先运行: npm install ws');
    process.exit(1);
  }
}

const CDP_PORT = Number(process.env.CDP_PORT || 9222);

function arg(name, def = null) {
  const i = process.argv.indexOf(`--${name}`);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : def;
}

function cdp(pathname, method = 'GET') {
  return new Promise((resolve, reject) => {
    const req = http.request(
      { host: '127.0.0.1', port: CDP_PORT, path: pathname, method },
      (res) => {
        let data = '';
        res.on('data', (c) => (data += c));
        res.on('end', () => {
          try {
            resolve(JSON.parse(data));
          } catch {
            reject(new Error(`CDP 响应不是 JSON: ${data.slice(0, 120)}`));
          }
        });
      }
    );
    req.on('error', reject);
    req.end();
  });
}

/* ─────────── 纯函数：解析（tools/test_browser_collect.js 单测这些） ─────────── */

/** 深度遍历收集 Tweet 节点。
 *  不写死路径：X 的层级会变（有时包在 TweetWithVisibilityResults 里），
 *  只认 __typename === 'Tweet' 且带 legacy 和 rest_id 的节点。 */
function harvestTweets(node, out = [], seen = new Set()) {
  if (!node || typeof node !== 'object') return out;
  if (Array.isArray(node)) {
    for (const item of node) harvestTweets(item, out, seen);
    return out;
  }
  if (node.__typename === 'Tweet' && node.legacy && node.rest_id) {
    if (!seen.has(node.rest_id)) {
      seen.add(node.rest_id);
      out.push(node);
    }
  }
  for (const key of Object.keys(node)) {
    if (key === '__typename' || key === 'legacy') continue;
    harvestTweets(node[key], out, seen);
  }
  return out;
}

/** 找游标。只要 cursorType === 'Bottom' 的，取到 Top 会往回翻，
 *  症状是「一直拿到重复内容」，很难查。 */
function findCursor(node, want = 'Bottom') {
  let found = null;
  const walk = (n) => {
    if (found || !n || typeof n !== 'object') return;
    if (Array.isArray(n)) return n.forEach(walk);
    if (n.cursorType === want && n.value) {
      found = n.value;
      return;
    }
    Object.values(n).forEach(walk);
  };
  walk(node);
  return found;
}

/** X 原生 Tweet 节点 → 扁平记录。
 *  注意输出的是**半成品**：字段名跟 X 原生一致（likeCount），
 *  后续必须过 pipeline 的 normalize_record 才能进 inbox，
 *  否则会跟已归档的归一化字段（likes）混排，互动量会读成 0。 */
function toRecord(tw) {
  const lg = tw.legacy || {};
  const user = (tw.core && tw.core.user_results && tw.core.user_results.result) || {};
  const handle =
    (user.core && user.core.screen_name) || (user.legacy && user.legacy.screen_name) || '';
  // note_tweet 是长推文的完整正文，full_text 会被截断
  const note =
    tw.note_tweet && tw.note_tweet.note_tweet_results && tw.note_tweet.note_tweet_results.result;
  const text = (note && note.text) || lg.full_text || '';
  return {
    id: tw.rest_id,
    created_at: lg.created_at || '',
    text,
    likeCount: lg.favorite_count ?? 0,
    retweetCount: lg.retweet_count ?? 0,
    replyCount: lg.reply_count ?? 0,
    quoteCount: lg.quote_count ?? 0,
    viewCount: tw.views && tw.views.count ? Number(tw.views.count) : 0,
    url: handle ? `https://x.com/${handle}/status/${tw.rest_id}` : '',
    isRetweet: Boolean(lg.retweeted_status_result),
    lang: lg.lang || '',
  };
}

/** Fetch.getResponseBody 返回的可能是 base64（大响应基本都是）。
 *  判断依据是「不以 { 或 [ 开头」，而不是猜长度 —— X 的 JSON 一定以此开头。 */
function decodeBody(body) {
  if (!body) return '';
  const head = body.trimStart().slice(0, 1);
  if (head === '{' || head === '[') return body;
  try {
    return Buffer.from(body, 'base64').toString('utf8');
  } catch {
    return body;
  }
}

/* ───────────────────────────── 主流程 ───────────────────────────── */

async function main() {
  const handle = arg('handle');
  if (!handle) {
    console.error(
      '用法: node tools/browser_collect.js --handle <screen_name> [--target 2000] [--out 路径] [--stop-at <id>] [--max-idle 6]'
    );
    process.exit(1);
  }
  const target = Number(arg('target', 2000));
  const maxScrolls = Number(arg('max-scrolls', 400));
  const maxIdle = Number(arg('max-idle', 6));
  const stopAt = arg('stop-at', '');
  const outPath = arg('out', path.join('inbox', `${handle.toLowerCase()}_browser.jsonl`));

  let version;
  try {
    version = await cdp('/json/version');
  } catch {
    console.error(`连不上 CDP (127.0.0.1:${CDP_PORT})。请先运行：`);
    console.error('  node tools/xlogin.js --profile .xprofile');
    process.exit(2);
  }
  console.log(`[browser] 已连接 ${version.Browser}`);

  const WS = loadWs();
  const tab = await cdp(`/json/new?${encodeURIComponent('about:blank')}`, 'PUT');
  const ws = new WS(tab.webSocketDebuggerUrl, { perMessageDeflate: false });
  let msgId = 0;
  const pending = new Map();
  const send = (method, params) =>
    new Promise((resolve) => {
      const id = ++msgId;
      pending.set(id, resolve);
      ws.send(JSON.stringify({ id, method, params }));
    });

  const evaluate = async (expression) => {
    const r = await send('Runtime.evaluate', {
      expression,
      returnByValue: true,
      awaitPromise: true,
    });
    if (r && r.exceptionDetails) {
      throw new Error((r.exceptionDetails.exception && r.exceptionDetails.exception.description) || '页面内执行出错');
    }
    return r && r.result ? r.result.value : undefined;
  };

  // 收集到的分页响应。用 Set 记 requestId 去重 ——
  // 同一次请求可能因为 continue 重放触发多次 paused 事件。
  const pages = [];
  const seenReq = new Set();
  let sawTimelineEndpoint = false;

  ws.on('message', (raw) => {
    const msg = JSON.parse(raw);
    if (msg.id && pending.has(msg.id)) {
      pending.get(msg.id)(msg.result);
      pending.delete(msg.id);
      return;
    }
    if (msg.method === 'Fetch.requestPaused') {
      const { requestId, request, responseStatusCode } = msg.params;
      // 只拦时间线接口。名字可能是 UserTweets / UserOriginalsTimeline /
      // UserMedia，这几种都要；但不要宽到拦下所有 graphql，那会把页面搞死。
      const isTimeline =
        request.url &&
        /\/i\/api\/graphql\/[^/]+\/(UserTweets|UserOriginalsTimeline|UserMedia)/.test(request.url);
      if (isTimeline) sawTimelineEndpoint = true;

      if (isTimeline && responseStatusCode) {
        if (seenReq.has(requestId)) {
          send('Fetch.continueRequest', { requestId });
          return;
        }
        seenReq.add(requestId);
        send('Fetch.getResponseBody', { requestId })
          .then((r) => {
            const text = decodeBody((r && r.body) || '');
            let vars = {};
            try {
              vars = JSON.parse(new URL(request.url).searchParams.get('variables') || '{}');
            } catch {
              /* 参数解析失败不影响 body 可用 */
            }
            pages.push({ status: responseStatusCode, text, cursor: vars.cursor || '' });
            return send('Fetch.continueRequest', { requestId });
          })
          .catch(() => send('Fetch.continueRequest', { requestId }));
      } else {
        send('Fetch.continueRequest', { requestId });
      }
    }
  });
  await new Promise((r) => ws.on('open', r));

  await send('Fetch.enable', {
    patterns: [{ urlPattern: '*/i/api/graphql/*', requestStage: 'Response' }],
  });
  await send('Page.enable');
  await send('Runtime.enable');

  const profileUrl = `https://x.com/${handle}`;
  console.log(`[browser] 打开 ${profileUrl}`);
  await send('Page.navigate', { url: profileUrl });
  await new Promise((r) => setTimeout(r, 9000));

  // 先确认登录态。未登录时时间线完全不加载，滚多少都没用。
  const state = await evaluate(`(() => ({
    articles: document.querySelectorAll('article[data-testid="tweet"]').length,
    accountMenu: !!document.querySelector('[data-testid="SideNav_AccountSwitcher_Button"]'),
    url: location.href,
    title: document.title,
  }))()`);
  if (!state.accountMenu) {
    console.error('[browser] 未登录。时间线在未登录状态下完全不加载。');
    console.error('          请先运行：node tools/xlogin.js --profile .xprofile');
    ws.close();
    process.exit(3);
  }
  console.log(`[browser] 已登录 · ${state.title}`);
  console.log(`[browser] 首屏渲染 ${state.articles} 条，开始滚动翻页（目标 ${target} 条）`);

  // 滚动翻页：每次滚到底 + 等渲染，直到条数够了 / 连续多轮无新增 / 碰到停止点。
  // 解析做缓存（p.parsed 标记），因为每页 200KB JSON，重复 parse 很贵。
  const all = new Map();
  let lastCount = 0;
  let idle = 0;
  let hitStop = false;

  const harvestAll = () => {
    let added = 0;
    for (const p of pages) {
      if (!p.text || p.parsed) continue;
      p.parsed = true;
      let json;
      try {
        json = JSON.parse(p.text);
      } catch {
        console.warn('  ! 有一页 JSON 解析失败，跳过');
        continue;
      }
      for (const tw of harvestTweets(json)) {
        if (all.has(tw.rest_id)) continue;
        if (stopAt && tw.rest_id === stopAt) hitStop = true;
        all.set(tw.rest_id, tw);
        added++;
      }
    }
    return added;
  };

  for (let i = 0; i < maxScrolls; i++) {
    const added = harvestAll();
    if (all.size !== lastCount) {
      console.log(`  · 第 ${i} 轮: +${added} 条，累计 ${all.size}`);
      lastCount = all.size;
      idle = 0;
    } else {
      idle++;
    }

    if (hitStop) {
      console.log(`  · 已碰到停止点 ${stopAt}`);
      break;
    }
    if (all.size >= target) {
      console.log(`  · 已达到目标 ${target} 条`);
      break;
    }
    // 连续 N 轮无新增基本就是到底了（到底后还会有一两次空响应）。
    // 有置顶推文的账号在首次滚动时容易误判：置顶那条会让时间线「跳回」，
    // 页面高度短暂不变，几轮内看起来像到底。所以阈值可调，补抓历史时放大到 15。
    if (idle >= maxIdle) {
      console.log(`  · 连续 ${maxIdle} 轮无新增，判断已到底`);
      break;
    }

    await evaluate('window.scrollTo(0, document.body.scrollHeight)');
    await new Promise((r) => setTimeout(r, 2200 + Math.random() * 1400));
  }

  harvestAll(); // 收尾再解一次，防止最后一页还没被解析

  if (!sawTimelineEndpoint) {
    console.error('[browser] 全程没观察到时间线接口请求。');
    console.error('          X 可能改了接口名，检查正则里的 UserTweets|UserOriginalsTimeline。');
  }

  const records = [...all.values()]
    .map(toRecord)
    .filter((r) => r.text && r.text.trim().length >= 20);
  records.sort((a, b) => (a.id < b.id ? 1 : a.id > b.id ? -1 : 0));

  const dir = path.dirname(outPath);
  if (dir && !fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(outPath, records.map((r) => JSON.stringify(r)).join('\n') + '\n', 'utf8');

  console.log(`[browser] 解析出 ${records.length} 条可用推文（原始 ${all.size} 条，过滤掉过短的）`);
  console.log(`[browser] 写入 ${outPath}`);
  const ts = records
    .map((r) => new Date(r.created_at).getTime())
    .filter((n) => !Number.isNaN(n));
  if (ts.length) {
    const fmt = (n) => new Date(n).toISOString().slice(0, 10);
    console.log(`[browser] 时间范围 ${fmt(Math.min(...ts))} → ${fmt(Math.max(...ts))}`);
  }
  console.log(`[browser] 共抓到 ${pages.length} 个分页响应`);

  ws.close();
  process.exit(0);
}

if (require.main === module) {
  main().catch((e) => {
    console.error('[browser] 失败:', e.message);
    process.exit(1);
  });
}

module.exports = { harvestTweets, findCursor, toRecord, decodeBody };
