async (page) => {
  if (page.url() !== 'http://127.0.0.1:9875/fixture?page=A')
    throw new Error('Expected the owned loopback fixture A');
  const value = await page.evaluate(() => ({
    counter: document.querySelector('#counter').textContent,
    local_storage: localStorage.getItem('webrobot-owned-fixture-count-A'),
    cookie_preserved: document.cookie.split('; ').includes('webrobot_owned_fixture=kept')
  }));
  if (value.counter !== '1' || value.local_storage !== '1' || !value.cookie_preserved)
    throw new Error('Synthetic profile storage did not survive browser restart');
  await page.screenshot({ path: 'page-a-after-restart.png' });
  return {
    status: 'passed', ...value,
    scope: 'Synthetic local fixture cookie and localStorage, not a platform login'
  };
}
