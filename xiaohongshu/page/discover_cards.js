async (page, args) => {
  const origin = 'https://www.xiaohongshu.com';
  const profilePath = `/user/profile/${args.profile_id}`;
  const current = new URL(page.url());
  if (current.origin !== origin) return {ok: false, error: 'select_the_dedicated_xiaohongshu_tab'};
  if (current.pathname === '/website-login/error') return {ok: false, error: 'website_access_restricted'};
  const profile = origin + profilePath;
  if (current.pathname !== profilePath) await page.goto(profile, {waitUntil: 'domcontentloaded', timeout: 15000});

  const read = () => page.evaluate(({origin, profilePath}) => {
    const text = document.body?.innerText ?? '';
    const restricted = location.pathname === '/website-login/error' || /检测到异常访问[，,].*本次访问已被限制/.test(text);
    const blocked = restricted ? 'website_access_restricted'
      : /请完成验证|拖动滑块|依次点击文字|访问太频繁/.test(text) ? 'verification_required'
      : /扫码登录|登录后查看更多|登录后查看全部/.test(text) ? 'website_login_required' : null;
    const grid = document.querySelector('#userPostedFeeds');
    const links = [...(grid?.querySelectorAll('a[href]') ?? [])].flatMap(link => {
      const url = new URL(link.href);
      const id = url.pathname.slice(profilePath.length + 1);
      return url.origin === origin && url.pathname.startsWith(profilePath + '/') && /^[0-9a-f]{24}$/.test(id)
        ? [{id, url: url.href}] : [];
    });
    const scroller = document.scrollingElement;
    return {blocked, links, height: scroller.scrollHeight, top: scroller.scrollTop, viewport: scroller.clientHeight,
      bottom: scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 5};
  }, {origin, profilePath});

  await page.keyboard.press('Home');
  await page.waitForFunction(() => document.scrollingElement.scrollTop < 5, null, {timeout: 3000}).catch(() => {});
  const center = await page.evaluate(() => ({x: innerWidth * 0.65, y: innerHeight * 0.7}));
  await page.mouse.move(center.x, center.y);
  const target = args.note_ids ? new Set(args.note_ids) : null;
  const found = new Map();
  const visibleCounts = [];
  let stalled = 0;
  let bottomReached = false;
  const deadline = Date.now() + (args.scan_budget_ms ?? 50000);
  let steps = 0;
  let lastTop = 0;
  for (; steps < 150; steps++) {
    const state = await read();
    if (state.blocked) return {ok: false, error: state.blocked};
    for (const row of state.links) if (!target || target.has(row.id)) found.set(row.id, row.url);
    lastTop = state.top;
    if (!target && visibleCounts.at(-1) !== found.size) visibleCounts.push(found.size);
    if (target && found.size === target.size) break;
    if (Date.now() >= deadline) break;
    // The profile grid virtualizes earlier rows. Visit the intervening viewports.
    await page.mouse.wheel(0, Math.floor(state.viewport * 0.8));
    try {
      await page.waitForFunction(({top, height}) => {
        const scroller = document.scrollingElement;
        return Math.abs(scroller.scrollTop - top) > 5 || scroller.scrollHeight !== height;
      }, {top: state.top, height: state.height}, {polling: 100, timeout: state.bottom ? 2400 : 1100});
      await page.waitForTimeout(170);
      stalled = 0;
    } catch {
      stalled++;
      if (stalled >= 2) {
        const latest = await read();
        if (latest.blocked) return {ok: false, error: latest.blocked};
        for (const row of latest.links) if (!target || target.has(row.id)) found.set(row.id, row.url);
        bottomReached = latest.bottom;
        break;
      }
    }
  }
  const scan = {steps, last_scroll_position: Math.round(lastTop), bottom_reached: bottomReached,
    budget_reached: Date.now() >= deadline};
  if (target) return {ok: true, value: {links: Object.fromEntries(found), missing: [...target].filter(id => !found.has(id)), scan}};
  return {ok: true, value: {note_ids: [...found.keys()], listing_evidence: {
    ...scan, observed_after_scrolling: visibleCounts, explicit_terminal_label: false}}};
}
