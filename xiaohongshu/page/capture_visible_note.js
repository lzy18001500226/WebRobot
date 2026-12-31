async (page, args) => {
  const origin = 'https://www.xiaohongshu.com';
  const authorPath = `/user/profile/${args.profile_id}`;
  const target = new URL(args.url);
  const current = new URL(page.url());
  if (target.origin !== origin || target.pathname !== authorPath + '/' + args.note_id || current.origin !== origin) {
    return {ok: false, error: 'unexpected_note_link_or_tab'};
  }
  if (current.pathname === '/website-login/error') return {ok: false, error: 'website_access_restricted'};

  await page.goto(target.href, {waitUntil: 'domcontentloaded', timeout: 15000});
  const read = () => page.evaluate(({origin, authorPath}) => {
    const text = document.body?.innerText ?? '';
    const restricted = location.pathname === '/website-login/error' || /检测到异常访问[，,].*本次访问已被限制/.test(text);
    const blocked = restricted ? 'website_access_restricted'
      : /请完成验证|拖动滑块|依次点击文字|访问太频繁/.test(text) ? 'verification_required'
      : /扫码登录|登录后查看更多|登录后查看全部/.test(text) ? 'website_login_required' : null;
    const container = document.querySelector('#noteContainer');
    if (!container) return {blocked, unavailable: /笔记暂时无法浏览|笔记不见了|内容已删除/.test(text)};
    const panel = container.querySelector('.comments-el');
    const commentText = panel?.innerText ?? '';
    const empty = /这是一片荒地|暂无评论/.test(commentText);
    const comments = [...(panel?.querySelectorAll('[id^="comment-"]') ?? [])].map(row => {
      const child = row.classList.contains('comment-item-sub');
      const parent = child ? row.closest('.parent-comment')?.querySelector(':scope > .comment-item')?.id.slice(8) : null;
      return {id: row.id.slice(8), parent: parent ?? null, missing_parent: child && !parent,
        text: row.querySelector('.content')?.innerText?.trim() ?? null};
    });
    const slides = [...container.querySelectorAll('.swiper-slide[data-swiper-slide-index]:not(.swiper-slide-duplicate)')];
    const images = slides.map(slide => {
      const image = slide.querySelector('img');
      return {slot: Number(slide.dataset.swiperSlideIndex), url: image?.currentSrc || image?.src || ''};
    })
      .filter(image => image.url.startsWith('https://') && new URL(image.url).hostname.endsWith('.xhscdn.com'));
    const video = container.querySelector('video');
    const urls = [...new Set([video?.currentSrc, ...performance.getEntriesByType('resource').map(row => row.name)])]
      .filter(url => url?.startsWith('https://') && new URL(url).hostname.endsWith('.xhscdn.com') && /\.mp4$/i.test(new URL(url).pathname));
    return {id: location.pathname.split('/').at(-1), title: container.querySelector('#detail-title')?.innerText,
      caption: container.querySelector('#detail-desc')?.innerText ?? '', published: container.querySelector('.bottom-container')?.innerText ?? '',
      source: location.origin === origin ? location.origin + location.pathname : null,
      owner: [...container.querySelectorAll('.author a[href]')].some(link => new URL(link.href).pathname === authorPath),
      blocked, gallery_count: slides.length, active: container.querySelector('.swiper-slide-active')?.dataset.swiperSlideIndex,
      images, video_player: Boolean(video || container.querySelector('.video-player-media')),
      video_duration: video?.duration ?? null, video_urls: urls,
      comment_state: {declared: empty ? 0 : Number((commentText.match(/共\s*([\d,]+)\s*条评论/)?.[1] ?? '-1').replace(/,/g, '')),
        ended: empty || /THE END|没有更多评论/.test(commentText),
        pending: /展开\s*\d+\s*条回复|查看更多回复|展开更多回复/.test(commentText),
        loading: /正在加载|加载中/.test(commentText)},
      comments};
  }, {origin, authorPath});

  try { await page.locator('#noteContainer #detail-title').waitFor({state: 'visible', timeout: 5500}); }
  catch {
    const state = await read();
    return {ok: false, error: state.blocked ?? (state.unavailable ? 'note_not_available' : 'note_did_not_render')};
  }
  await page.waitForFunction(({note, path}) => location.pathname.split('/').at(-1) === note
    && [...document.querySelectorAll('#noteContainer .author a[href]')].some(link => new URL(link.href).pathname === path),
  {note: args.note_id, path: authorPath}, {timeout: 3500}).catch(() => {});
  const assets = new Map();
  const comments = new Map();
  let observation;
  let conflict = false;
  let commentSteps = 0;
  const commentLimit = args.comment_steps ?? 45;
  let phase = 'initial';
  const observe = async () => {
    observation = await read();
    if (observation.blocked) throw Error(observation.blocked);
    if (observation.id !== args.note_id || !observation.owner) {
      throw Error(`note_identity_not_verified (${phase}; note=${observation.id === args.note_id}; author=${Boolean(observation.owner)})`);
    }
    for (const item of observation.images) assets.set(item.slot, item);
    for (const row of observation.comments) {
      if (comments.has(row.id) && comments.get(row.id).parent !== row.parent) conflict = true;
      comments.set(row.id, row);
    }
  };
  const waitForActiveImage = () => page.waitForFunction(() => {
    const image = document.querySelector('#noteContainer .swiper-slide-active img');
    const source = image?.currentSrc || image?.src;
    return source?.startsWith('https://') && new URL(source).hostname.endsWith('.xhscdn.com');
  }, null, {timeout: 3500}).catch(() => {});
  try {
    await observe();
    phase = 'media';
    if (!args.comments_only && !observation.video_player && assets.size < observation.gallery_count) {
      await waitForActiveImage();
      await observe();
    }
    for (let attempt = 0; !args.comments_only && !observation.video_player
         && assets.size < observation.gallery_count && attempt < 35; attempt++) {
      const right = page.locator('#noteContainer .arrow-controller.right:not(.forbidden)').filter({visible: true});
      if (await right.count() !== 1) break;
      const last = observation.active;
      await right.click({timeout: 2500});
      await page.waitForFunction(index => document.querySelector('#noteContainer .swiper-slide-active')?.dataset.swiperSlideIndex !== index,
        last, {timeout: 1800}).catch(() => {});
      await waitForActiveImage();
      await observe();
    }
    if (!args.comments_only && observation.video_player && !Number.isFinite(observation.video_duration)) {
      await page.waitForFunction(() => Number.isFinite(document.querySelector('#noteContainer video')?.duration),
        null, {timeout: 3500}).catch(() => {});
      await observe();
    }
    phase = 'comments';
    let idleExpansions = 0;
    for (; commentSteps < commentLimit; commentSteps++) {
      const c = observation.comment_state;
      if (c.ended && !c.pending && !c.loading) break;
      const more = page.locator('#noteContainer .comments-el').getByText(/^(展开\s*\d+\s*条回复|查看更多回复|展开更多回复)$/).filter({visible: true});
      const before = observation.comments.length;
      const expand = !c.loading && await more.count() > 0;
      if (expand) {
        const control = more.first();
        await control.scrollIntoViewIfNeeded({timeout: 6000});
        await control.click({timeout: 6500});
      } else if (!c.ended && !c.loading) {
        await page.locator('#noteContainer .note-scroller').hover({timeout: 2500});
        await page.mouse.wheel(0, 1100);
      }
      await page.waitForFunction(({count, waitedForEnd, wasLoading}) => {
        const panel = document.querySelector('#noteContainer .comments-el');
        const text = panel?.innerText ?? '';
        if (/正在加载|加载中/.test(text)) return false;
        return (panel?.querySelectorAll('[id^="comment-"]').length ?? 0) > count
          || (waitedForEnd && /THE END|没有更多评论/.test(text)) || wasLoading;
      }, {count: before, waitedForEnd: !c.ended && !expand, wasLoading: c.loading}, {timeout: 2300}).catch(() => {});
      await observe();
      idleExpansions = expand && observation.comments.length === before && !observation.comment_state.loading
        && (await more.count()) ? idleExpansions + 1 : 0;
      if (idleExpansions >= 3) break;
    }
    await observe();
  } catch (error) {
    return {ok: false, error: String(error.message).split('\n')[0]};
  }

  const rows = [...comments.values()];
  const c = observation.comment_state;
  c.steps = commentSteps;
  const commentsEnded = !conflict && c.ended && !c.pending && !c.loading
    && rows.every(row => !row.missing_parent && typeof row.text === 'string');
  const completeComments = commentsEnded && c.declared === rows.length;
  if (commentsEnded && c.declared > rows.length) c.coverage = 'visible_terminal_count_mismatch';
  const images = [...assets.values()].sort((a, b) => a.slot - b.slot);
  const video = observation.video_player && observation.video_urls.length === 1 && Number.isFinite(observation.video_duration)
    ? {duration: observation.video_duration, media_url: observation.video_urls[0]} : null;
  const completeMedia = args.comments_only || (observation.video_player ? Boolean(video)
    : observation.gallery_count > 0 && images.length === observation.gallery_count);
  const record = {id: observation.id, profile_id: args.profile_id, owner: observation.owner, blocked: false, title: observation.title,
    caption: observation.caption, published: observation.published, source: origin + '/explore/' + observation.id,
    gallery_count: observation.gallery_count, images, video, comment_state: c,
    comments: rows.map(({id, parent, text}) => ({id, parent, text}))};
  return {ok: true, value: {complete: completeComments && completeMedia,
    archivable: completeMedia && (completeComments || c.coverage === 'visible_terminal_count_mismatch'),
    incomplete: [!completeComments && 'comments', !completeMedia && 'media'].filter(Boolean), record}};
}
