// Read rendered captions sequentially in the selected dedicated Edge tab.
async (detail, jobs, creatorPath, continueBatch) => {
  const observed = [];
  const origin = 'https://www.douyin.com';
  const current = new URL(detail.url());
  const stopped = (reason, job) => ({observed, blocked: reason, stopped_at: job.id});
  if (!jobs.length) return {observed, blocked: null};
  if (current.origin !== origin || (current.pathname !== creatorPath && !/^\/(note|video)\/\d+$/.test(current.pathname))) {
    return stopped('select_douyin_task_tab', jobs[0]);
  }

  async function blockingPrompt() {
    return detail.evaluate(() => {
      const visible = el => el.getBoundingClientRect().width > 20 && el.getBoundingClientRect().height > 20
        && getComputedStyle(el).visibility === 'visible';
      if ([...document.querySelectorAll('iframe')].some(el => /captcha|verify/i.test(el.src) && visible(el)) ||
          /依次点击文字|拖动滑块完成验证/.test(document.body?.innerText ?? '')) return 'verification_required';
      if (/登录后免费畅享高清视频|使用抖音扫码登录/.test(document.body?.innerText ?? '')) return 'website_login_required';
      return null;
    });
  }

  const authorLink = detail.locator(`[data-e2e="user-info"] a[href*="${creatorPath}"]`).filter({visible: true}).first();
  const matchesAuthor = () => authorLink.evaluate((link, path) => new URL(link.href).pathname === path, creatorPath);
  const initialBlock = await blockingPrompt();
  if (initialBlock) return stopped(initialBlock, jobs[0]);
  if (current.pathname !== creatorPath && !(await authorLink.count() && await matchesAuthor().catch(() => false))) {
    return stopped('select_configured_creator_tab', jobs[0]);
  }

  for (const [index, job] of jobs.entries()) {
    try {
      // Leave the processed page visible briefly before advancing.
      if (index > 0 || continueBatch) await new Promise(resolve => setTimeout(resolve, 2500));
      const preNavigationBlock = await blockingPrompt();
      if (preNavigationBlock) return stopped(preNavigationBlock, job);
      if (detail.url().split('?')[0] !== job.url) {
        await detail.goto(job.url, {waitUntil: 'domcontentloaded', timeout: 12000});
      }
      let blocked = await blockingPrompt();
      if (blocked) return stopped(blocked, job);
      const posted = detail.getByText(/^发布时间[：:]/).filter({visible: true});
      await posted.first().waitFor({state: 'visible', timeout: 6500});
      blocked = await blockingPrompt();
      if (blocked) return stopped(blocked, job);
      await authorLink.waitFor({state: 'visible', timeout: 5000});
      const sameAuthor = await matchesAuthor();
      if (!sameAuthor) {
        observed.push({id: job.id, error: 'author_unverified'});
        continue;
      }
      const captionPanel = detail.locator('.daVLa2m7');
      const expand = captionPanel.getByRole('button', {name: '展开', exact: true});
      const expanded = await expand.count() === 1 && await expand.isVisible();
      if (expanded) {
        await expand.click({timeout: 2500});
        await captionPanel.getByRole('button', {name: '收起', exact: true}).waitFor({timeout: 2500});
      }
      const result = await detail.evaluate(prefix => {
        const visible = el => el.getBoundingClientRect().width > 0 && el.getBoundingClientRect().height > 0;
        const richText = [...document.querySelectorAll('.m53pwJvW')].filter(visible);
        const nearNoteCaption = richText.filter(el => el.closest('.daVLa2m7'));
        const candidates = nearNoteCaption.length ? nearNoteCaption : richText;
        function render(node, metadata) {
          if (node.nodeType === Node.TEXT_NODE) return node.nodeValue;
          if (node.nodeType !== Node.ELEMENT_NODE || node.hidden) return '';
          if (node.tagName === 'BR') return '\n';
          if (node.matches('img.qz6Hz920[alt]')) {
            metadata.emoji++;
            return node.alt;
          }
          return [...node.childNodes].map(child => render(child, metadata)).join('');
        }
        const unique = new Map();
        for (const candidate of candidates) {
          const metadata = {emoji: 0};
          const caption = render(candidate, metadata).trim();
          const key = caption.normalize('NFKC').replace(/\s+/g, '');
          if (prefix && key.startsWith(prefix) && key.length > prefix.length) unique.set(key, {caption, ...metadata});
        }
        if (unique.size === 1) return unique.values().next().value;
        return {error: unique.size ? 'ambiguous_caption' : 'rendered_caption_did_not_extend_list_prefix'};
      }, job.prefix);
      if (detail.url().split('?')[0] !== job.url || result.error) {
        observed.push({id: job.id, error: result.error ?? 'page_url_changed'});
        continue;
      }
      blocked = await blockingPrompt();
      if (blocked) return stopped(blocked, job);
      observed.push({id: job.id, text: result.caption, expanded, emoji: result.emoji});
    } catch (error) {
      const blocked = await blockingPrompt().catch(() => null);
      if (blocked) return stopped(blocked, job);
      observed.push({id: job.id, error: String(error.message).split('\n')[0]});
    }
  }
  return {observed, blocked: null};
}
