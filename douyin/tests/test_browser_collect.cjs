const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(__dirname + '/../page/browser_collect.js', 'utf8');

function harness(handler, captcha = false) {
  const context = {location: {hostname: 'www.douyin.com'}, window: {},
    document: {querySelectorAll: () => captcha ? [{src: 'https://example.test/verify', getBoundingClientRect: () => ({width: 100})}] : []},
    URLSearchParams, URL, AbortController, setTimeout, clearTimeout, Date,
    fetch: async (url, options) => {
      const value = await handler(new URL(url, 'https://www.douyin.com'), options);
      return {ok: true, status: 200, json: async () => value};
    }};
  vm.runInNewContext(source, context);
  context.window.WebRobotDouyin.intervalMs = 0;
  return context.window.WebRobotDouyin;
}

(async () => {
  let api = harness(async url => ({status_code: 0, has_more: url.searchParams.get('max_cursor') === '0' ? 1 : 0,
    max_cursor: '10', aweme_list: url.searchParams.get('max_cursor') === '0' ? [{aweme_id: 'a'}, {aweme_id: 'b'}] : [{aweme_id: 'b'}, {aweme_id: 'c'}]}));
  api.startWorks({sec_user_id: 'test'}); await api.state.promise;
  assert.equal(api.state.complete, true); assert.equal(api.state.works.length, 3);

  const visited = [];
  api = harness(async url => {
    visited.push(url.pathname);
    if (url.pathname.endsWith('/reply/')) return {status_code: 0, has_more: 0, cursor: 1, comments: [{cid: 'reply'}]};
    return {status_code: 0, has_more: 0, cursor: 1, total: 2, comments: [{cid: 'root', reply_comment_total: 1}]};
  });
  api.startComments([{aweme_id: 'a'}]); await api.state.promise;
  assert.equal(api.state.finished, true); assert.equal(api.state.comments.length, 2);
  assert.equal(api.state.posts[0].reply_count, 1); assert.equal(visited.length, 2);
  const seed = api.state;
  api.startComments([{aweme_id: 'a'}], seed); await api.state.promise;
  assert.equal(visited.length, 2); assert.equal(api.state.comments.length, 2);

  api = harness(async () => ({status_code: 0, has_more: 1, cursor: 0, comments: []}));
  api.startComments([{aweme_id: 'a'}]); await api.state.promise;
  assert.equal(api.state.finished, false); assert.equal(api.state.error, 'comments_cursor_stalled');

  let requested = false;
  api = harness(async () => { requested = true; }, true);
  api.startComments([{aweme_id: 'a'}]); await api.state.promise;
  assert.equal(requested, false); assert.equal(api.state.error, 'verification_required');
  assert.equal(api.state.finished, false);

  api = harness(() => new Promise(() => {})); api.timeoutMs = 10;
  api.startComments([{aweme_id: 'a'}]); await api.state.promise;
  assert.equal(api.state.error, 'request_timeout'); assert.equal(api.state.running, false);
  console.log('PASS: pagination, deduplication, replies, resume, cursor stall, CAPTCHA stop, timeout');
})().catch(error => { console.error(error); process.exitCode = 1; });
