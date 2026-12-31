async (page) => {
  // Owned fixture only. B stays the CLI's selected page throughout this probe.
  const pages = page.context().pages();
  if (pages.length !== 2 || pages.some(p => !p.url().startsWith('http://127.0.0.1:9875/fixture?page=')))
    throw new Error('Expected only the two owned loopback fixture pages');
  const a = pages.find(p => new URL(p.url()).searchParams.get('page') === 'A');
  const b = pages.find(p => new URL(p.url()).searchParams.get('page') === 'B');
  if (!a || !b || page !== b) throw new Error('Select fixture B before this probe');
  const read = async p => ({
    title: await p.title(),
    counter: await p.locator('#counter').innerText(),
    live_time: await p.locator('#freshness').innerText(),
    click: await p.locator('#persistence').innerText()
  });
  const before = { a: await read(a), b: await read(b) };
  if (before.a.counter !== '0' || before.b.counter !== '0')
    throw new Error('Use a fresh dedicated profile; initial counters must be zero');
  await a.screenshot({ path: 'page-a-while-b-current.png' });
  // Coordinates inspected in the saved 1280x800 screenshot, not Windows input.
  await a.mouse.click(177, 349);
  await a.waitForFunction(() => document.querySelector('#counter').textContent === '1');
  await a.evaluate(() => {
    document.cookie = 'webrobot_owned_fixture=kept; Max-Age=3600; Path=/; SameSite=Lax';
  });
  await a.screenshot({ path: 'page-a-after-click.png' });
  await b.screenshot({ path: 'page-b-after-a-click.png' });
  const after = { a: await read(a), b: await read(b) };
  if (after.a.counter !== '1' || after.b.counter !== '0' ||
      !after.a.click.includes('Last click trusted: true'))
    throw new Error('Page input or independent page state verification failed');
  const cdp = await page.context().newCDPSession(a);
  const browser = await cdp.send('Browser.getVersion');
  await cdp.detach();
  return {
    status: 'passed', before, after, selected_page: await page.title(),
    browser, input_method: 'Playwright Page.mouse.click on page A',
    screenshot_target: 'Explicit page A while CLI selected page B',
    windows_input_sent: false,
    scope: 'Owned local fixture; no real-site login or CAPTCHA test'
  };
}
