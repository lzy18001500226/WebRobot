/* Run through CDP Runtime.evaluate in an authenticated www.douyin.com tab.
 * Uses the page's ordinary fetch/session; no cookie export or signature spoofing.
 * Endpoint names were checked against the pinned MediaCrawler source.
 * A CAPTCHA stops the job and requires the user to complete it in the browser.
 */
(() => {
  if (location.hostname !== 'www.douyin.com') throw Error('Open www.douyin.com first');
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const captchaVisible = () => [...document.querySelectorAll('iframe')].some(frame =>
    /verify|captcha/i.test(frame.src) && frame.getBoundingClientRect().width > 20);
  const api = {
    state: null,
    intervalMs: 3000,
    timeoutMs: 15000,
    lastRequest: 0,
    async request(path, params) {
      if (captchaVisible()) throw Error('verification_required');
      await sleep(Math.max(0, api.lastRequest + api.intervalMs - Date.now()));
      if (captchaVisible()) throw Error('verification_required');
      api.lastRequest = Date.now();
      if (api.state) api.state.requests++;
      const controller = new AbortController();
      let timer;
      try {
        const task = (async () => {
          const query = new URLSearchParams({aid: '6383', device_platform: 'webapp', ...params});
          const response = await fetch(path + '?' + query, {credentials: 'include', signal: controller.signal});
          if (!response.ok) throw Error('http_' + response.status);
          const value = await response.json();
          if (value.status_code !== 0) throw Error('api_status_' + value.status_code);
          return value;
        })();
        return await Promise.race([task, new Promise((_, reject) => {
          timer = setTimeout(() => {
            controller.abort();
            reject(Error(captchaVisible() ? 'verification_required' : 'request_timeout'));
          }, api.timeoutMs);
        })]);
      } finally { clearTimeout(timer); }
    },
    startWorks(creator) {
      if (api.state?.running) throw Error('job_already_running');
      const state = api.state = {schema_version: 1, creator, transport: 'authenticated_browser_fetch', collected_at: new Date().toISOString(), requests: 0, running: true, complete: false, pages: [], works: []};
      state.promise = (async () => {
        try {
          const seen = new Set();
          let cursor = '0';
          for (let page = 0; page < 10000; page++) {
            const data = await api.request('/aweme/v1/web/aweme/post/', {sec_user_id: creator.sec_user_id, count: '18', max_cursor: cursor, locate_query: 'false', publish_video_strategy_type: '2'});
            if (!Array.isArray(data.aweme_list) || data.has_more === undefined) throw Error('invalid_works_page');
            state.pages.push({input_cursor: cursor, next_cursor: String(data.max_cursor), has_more: data.has_more, count: data.aweme_list.length});
            for (const work of data.aweme_list) if (!seen.has(work.aweme_id)) {
              seen.add(work.aweme_id);
              state.works.push(work);
            }
            if (!data.has_more) { state.complete = true; break; }
            if (String(data.max_cursor) === cursor) throw Error('works_cursor_stalled');
            cursor = String(data.max_cursor);
          }
          if (!state.complete) throw Error('works_safety_limit');
        } catch (error) { state.error = error.message; }
        finally { state.running = false; state.finished_at = new Date().toISOString(); }
      })();
      return api.progress();
    },
    startComments(works, seed) {
      if (api.state?.running) throw Error('job_already_running');
      const completed = new Set((seed?.posts || []).filter(post => post.complete).map(post => post.aweme_id));
      const state = api.state = {
        schema_version: 1, started_at: new Date().toISOString(), works_total: works.length,
        running: true, finished: false, processed: completed.size, requests: 0, current: null,
        posts: (seed?.posts || []).filter(post => completed.has(post.aweme_id)),
        comments: (seed?.comments || []).filter(row => completed.has(row.aweme_id)),
        pages: (seed?.pages || []).filter(row => completed.has(row.aweme_id)), errors: []
      };
      const pull = async (work, post, parent) => {
        let cursor = '0', count = 0, pages = 0;
        const seen = new Set();
        for (let page = 0; page < 10000; page++) {
          const query = parent ? {item_id: work.aweme_id, comment_id: parent, cursor, count: '20', item_type: '0'} : {aweme_id: work.aweme_id, cursor, count: '20', item_type: '0'};
          const data = await api.request(parent ? '/aweme/v1/web/comment/list/reply/' : '/aweme/v1/web/comment/list/', query);
          if (data.has_more === undefined) throw Error('invalid_comments_page');
          state.pages.push({aweme_id: work.aweme_id, parent_comment_id: parent || null, input_cursor: cursor, fetched_at: new Date().toISOString(), response: data});
          pages++;
          if (!parent && post.api_total === null) post.api_total = data.total;
          for (const comment of data.comments || []) if (!seen.has(comment.cid)) {
            seen.add(comment.cid); count++;
            state.comments.push({aweme_id: work.aweme_id, parent_comment_id: parent || null, comment});
          }
          if (!data.has_more) return {count, pages, complete: true};
          if (String(data.cursor) === cursor) throw Error('comments_cursor_stalled');
          cursor = String(data.cursor);
        }
        throw Error('comments_safety_limit');
      };
      state.promise = (async () => {
        try {
          for (const work of works) {
            if (completed.has(work.aweme_id)) continue;
            state.current = work.aweme_id;
            const post = {aweme_id: work.aweme_id, declared_comment_count: work.statistics?.comment_count || 0, api_total: null, root_complete: false, root_count: 0, reply_count: 0, replies: [], complete: false};
            state.posts.push(post);
            try {
              const root = await pull(work, post, null);
              post.root_complete = root.complete; post.root_count = root.count;
              for (const row of state.comments.filter(row => row.aweme_id === work.aweme_id && !row.parent_comment_id)) {
                const comment = row.comment;
                if ((comment.reply_comment_total || 0) > 0) {
                  const reply = await pull(work, post, String(comment.cid));
                  post.replies.push({parent_comment_id: comment.cid, declared: comment.reply_comment_total, ...reply});
                  post.reply_count += reply.count;
                }
              }
              post.complete = post.root_complete && post.replies.every(reply => reply.complete);
            } catch (error) {
              post.error = error.message;
              state.errors.push({aweme_id: work.aweme_id, error: error.message});
              throw error; // Export a checkpoint; do not silently skip failures.
            }
            state.processed++;
          }
          state.finished = true;
        } catch (error) { state.error = error.message; }
        finally { state.running = false; state.current = null; state.finished_at = new Date().toISOString(); }
      })();
      return api.progress();
    },
    progress() {
      const s = api.state;
      return s && {running: s.running, complete: s.complete ?? s.finished, works: s.works?.length ?? s.works_total, processed: s.processed, comments: s.comments?.length, requests: s.requests, error: s.error, current: s.current};
    },
    makeExport(filename) {
      if (!api.state) throw Error('no_job');
      const previous = document.getElementById('webrobot-export');
      if (previous) { URL.revokeObjectURL(previous.href); previous.remove(); }
      const anchor = document.createElement('a');
      anchor.id = 'webrobot-export'; anchor.download = filename; anchor.style.display = 'none';
      anchor.href = URL.createObjectURL(new Blob([JSON.stringify({...api.state, promise: undefined})], {type: 'application/json'}));
      document.body.appendChild(anchor);
      return {selector: '#webrobot-export', filename};
    },
    cleanupExport() {
      const anchor = document.getElementById('webrobot-export');
      if (anchor) { URL.revokeObjectURL(anchor.href); anchor.remove(); }
    }
  };
  window.WebRobotDouyin = api;
  return {ready: true, interval_ms: api.intervalMs, timeout_ms: api.timeoutMs};
})()
