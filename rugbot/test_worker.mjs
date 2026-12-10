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
