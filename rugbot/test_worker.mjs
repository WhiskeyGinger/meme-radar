// node rugbot/test_worker.mjs — signs requests like Discord does and fakes GitHub, RugCheck and Discord.
import assert from 'node:assert/strict';
import worker, { answer, coinCard, walletCard, COMMAND, COMMANDS, FollowList, ensureCommands } from './worker.js';

const kp = await crypto.subtle.generateKey({ name: 'Ed25519' }, true, ['sign', 'verify']);
const pub = Buffer.from(await crypto.subtle.exportKey('raw', kp.publicKey)).toString('hex');
const FLAG = 'F1agged1111111111111111111111111111111111111';
const WATCH = 'Watch111111111111111111111111111111111111111';
const COIN = 'Co1n'+'1'.repeat(36)+'pump';
const CLEAN = 'C1ean11111111111111111111111111111111111111';
const LIST = { updated: new Date().toISOString(), flagged: [FLAG], watch: [WATCH], coverage: { decided: 120 },
  detail: { [FLAG]: { tier: 'flagged', rugs: 5, ok: 1, rate: 0.8333, last: new Date().toISOString(), coins: ['KROG', 'QEPE'] },
            [WATCH]: { tier: 'watch', rugs: 2, ok: 0, rate: 1, last: new Date().toISOString(), coins: ['A', 'B'] } } };
const calls = [];
globalThis.fetch = async (url, opt = {}) => {
  calls.push([url, opt.method || 'GET', opt.body]);
  if (url.includes('flagged.json')) return new Response(JSON.stringify(LIST));
  if (url.includes('rugcheck.xyz') && url.includes(COIN))
    return new Response(JSON.stringify({ tokenMeta: { symbol: 'RUGME' }, topHolders: [{ owner: 'POOL', pct: 80 }, { owner: FLAG, pct: 3.2 }, { owner: WATCH, pct: 1.1 }, { owner: 'x', pct: 1 }] }));
  if (url.includes('rugcheck.xyz')) return new Response('{"error":"not found"}', { status: 400 });
  if (url.includes('discord.com')) return new Response('{}');
  throw new Error(url);
};
async function signed(obj, key = kp.privateKey) {
  const body = JSON.stringify(obj), ts = String(Math.floor(Date.now() / 1000));
  const sig = Buffer.from(await crypto.subtle.sign('Ed25519', key, new TextEncoder().encode(ts + body))).toString('hex');
  return new Request('https://w.example/', { method: 'POST', body, headers: { 'x-signature-ed25519': sig, 'x-signature-timestamp': ts } });
}
const env = { DISCORD_PUBLIC_KEY: pub, DISCORD_APPLICATION_ID: '123', DISCORD_TOKEN: 'tok' };
const waits = []; const ctx = { waitUntil: (p) => waits.push(p) };

// Discord's endpoint check and signature handling
let r = await worker.fetch(await signed({ type: 1 }), env, ctx);
assert.equal(r.status, 200); assert.deepEqual(await r.json(), { type: 1 });
const other = await crypto.subtle.generateKey({ name: 'Ed25519' }, true, ['sign', 'verify']);
r = await worker.fetch(await signed({ type: 1 }, other.privateKey), env, ctx); assert.equal(r.status, 401);

// /rugcheck → deferred, then the card is PATCHed to the original response
r = await worker.fetch(await signed({ type: 2, token: 'itok', data: { name: 'rugcheck', options: [{ name: 'address', value: COIN }] } }), env, ctx);
assert.deepEqual(await r.json(), { type: 5 }); await Promise.all(waits);
const patch = calls.find(([u, m]) => m === 'PATCH');
assert.equal(patch[0], 'https://discord.com/api/v10/webhooks/123/itok/messages/@original');
const sent = JSON.parse(patch[2]);
assert.equal(sent.embeds[0].title, '🚩 $RUGME · 1 flagged wallet in top holders'); assert.deepEqual(sent.allowed_mentions, { parse: [] });
assert.match(sent.embeds[0].fields[0].value, /holds \*\*3\.2%\*\* · 5\/6 collapsed/); assert.match(sent.embeds[0].fields[0].value, /🔎/);

// wallet answers
let c = await answer(FLAG); assert.equal(c.embeds[0].title, '🚩 Flagged wallet'); assert.match(c.embeds[0].fields[1].value, /\$KROG/);
c = await answer(WATCH); assert.equal(c.embeds[0].title, '🔎 Wallet on watch');
c = await answer(CLEAN); assert.equal(c.embeds[0].title, '✅ Not on the Rug Intel list'); assert.match(c.embeds[0].fields[0].value, /120/);
c = await answer('not an address'); assert.equal(c.embeds[0].title, '⚠️ Rug Intel');
c = coinCard(COIN, { topHolders: [{ owner: 'z', pct: 2 }] }, LIST); assert.match(c.embeds[0].title, /^✅/);
for (const card of [walletCard(FLAG, LIST), coinCard(COIN, { topHolders: [{ owner: FLAG, pct: 2 }] }, LIST)])
  for (const f of card.embeds[0].fields) assert.ok(f.value.length <= 1024);

// /register puts exactly the one command, with the bot token
r = await worker.fetch(new Request('https://w.example/register'), env, ctx); assert.equal(r.status, 200);
const put = calls.find(([u, m]) => m === 'PUT'); assert.equal(put[0], 'https://discord.com/api/v10/applications/123/commands');
assert.deepEqual(JSON.parse(put[2]), COMMANDS); assert.equal(COMMANDS[0], COMMAND);
r = await worker.fetch(new Request('https://w.example/register'), {}, ctx); assert.equal(r.status, 400);

// read only: no trading code
const src = (await import('node:fs')).readFileSync(new URL('./worker.js', import.meta.url), 'utf8').toLowerCase();
for (const w of ['private_key', 'secret_key', 'keypair', 'sendtransaction', 'signtransaction', 'jup.ag', '/swap']) assert.ok(!src.includes(w), w);
console.log('worker tests passed');

// 📌 /follow: a fake Durable Object namespace backed by the real FollowList class
const store = new Map(); const fl = new FollowList({ storage: { get: async (k) => store.get(k), put: async (k, v) => store.set(k, v) } });
const fenv = { ...env, FOLLOW: { idFromName: (n) => n, get: () => ({ fetch: (u, o = {}) => fl.fetch(new Request('https://do/', o)) }) } };
const W1 = 'Wa11et1111111111111111111111111111111111111';
const follow = async (sub, opts = [], chan = '🧠┃smart-trades') => (await (await worker.fetch(await signed({ type: 2, token: 't',
  channel: { name: chan }, member: { user: { username: 'owner' } }, data: { name: 'follow', options: [{ type: 1, name: sub, options: opts }] } }), fenv, ctx)).json());
r = await follow('add', [{ name: 'wallet', value: W1 }, { name: 'name', value: 'Big*Dog' }]);
assert.equal(r.type, 4); assert.equal(r.data.embeds[0].title, '📌 Now following BigDog'); assert.deepEqual(r.data.allowed_mentions, { parse: [] });
r = await worker.fetch(new Request('https://w.example/followed.json'), fenv, ctx); let fj = await r.json();
assert.equal(fj.add[W1].name, 'BigDog'); assert.equal(fj.add[W1].by, 'owner');
r = await follow('list', [], '📣┃call-check'); assert.match(r.data.embeds[0].description, /BigDog/);
r = await follow('add', [{ name: 'wallet', value: 'nope' }, { name: 'name', value: 'x' }]); assert.equal(r.data.flags, 64);
r = await follow('list', [], 'general'); assert.equal(r.data.flags, 64); assert.match(r.data.embeds[0].description, /smart-trades/);
r = await follow('remove', [{ name: 'wallet', value: 'bigdog' }]); assert.match(r.data.embeds[0].title, /Stopped following BigDog/);
r = await follow('remove', [{ name: 'wallet', value: CLEAN }]); fj = await (await worker.fetch(new Request('https://w.example/followed.json'), fenv, ctx)).json();
assert.deepEqual(Object.keys(fj.add), []); assert.ok(fj.removed[CLEAN]);
r = await follow('add', [{ name: 'wallet', value: CLEAN }, { name: 'name', value: 'Back' }]); fj = await getJson();
async function getJson() { return (await worker.fetch(new Request('https://w.example/followed.json'), fenv, ctx)).json(); }
assert.ok(!fj.removed[CLEAN]); assert.equal(fj.add[CLEAN].name, 'Back');

// the cron registers the commands only when Discord is missing one
let puts = 0; const fake = (have) => async (u, o = {}) => { if (o.method === 'PUT') { puts++; return new Response('[]'); } return new Response(JSON.stringify(have)); };
assert.equal(await ensureCommands(env, fake([COMMAND])), true); assert.equal(puts, 1);
assert.equal(await ensureCommands(env, fake(COMMANDS)), false); assert.equal(puts, 1);
assert.equal(await ensureCommands({}, fake([])), false);
console.log('✅ follow tests passed');

// 🪞 /copybot: the kill switch, stored next to the follow list and served in followed.json
const cbot = async (sub, chan = '🤖┃bot-dry-run') => (await (await worker.fetch(await signed({ type: 2, token: 't',
  channel: { name: chan }, member: { user: { username: 'owner' } }, data: { name: 'copybot', options: [{ type: 1, name: sub }] } }), fenv, ctx)).json());
r = await cbot('status'); assert.equal(r.data.embeds[0].title, '🟢 Copy bot is running');
r = await cbot('stop'); assert.equal(r.data.embeds[0].title, '🛑 Copy bot paused');
fj = await getJson(); assert.equal(fj.copybot.paused, true); assert.equal(fj.copybot.by, 'owner'); assert.equal(fj.add[CLEAN].name, 'Back');
r = await follow('add', [{ name: 'wallet', value: W1 }, { name: 'name', value: 'Two' }]); fj = await getJson();
assert.equal(fj.copybot.paused, true);                                          // /follow keeps the switch as it is
r = await cbot('status'); assert.equal(r.data.embeds[0].title, '🛑 Copy bot is paused');
r = await cbot('start'); fj = await getJson(); assert.equal(fj.copybot.paused, false);
r = await cbot('stop', 'general'); assert.equal(r.data.flags, 64); fj = await getJson(); assert.equal(fj.copybot.paused, false);
assert.ok(COMMANDS.some((c) => c.name === 'copybot'));
console.log('✅ copybot switch tests passed');
// 📣 #pump-calls relay
{
  const { parsePump, pumpCard, pumpRelay, boldCoin } = await import('./worker.js');
  const t = (title, body) => pumpCard(title, body).embeds[0];
  const call = t('@kryptokingg called BALLHOG', 'Low key good, ballhog to the moon');
  assert.equal(call.title, '🧪 TESTING · 📣 CALL · $BALLHOG');
  assert.match(call.description, /\*\*@kryptokingg\*\* called \*\*\$BALLHOG\*\*/);
  assert.match(call.description, /> Low key good, \*\*ballhog\*\* to the moon/);
  assert.equal(call.color, 3447003); assert.match(call.footer.text, /^🧪 Testing/);
  const up = t('@schoen updated their POLYBEAR call', 'POLYBEAR: live on twitch');
  assert.equal(up.title, '🧪 TESTING · ✏️ CALL UPDATED · $POLYBEAR'); assert.match(up.description, /> live on twitch/);
  assert.match(up.description, /\*\*@schoen\*\* updated their \*\*\$POLYBEAR\*\* call/);
  const pop = t('New popular coin: MOONCAT', 'MOONCAT is up 54x!');
  assert.equal(pop.title, '🧪 TESTING · 🔥 NEW POPULAR COIN · $MOONCAT'); assert.match(pop.description, /> \*\*MOONCAT\*\* is up 54x!/);
  assert.equal(t('Now trending: mooncat', 'x').title, '🧪 TESTING · ⚡ TRENDING · $MOONCAT');
  assert.match(t('54 traders aped into MOONCAT', '$151.8k flowed in').description, /54 traders aped in/);
  const mk = t('@cupsey', 'called Vikings · Vikings vs. Patriots at 63% · Almost 2x');
  assert.equal(mk.title, '🧪 TESTING · 🎯 MARKET CALL · Vikings'); assert.equal(mk.url, undefined);
  assert.equal(parsePump('@cupsey called Vikings · Vikings vs. Patriots at 63%', 'x').kind, 'market');
  assert.equal(t('Something new', 'hello').title, '🧪 TESTING · 📣 PUMP.FUN · Something new');
  assert.equal(boldCoin('the CATS and $CAT and cat', 'CAT'), 'the CATS and **$CAT** and **cat**');
  assert.deepEqual(pumpCard('a', 'b').allowed_mentions, { parse: [] });

  const sent = []; const f = async (u, o) => { sent.push([u, JSON.parse(o.body)]); return new Response('{}'); };
  const penv = { PUMP_RELAY_KEY: 'k3y', PUMP_CALLS_WEBHOOK: 'https://discord.com/api/webhooks/1/x' };
  const post = (body, key = 'k3y') => new Request('https://w.example/pump', { method: 'POST', body, headers: key ? { 'x-relay-key': key } : {} });
  assert.equal((await pumpRelay(post('{"title":"Now trending: MOONCAT","body":"hi"}', 'nope'), penv, f)).status, 401);
  assert.equal((await pumpRelay(post('{"title":"x"}', null), penv, f)).status, 401);
  assert.equal((await pumpRelay(post('{"title":"x"}'), {}, f)).status, 503);
  assert.equal((await pumpRelay(post('{}'), penv, f)).status, 400);
  assert.equal(sent.length, 0);
  assert.equal((await pumpRelay(post('{"title":"Now trending: MOONCAT","body":"hi"}'), penv, f)).status, 200);
  assert.equal((await pumpRelay(post('@kryptokingg called BALLHOG\nLow key good'), penv, f)).status, 200);
  assert.equal(sent[0][0], 'https://discord.com/api/webhooks/1/x?wait=true');
  assert.match(sent[0][1].embeds[0].title, /· \$MOONCAT$/); assert.match(sent[1][1].embeds[0].title, /· \$BALLHOG$/);
  assert.equal(sent[1][1].username, 'Odds & Ends · Pump Calls');
  const viaWorker = await worker.fetch(post('{"title":"Now trending: X1","body":"y"}'), { ...env, ...penv }, ctx);
  assert.equal(viaWorker.status, 200);
  console.log('pump relay ok');
}

// 📣 #pump-calls: Shortcut posts to the Worker with its own webhook path
{
  const { splitNotification, webhookPassthrough } = await import('./worker.js');
  assert.deepEqual(splitNotification('📣 @kryptokingg called BALLHOG\nLow key good\nPump test'), { title: '@kryptokingg called BALLHOG', body: 'Low key good' });
  assert.deepEqual(splitNotification('🔥 New popular coin: MOONCAT\nMOONCAT is up 54x!\nPump test').title, 'New popular coin: MOONCAT');
  const sent = []; const f = async (u, o) => { sent.push([u, o.body]); return new Response('{"id":"1"}'); };
  const P = '/api/webhooks/123456789/abcdefghijklmnopqrstuvwxyz_-123';
  const req = (body, ct = 'application/json') => new Request('https://w.example' + P + '?wait=true', { method: 'POST', body, headers: { 'content-type': ct } });
  const m = P.match(/^\/api\/webhooks\/(\d+)\/(.+)$/);
  let r = await webhookPassthrough(req(JSON.stringify({ content: '📣 @kryptokingg called BALLHOG\nLow key good\nPump test' })), m, f);
  assert.equal(r.status, 200); assert.equal(sent[0][0], 'https://discord.com' + P + '?wait=true');
  let card = JSON.parse(sent[0][1]); assert.equal(card.embeds[0].title, '🧪 TESTING · 📣 CALL · $BALLHOG'); assert.equal(card.content, undefined);
  await webhookPassthrough(req('content=' + encodeURIComponent('⚡ Now trending: MOONCAT\nhi\nPump test'), 'application/x-www-form-urlencoded'), m, f);
  assert.match(JSON.parse(sent[1][1]).embeds[0].title, /· \$MOONCAT$/);
  await webhookPassthrough(req('🔥 54 traders aped into MOONCAT\n$151.8k flowed in', 'text/plain'), m, f);
  assert.match(JSON.parse(sent[2][1]).embeds[0].title, /· \$MOONCAT$/);
  const own = JSON.stringify({ embeds: [{ title: 'mine' }] });
  await webhookPassthrough(req(own), m, f); assert.equal(sent[3][1], own);                   // already a card: unchanged
  r = await worker.fetch(req(JSON.stringify({ content: '📣 @a called WIF\nx' })), env, ctx); assert.equal(r.status, 200);
  r = await worker.fetch(new Request('https://w.example/api/webhooks/1/short', { method: 'POST', body: '{}' }), env, ctx);
  assert.notEqual(r.status, 200);                                                         // not a webhook link: not forwarded
  console.log('pump passthrough ok');
}

// 📰 /pumpcheck
{
  const { pumpCheck, PUMP_TEST_URLS } = await import('./worker.js');
  let i = 0; const f = async () => (i++ === 0 ? new Response('[{"text":"gm","mint":"x"},{"text":"wif"}]') : new Response('Client not allowed', { status: 403 }));
  const t = await (await pumpCheck(f)).text();
  assert.match(t, /✅ posts \(replies\): HTTP 200 · 2 items/); assert.match(t, /❌ .*HTTP 403 · not JSON \(Client not allowed\)/);
  assert.match(t, /can run from this Worker/); assert.equal(i, PUMP_TEST_URLS.length);
  assert.match(await (await pumpCheck(async () => new Response('nope', { status: 404 }))).text(), /did not give posts/);
  console.log('pumpcheck ok');
}

// 🥃 /xfeed
{
  const X = await import('./xfeed.js');
  class Storage { constructor() { this.m = new Map(); } async get(k) { return this.m.get(k); } async put(k, v) { this.m.set(k, structuredClone(v)); } }
  const store = new X.XFeedStore({ storage: new Storage() });
  const xenv = { DISCORD_TOKEN: 'tok', XFEED: { idFromName: () => 'id', get: () => ({ fetch: (u, o) => store.fetch(new Request(u, o)) }) } };
  const ALL = (1n << 50n) - 1n;
  const ix = (sub, opts = [], perms = ALL, app = ALL) => ({ channel_id: '555', app_permissions: String(app), member: { permissions: String(perms), user: { username: 'owner' } },
    data: { name: 'xfeed', options: [{ name: sub, options: opts.map(([name, value]) => ({ name, value })) }] } });
  // only admins
  assert.equal((await X.xfeedAnswer(ix('add', [['account', 'elonmusk']], 2048n), xenv)).flags, 64);
  assert.equal(X.XFEED.default_member_permissions, '8');
  // bot can't post here → tells how to fix, nothing saved
  const noperm = await X.xfeedAnswer(ix('add', [['account', 'elonmusk']], ALL, 1024n), xenv);
  assert.match(noperm.embeds[0].description, /Send Messages/); assert.equal((await X.getFeed(xenv)).accounts.elonmusk, undefined);
  // bad name
  assert.equal((await X.xfeedAnswer(ix('add', [['account', 'not a name!']]), xenv)).flags, 64);
  assert.equal(X.handleOf('https://x.com/ElonMusk/status/1'), 'ElonMusk'); assert.equal(X.handleOf('@Tyrelle_AB'), 'Tyrelle_AB');
  // add two
  assert.match((await X.xfeedAnswer(ix('add', [['account', '@ElonMusk'], ['only_coins', true]]), xenv)).embeds[0].title, /Now following @ElonMusk/);
  await X.xfeedAnswer(ix('add', [['account', 'TyrelleAB']]), xenv);
  let feed = await X.getFeed(xenv);
  assert.deepEqual(Object.keys(feed.accounts).sort(), ['elonmusk', 'tyrelleab']); assert.equal(feed.accounts.elonmusk.only_coins, true); assert.equal(feed.accounts.elonmusk.channel, '555');

  // cron: first look records the newest post without posting; later only new own posts go out, oldest first
  const posts = []; let tl = { elonmusk: [], tyrelleab: [] }; let blocked = false;
  const st = (id, text, extra = {}) => ({ type: 'status', id, text, url: 'https://x.com/a/status/' + id, author: { screen_name: extra.who || 'TyrelleAB' }, created_timestamp: 1765400000, ...extra });
  const fx = async (u, o = {}) => {
    if (u.startsWith('https://api.fxtwitter.com/')) {
      const h = decodeURIComponent(u.split('/profile/')[1].split('/')[0]).toLowerCase();
      if (h === 'elonmusk' && blocked) return new Response('{}', { status: 403 });
      return new Response(JSON.stringify({ code: 200, results: tl[h] }));
    }
    if (u.includes('/channels/555/messages')) { posts.push(JSON.parse(o.body)); return new Response('{}'); }
    throw new Error(u);
  };
  tl.tyrelleab = [st('100', 'old one')]; tl.elonmusk = [st('900', 'old', { who: 'elonmusk' })];
  assert.equal((await X.xfeedTick(xenv, fx)).sent, 0); assert.equal(posts.length, 0);
  tl.tyrelleab = [st('103', 'third'), st('102', 'a reply', { replying_to: { screen_name: 'x' } }), st('101', 'second'), st('100', 'old one')];
  tl.elonmusk = [st('902', 'Cybercab rides are $5', { who: 'elonmusk' }), st('901', 'buying more $DOGE', { who: 'elonmusk' }), st('900', 'old', { who: 'elonmusk' })];
  const log = await X.xfeedTick(xenv, fx);
  assert.equal(log.sent, 3);
  assert.deepEqual(posts.map((p) => p.embeds[0].description), ['buying more $DOGE', 'second', 'third']);
  assert.equal(posts[0].embeds[0].title, '🥃 X LIVE FEED · @elonmusk'); assert.deepEqual(posts[0].allowed_mentions, { parse: [] });
  assert.equal(posts[1].embeds[0].fields[1].value, '[View on X](https://x.com/a/status/101)');
  assert.equal((await X.xfeedTick(xenv, fx)).sent, 0);                                       // nothing new: nothing posted twice
  // X blocks an account → list says so
  blocked = true; await X.xfeedTick(xenv, fx);
  const list = await X.xfeedAnswer(ix('list'), xenv);
  assert.match(list.embeds[0].description, /\*\*@ElonMusk\*\* → <#555> · coin posts only · 🚫 X is blocking/);
  assert.match(list.embeds[0].description, /\*\*@TyrelleAB\*\* → <#555> · ✅ coming through/);
  assert.deepEqual((await X.xfeedStatus(xenv)).map((a) => a.status).sort(), ['blocked', 'ok']);
  // remove
  assert.match((await X.xfeedAnswer(ix('remove', [['account', 'elonmusk']]), xenv)).embeds[0].title, /Stopped following @ElonMusk/);
  assert.equal((await X.xfeedAnswer(ix('remove', [['account', 'elonmusk']]), xenv)).flags, 64);
  assert.ok(X.aboutCoins('new $PEPE launch') && X.aboutCoins('Solana is fast') && !X.aboutCoins('All Cybercab rides in Miami are $5'));

  // through the Worker: signed /xfeed interaction answers; cron runs the feed
  const wenv = { ...env, ...xenv };
  const r = await worker.fetch(await signed({ type: 2, ...ix('list') }), wenv, ctx);
  assert.match((await r.json()).data.embeds[0].title, /X feed · 1 account/);
  assert.ok(COMMANDS.some((c) => c.name === 'xfeed'));
  // an account whose timeline was empty/unreadable when added still gets its first post (posted after it was added)
  posts.length = 0; tl.newbie = null;
  const fx2 = async (u, o = {}) => {
    if (u.includes('/profile/newbie/')) return tl.newbie ? new Response(JSON.stringify({ code: 200, results: tl.newbie })) : new Response('{"code":404}', { status: 404 });
    return fx(u, o);
  };
  await X.xfeedAnswer(ix('add', [['account', 'newbie']]), xenv);
  await X.xfeedTick(xenv, fx2); assert.equal((await X.getFeed(xenv)).accounts.newbie.status, 'not_found');
  const now = Math.floor(Date.now() / 1000) + 5;
  tl.newbie = [st('51', 'my first post', { who: 'newbie', created_timestamp: now }), st('50', 'from last year', { who: 'newbie', created_timestamp: 1700000000 })];
  await X.xfeedTick(xenv, fx2);
  assert.deepEqual(posts.map((p) => p.embeds[0].description), ['my first post']);
  await X.xfeedTick(xenv, fx2); assert.equal(posts.length, 1);
  console.log('xfeed ok');
}
