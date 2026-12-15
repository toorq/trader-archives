/* 捐助模块专项校验：图片真的能加载、位置正确、窄屏不溢出、深浅色都可读。

   改版后捐助从页脚移到了左侧栏（.rail-donate），窄屏无侧栏时回落到页脚
   <details class="donate">。所以选择器不能写死其中一处，必须按视口判断
   「这一屏该出现哪一个」，否则一改布局这个脚本就整片红。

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

async function open(url, width = 1440, height = 900, scheme = 'dark') {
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
    const ready = await ev(`!!document.querySelector('[data-donate]') && document.readyState !== 'loading'`);
    if (ready) break;
    await new Promise(r => setTimeout(r, 250));
    waited += 250;
  }
  return { ev, errs, waitMs: waited, close: () => { try { ws.close(); } catch (e) {} httpJson('/json/close/' + t.id, 'PUT').catch(() => {}); } };
}

// 宽屏查侧栏版，窄屏查页脚版。返回「当前可见的那个」的描述对象。
const VISIBLE_DONATE = `(() => {
  const rail = document.querySelector('.rail-donate[data-donate="rail"]');
  const foot = document.querySelector('footer details.donate');
  const shown = (el) => el && el.getBoundingClientRect().width > 0 &&
                        getComputedStyle(el).display !== 'none' &&
                        (el.offsetParent !== null || getComputedStyle(el).position === 'fixed');
  return { rail: shown(rail) ? 'rail' : null, foot: shown(foot) ? 'foot' : null };
})()`;

(async () => {
  // ---------- 宽屏：必须走侧栏 ----------
  console.log('[宽屏 1440 · 侧栏版]');
  const pages = [
    ['首页', '/index.html'],
    ['检索页', '/search.html'],
    ['作者页', '/jason60704294/index.html'],
    ['人物志', '/jason60704294/profile.html'],
    ['系统文', '/jason60704294/system.html'],
  ];
  for (const [label, path] of pages) {
    const p = await open(BASE + path, 1440, 900);
    const which = await p.ev(VISIBLE_DONATE);
    if (!which || (!which.rail && !which.foot)) {
      bad(`${label} 找不到可见的捐助模块（等 ${p.waitMs}ms）`); p.close(); continue;
    }
    which.rail ? ok(`${label} 捐助在侧栏`) : bad(`${label} 宽屏捐助跑到页脚了（应为侧栏）`);
    which.rail && which.foot ? bad(`${label} 侧栏和页脚同时可见，出现两个二维码`) : null;

    const d = await p.ev(`(() => {
      const det = document.querySelector('.rail-donate[data-donate="rail"]');
      const img = det.querySelector('img');
      const r = img.getBoundingClientRect();
      const railR = document.querySelector('.rail').getBoundingClientRect();
      return new Promise(res => {
        const done = () => res({
          src: img.getAttribute('src'),
          naturalW: img.naturalWidth, naturalH: img.naturalHeight,
          complete: img.complete, alt: img.getAttribute('alt'),
          renderW: Math.round(r.width), renderH: Math.round(r.height),
          // 在首屏内且完整可见（不被侧栏底边裁掉）
          inViewport: r.top >= 0 && r.bottom <= innerHeight + 1,
          insideRail: r.left >= railR.left - 1 && r.right <= railR.right + 1,
          headText: det.querySelector('.rd-h').textContent.replace(/\\s+/g, ' ').trim(),
          copyLen: det.querySelector('.rd-copy').textContent.trim().length,
          bg: getComputedStyle(img).backgroundColor,
        });
        if (img.complete && img.naturalWidth > 0) return setTimeout(done, 120);
        let n = 0;
        const timer = setInterval(() => {
          n++;
          if ((img.complete && img.naturalWidth > 0) || n > 40) { clearInterval(timer); done(); }
        }, 50);
      });
    })()`);
    d.naturalW > 0 ? ok(`${label} 图片真实加载 ${d.naturalW}×${d.naturalH}`) : bad(`${label} 图片未加载（404 或 CSP 拦截）src=${d.src}`);
    d.renderW >= 150 ? ok(`${label} 二维码显示 ${d.renderW}×${d.renderH}px（足够扫码）`) : bad(`${label} 二维码过小 ${d.renderW}px`);
    d.inViewport ? ok(`${label} 二维码在首屏内可见，无需滚动`) : bad(`${label} 二维码被挤出首屏（改版的核心目的没达成）`);
    d.insideRail ? ok(`${label} 二维码在侧栏边界内`) : bad(`${label} 二维码溢出侧栏`);
    d.bg === 'rgb(255, 255, 255)' ? ok(`${label} 二维码底色纯白（扫码需要）`) : bad(`${label} 二维码底色 ${d.bg}`);
    d.alt && d.alt.length ? ok(`${label} 有 alt`) : bad(`${label} 缺 alt`);
    d.headText.includes('咖啡') ? ok(`${label} 标题文案：${d.headText}`) : bad(`${label} 标题异常：${d.headText}`);
    d.copyLen > 20 ? ok(`${label} 说明文案 ${d.copyLen} 字`) : bad(`${label} 说明文案过短`);
    p.errs.length ? bad(`${label} JS 异常: ${p.errs[0]}`) : ok(`${label} 无 JS 异常`);
    p.close();
  }

  // ---------- 窄屏：必须回落到页脚 <details>，且能展开 ----------
  console.log('\n[窄屏 390 · 页脚版]');
  let p = await open(BASE + '/jason60704294/profile.html', 390, 844);
  const which = await p.ev(VISIBLE_DONATE);
  which && which.foot ? ok('窄屏捐助回落到页脚') : bad('窄屏没有捐助入口');
  !which || !which.rail ? ok('窄屏侧栏版已隐藏（不重复）') : bad('窄屏仍有侧栏版捐助');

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
        naturalW: img.naturalWidth,
      });
    }, 400));
  })()`);
  console.log(`  模块宽 ${m.detW}px · 图宽 ${m.imgW}px · 布局 ${m.flexDir}`);
  m.overflow <= 0 ? ok('390px 无横向溢出') : bad(`390px 溢出 ${m.overflow}px`);
  m.imgW <= m.detW ? ok('图片不撑破容器') : bad(`图片 ${m.imgW} > 容器 ${m.detW}`);
  m.flexDir === 'column' ? ok('窄屏改为纵向堆叠') : bad(`窄屏布局 ${m.flexDir}`);
  m.naturalW > 0 ? ok('窄屏图片也真实加载') : bad('窄屏图片未加载');
  p.close();

  // ---------- 展开/收起交互（页脚版） ----------
  console.log('\n[页脚版展开交互]');
  p = await open(BASE + '/index.html', 390, 844);
  const click = await p.ev(`(() => {
    const det = document.querySelector('footer details.donate');
    const sum = det.querySelector('summary');
    const before = det.getBoundingClientRect().height;
    const wasOpen = det.open;
    sum.click();
    return new Promise(r => setTimeout(() => {
      const img = det.querySelector('img');
      r({
        wasOpen, before: Math.round(before),
        after: Math.round(det.getBoundingClientRect().height),
        open: det.open,
        imgW: Math.round(img.getBoundingClientRect().width),
        imgVisible: img.getBoundingClientRect().width > 0 && img.naturalWidth > 0,
        copyText: det.querySelector('.donate-copy') ? det.querySelector('.donate-copy').textContent.replace(/\\s+/g,' ').trim().slice(0, 40) : null,
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      });
    }, 400));
  })()`);
  console.log(`  收起 ${click.before}px → 展开 ${click.after}px · 图宽 ${click.imgW}px`);
  click.wasOpen === false ? ok('默认收起') : bad('默认未收起');
  click.before < 80 ? ok(`收起态 ${click.before}px 不占版面`) : bad(`收起态过高 ${click.before}px`);
  click.open ? ok('点击后展开') : bad('点击后未展开');
  click.after > click.before + 150 ? ok(`展开后高度 +${click.after - click.before}px`) : bad('展开后没有内容');
  click.imgVisible ? ok(`二维码可见 ${click.imgW}px`) : bad('二维码不可见');
  click.copyText && click.copyText.length > 10 ? ok('说明文案已渲染') : bad('说明文案缺失');
  click.overflow <= 0 ? ok('展开后无横向溢出') : bad(`展开后溢出 ${click.overflow}px`);

  const close = await p.ev(`(() => {
    const det = document.querySelector('footer details.donate');
    det.querySelector('summary').click();
    return new Promise(r => setTimeout(() => r(det.open), 300));
  })()`);
  close === false ? ok('再次点击可收起') : bad('无法收起');
  p.close();

  // ---------- 浅色主题 ----------
  console.log('\n[浅色主题]');
  p = await open(BASE + '/index.html', 1440, 900, 'light');
  const lt = await p.ev(`(() => {
    const det = document.querySelector('.rail-donate[data-donate="rail"]');
    const head = det.querySelector('.rd-h');
    const copy = det.querySelector('.rd-copy');
    return {
      headColor: getComputedStyle(head).color,
      copyColor: getComputedStyle(copy).color,
      detBg: getComputedStyle(det).backgroundColor,
    };
  })()`);
  console.log(`  标题色 ${lt.headColor} · 文案色 ${lt.copyColor} · 卡片底 ${lt.detBg}`);
  lt.headColor !== lt.copyColor ? ok('标题与文案有层次区分') : bad('标题与文案同色');
  p.close();

  console.log(`\n通过 ${pass} / 失败 ${fail}`);
  process.exit(fail ? 1 : 0);
})();
