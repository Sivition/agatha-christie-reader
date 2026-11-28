/* Optional owner-run read-only export of rendered Telegram Web K messages.
 * Change the three settings below before running. No network upload, no credentials.
 * Based on the successful Christie export; generalized variant requires validation.
 */
(async () => {
  const channel = 'books_AgKr'; // username without @
  const peer = '-2216286519'; // exact data-peer-id of the target channel
  const anchors = [295, 316]; // independently confirmed existing message IDs
  if (!/^[A-Za-z0-9_]+$/.test(channel) || !/^-\d+$/.test(peer) || !anchors.length) throw Error('Check channel, peer and anchors');
  if (location.origin !== 'https://web.telegram.org' || !location.pathname.startsWith('/k/')) throw Error('Open Telegram Web K');
  const records = new Map(), sleep = ms => new Promise(r => setTimeout(r, ms));
  const selector = `[data-peer-id="${peer}"][data-mid]`;
  const getRoot = () => [...document.querySelectorAll('.bubbles-scrollable')].find(el => el.clientHeight > 0 && el.querySelector(selector));
  function collect() {
    const root = getRoot();
    if (!root) throw Error('Target channel history not found');
    for (const bubble of root.querySelectorAll(selector)) {
      for (const e of [bubble, ...bubble.querySelectorAll('[data-mid]')]) {
        const raw = Number(e.dataset.mid);
        if (!Number.isInteger(raw) || raw <= 0 || raw >= 8589934592) continue;
        const id = raw >= 4294967296 ? raw - 4294967296 : raw;
        if (!id) continue;
        const row = {id, url: `https://t.me/${channel}/${id}`, text: e.innerText || e.textContent || '', titles: [...e.querySelectorAll('[title],[aria-label]')].map(x => x.title || x.getAttribute('aria-label')).filter(Boolean)};
        const prev = records.get(id);
        if (!prev || JSON.stringify(row).length > JSON.stringify(prev).length) records.set(id, row);
      }
    }
  }
  let root = getRoot();
  if (!root) throw Error('Open the exact channel, not discussion or search results');
  root.scrollTop = root.scrollHeight;
  await sleep(1200);
  let stable = 0, reachedStart = false;
  for (let i = 0; i < 1000; i++) {
    collect(); const before = records.size; root = getRoot();
    root.scrollTop -= Math.max(200, root.clientHeight * 0.65);
    await sleep(600); collect();
    stable = root.scrollTop <= 5 && records.size === before ? stable + 1 : 0;
    if (i % 5 === 0) console.log('Collected:', records.size);
    if (stable >= 15) { reachedStart = true; break; }
  }
  const missing = anchors.filter(id => !records.has(id));
  const messages = [...records.values()].sort((a,b) => a.id-b.id);
  if (missing.length || !reachedStart) console.warn('Partial export; inspect before importing', {missing, reachedStart});
  const blob = new Blob([JSON.stringify({channel, peer, reachedStart, missingAnchors: missing, messages}, null, 2)], {type:'application/json'});
  const url = URL.createObjectURL(blob), a = document.createElement('a');
  a.href = url; a.download = channel + '_channel.json'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  console.log('Collected', messages.length, 'records; completeness requires review');
})();
