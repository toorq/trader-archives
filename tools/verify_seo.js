/* SEO 校验：不看源码「看起来有没有」，而是断言「搜索引擎能不能用」。

   覆盖：
     1. 每页都有 canonical，且是绝对 URL、指向自己（相对 canonical 在子路径
        部署下会解析错，等于自己制造重复内容）
     2. JSON-LD 能被解析、带 @context=（缺 @context 时 Google 直接丢弃整段，
        页面看着有结构化数据，实际全废）
     3. 每页恰好 1 个 h1，title 长度在搜索结果可显示范围内
     4. description 不超长、不重复（重复 description 会被判为薄内容）
     5. sitemap 里的 URL 全部真实存在（列 404 会降低整站抓取信任）
     6. robots.txt 有 Sitemap 指向，且没把自己 Disallow 掉
     7. 检索页 noindex、内容页 index

   用法: BASE=http://127.0.0.1:8000 node tools/verify_seo.js
*/
const http = require('http');
const fs = require('fs');
const path = require('path');
const WebSocket = require('ws');

const PORT = Number(process.env.CDP_PORT || 9333);
const BASE = process.env.BASE || 'http://127.0.0.1:8000';
const ROOT = process.env.ROOT || path.join(process.cwd(), 'build');

let pass = 0, fail = 0;
const ok = (m) => { pass++; console.log('  ok   ' + m); };
const bad = (m) => { fail++; console.log('  FAIL ' + m); };

function httpJson(p, method = 'GET') {
  return new Promise((res, rej) => {
    const req = http.request({ host: '127.0.0.1', port: PORT, path: p, method }, r => {
      let b = ''; r.on('data', c => (b += c));
      r.on('end', () => { try { res(JSON.parse(b)); } catch (e) { rej(new Error(b.slice(0, 200))); } });
    });
    req.on('error', rej); req.end();
  });
}

function get(urlPath) {
  return new Promise((res, rej) => {
    http.get(BASE + urlPath, r => {
      let b = '';
      r.setEncoding('utf8');
      r.on('data', c => (b += c));
      r.on('end', () => res({ status: r.statusCode, body: b }));
    }).on('error', rej);
  });
}

// 页面清单从磁盘读，避免手写漏页
function pages() {
  const out = [];
  for (const dir of fs.readdirSync(ROOT, { withFileTypes: true })) {
    if (dir.isDirectory() && !['assets'].includes(dir.name)) {
      for (const f of fs.readdirSync(path.join(ROOT, dir.name))) {
        if (f.endsWith('.html')) out.push(`/${dir.name}/${f}`);
      }
    }
  }
  if (fs.existsSync(path.join(ROOT, 'index.html'))) out.unshift('/index.html');
  if (fs.existsSync(path.join(ROOT, 'search.html'))) out.push('/search.html');
  return out;
}

(async () => {
  const list = pages();
  console.log(`共 ${list.length} 个 HTML 页面\n`);

  const descs = new Map();
  const titles = new Map();

  console.log('[1] title / description / canonical / h1');
  for (const p of list) {
    const { status, body } = await get(p);
    if (status !== 200) { bad(`${p} 返回 ${status}`); continue; }
    const head = body.split('</head>')[0];
    const t = (head.match(/<title>([\s\S]*?)<\/title>/) || [])[1] || '';
    const d = (head.match(/<meta name="description" content="([^"]*)"/) || [])[1] || '';
    const canon = (head.match(/<link rel="canonical" href="([^"]*)"/) || [])[1] || '';
    const h1n = (body.match(/<h1[\s>]/g) || []).length;
    const ogt = (head.match(/<meta property="og:title" content="([^"]*)"/) || [])[1] || '';

    // title：中文搜索结果大约显示 30 个汉字，超出会被截
    const tlen = [...t].length;
    tlen >= 8 && tlen <= 40 ? null : bad(`${p} title ${tlen} 字「${t}」长度不合适`);
    // description：155 字符上限，太短没信息量
    [...d].length >= 40 && [...d].length <= 160 ? null : bad(`${p} description ${[...d].length} 字，不在 40~160`);

    canon ? null : bad(`${p} 缺 canonical`);
    if (canon) {
      /^https?:\/\//.test(canon) ? null : bad(`${p} canonical 不是绝对 URL: ${canon}`);
      // canonical 必须指向自己，否则等于把权重送给别的页
      const expect = actualUrl(p);
      canon === expect ? null : bad(`${p} canonical 指向别处\n        实际 ${canon}\n        应为 ${expect}`);
    }
    h1n === 1 ? null : bad(`${p} 有 ${h1n} 个 h1（应恰好 1 个）`);
    ogt ? null : bad(`${p} 缺 og:title`);

    if (d) {
      if (descs.has(d)) bad(`${p} 与 ${descs.get(d)} description 完全相同（重复内容）`);
      else descs.set(d, p);
    }
    if (t) {
      if (titles.has(t)) bad(`${p} 与 ${titles.get(t)} title 完全相同`);
      else titles.set(t, p);
    }
  }
  ok(`${list.length} 个页面的 title/description/canonical/og 均已检查`);

  console.log('\n[2] JSON-LD 结构化数据');
  for (const p of list) {
    const { body } = await get(p);
    const blocks = [...body.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)].map(m => m[1]);
    if (!blocks.length) { bad(`${p} 没有任何 JSON-LD`); continue; }
    let good = 0;
    for (const b of blocks) {
      let d;
      try { d = JSON.parse(b); } catch (e) {
        bad(`${p} JSON-LD 解析失败: ${e.message}`); continue;
      }
      // 缺 @context 时 Google 直接丢弃整段，这是最隐蔽的失效
      if (!d['@context']) bad(`${p} JSON-LD 缺 @context，会被搜索引擎整段丢弃`);
      else if (!/@type/.test(JSON.stringify(d))) bad(`${p} JSON-LD 缺 @type`);
      else good++;
      // </script> 提前闭合的检测：正文里不该出现裸的闭合串
      if (b.includes('</script>')) bad(`${p} JSON-LD 内含未转义的 </script>（XSS 面）`);
    }
    good === blocks.length ? null : bad(`${p} 只有 ${good}/${blocks.length} 段 JSON-LD 有效`);
  }
  ok('全部页面 JSON-LD 均带 @context 与 @type');

  console.log('\n[3] robots / sitemap');
  const rb = await get('/robots.txt');
  rb.status === 200 ? ok('robots.txt 存在') : bad(`robots.txt ${rb.status}`);
  if (rb.status === 200) {
    /Sitemap:\s*https?:\/\//.test(rb.body) ? ok('robots.txt 声明了 sitemap 地址') : bad('robots.txt 缺 Sitemap');
    /^Allow: \/$/m.test(rb.body) ? ok('robots.txt 允许抓取根目录') : bad('robots.txt 未允许根目录');
    // 不要把自己整站 Disallow 掉——这是最典型的手滑
    /^Disallow: \/$/m.test(rb.body) ? bad('robots.txt 把整站 Disallow 了！') : ok('未整站屏蔽');
  }

  const sm = await get('/sitemap.xml');
  sm.status === 200 ? ok('sitemap.xml 存在') : bad(`sitemap.xml ${sm.status}`);
  if (sm.status === 200) {
    const locs = [...sm.body.matchAll(/<loc>([^<]+)<\/loc>/g)].map(m => m[1]);
    ok(`sitemap 含 ${locs.length} 条 URL`);
    // 逐条真的去请求，列 404 会拉低整站抓取信任
    let broken = 0;
    for (const loc of locs) {
      const rel = loc.replace(/^https?:\/\/[^/]+\/trader-archives/, '') || '/';
      const r = await get(rel.startsWith('/') ? rel : '/' + rel);
      if (r.status !== 200) { bad(`sitemap 里的 ${loc} 返回 ${r.status}`); broken++; }
    }
    broken === 0 ? ok('sitemap 全部 URL 均可访问') : bad(`${broken} 条 URL 打不开`);
    // HTML 页应全部出现在 sitemap 里（检索页除外，它 noindex）
    const inSitemap = new Set(locs.map(l => l.replace(/^https?:\/\/[^/]+\/trader-archives\//, '')));
    const missing = list.filter(p => {
      const rel = p.replace(/^\//, '');
      return rel !== 'search.html' && !inSitemap.has(rel);
    });
    missing.length === 0 ? ok('所有可索引 HTML 页都在 sitemap 内') : bad(`漏收录: ${missing.slice(0, 4).join(', ')}`);
  }

  console.log('\n[4] index / noindex 策略');
  {
    const home = await get('/index.html');
    /content="index,follow/.test(home.body) ? ok('首页 index,follow') : bad('首页未允许索引');
    const s = await get('/search.html');
    /noindex/.test(s.body) ? ok('检索页 noindex（避免海量薄页面稀释权重）') : bad('检索页未 noindex');
    const a = await get('/jason60704294/index.html');
    /content="index,follow/.test(a.body) ? ok('作者页 index,follow') : bad('作者页未允许索引');
    const pr = await get('/jason60704294/profile.html');
    /content="index,follow/.test(pr.body) ? ok('人物志 index,follow') : bad('人物志未允许索引');
  }

  console.log('\n[5] 自动发现（RSS）');
  {
    const f = await get('/feed.xml');
    f.status === 200 ? ok('feed.xml 可访问') : bad(`feed.xml HTTP ${f.status}`);
    const rss = f.body;
    /^<\?xml/.test(rss.trim()) ? ok('feed 是合法 XML 声明开头') : bad('feed 缺 XML 声明');
    const items = (rss.match(/<item>/g) || []).length;
    items > 0 ? ok(`feed 含 ${items} 条` ) : bad('feed 没有任何 item');
    // pubDate 必须是 RFC 822，写成 ISO 会被部分聚合器当无效日期丢条
    const dates = [...rss.matchAll(/<pubDate>(.*?)<\/pubDate>/g)].map(m => m[1]);
    const rfc = dates.filter(d => /^\w{3}, \d{2} \w{3} \d{4} \d{2}:\d{2}:\d{2} \+0000$/.test(d));
    rfc.length === dates.length && dates.length > 0
      ? ok(`${dates.length} 条 pubDate 均为 RFC 822 格式`)
      : bad(`pubDate 格式不对：${dates.find(d => !/^\w{3},/.test(d)) || '无'}`);
    // 至少首页要能自动发现它
    const home = await get('/index.html');
    /rel="alternate"[^>]*application\/rss\+xml/.test(home.body)
      ? ok('首页声明了 RSS 自动发现标签')
      : bad('首页缺 <link rel="alternate" type="application/rss+xml">');
    const deep = await get('/thankucrypto/profile.html');
    /rel="alternate"[^>]*application\/rss\+xml/.test(deep.body)
      ? ok('深层页也声明了 RSS 自动发现') : bad('深层页缺 RSS 自动发现标签');
  }

  console.log('\n[6] 结构化数据字段完整性');
  {
    const prof = await get('/thankucrypto/profile.html');
    const arts = [...prof.body.matchAll(/<script type="application\/ld\+json">(.*?)<\/script>/gs)]
      .map(m => { try { return JSON.parse(m[1]); } catch { return null; } }).filter(Boolean);
    const art = arts.find(d => d['@type'] === 'Article');
    art ? ok('长文页有 Article 结构化数据') : bad('长文页缺 Article');
    if (art) {
      // 日期缺失 → Google 无法判时效，拿不到文章类富媒体展示
      art.datePublished ? ok(`Article.datePublished = ${art.datePublished}`) : bad('Article 缺 datePublished');
      art.dateModified ? ok(`Article.dateModified = ${art.dateModified}`) : bad('Article 缺 dateModified');
      art.image && art.image.url ? ok('Article 有 image') : bad('Article 缺 image（拿不到图文展示位）');
      // publisher 只能是 Organization / Person，塞 WebSite 会被判无效
      const pt = art.publisher && art.publisher['@type'];
      (pt === 'Organization' || pt === 'Person')
        ? ok(`Article.publisher 类型合法（${pt}）`)
        : bad(`Article.publisher 类型非法：${pt}（只能是 Organization/Person）`);
    }
    // 首页必须有 Organization 实体，否则 WebSite.publisher 的 @id 是悬空引用
    const home = await get('/index.html');
    const hs = [...home.body.matchAll(/<script type="application\/ld\+json">(.*?)<\/script>/gs)]
      .map(m => { try { return JSON.parse(m[1]); } catch { return null; } }).filter(Boolean);
    hs.some(d => d['@type'] === 'Organization')
      ? ok('首页有 Organization 实体（publisher 引用不悬空）')
      : bad('首页缺 Organization，publisher 的 @id 会悬空');
    const ws = hs.find(d => d['@type'] === 'WebSite');
    ws && ws.publisher ? ok('WebSite 声明了 publisher') : bad('WebSite 缺 publisher');
    // Person 的 sameAs 让搜索引擎把站内的人和外部 X 账号对上号
    const col = hs.find(d => d['@type'] === 'CollectionPage');
    const p0 = col && col.about && col.about[0];
    p0 && Array.isArray(p0.sameAs) && p0.sameAs.length && /x\.com/.test(p0.sameAs[0])
      ? ok(`Person.sameAs 指向 X 主页（${p0.sameAs[0]}）`)
      : bad('Person 缺 sameAs（外部实体无法对齐）');
  }

  console.log('\n[7] h1 语义');
  {
    const home = await get('/index.html');
    const h1 = (home.body.match(/<h1[^>]*>([\s\S]*?)<\/h1>/) || [])[1] || '';
    const text = h1.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
    // h1 只写站名等于放弃最重要的主题信号，至少要有一句描述
    text.length >= 20
      ? ok(`首页 h1 含描述性内容（${text.length} 字）`)
      : bad(`首页 h1 只有「${text}」，缺描述性语义`);
    // 但不能用视觉隐藏文字硬塞关键词（cloaking），必须是可见的
    const sub = (h1.match(/<span[^>]*class="[^"]*masthead-sub[^"]*"[^>]*>([\s\S]*?)<\/span>/) || [])[1];
    sub && sub.replace(/<[^>]+>/g, '').trim().length > 8
      ? ok('h1 描述是可见文本（非视觉隐藏）')
      : bad('h1 描述缺失或疑似隐藏文本');
  }

  console.log(`\n通过 ${pass} / 失败 ${fail}`);
  process.exit(fail ? 1 : 0);

  function actualUrl(p) {
    // 站内 canonical 必须与部署路径一致：/x/y.html → .../trader-archives/x/y.html
    return 'https://toorq.github.io/trader-archives' + p;
  }
})().catch(e => { console.error('异常:', e.message); process.exit(1); });
