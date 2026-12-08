#!/usr/bin/env node
/*
 * tools/browser_collect.js 的解析层单测。
 *
 * 为什么可以脱离浏览器测：真正容易出错的不是「连 CDP」，而是「从 X 那坨
 * 嵌套很深的 GraphQL 响应里正确挖出推文和游标」。这部分是纯函数，用构造
 * 数据测比真跑一遍浏览器快几百倍，而且能覆盖真跑时碰不到的边界。
 *
 * 运行：node tools/test_browser_collect.js
 * CI 里也会跑（不需要浏览器、不需要登录、不联网）。
 */

const fs = require('fs');
const path = require('path');
const assert = require('assert');

// browser_collect.js 本身已经 module.exports 了四个纯函数，
// 直接 require 即可 —— 它用 require.main === module 保护了主流程，
// 被 require 时不会真的去连浏览器。
const { harvestTweets, findCursor, toRecord, decodeBody } = require('./browser_collect.js');

// ---------- 构造贴近真实响应的数据 ----------

function mkTweet(id, opts = {}) {
  const t = {
    __typename: 'Tweet',
    rest_id: id,
    core: { user_results: { result: { core: { screen_name: 'thankUcrypto' } } } },
    legacy: {
      created_at: opts.date || 'Mon Aug 24 06:45:32 +0000 2026',
      full_text: opts.text || '推文正文内容测试一二三四五六',
      favorite_count: opts.likes ?? 966,
      retweet_count: opts.rt ?? 40,
      reply_count: opts.reply ?? 256,
      quote_count: opts.quote ?? 10,
      lang: 'zh',
      retweeted_status_result: opts.isRetweet ? { rest_id: 'orig' } : null,
    },
  };
  if (opts.views) t.views = { count: String(opts.views) };
  if (opts.note) t.note_tweet = { note_tweet_results: { result: { text: opts.note } } };
  return t;
}

/** X 有时把推文包在 TweetWithVisibilityResults 里（受限内容），有时直接给 Tweet。
 *  两种都要能取到，不然会漏掉一部分推文。 */
function wrapVisibility(tw) {
  return { __typename: 'TweetWithVisibilityResults', tweet: tw };
}

function buildPayload(tweets, bottomCursor) {
  const entries = tweets.map((tw, i) => ({
    entryId: `tweet-${i}`,
    content: {
      entryType: 'TimelineTimelineItem',
      itemContent: { itemType: 'TimelineTweet', tweet_results: { result: tw } },
    },
  }));
  if (bottomCursor) {
    entries.push({
      entryId: 'cursor-bottom-1',
      content: { entryType: 'TimelineTimelineCursor', cursorType: 'Bottom', value: bottomCursor },
    });
  }
  entries.push({
    entryId: 'cursor-top-1',
    content: { entryType: 'TimelineTimelineCursor', cursorType: 'Top', value: 'TOP_CURSOR' },
  });
  return {
    data: {
      user: {
        result: {
          timeline_v2: {
            timeline: { instructions: [{ type: 'TimelineAddEntries', entries }] },
          },
        },
      },
    },
  };
}

// ---------- 测试 ----------

const results = [];
function test(name, fn) {
  try {
    fn();
    results.push({ name, ok: true });
    console.log(`  ok   ${name}`);
  } catch (e) {
    results.push({ name, ok: false, err: e.message });
    console.log(`  FAIL ${name}`);
    console.log(`       ${e.message}`);
  }
}

console.log('harvestTweets');

test('穿透 TweetWithVisibilityResults 包装', () => {
  const p = buildPayload([wrapVisibility(mkTweet('111'))]);
  const got = harvestTweets(p);
  assert.strictEqual(got.length, 1);
  assert.strictEqual(got[0].rest_id, '111');
});

test('直接 Tweet 也能取到', () => {
  const p = buildPayload([mkTweet('222')]);
  assert.strictEqual(harvestTweets(p)[0].rest_id, '222');
});

test('包装与直接混排时都能取到', () => {
  const p = buildPayload([wrapVisibility(mkTweet('1')), mkTweet('2'), wrapVisibility(mkTweet('3'))]);
  const ids = harvestTweets(p).map((t) => t.rest_id);
  assert.deepStrictEqual(ids, ['1', '2', '3']);
});

test('同一条出现在两个分支时只保留一次', () => {
  // 置顶推 + 时间线里再次出现是真实情况，不去重会写两遍
  const tw = mkTweet('999');
  const p = { a: buildPayload([tw]), b: buildPayload([tw]) };
  assert.strictEqual(harvestTweets(p).length, 1);
});

test('没有 rest_id 的节点不算推文', () => {
  const bad = { __typename: 'Tweet', legacy: { full_text: '缺 id' } };
  assert.strictEqual(harvestTweets({ x: bad }).length, 0);
});

test('没有 legacy 的节点不算推文（模块/广告位）', () => {
  const bad = { __typename: 'Tweet', rest_id: '1' };
  assert.strictEqual(harvestTweets({ x: bad }).length, 0);
});

test('空输入不抛异常', () => {
  assert.strictEqual(harvestTweets(null).length, 0);
  assert.strictEqual(harvestTweets({}).length, 0);
  assert.strictEqual(harvestTweets([]).length, 0);
});

console.log('findCursor');

test('取 Bottom 游标', () => {
  const p = buildPayload([mkTweet('1')], 'BOTTOM_ABC');
  assert.strictEqual(findCursor(p, 'Bottom'), 'BOTTOM_ABC');
});

test('不会误取 Top 游标', () => {
  // 取错游标会往回翻，表现为「一直拿到重复内容」，很难查
  const p = buildPayload([mkTweet('1')], 'BOTTOM_ABC');
  assert.strictEqual(findCursor(p, 'Bottom'), 'BOTTOM_ABC');
  assert.notStrictEqual(findCursor(p, 'Bottom'), 'TOP_CURSOR');
});

test('没有 Bottom 游标时返回 null（到底了）', () => {
  const p = buildPayload([mkTweet('1')], null);
  assert.strictEqual(findCursor(p, 'Bottom'), null);
});

console.log('toRecord');

test('note_tweet 长文优先于被截断的 full_text', () => {
  const tw = mkTweet('1', { text: '被截断的短版本', note: '完整的长推文正文' });
  assert.strictEqual(toRecord(tw).text, '完整的长推文正文');
});

test('没有 note_tweet 时用 full_text', () => {
  const tw = mkTweet('1', { text: '普通推文正文' });
  assert.strictEqual(toRecord(tw).text, '普通推文正文');
});

test('互动量字段映射正确', () => {
  const tw = mkTweet('1', { likes: 12, rt: 3, reply: 4, quote: 5, views: 6000 });
  const r = toRecord(tw);
  assert.strictEqual(r.likeCount, 12);
  assert.strictEqual(r.retweetCount, 3);
  assert.strictEqual(r.replyCount, 4);
  assert.strictEqual(r.quoteCount, 5);
  assert.strictEqual(r.viewCount, 6000);
});

test('没有 views 时是 0 而不是 undefined', () => {
  const r = toRecord(mkTweet('1'));
  assert.strictEqual(r.viewCount, 0);
});

test('互动量为 0 不被当成缺失', () => {
  // `a or b` 的写法会把 0 吃掉，这里是回归保护
  const tw = mkTweet('1', { likes: 0, rt: 0, reply: 0, quote: 0 });
  const r = toRecord(tw);
  assert.strictEqual(r.likeCount, 0);
  assert.strictEqual(r.quoteCount, 0);
});

test('从 core 里取到 screen_name 拼出链接', () => {
  assert.strictEqual(toRecord(mkTweet('123')).url, 'https://x.com/thankUcrypto/status/123');
});

test('转推被标记出来', () => {
  assert.strictEqual(toRecord(mkTweet('1', { isRetweet: true })).isRetweet, true);
  assert.strictEqual(toRecord(mkTweet('1')).isRetweet, false);
});

test('取不到 screen_name 时 url 为空（不拼出半截链接）', () => {
  const tw = mkTweet('1');
  tw.core = {};
  assert.strictEqual(toRecord(tw).url, '');
});

console.log('decodeBody');

test('明文 JSON 原样返回', () => {
  const plain = '{"data":{"x":1}}';
  assert.strictEqual(decodeBody(plain), plain);
});

test('数组开头的明文也原样返回', () => {
  const plain = '[{"a":1}]';
  assert.strictEqual(decodeBody(plain), plain);
});

test('base64 响应被正确解码', () => {
  // 实测 X 的大响应（200KB+）几乎都是 base64，不解码会解析失败
  const plain = JSON.stringify({ data: { hello: '世界' } });
  const b64 = Buffer.from(plain, 'utf8').toString('base64');
  assert.strictEqual(decodeBody(b64), plain);
});

test('base64 解码后是合法 JSON', () => {
  const b64 = Buffer.from('{"rest_id":"123"}', 'utf8').toString('base64');
  assert.doesNotThrow(() => JSON.parse(decodeBody(b64)));
});

test('空输入返回空串而不是崩', () => {
  assert.strictEqual(decodeBody(''), '');
  assert.strictEqual(decodeBody(null), '');
  assert.strictEqual(decodeBody(undefined), '');
});

test('前导空白不影响判断', () => {
  const plain = '  {"a":1}';
  assert.strictEqual(decodeBody(plain), plain);
});

test('乱码输入不抛异常（宁可返回原文）', () => {
  assert.doesNotThrow(() => decodeBody('!!!not-base64!!!'));
});

// ---------- 汇总 ----------

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} 通过`);
if (failed.length) {
  console.log('\n失败项：');
  failed.forEach((f) => console.log(` · ${f.name}\n   ${f.err}`));
  process.exit(1);
}
