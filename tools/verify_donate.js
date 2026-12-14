/* 捐助模块专项校验：图片真的能加载、展开交互可用、窄屏不溢出、深浅色都可读。
   BASE=http://127.0.0.1:8000 node tools/verify_donate.js
*/
const http = require('http');
const WebSocket = require('ws');

const PORT = Number(process.env.CDP_PORT || 9333);
const BASE = process.env.BASE || 'http://127.0.0.1:8000';

let pass = 0, fail = 0;
const ok = (m) => { pass++; console.log('  ok  ' + m); };
const bad = (m) => { fail++; console.log('  FAIL ' + m); };

function httpJson(p, method = 'GET') {
  return new Promise((res, rej) => {
    const req = http.request({ host: '127.0.0.1', port: PORT, path: p, method }, r => {
      let b = ''; r.on('data', c => (b += c));
      r.on('end', () => { try { res(JSON.parse(b)); } catch (e) { rej(new Error(b.slice(0, 300))); } });
    });
    req.on('error', rej); req.end();
  });
}

async function open(url, width = 1265, height = 900, scheme = 'dark') {
  const t = await httpJson('/json/new?about:blank', 'PUT');
  const ws = new WebSocket(t.webSocketDebuggerUrl, { perMessageDeflate: false });
  await new Promise((r, j) => { ws.on('open', r); ws.on('error', j); });
  let id = 0; const pend = new Map(); const errs = [];
  ws.on('message', m => {
    const msg = JSON.parse(m);
    if (msg.id && pend.has(msg.id)) { pend.get(msg.id)(msg); pend.delete(msg.id); }
    if (msg.method === 'Runtime.exceptionThrown') errs.push(msg.params.exceptionDetails.text);
  });
  const send = (method, params) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  await send('Runtime.enable'); await send('Page.enable');
  if (process.env.NOCACHE) await send('Network.setCacheDisabled', { cacheDisabled: true });
  await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: width < 500 });
  await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: scheme }] });
  await send('Page.navigate', { url });
  // 等页面真正具备捐助模块再返回，而不是固定 sleep。
  // 教训：原来固定等 1100ms，本地够用；打线上时 system.html 首页要拉的东西
  // 更多，1.1s 时 body 还只有 1.2KB（只有外壳），于是误报「缺捐助模块」。
  // 固定延时在跨网络环境必然不稳，改成轮询到条件满足。
  const ev = async (expr) => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    if (r.result && r.result.exceptionDetails) return undefined;
    return r.result && r.result.result ? r.result.result.value : undefined;
  };
  let waited = 0;
  while (waited < 20000) {
    const ready = await ev(`!!document.querySelector('footer details.donate') && document.readyState !== 'loading'`);
    if (ready) break;
    await new Promise(r => setTimeout(r, 250));
    waited += 250;
  }
  return { ev, errs, waitMs: waited, close: () => { try { ws.close(); } catch (e) {} httpJson('/json/close/' + t.id, 'PUT').catch(() => {}); } };
}

(async () => {
  // 每个页型都查：图片真的加载出来（naturalWidth > 0 才算，否则是 404/CSP 拦截）
  const pages = [
    ['首页', '/index.html'],
    ['检索页', '/search.html'],
    ['作者页', '/jason60704294/index.html'],
    ['人物志', '/jason60704294/profile.html'],
    ['系统文', '/jason60704294/system.html'],
  ];

  console.log('[图片加载 · 控件存在]');
  for (const [label, path] of pages) {
    const p = await open(BASE + path);
    // 关键：details 收起 + loading="lazy" 时浏览器根本不会发图片请求，
    // naturalWidth 恒为 0。必须先展开再等加载，否则测的是「懒惰加载有没有偷懒」，
    // 不是「图片能不能加载」。
    const d = await p.ev(`(() => {
      const det = document.querySelector('footer details.donate');
      if (!det) return { hasDet: false };
      const img = det.querySelector('img');
      const sum = det.querySelector('summary');
      const collapsedH = Math.round(det.getBoundingClientRect().height);
      const wasOpen = det.open;
      det.open = true;
      return new Promise(r => {
        const done = () => r({
          hasDet: true, hasSummary: !!sum,
          summaryText: sum.textContent.replace(/\\s+/g,' ').trim(),
          src: img.getAttribute('src'),
          naturalW: img.naturalWidth, naturalH: img.naturalHeight,
          complete: img.complete, alt: img.getAttribute('alt'),
          open: wasOpen, detH: collapsedH,
          renderW: Math.round(img.getBoundingClientRect().width),
        });
        if (img.complete && img.naturalWidth > 0) return setTimeout(done, 120);
        let n = 0;
        const timer = setInterval(() => {
          n++;
          if ((img.complete && img.naturalWidth > 0) || n > 40) { clearInterval(timer); done(); }
        }, 50);
      });
    })()`);
    if (!d.hasDet) { bad(`${label} 缺捐助模块（等 ${p.waitMs}ms 后仍无，可能页面未加载完或未部署）`); p.close(); continue; }
    console.log(`  ${label}: src=${d.src} 实际=${d.naturalW}x${d.naturalH} complete=${d.complete} 显示宽=${d.renderW}px 等待=${p.waitMs}ms`);
    ok(`${label} 有捐助模块`);
    d.hasSummary && d.summaryText ? ok(`${label} 摘要可点：${d.summaryText}`) : bad(`${label} 摘要缺失`);
    d.naturalW > 0 ? ok(`${label} 图片真实加载 ${d.naturalW}x${d.naturalH}`) : bad(`${label} 图片未加载（404 或 CSP 拦截）`);
    d.renderW > 0 ? ok(`${label} 图片可见 ${d.renderW}px`) : bad(`${label} 图片不可见`);
    d.alt && d.alt.length > 0 ? ok(`${label} 有 alt 文本`) : bad(`${label} 缺 alt`);
    d.open === false ? ok(`${label} 默认收起（高 ${d.detH}px）`) : bad(`${label} 默认未收起`);
    d.detH < 100 ? ok(`${label} 收起态不占版面`) : bad(`${label} 收起态过高 ${d.detH}px`);
    p.errs.length ? bad(`${label} JS 异常: ${p.errs[0]}`) : ok(`${label} 无 JS 异常`);
    p.close();
  }

  // 展开交互
  console.log('\n[展开交互]');
  let p = await open(BASE + '/jason60704294/profile.html');
  const click = await p.ev(`(() => {
    const det = document.querySelector('footer details.donate');
    const sum = det.querySelector('summary');
    const before = det.getBoundingClientRect().height;
    sum.click();
    return new Promise(r => setTimeout(() => {
      const img = det.querySelector('img');
      const copy = det.querySelector('.donate-copy');
      r({
        before: Math.round(before),
        after: Math.round(det.getBoundingClientRect().height),
        open: det.open,
        imgW: Math.round(img.getBoundingClientRect().width),
        imgVisible: img.getBoundingClientRect().width > 0 && img.naturalWidth > 0,
        copyText: copy ? copy.textContent.replace(/\\s+/g,' ').trim().slice(0, 60) : null,
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      });
    }, 350));
  })()`);
  console.log(`  收起 ${click.before}px → 展开 ${click.after}px · 图宽 ${click.imgW}px`);
  console.log(`  文案: ${click.copyText}...`);
  click.open ? ok('点击后展开') : bad('点击后未展开');
  click.after > click.before + 150 ? ok(`展开后高度增加 ${click.after - click.before}px`) : bad('展开后没有内容');
  click.imgVisible ? ok(`二维码可见 ${click.imgW}px 宽`) : bad('二维码不可见');
  click.copyText && click.copyText.length > 10 ? ok('说明文案已渲染') : bad('说明文案缺失');
  click.overflow <= 0 ? ok('展开后无横向溢出') : bad(`展开后溢出 ${click.overflow}px`);

  // 再点一次应能收起
  const close = await p.ev(`(() => {
    const det = document.querySelector('footer details.donate');
    det.querySelector('summary').click();
    return new Promise(r => setTimeout(() => r(det.open), 300));
  })()`);
  close === false ? ok('再次点击可收起') : bad('无法收起');
  p.errs.length ? bad('JS 异常') : ok('无 JS 异常');
  p.close();

  // 窄屏
  console.log('\n[390px 窄屏]');
  p = await open(BASE + '/jason60704294/profile.html', 390, 900);
  const m = await p.ev(`(() => {
    const det = document.querySelector('footer details.donate');
    det.open = true;
    return new Promise(r => setTimeout(() => {
      const img = det.querySelector('img');
      const body = det.querySelector('.donate-body');
      r({
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        imgW: Math.round(img.getBoundingClientRect().width),
        detW: Math.round(det.getBoundingClientRect().width),
        flexDir: getComputedStyle(body).flexDirection,
      });
    }, 300));
  })()`);
  console.log(`  模块宽 ${m.detW}px · 图宽 ${m.imgW}px · 布局 ${m.flexDir}`);
  m.overflow <= 0 ? ok('390px 无横向溢出') : bad(`390px 溢出 ${m.overflow}px`);
  m.imgW <= m.detW ? ok('图片不撑破容器') : bad(`图片 ${m.imgW} > 容器 ${m.detW}`);
  m.flexDir === 'column' ? ok('窄屏改为纵向堆叠') : bad(`窄屏布局 ${m.flexDir}`);
  p.close();

  // 浅色主题可读性
  console.log('\n[浅色主题]');
  p = await open(BASE + '/index.html', 1265, 900, 'light');
  const lt = await p.ev(`(() => {
    const det = document.querySelector('footer details.donate');
    det.open = true;
    const sum = det.querySelector('summary');
    const copy = det.querySelector('.donate-copy');
    const img = det.querySelector('img');
    const cs = getComputedStyle;
    return {
      summaryColor: cs(sum).color,
      copyColor: cs(copy).color,
      detBg: cs(det).backgroundColor,
      imgBg: cs(img).backgroundColor,
      imgBorder: cs(img).borderColor,
    };
  })()`);
  console.log(`  摘要色 ${lt.summaryColor} · 正文色 ${lt.copyColor} · 模块底 ${lt.detBg} · 图底 ${lt.imgBg}`);
  lt.imgBg === 'rgb(255, 255, 255)' ? ok('二维码底色纯白（扫码识别需要）') : bad(`二维码底色 ${lt.imgBg}`);
  lt.summaryColor !== lt.detBg ? ok('摘要文字与背景有对比') : bad('摘要文字与背景同色');
  p.close();

  console.log(`\n通过 ${pass} / 失败 ${fail}`);
  process.exit(fail ? 1 : 0);
})();
