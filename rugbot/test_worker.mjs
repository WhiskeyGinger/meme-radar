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

// 📣 #pump-calls relay
{
  const { parsePump, pumpCard, pumpRelay } = await import('./worker.js');
  const t = (title, body) => pumpCard(title, body).embeds[0];
  assert.equal(t('@kryptokingg called BALLHOG', 'Low key good').title, '$BALLHOG');
  assert.match(t('@kryptokingg called BALLHOG', 'Low key good').description, /Called by \*\*@kryptokingg\*\*/);
  const up = t('@schoen updated their POLYBEAR call', 'POLYBEAR: live on twitch');
  assert.equal(up.title, '$POLYBEAR'); assert.match(up.description, /> live on twitch/); assert.match(up.author.name, /UPDATED/);
  assert.equal(t('New popular coin: MOONCAT', 'MOONCAT is up 54x!').title, '$MOONCAT');
  assert.equal(t('Now trending: mooncat', 'x').title, '$MOONCAT');
  assert.match(t('54 traders aped into MOONCAT', '$151.8k flowed in').description, /54 traders aped in/);
  const mk = t('@cupsey', 'called Vikings · Vikings vs. Patriots at 63% · Almost 2x');
  assert.equal(mk.title, 'Vikings'); assert.match(mk.author.name, /MARKET/); assert.equal(mk.url, undefined);
  assert.equal(parsePump('@cupsey called Vikings · Vikings vs. Patriots at 63%', 'x').kind, 'market');
  assert.equal(t('Something new', 'hello').title, 'Something new');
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
  assert.equal(sent[0][1].embeds[0].title, '$MOONCAT'); assert.equal(sent[1][1].embeds[0].title, '$BALLHOG');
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
  let card = JSON.parse(sent[0][1]); assert.equal(card.embeds[0].title, '$BALLHOG'); assert.equal(card.content, undefined);
  await webhookPassthrough(req('content=' + encodeURIComponent('⚡ Now trending: MOONCAT\nhi\nPump test'), 'application/x-www-form-urlencoded'), m, f);
  assert.equal(JSON.parse(sent[1][1]).embeds[0].title, '$MOONCAT');
  await webhookPassthrough(req('🔥 54 traders aped into MOONCAT\n$151.8k flowed in', 'text/plain'), m, f);
  assert.equal(JSON.parse(sent[2][1]).embeds[0].title, '$MOONCAT');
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
