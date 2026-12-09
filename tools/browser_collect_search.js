/**
 * 用 X 搜索时间线补抓历史推文（含回复）。
 *
 * 为什么需要这个脚本：
 *   作者主页的原创时间线（UserOriginalsTimeline）只返回最近一段，
 *   实测 Web3Feng 主页只给到 2024-03，而账号有 8857 帖、2021-05 注册，
 *   中间 2024-03 → 2025-09 几乎全是空的。
 *   搜索页的 SearchTimeline 不受这个限制，可以按 since/until 分段取。
 *
 * 用法：
 *   node tools/browser_collect_search.js --handle Web3Feng --since 2021-01-01 --until 2026-12-31
 *   node tools/browser_collect_search.js --handle Web3Feng --since 2025-01-01 --until 2025-12-31 --out inbox/x.jsonl
 *
 * 原理与 browser_collect.js 一致：Fetch 域在 Response 阶段取 body，
 * 翻页交给浏览器自己滚动，不构造请求（避免 x-client-transaction-id 403）。
 */
const fs = require('fs');
const http = require('http');
const path = require('path');

const CDP_PORT = Number(process.env.CDP_PORT || 9222);

function arg(name, def) {
  const i = process.argv.indexOf(`--${name}`);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : def;
}

function cdp(p, method = 'GET') {
  return new Promise((res, rej) => {
    const req = http.request({ host: '127.0.0.1', port: CDP_PORT, path: p, method }, (r) => {
      let b = '';
      r.on('data', (c) => (b += c));
      r.on('end', () => {
        try {
          res(JSON.parse(b));
        } catch (e) {
          rej(new Error(b.slice(0, 300)));
        }
      });
    });
    req.on('error', rej);
    req.end();
  });
}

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

/**
 * 从 SearchTimeline 的 JSON 里捞出推文。结构比 UserTweets 深一层，用递归兜底。
 *
 * 关键：搜索时间线会把「转推」也算进结果，此时 legacy.full_text 是**原推作者**的文字，
 * 不是目标账号写的。必须用 core.user_results.result.core.screen_name 比对属主，
 * 否则会把别人的推文当成这个人的原创（实测不过滤时 4323 条里只有约 1/4 是本人原创）。
 */
function harvestTweets(json, owner) {
  const out = [];
  const seen = new Set();
  const ownerLc = (owner || '').toLowerCase();
  const visit = (node) => {
    if (!node || typeof node !== 'object') return;
    if (Array.isArray(node)) {
      for (const v of node) visit(v);
      return;
    }
    // 推文节点的特征：有 rest_id + legacy.full_text
    if (node.rest_id && node.legacy && typeof node.legacy.full_text === 'string') {
      const lg = node.legacy;
      const id = String(node.rest_id);
      // note_tweet 是长推文（X Premium 长文字）的完整正文，legacy.full_text
      // 对它只保留 280 字符的截断预览。不读这里的话，长推文会在句中腰斩，
      // 而这类作者最有价值的判断恰好都写在长推文里（实测 blknoiz06 有
      // 1028/2532 条被截在 280 字符，正文断在 "but i believe" 这种半句上）。
      const note =
        node.note_tweet &&
        node.note_tweet.note_tweet_results &&
        node.note_tweet.note_tweet_results.result;
      const fullText = (note && note.text) || lg.full_text;
      const user =
        (node.core && node.core.user_results && node.core.user_results.result) ||
        (node.user_results && node.user_results.result) ||
        {};
      const sn =
        (user.core && user.core.screen_name) ||
        (user.legacy && user.legacy.screen_name) ||
        '';
      const isRetweet = !!lg.retweeted_status_result;
      // 只收本人原创：属主必须匹配，且不是转推
      if (sn && ownerLc && sn.toLowerCase() !== ownerLc) {
        // 不是本人，跳过（但仍往下递归，不影响其他节点）
      } else if (!seen.has(id)) {
        seen.add(id);
        out.push({
          id,
          created_at: lg.created_at,
          text: fullText,
          likeCount: lg.favorite_count || 0,
          retweetCount: lg.retweet_count || 0,
          replyCount: lg.reply_count || 0,
          quoteCount: lg.quote_count || 0,
          url: `https://x.com/i/status/${id}`,
          author: sn,
          isRetweet,
        });
      }
    }
    for (const k of Object.keys(node)) visit(node[k]);
  };
  visit(json);
  return out;
}

async function main() {
  const handle = arg('handle');
  if (!handle) {
    console.error('用法: node tools/browser_collect_search.js --handle <screen_name> [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--out 路径]');
    process.exit(1);
  }
  const since = arg('since', '2021-01-01');
  const until = arg('until', new Date().toISOString().slice(0, 10));
  const maxScrolls = Number(arg('max-scrolls', 800));
  const maxIdle = Number(arg('max-idle', 12));
  const outPath = arg('out', path.join('inbox', `${handle.toLowerCase()}_search.jsonl`));
  const dumpRaw = arg('dump-raw', '');

  let version;
  try {
    version = await cdp('/json/version');
  } catch {
    console.error(`连不上 CDP (127.0.0.1:${CDP_PORT})。先启动带调试端口的浏览器。`);
    process.exit(2);
  }
  console.log(`[search] 已连接 ${version.Browser}`);

  const WebSocket = require('ws');
  // q 里带 since/until，f=live 保证按时间倒序（不带就是「热门」，拿不到完整历史）
  // -filter:retweets / -filter:replies 交给 X 服务端过滤，比本地判断可靠：
  // 引用推文（quote）的 text 里没有 "RT @" 前缀、isRetweet 也是 false，
  // 只在本地过滤会把别人的广告/新闻当成他的原创（实测李布朗、Sahara AI 都混进来过）。
  const onlyOriginal = arg('with-replies', '') !== '1';
  const q = `from:${handle} since:${since} until:${until}` +
    (onlyOriginal ? ' -filter:retweets -filter:replies' : ' -filter:retweets');
  const url = `https://x.com/search?q=${encodeURIComponent(q)}&f=live`;
  // 先在空白页开标签，等 Fetch.enable 挂上之后再导航。
  // 直接 /json/new?<搜索页URL> 会让 Chrome 立刻开始加载，首屏那个
  // SearchTimeline 请求往往在 Fetch.enable 生效前就发出去了，
  // 结果是「一页都没拦到」→ 误报「登录态失效或接口改名」。
  const tab = await cdp(`/json/new?${encodeURIComponent('about:blank')}`, 'PUT');
  const ws = new WebSocket(tab.webSocketDebuggerUrl, { perMessageDeflate: false });
  let msgId = 0;
  const pending = new Map();
  const send = (method, params) =>
    new Promise((resolve) => {
      const id = ++msgId;
      pending.set(id, resolve);
      ws.send(JSON.stringify({ id, method, params }));
    });
  const evaluate = async (expression) => {
    const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    return r && r.result ? r.result.value : undefined;
  };

  const pages = [];
  const seenReq = new Set();
  let sawSearch = false;

  ws.on('message', (raw) => {
    const msg = JSON.parse(raw);
    if (msg.id && pending.has(msg.id)) {
      pending.get(msg.id)(msg.result);
      pending.delete(msg.id);
      return;
    }
    if (msg.method === 'Fetch.requestPaused') {
      const { requestId, request, responseStatusCode } = msg.params;
      const isSearch = request.url && /\/i\/api\/graphql\/[^/]+\/(SearchTimeline|SearchAdaptive)/.test(request.url);
      if (isSearch) sawSearch = true;
      if (isSearch && responseStatusCode) {
        if (seenReq.has(requestId)) {
          send('Fetch.continueRequest', { requestId });
          return;
        }
        seenReq.add(requestId);
        send('Fetch.getResponseBody', { requestId })
          .then((r) => {
            pages.push({ text: decodeBody((r && r.body) || '') });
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

  console.log(`[search] 查询 ${q}（f=live 按时间倒序）`);
  await send('Page.navigate', { url });
  await new Promise((r) => setTimeout(r, 9000));

  const all = new Map();
  let lastCount = 0;
  let idle = 0;

  const harvestAll = () => {
    for (const p of pages) {
      if (!p.text || p.parsed) continue;
      p.parsed = true;
      let json;
      try {
        json = JSON.parse(p.text);
      } catch {
        continue;
      }
      if (dumpRaw && !global.__dumped) {
        global.__dumped = true;
        fs.writeFileSync(dumpRaw, p.text, 'utf8');
        console.log(`[search] 已导出原始 JSON → ${dumpRaw}`);
      }
      for (const tw of harvestTweets(json, handle)) {
        if (!all.has(tw.id)) all.set(tw.id, tw);
      }
    }
  };

  for (let i = 0; i < maxScrolls; i++) {
    harvestAll();
    if (all.size !== lastCount) {
      console.log(`  · 第 ${i} 轮: 累计 ${all.size}`);
      lastCount = all.size;
      idle = 0;
    } else {
      idle++;
    }
    if (idle >= maxIdle) {
      console.log(`  · 连续 ${maxIdle} 轮无新增，本段到底`);
      break;
    }
    await evaluate('window.scrollTo(0, document.body.scrollHeight)');
    await new Promise((r) => setTimeout(r, 2400 + Math.random() * 1600));
  }
  harvestAll();

  if (!sawSearch) {
    console.error('[search] 全程没观察到 SearchTimeline 请求 —— 登录态失效或接口改名，未写入文件');
    process.exitCode = 3;
    try {
      await cdp('/json/close/' + tab.id);
    } catch {}
    ws.close();
    return;
  }

  const rows = [...all.values()];
  fs.writeFileSync(outPath, rows.map((r) => JSON.stringify(r)).join('\n') + '\n', 'utf8');
  const dates = rows
    .map((r) => {
      const d = new Date(r.created_at);
      return isNaN(d) ? null : d;
    })
    .filter(Boolean)
    .sort((a, b) => a - b);

  console.log(`[search] 写入 ${outPath}`);
  console.log(`[search] 共 ${rows.length} 条`);
  if (dates.length) {
    console.log(`[search] 时间范围 ${dates[0].toISOString().slice(0, 10)} → ${dates.at(-1).toISOString().slice(0, 10)}`);
  }
  try {
    await cdp('/json/close/' + tab.id);
  } catch {}
  ws.close();
}

main().catch((e) => {
  console.error('[search] 失败：', e.message);
  process.exit(1);
});
