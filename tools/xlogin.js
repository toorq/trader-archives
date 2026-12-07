#!/usr/bin/env node
/*
 * 一次性登录工具：开一个持久的 Chrome profile，人工登录，之后复用。
 *
 * 关键设计：不读取、不复制、不打印 cookie。
 * 登录态完全由 Chrome 自己存在 --user-data-dir 指向的目录里，脚本只负责
 * 「开窗口」和「查状态」。好处是：
 *   · 不经过 shell、不进日志、不会被误提交到 git
 *   · X 刷新 cookie 时浏览器自己处理，不会因为手抄的字符串过期而失败
 *
 * 用法：
 *   node tools/xlogin.js                  # 开窗口登录（首次）
 *   node tools/xlogin.js --check          # 只看登录状态，不开窗口
 *   node tools/xlogin.js --profile 路径   # 指定 profile 目录
 *
 * 登录完之后**不要关浏览器**，留着给 browser_collect.js 用；
 * 或者关掉也行 —— 下次 browser_collect.js 用同一个 --profile 启动就能复用登录态。
 */

const http = require('http');
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

function arg(name, def = null) {
  const i = process.argv.indexOf(`--${name}`);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : def;
}
function flag(name) {
  return process.argv.includes(`--${name}`);
}

const PORT = Number(process.env.CDP_PORT || 9222);
const PROFILE = path.resolve(arg('profile', '.xprofile'));
const PROXY = process.env.BROWSER_PROXY || 'http://127.0.0.1:7890';

const CHROME_CANDIDATES = [
  'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
  process.env.LOCALAPPDATA + '\\Google\\Chrome\\Application\\chrome.exe',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
];

function findChrome() {
  for (const p of CHROME_CANDIDATES) {
    if (p && fs.existsSync(p)) return p;
  }
  return null;
}

function cdp(pathname) {
  return new Promise((resolve, reject) => {
    const req = http.request(
      { host: '127.0.0.1', port: PORT, path: pathname, method: 'GET' },
      (res) => {
        let d = '';
        res.on('data', (c) => (d += c));
        res.on('end', () => {
          try {
            resolve(JSON.parse(d));
          } catch {
            reject(new Error(d.slice(0, 120)));
          }
        });
      }
    );
    req.on('error', reject);
    req.end();
  });
}

/** 等在终端按回车。用 readline 而不是同步读 stdin —— Windows 下同步读会把
 *  管道输入也吃掉，导致非交互运行时行为诡异。非 TTY（如 CI）直接跳过等待。 */
function promptEnter(text) {
  if (!process.stdin.isTTY) {
    console.log('[login] 非交互环境，跳过等待。');
    return Promise.resolve();
  }
  return new Promise((resolve) => {
    const rl = require('readline').createInterface({
      input: process.stdin,
      output: process.stdout,
    });
    rl.question(text, () => {
      rl.close();
      resolve();
    });
  });
}

/** 用 CDP 检查某个标签页里 x.com 的登录态。
 *  判断依据是「能不能看到自己的账号菜单」以及「时间线有没有加载出推文」，
 *  而不是解析 cookie —— cookie 名和格式都改过好几轮了。 */
async function checkLogin() {
  const targets = await cdp('/json/list');
  const page = targets.find((t) => t.type === 'page' && t.webSocketDebuggerUrl);
  if (!page) return { ok: false, reason: '没有可用的标签页' };

  let WebSocket;
  try {
    WebSocket = require('ws');
  } catch {
    return { ok: false, reason: '缺少依赖 ws（npm install ws）' };
  }

  const ws = new WebSocket(page.webSocketDebuggerUrl, { perMessageDeflate: false });
  let id = 0;
  const pending = new Map();
  const send = (method, params) =>
    new Promise((resolve) => {
      const i = ++id;
      pending.set(i, resolve);
      ws.send(JSON.stringify({ id: i, method, params }));
    });
  ws.on('message', (raw) => {
    const m = JSON.parse(raw);
    if (m.id && pending.has(m.id)) {
      pending.get(m.id)(m.result);
      pending.delete(m.id);
    }
  });
  await new Promise((r) => ws.on('open', r));
  await send('Runtime.enable');
  await send('Page.navigate', { url: 'https://x.com/home' });
  await new Promise((r) => setTimeout(r, 9000));

  const r = await send('Runtime.evaluate', {
    expression: `(() => {
      const txt = document.body.innerText || '';
      const arts = document.querySelectorAll('article[data-testid="tweet"]').length;
      const side = document.querySelector('[data-testid="SideNav_AccountSwitcher_Button"]');
      return {
        articles: arts,
        accountMenu: !!side,
        handleText: side ? side.innerText.replace(/\\n/g, ' ').slice(0, 60) : '',
        url: location.href,
        hasLoginForm: !!document.querySelector('input[name="text"]'),
        snippet: txt.slice(0, 120).replace(/\\n/g, ' '),
      };
    })()`,
    returnByValue: true,
  });
  ws.close();
  const v = r?.result?.value || {};
  // 时间线有内容 + 存在账号菜单 = 确实登录了。只有菜单没推文可能是网络问题，单独报。
  if (v.articles > 0 && v.accountMenu) {
    return { ok: true, ...v };
  }
  if (v.accountMenu && v.articles === 0) {
    return { ok: false, reason: '已登录但时间线没加载出推文（检查代理）', ...v };
  }
  return { ok: false, reason: '未登录', ...v };
}

async function main() {
  if (flag('check')) {
    try {
      const s = await checkLogin();
      console.log(JSON.stringify(s, null, 2));
      process.exit(s.ok ? 0 : 1);
    } catch (e) {
      console.error(`连不上 CDP (127.0.0.1:${PORT})：${e.message}`);
      console.error('浏览器没在运行。先执行 node tools/xlogin.js 打开登录窗口，或让 browser_collect.js 自己启动。');
      process.exit(2);
    }
  }

  const chrome = findChrome();
  if (!chrome) {
    console.error('找不到 Chrome，请手动指定或用 --profile 配合已安装的浏览器。');
    process.exit(1);
  }
  if (!fs.existsSync(PROFILE)) fs.mkdirSync(PROFILE, { recursive: true });

  // 已在跑就直接复用，避免两个实例抢同一个 profile（Chrome 会拒绝）
  try {
    const v = await cdp('/json/version');
    console.log(`[login] 已有浏览器在运行：${v.Browser}`);
    console.log('[login] 直接在这个窗口里登录即可（若已是登录态可忽略）');
    const s = await checkLogin();
    console.log(s.ok ? `[login] 已登录：${s.handleText}` : `[login] ${s.reason}`);
    process.exit(s.ok ? 0 : 1);
  } catch {
    // 没在跑，往下启动
  }

  const UA =
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36';

  const args = [
    `--remote-debugging-port=${PORT}`,
    `--user-data-dir=${PROFILE}`,
    `--proxy-server=${PROXY}`,
    `--user-agent=${UA}`,
    '--disable-blink-features=AutomationControlled',
    '--no-first-run',
    '--no-default-browser-check',
    // 关掉「Chrome 正受自动测试软件控制」的提示条，不影响登录功能
    '--disable-infobars',
    'https://x.com/home',
  ];

  console.log(`[login] profile: ${PROFILE}`);
  console.log(`[login] 代理   : ${PROXY}`);
  console.log('[login] 正在打开浏览器窗口，请在窗口里用你的账号登录。');
  console.log('[login] 登录完成后回到这里按回车，脚本会检查一次登录状态。');
  console.log('[login] （直接关掉窗口也行，登录态已经存进 profile 了）');

  const child = spawn(chrome, args, { detached: true, stdio: 'ignore' });
  child.unref();

  // 等窗口起来 + 首屏加载。X 的登录页比较重，6 秒内检查往往是「未登录」，
  // 所以这里先给足时间，再问一次「登好了吗」，避免把人搞糊涂。
  await new Promise((r) => setTimeout(r, 8000));
  let status = null;
  try {
    status = await checkLogin();
  } catch (e) {
    console.error(`[login] 检查状态失败：${e.message}`);
  }

  if (status?.ok) {
    console.log(`\n[login] ✓ 已登录：${status.handleText}`);
    console.log('[login] 现在可以抓取了：');
    console.log('        node tools/browser_collect.js --handle <screen_name>');
    return;
  }

  console.log(`\n[login] 当前还未登录（${status?.reason || '未知'}）。`);
  await promptEnter('[login] 在浏览器窗口里登录完成后，按回车检查状态... ');

  try {
    status = await checkLogin();
  } catch (e) {
    console.error(`[login] 检查状态失败：${e.message}`);
    return;
  }
  if (status?.ok) {
    console.log(`[login] ✓ 已登录：${status.handleText}`);
    console.log('[login] 现在可以抓取了：');
    console.log('        node tools/browser_collect.js --handle <screen_name>');
  } else {
    console.log(`[login] 仍未检测到登录（${status?.reason || '未知'}）。`);
    console.log('[login] 可以再执行一次 node tools/xlogin.js --check 复查。');
  }
}

main().catch((e) => {
  console.error('[login] 失败:', e.message);
  process.exit(1);
});
