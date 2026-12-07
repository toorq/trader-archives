#!/usr/bin/env node
/*
 * 用浏览器登录态抓取 X 推文。
 *
 * 为什么不直接读 cookie 字符串拼请求：
 *   X 的 GraphQL 接口除了 auth_token / ct0 两个 cookie，还要 x-csrf-token 头、
 *   固定的 bearer、以及每个 query 各自的 queryId 和 features 组合。这些 ID
 *   随时轮换，硬编码等于给自己埋一个每几周就要修一次的雷。
 *
 * 这里的做法是「让浏览器自己干活」：
 *   1. 打开作者主页，等它自己发出第一个 UserTweets 请求
 *   2. 把那个请求的 URL / features 记下来（queryId 也就顺带拿到了）
 *   3. 在页面上下文里用 fetch 复用同一套参数，只换 cursor 往后翻
 *
 * cookie 由浏览器自动带，不经过本脚本；queryId 每次运行现场捕获，不用硬编码。
 * 代价是需要一个已登录的 Chrome profile（见 tools/xlogin.js）。
 *
 * 用法：
 *   node tools/browser_collect.js --handle thankUcrypto --out inbox/thankucrypto_browser.jsonl
 *   node tools/browser_collect.js --handle thankUcrypto --max-pages 20 --stop-at 1899301797225025701
 */

const http = require('http');
const fs = require('fs');
const path = require('path');

// ws 是唯一依赖，项目里已有（tools/verify_*.js 也要用）
let WebSocket;
try {
  WebSocket = require('ws');
} catch {
  console.error('缺少依赖 ws，请先运行: npm install ws');
  process.exit(1);
}

const CDP_PORT = Number(process.env.CDP_PORT || 9222);
const PROXY = process.env.BROWSER_PROXY || 'http://127.0.0.1:7890';

function arg(name, def = null) {
  const i = process.argv.indexOf(`--${name}`);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : def;
}
function flag(name) {
  return process.argv.includes(`--${name}`);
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
          } catch (e) {
            reject(new Error(`CDP 响应不是 JSON: ${data.slice(0, 120)}`));
          }
        });
      }
    );
    req.on('error', reject);
    req.end();
  });
}

/** 深度遍历，收集所有 Tweet 对象。
 *  GraphQL 的结构会随版本变（有时多一层 TweetWithVisibilityResults 包装），
 *  所以不写死路径 —— 只认 __typename === 'Tweet' 且带 legacy 的节点。 */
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

/** 从任意一层响应里挖出 cursor。
 *  entries 有两种形状：TimelineTimelineItem（单条）和
 *  TimelineTimelineCursor（翻页游标），只看后者。 */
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

function toRecord(tw) {
  const lg = tw.legacy || {};
  const user = tw.core?.user_results?.result || {};
  const handle = user.core?.screen_name || user.legacy?.screen_name || '';
  // note_tweet 是长推文的完整正文，full_text 会被截断到 280 字左右
  const longText = tw.note_tweet?.note_tweet_results?.result?.text;
  const text = longText || lg.full_text || '';
  return {
    id: tw.rest_id,
    created_at: lg.created_at || '',
    text,
    likeCount: lg.favorite_count ?? 0,
    retweetCount: lg.retweet_count ?? 0,
    replyCount: lg.reply_count ?? 0,
    quoteCount: lg.quote_count ?? 0,
    viewCount: tw.views?.count ? Number(tw.views.count) : 0,
    url: handle ? `https://x.com/${handle}/status/${tw.rest_id}` : '',
    isRetweet: Boolean(lg.retweeted_status_result),
    lang: lg.lang || '',
  };
}

async function main() {
  const handle = arg('handle');
  if (!handle) {
    console.error('用法: node tools/browser_collect.js --handle <screen_name> [--out 路径] [--max-pages 30] [--stop-at <id>]');
    process.exit(1);
  }
  const maxPages = Number(arg('max-pages', 30));
  const stopAt = arg('stop-at', '');
  const outPath = arg('out', path.join('inbox', `${handle.toLowerCase()}_browser.jsonl`));
  const scrollWait = Number(arg('wait', 6000));

  // 先确认 CDP 有活着的浏览器
  let version;
  try {
    version = await cdp('/json/version');
  } catch (e) {
    console.error(`连不上 CDP (127.0.0.1:${CDP_PORT})。请先启动浏览器：`);
    console.error(`  node tools/xlogin.js --profile .xprofile`);
    process.exit(2);
  }
  console.log(`[browser] 已连接 ${version.Browser}`);

  const target = await cdp(`/json/new?${encodeURIComponent('about:blank')}`, 'PUT');
  const ws = new WebSocket(target.webSocketDebuggerUrl, { perMessageDeflate: false });
  let msgId = 0;
  const pending = new Map();
  const send = (method, params) =>
    new Promise((resolve) => {
      const id = ++msgId;
      pending.set(id, resolve);
      ws.send(JSON.stringify({ id, method, params }));
    });

  // 捕获第一个 UserTweets 请求，用来拿到 queryId + features
  let captured = null;
  ws.on('message', (raw) => {
    const msg = JSON.parse(raw);
    if (msg.id && pending.has(msg.id)) {
      pending.get(msg.id)(msg.result);
      pending.delete(msg.id);
      return;
    }
    if (msg.method === 'Network.requestWillBeSent') {
      const url = msg.params.request.url;
      if (!captured && url.includes('/i/api/graphql/') && /UserTweets/i.test(url)) {
        captured = { url, headers: msg.params.request.headers };
      }
    }
  });
  await new Promise((r) => ws.on('open', r));
  await send('Network.enable');
  await send('Page.enable');
  await send('Runtime.enable');

  const evaluate = async (expression) => {
    const r = await send('Runtime.evaluate', {
      expression,
      returnByValue: true,
      awaitPromise: true,
    });
    if (r?.exceptionDetails) {
      throw new Error(r.exceptionDetails.exception?.description || '页面内执行出错');
    }
    return r?.result?.value;
  };

  const profileUrl = `https://x.com/${handle}`;
  console.log(`[browser] 打开 ${profileUrl}`);
  await send('Page.navigate', { url: profileUrl });

  // 等首个 UserTweets 请求出现
  for (let i = 0; i < 30 && !captured; i++) {
    await new Promise((r) => setTimeout(r, 500));
  }

  // 没捕获到说明没登录：时间线不加载，自然也没有请求
  if (!captured) {
    const state = await evaluate(`(() => {
      const arts = document.querySelectorAll('article[data-testid="tweet"]').length;
      // 账号切换按钮只在登录后出现，比匹配「登录」二字可靠得多
      const menu = !!document.querySelector('[data-testid="SideNav_AccountSwitcher_Button"]');
      return { articles: arts, accountMenu: menu, bodyLen: (document.body.innerText || '').length };
    })()`);
    if (state.accountMenu && state.articles === 0) {
      console.error('[browser] 已登录，但时间线没有加载出推文。');
      console.error('          通常是代理不通或页面被限流，先确认 https://x.com/home 能正常打开。');
    } else {
      console.error('[browser] 没有捕获到 UserTweets 请求，说明当前是未登录状态。');
      console.error(`          页面状态: ${JSON.stringify(state)}`);
      console.error('          请先运行 node tools/xlogin.js --profile .xprofile 登录一次。');
    }
    ws.close();
    process.exit(3);
  }

  const first = new URL(captured.url);
  const queryId = first.pathname.split('/').filter(Boolean).pop();
  console.log(`[browser] 捕获 queryId=${queryId}`);

  // 页面上下文里的翻页函数。用 fetch 而不是再开导航：
  // 同源请求自动带 cookie，也不需要每次重新渲染整个时间线。
  const fetchPage = async (cursor) => {
    const vars = JSON.parse(first.searchParams.get('variables') || '{}');
    if (cursor) vars.cursor = cursor;
    // userId 可能不在 variables 里（有时在路径或 rest_id 上），缺了就报清楚，
    // 不要让它变成「翻页全空」这种难查的症状
    if (!vars.userId) {
      throw new Error('捕获到的 UserTweets 请求里没有 userId，无法翻页。请确认页面是作者主页而非首页时间线。');
    }
    const features = first.searchParams.get('features');
    const fieldToggles = first.searchParams.get('fieldToggles');
    const qs = new URLSearchParams({ variables: JSON.stringify(vars) });
    if (features) qs.set('features', features);
    if (fieldToggles) qs.set('fieldToggles', fieldToggles);
    // csrf 从 cookie 里取，跟浏览器的双提交校验一致
    const expr = `(async () => {
      const ct0 = (document.cookie.match(/(?:^|;\\s*)ct0=([^;]+)/) || [])[1] || '';
      const r = await fetch('/i/api/graphql/${queryId}/UserTweets?' + ${JSON.stringify(qs.toString())}, {
        headers: { 'content-type': 'application/json', 'x-csrf-token': ct0 },
        credentials: 'include'
      });
      return { status: r.status, body: await r.text() };
    })()`;
    const res = await evaluate(expr);
    if (res.status !== 200) {
      throw new Error(`请求失败 status=${res.status} body=${String(res.body).slice(0, 300)}`);
    }
    return JSON.parse(res.body);
  };

  const all = [];
  const seen = new Set();
  let cursor = '';
  let hitStop = false;

  for (let page = 0; page < maxPages; page++) {
    const payload = await fetchPage(cursor);

    const tweets = harvestTweets(payload);
    let fresh = 0;
    for (const tw of tweets) {
      if (seen.has(tw.rest_id)) continue;
      seen.add(tw.rest_id);
      if (stopAt && tw.rest_id === stopAt) {
        hitStop = true;
      }
      all.push(tw);
      fresh++;
    }
    console.log(`  ← 第 ${page + 1} 页: ${tweets.length} 条，新增 ${fresh}，累计 ${all.length}`);

    const next = findCursor(payload, 'Bottom');
    if (!next || next === cursor) {
      console.log('  · 没有更多游标，结束');
      break;
    }
    if (hitStop) {
      console.log(`  · 已碰到停止点 ${stopAt}，结束`);
      break;
    }
    cursor = next;
    await new Promise((r) => setTimeout(r, 1200 + Math.random() * 800));
  }

  // 单条作者信息一并记下，方便排查「抓错人」
  const meta = await evaluate(`(() => {
    const m = document.querySelector('meta[property="og:title"]');
    return { title: m ? m.content : document.title, url: location.href };
  })()`);

  const records = all.map(toRecord).filter((r) => r.text && r.text.trim().length >= 20);
  records.sort((a, b) => a.id.localeCompare(b.id));

  const dir = path.dirname(outPath);
  if (dir && !fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(outPath, records.map((r) => JSON.stringify(r)).join('\n') + '\n', 'utf8');

  console.log(`[browser] ${meta.title}`);
  console.log(`[browser] 写入 ${records.length} 条 → ${outPath}`);
  const dates = records.map((r) => r.created_at).filter(Boolean).sort();
  if (dates.length) {
    console.log(`[browser] 时间范围 ${dates[0]} → ${dates[dates.length - 1]}`);
  }
  ws.close();
  process.exit(0);
}

main().catch((e) => {
  console.error('[browser] 失败:', e.message);
  process.exit(1);
});
