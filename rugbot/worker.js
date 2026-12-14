// 🛡️ Rug Intel · /rugcheck — a Discord slash command on a free Cloudflare Worker.
//
// /rugcheck address:<wallet or coin contract>
//   • a wallet on the list  → 🚩 Flagged / 🔎 On watch card with its track record
//   • a coin (contract)     → its top holders (RugCheck) compared with the list
//   • anything else         → ✅ Not on the list (with what that does and doesn't mean)
//
// Data: flagged.json on meme-radar's public wallets-data branch (written hourly by wallets.py). Read only. No wallet keys, no
// trading. Paste this whole file into the Worker, then set (Settings → Variables and Secrets):
//   DISCORD_PUBLIC_KEY      text   (Developer Portal → General Information → Public Key)
//   DISCORD_APPLICATION_ID  text   (Developer Portal → General Information → Application ID)
//   DISCORD_TOKEN           secret (Developer Portal → Bot → Reset Token); only used once, by /register
// Then open https://<your worker>/register once, and set the Interactions Endpoint URL to https://<your worker>/

import { XFEED, XFeedStore, xfeedAnswer, xfeedTick, xfeedStatus } from './xfeed.js';
export { XFeedStore };

const LIST_URL = 'https://raw.githubusercontent.com/WhiskeyGinger/meme-radar/wallets-data/flagged.json';
const RUGCHECK_API = 'https://api.rugcheck.xyz/v1/tokens/%s/report';
const API = 'https://discord.com/api/v10';
const RED = 0xE03C3C, AMBER = 0xF2C230, GREEN = 0x3BA55C;
const FOOTER = 'Rug Intel · on-chain track records, not accusations · research only · not advice';
const BASE58 = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;

// 📌 /follow — add or remove wallets the 🧠 smart-trades feed and 📣 call check follow by name (added 2026-12-08).
// Works only in channels whose name contains one of FOLLOW_CHANNELS (both private). The list lives in a Durable Object
// (FollowList, declared in wrangler.toml, nothing to set up) and is served read-only at GET /followed.json, which meme-radar's
// smart_feed.py reads every minute. Built-in wallets (smart_feed.PINNED) can be hidden with remove and brought back with add.
export const FOLLOW_CHANNELS = ['smart-trades', 'call-check'];
export const FOLLOW = {
  name: 'follow', type: 1, contexts: [0],
  description: 'Add, remove or list the wallets followed in smart trades and call check',
  options: [
    { type: 1, name: 'add', description: 'Follow a wallet by name', options: [
      { type: 3, name: 'wallet', description: 'Solana wallet address', required: true },
      { type: 3, name: 'name', description: 'Name to show on its trades (e.g. Cupsey)', required: true, max_length: 32 }] },
    { type: 1, name: 'remove', description: 'Stop following a wallet', options: [
      { type: 3, name: 'wallet', description: 'Wallet address (or its name)', required: true }] },
    { type: 1, name: 'list', description: 'Show the wallets you added or removed' },
  ],
};

export class FollowList {
  constructor(state) { this.state = state; }
  async fetch(req) {
    let list = (await this.state.storage.get('list')) || { add: {}, removed: {} };
    if (req.method === 'POST') { list = await req.json(); await this.state.storage.put('list', list); }
    return json(list);
  }
}

const followStub = (env) => env.FOLLOW.get(env.FOLLOW.idFromName('main'));
export async function getFollow(env) { return (await followStub(env).fetch('https://do/')).json(); }
async function putFollow(env, list) { await followStub(env).fetch('https://do/', { method: 'POST', body: JSON.stringify(list) }); }

const PIN = 0x5865F2;
const note = (title, description, color = PIN) => ({ embeds: [{ title, description, color, footer: { text: 'Follow list · smart trades + call check pick it up within a minute · research only' } }] });

export async function followAnswer(i, env) {
  const ch = (i.channel && i.channel.name) || '';
  if (!FOLLOW_CHANNELS.some((n) => ch.includes(n))) return { ...note('📌 Follow', 'Use **/follow** in 🧠 smart-trades or 📣 call-check.', AMBER), flags: 64 };
  const sub = (i.data.options || [])[0] || {}; const opt = (k) => (((sub.options || []).find((o) => o.name === k) || {}).value || '').trim();
  const who = ((i.member && i.member.user) || i.user || {}).username || 'someone';
  const list = await getFollow(env); list.add = list.add || {}; list.removed = list.removed || {};
  if (sub.name === 'list') {
    const rows = Object.entries(list.add).map(([a, r]) => `📌 **${r.name}** · [\`${short(a)}\`](${solscan(a)}) · added by ${r.by}`);
    const gone = Object.entries(list.removed).map(([a, r]) => `🚫 ${r.name || short(a)} · removed by ${r.by}`);
    return note('📌 Followed wallets', ([...rows, ...gone].join('\n') || 'Nothing added yet. Built-in wallets (Cupsey, kryptokingg, Trey, Shoen, ®️ creator) are followed anyway.').slice(0, 4000)
      + '\n\nAdd one: `/follow add wallet:<address> name:<name>`');
  }
  if (sub.name === 'add') {
    const addr = opt('wallet'), name = opt('name').replace(/[*_`~|>@#]/g, '').slice(0, 32);
    if (!BASE58.test(addr)) return { ...note('📌 Follow', 'That doesn\'t look like a Solana wallet address.', AMBER), flags: 64 };
    if (!name) return { ...note('📌 Follow', 'Give it a name to show on its trades.', AMBER), flags: 64 };
    if (Object.keys(list.add).length >= 50) return { ...note('📌 Follow', 'The list is full (50). Remove one first.', AMBER), flags: 64 };
    list.add[addr] = { name, by: who, at: new Date().toISOString() }; delete list.removed[addr];
    await putFollow(env, list);
    return note(`📌 Now following ${name}`, `[\`${short(addr)}\`](${solscan(addr)}) · its buys and sells post in 🧠 smart-trades and its sells get checked in 📣 call-check from the next minute.\nOnly trades from now on are posted.`, GREEN);
  }
  if (sub.name === 'remove') {
    const q = opt('wallet').toLowerCase();
    const hit = Object.keys(list.add).find((a) => a.toLowerCase() === q || list.add[a].name.toLowerCase() === q);
    if (hit) { const n = list.add[hit].name; delete list.add[hit]; await putFollow(env, list); return note(`🚫 Stopped following ${n}`, `\`${short(hit)}\` is off the list.`, RED); }
    if (!BASE58.test(opt('wallet'))) return { ...note('📌 Follow', 'No added wallet by that name. For a built-in one (Cupsey, kryptokingg, Trey, Shoen, ®️ creator) paste its address.', AMBER), flags: 64 };
    list.removed[opt('wallet')] = { by: who, at: new Date().toISOString() }; await putFollow(env, list);
    return note('🚫 Stopped following', `\`${short(opt('wallet'))}\` won't be followed (if it was a built-in wallet, \`/follow add\` brings it back).`, RED);
  }
  return { ...note('📌 Follow', 'Unknown option.', AMBER), flags: 64 };
}

// 🪞 /copybot — the copy bot's kill switch (added 2026-12-09). /copybot stop pauses new copy buys within ~15 seconds (open
// dry-run positions still sell on their rules); /copybot start resumes; /copybot status shows which. Stored next to the follow
// list (same Durable Object) and served in followed.json as {copybot: {paused, by, at}}, which smart_feed.py reads every look.
// Works only in a channel whose name contains one of COPYBOT_CHANNELS (private).
export const COPYBOT_CHANNELS = ['bot-dry-run'];
export const COPYBOT = {
  name: 'copybot', type: 1, contexts: [0],
  description: 'Pause, resume or check the copy bot',
  options: [
    { type: 1, name: 'stop', description: 'Pause new copy buys (kill switch)' },
    { type: 1, name: 'start', description: 'Resume copy buys' },
    { type: 1, name: 'status', description: 'Is the copy bot running or paused?' },
  ],
};

export async function copybotAnswer(i, env) {
  const ch = (i.channel && i.channel.name) || '';
  if (!COPYBOT_CHANNELS.some((n) => ch.includes(n))) return { ...note('🪞 Copy bot', 'Use **/copybot** in #bot-dry-run.', AMBER), flags: 64 };
  const sub = ((i.data.options || [])[0] || {}).name;
  const who = ((i.member && i.member.user) || i.user || {}).username || 'someone';
  const list = await getFollow(env); const cb = list.copybot || { paused: false };
  const foot = (e) => ({ embeds: [{ ...e.embeds[0], footer: { text: 'Copy bot · dry run · picked up within ~15 seconds' } }] });
  if (sub === 'stop' || sub === 'start') {
    list.copybot = { paused: sub === 'stop', by: who, at: new Date().toISOString() }; await putFollow(env, list);
    return sub === 'stop'
      ? foot(note('🛑 Copy bot paused', `No new copy buys until \`/copybot start\`. Open positions still sell on their rules. (by ${who})`, RED))
      : foot(note('🟢 Copy bot running', `Copying your followed wallets again. (by ${who})`, GREEN));
  }
  if (sub === 'status') return foot(note(cb.paused ? '🛑 Copy bot is paused' : '🟢 Copy bot is running',
    cb.at ? `Last changed by ${cb.by} · ${ago(cb.at)}` : 'Never paused.', cb.paused ? RED : GREEN));
  return { ...note('🪞 Copy bot', 'Unknown option.', AMBER), flags: 64 };
}

export const COMMAND = {
  name: 'rugcheck', type: 1,
  description: 'Check a Solana wallet or coin against the Rug Intel list',
  options: [{ type: 3, name: 'address', description: 'Wallet address, or a coin\'s contract address', required: true }],
};

const hex = (h) => new Uint8Array(h.match(/.{1,2}/g).map((b) => parseInt(b, 16)));
const short = (a) => a.slice(0, 4) + '…' + a.slice(-4);
const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { 'content-type': 'application/json' } });

export async function verify(req, body, publicKey) {
  const sig = req.headers.get('x-signature-ed25519'), ts = req.headers.get('x-signature-timestamp');
  if (!sig || !ts || !publicKey) return false;
  const data = new TextEncoder().encode(ts + body);
  for (const alg of [{ name: 'Ed25519' }, { name: 'NODE-ED25519', namedCurve: 'NODE-ED25519' }]) {
    try {
      const key = await crypto.subtle.importKey('raw', hex(publicKey), alg, false, ['verify']);
      return await crypto.subtle.verify(alg.name, key, hex(sig), data);
    } catch (e) { /* try the older algorithm name */ }
  }
  return false;
}

function ago(iso) {
  const m = Math.floor((Date.now() - Date.parse(iso)) / 60000);
  return m < 60 ? m + 'm ago' : m < 2880 ? Math.floor(m / 60) + 'h ago' : Math.floor(m / 1440) + 'd ago';
}

async function loadList(f) {
  const r = await f(LIST_URL, { cf: { cacheTtl: 300, cacheEverything: true } });
  if (!r.ok) throw new Error('list ' + r.status);
  const x = await r.json();
  x.watch = x.watch || []; x.detail = x.detail || {};
  return x;
}

const record = (d) => `**${d.rugs}** collapsed · **${d.ok}** survived · **${Math.round(100 * d.rate)}%** collapse rate`;
const solscan = (a) => 'https://solscan.io/account/' + a;
const buttons = (list) => [{ type: 1, components: list.slice(0, 5).map(([label, url]) => ({ type: 2, style: 5, label, url })) }];

function coverageLine(list) {
  const c = list.coverage || {};
  return `Rug Intel tracks **${c.decided || 0}** checked coins · **${list.flagged.length}** flagged · **${list.watch.length}** on watch · list updated ${list.updated ? ago(list.updated) : 'n/a'}`;
}

export function walletCard(addr, list) {
  const d = list.detail[addr];
  if (d) {
    const flagged = d.tier !== 'watch';
    return {
      embeds: [{
        title: flagged ? '🚩 Flagged wallet' : '🔎 Wallet on watch', color: flagged ? RED : AMBER, url: solscan(addr),
        description: '`' + addr + '`\n' + (flagged
          ? `Held a large share of **${d.rugs} coins that collapsed** when our scanner checked them.`
          : `Held a large share of **${d.rugs} coins that collapsed**: one more and it is flagged.`),
        fields: [
          { name: 'Track record', value: record(d) + ` · last seen ${ago(d.last)}` },
          { name: 'Collapsed coins it held', value: (d.coins || []).map((s) => '$' + s).join(' · ').slice(0, 1024) || '—' },
          { name: 'What this means', value: 'A repeat pattern fits a rug crew\'s helper wallet, but can also be a bot. Treat any coin it holds with extra caution.' },
        ],
        footer: { text: FOOTER }, timestamp: new Date().toISOString(),
      }],
      components: buttons([['Wallet on Solscan', solscan(addr)]]),
    };
  }
  return {
    embeds: [{
      title: '✅ Not on the Rug Intel list', color: GREEN, url: solscan(addr),
      description: '`' + addr + '`\nThis wallet isn\'t flagged or on watch, and it isn\'t a coin RugCheck knows.',
      fields: [{ name: 'Good to know', value: 'Not on the list ≠ safe. The list only knows wallets seen in coins our scanner checked.\n' + coverageLine(list) }],
      footer: { text: FOOTER }, timestamp: new Date().toISOString(),
    }],
    components: buttons([['Wallet on Solscan', solscan(addr)]]),
  };
}

export function coinCard(mint, report, list) {
  const sym = (report.tokenMeta && report.tokenMeta.symbol) || (report.token && report.token.symbol) || short(mint);
  const holders = (report.topHolders || []).filter((h) => h.owner || h.address);
  const hits = holders.map((h) => ({ a: h.owner || h.address, pct: Number(h.pct) || 0 })).filter((h) => list.detail[h.a]);
  const flagged = hits.filter((h) => list.detail[h.a].tier !== 'watch');
  const color = flagged.length ? RED : hits.length ? AMBER : GREEN;
  const title = flagged.length ? `🚩 $${sym} · ${flagged.length} flagged wallet${flagged.length > 1 ? 's' : ''} in top holders`
    : hits.length ? `🔎 $${sym} · watched wallet in top holders` : `✅ $${sym} · no listed wallets in top holders`;
  const rows = hits.slice(0, 10).map((h) => {
    const d = list.detail[h.a];
    return `${d.tier === 'watch' ? '🔎' : '🚩'} [\`${short(h.a)}\`](${solscan(h.a)}) · holds **${h.pct.toFixed(1)}%** · ${d.rugs}/${d.rugs + d.ok} collapsed`;
  });
  const fields = [];
  if (rows.length) fields.push({ name: 'Listed wallets holding this coin', value: rows.join('\n').slice(0, 1024) });
  fields.push({ name: 'Checked', value: `Top **${holders.length}** holders from RugCheck, right now.\n` + coverageLine(list) });
  if (!hits.length) fields.push({ name: 'Good to know', value: 'No match ≠ safe. Rug crews use fresh wallets too; check RugCheck\'s own warnings as well.' });
  return {
    embeds: [{
      title, color, url: 'https://rugcheck.xyz/tokens/' + mint,
      description: '`' + mint + '`' + (hits.length ? '\nThese wallets held large shares of coins that later collapsed. Extra caution.' : ''),
      fields, footer: { text: FOOTER }, timestamp: new Date().toISOString(),
    }],
    components: buttons([['Coin on RugCheck', 'https://rugcheck.xyz/tokens/' + mint], ['Chart on DexScreener', 'https://dexscreener.com/solana/' + mint]]),
  };
}

const errorCard = (text) => ({ embeds: [{ title: '⚠️ Rug Intel', description: text, color: AMBER, footer: { text: FOOTER } }] });

export async function answer(addr, f = fetch) {
  addr = (addr || '').trim();
  if (!BASE58.test(addr)) return errorCard('That doesn\'t look like a Solana address. Paste a wallet address or a coin\'s contract address.');
  let list;
  try { list = await loadList(f); } catch (e) { return errorCard('The Rug Intel list couldn\'t be loaded just now. Try again in a minute.'); }
  if (list.detail[addr]) return walletCard(addr, list);
  try {                                                                 // a coin? RugCheck knows it and lists its holders
    const r = await f(RUGCHECK_API.replace('%s', addr), { headers: { accept: 'application/json' } });
    if (r.ok) {
      const report = await r.json();
      if (report && Array.isArray(report.topHolders) && report.topHolders.length) return coinCard(addr, report, list);
    }
  } catch (e) { /* not a coin, or RugCheck is down: answer as a wallet */ }
  return walletCard(addr, list);
}

async function followUp(env, token, body, f = fetch) {
  await f(`${API}/webhooks/${env.DISCORD_APPLICATION_ID}/${token}/messages/@original`, {
    method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ ...body, allowed_mentions: { parse: [] } }),
  });
}

export const COMMANDS = [COMMAND, FOLLOW, XFEED, COPYBOT];

// Runs on the Worker's cron (wrangler.toml) so new commands appear without anyone opening /register: puts the commands only
// when Discord's list is missing one of them.
export async function ensureCommands(env, f = fetch) {
  if (!env.DISCORD_TOKEN || !env.DISCORD_APPLICATION_ID) return false;
  const url = `${API}/applications/${env.DISCORD_APPLICATION_ID}/commands`, auth = { authorization: 'Bot ' + env.DISCORD_TOKEN };
  const have = await f(url, { headers: auth }).then((r) => (r.ok ? r.json() : [])).catch(() => []);
  if (COMMANDS.every((c) => (have || []).some((h) => h.name === c.name && (h.options || []).length === (c.options || []).length))) return false;
  const r = await f(url, { method: 'PUT', headers: { 'content-type': 'application/json', ...auth }, body: JSON.stringify(COMMANDS) });
  return r.ok;
}

async function register(env, f = fetch) {
  if (!env.DISCORD_TOKEN || !env.DISCORD_APPLICATION_ID) return new Response('Set DISCORD_TOKEN and DISCORD_APPLICATION_ID first.', { status: 400 });
  const r = await f(`${API}/applications/${env.DISCORD_APPLICATION_ID}/commands`, {
    method: 'PUT', headers: { 'content-type': 'application/json', authorization: 'Bot ' + env.DISCORD_TOKEN }, body: JSON.stringify(COMMANDS),
  });
  return new Response(r.ok ? '✅ /rugcheck, /follow, /xfeed and /copybot are registered. Now set the Interactions Endpoint URL in the Developer Portal.' : '❌ Discord said ' + r.status + ': ' + (await r.text()).slice(0, 300),
    { status: r.ok ? 200 : 502, headers: { 'content-type': 'text/plain; charset=utf-8' } });
}

// 📣 #pump-calls relay (added 2026-12-11, owner's ask "put the calls on our themed cards, easy to tell the coin's name").
// The owner's iPhone Shortcut forwards each Pump.fun app notification here instead of straight to the channel's webhook:
//   POST /pump   header X-Relay-Key: <PUMP_RELAY_KEY>   JSON body {"title": "...", "body": "..."}
// The coin is read out of the notification ("@kryptokingg called BALLHOG", "Now trending: MOONCAT", "54 traders aped into
// MOONCAT"…) and posted as an Odds & Ends themed card: the ticker is the headline, then the caller and the message.
// A notification it can't read still posts, with the title as the headline. Set two secrets on the Worker:
//   PUMP_RELAY_KEY      any long random text (also typed into the Shortcut)
//   PUMP_CALLS_WEBHOOK  the #pump-calls webhook link (the one the Shortcut used before)
const PUMP_WHO = { username: 'Odds & Ends · Pump Calls', avatar_url: 'https://raw.githubusercontent.com/WhiskeyGinger/prediction-contest/main/brand/avatars/frog.png' };
const PUMP_KINDS = {
  call:     { icon: '📣', label: 'Call',      color: 0xF2C230 },
  market:   { icon: '🎯', label: 'Market call',   color: 0x5B8DEF },
  update:   { icon: '✏️', label: 'Call updated',  color: 0xE0962B },
  popular:  { icon: '🔥', label: 'New popular coin',  color: 0xFF7A59 },
  trending: { icon: '⚡', label: 'Trending',      color: 0x8BFF2E },
  aped:     { icon: '🦍', label: 'Traders aping', color: 0x8BFF2E },
  other:    { icon: '📣', label: 'Pump.fun',      color: 0xF2C230 },
};
const TICKER = /^[A-Za-z0-9$][A-Za-z0-9_.\-]{0,19}$/;
const clean = (s) => String(s ?? '').replace(/\s+/g, ' ').trim();

export function parsePump(title, body) {
  title = clean(title); body = clean(body);
  let m, kind = 'other', caller = null, coin = null, extra = null;
  const t = title.match(/^@?(\S+)$/) && /^called\s/i.test(body) ? `${title} ${body.split(/\s·\s|\n/)[0]}` : title;   // "@cupsey" + "called Vikings · …"
  if ((m = t.match(/^@?(\S+) called (.+)$/i)))                    { kind = 'call'; caller = m[1]; coin = m[2]; }
  else if ((m = t.match(/^@?(\S+) updated their (.+?) call$/i)))  { kind = 'update'; caller = m[1]; coin = m[2]; }
  else if ((m = t.match(/^New popular coin:\s*(.+)$/i)))           { kind = 'popular'; coin = m[1]; }
  else if ((m = t.match(/^Now trending:\s*(.+)$/i)))               { kind = 'trending'; coin = m[1]; }
  else if ((m = t.match(/^([\d,.]+k?) traders aped into (.+)$/i))) { kind = 'aped'; coin = m[2]; extra = `${m[1]} traders aped in`; }
  if (coin) {                                                        // "Vikings · Vikings vs. Patriots at 63%": coin, then the detail
    const parts = coin.split(/\s·\s/); coin = parts[0].trim(); if (parts.length > 1) extra = parts.slice(1).join(' · ');
  }
  if (t !== title) body = body.replace(/^called\s+\S+(\s·\s)?/i, '').trim();
  if (coin) body = body.replace(new RegExp('^\\$?' + coin.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ':\\s*', 'i'), '');   // "POLYBEAR: live on…"
  const lead = (extra || body.split(/\s·\s/)[0] || '').slice(0, 120);                        // "Vikings vs. Patriots at 63%"
  if (kind === 'call' && /\bvs\.?\s|\bat \d+(\.\d+)?%/i.test(lead)) kind = 'market';           // a prediction market, not a coin
  const ticker = !!coin && kind !== 'market' && TICKER.test(coin);
  return { kind, caller, coin, ticker, extra, body };
}

// 2026-12-11 (owner's job #2): the cards match the 🧪 TESTING cards in #graduates: same blue, a "🧪 TESTING · <TYPE> · $COIN"
// title, the testing note first in the footer, and the coin's name in bold everywhere it appears (call line and quoted message).
const PUMP_COLOR = 3447003;                                              // the 🎓 Graduates card blue
const PUMP_TESTING_NOTE = '🧪 Testing: these calls are still being tested. Not advice.';
const escRe = (s) => String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
export function boldCoin(text, coin) {
  if (!text || !coin) return text;
  const bare = coin.replace(/^\$/, '');
  return text.replace(new RegExp('(^|[^\\w$*])(\\$?' + escRe(bare) + ')(?![\\w*])', 'gi'), (_, pre, c) => `${pre}**${c}**`);
}

export function pumpCard(title, body, now = new Date()) {
  const p = parsePump(title, body), k = PUMP_KINDS[p.kind];
  const coin = p.coin ? (p.ticker ? '$' + p.coin.replace(/^\$/, '').toUpperCase() : p.coin) : null;
  const head = coin || clean(title) || 'Pump.fun';
  const lines = [];
  if (p.caller && coin) lines.push(p.kind === 'update' ? `**@${p.caller}** updated their **${coin}** call` : `**@${p.caller}** called **${coin}**`);
  else if (p.caller) lines.push(`Called by **@${p.caller}**`);
  else if (coin) lines.push(`${k.icon} ${k.label}: **${coin}**`);
  if (p.extra) lines.push(`**${p.extra}**`);
  if (p.body) lines.push('> ' + boldCoin(p.body.slice(0, 1500), p.coin));
  if (!coin && clean(title) && !p.body) lines.push(clean(title));
  const e = { title: `🧪 TESTING · ${k.icon} ${k.label.toUpperCase()} · ${head}`.slice(0, 256), color: PUMP_COLOR,
    description: lines.join('\n').slice(0, 4000) || undefined,
    footer: { text: `${PUMP_TESTING_NOTE} · From the Pump.fun app · very high risk · not advice` }, timestamp: now.toISOString() };
  if (coin) {
    if (p.ticker) e.url = 'https://dexscreener.com/search?q=' + encodeURIComponent(p.coin.replace(/^\$/, ''));
    e.fields = [{ name: p.kind === 'market' ? 'Pick' : 'Coin', value: `**${coin}**`, inline: true }, { name: 'Type', value: `${k.icon} ${k.label}`, inline: true }];
    if (p.caller) e.fields.push({ name: 'Caller', value: '@' + p.caller, inline: true });
  }
  return { ...PUMP_WHO, allowed_mentions: { parse: [] }, embeds: [e] };
}

function sameKey(a, b) {
  a = String(a || ''); b = String(b || ''); if (!a || !b || a.length !== b.length) return false;
  let d = 0; for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i); return d === 0;
}

export async function pumpRelay(req, env, f = fetch) {
  const say = (msg, status) => new Response(JSON.stringify({ ok: status === 200, message: msg }), { status, headers: { 'content-type': 'application/json' } });
  if (!env.PUMP_RELAY_KEY || !env.PUMP_CALLS_WEBHOOK) return say('Set PUMP_RELAY_KEY and PUMP_CALLS_WEBHOOK on the Worker first.', 503);
  const key = req.headers.get('x-relay-key') || new URL(req.url).searchParams.get('key');
  if (!sameKey(key, env.PUMP_RELAY_KEY)) return say('Wrong or missing key.', 401);
  const raw = await req.text(); let title = '', body = '';
  try { const j = JSON.parse(raw); title = j.title ?? j.Title ?? ''; body = j.body ?? j.Body ?? j.text ?? j.message ?? ''; }
  catch { [title, ...body] = raw.split('\n'); body = body.join('\n'); }                    // plain text: first line is the title
  if (!clean(title) && !clean(body)) return say('Empty notification.', 400);
  if (!clean(title)) { [title, ...body] = clean(body).split(/\n/); body = body.join(' '); }
  const r = await f(env.PUMP_CALLS_WEBHOOK + (env.PUMP_CALLS_WEBHOOK.includes('?') ? '&' : '?') + 'wait=true',
    { method: 'POST', redirect: 'manual', headers: { 'content-type': 'application/json' }, body: JSON.stringify(pumpCard(title, body)) });
  return r.ok ? say('Posted.', 200) : say('Discord said ' + r.status, 502);
}

// 📣 Easiest setup (2026-12-11): the Shortcut keeps its own Discord webhook link and only swaps the start of it,
//   https://discord.com/api/webhooks/<id>/<token>  →  https://<worker>/api/webhooks/<id>/<token>
// and keeps sending the same message. The Worker turns the message's text into the themed card and posts it to that same
// webhook. No secrets to set: whoever holds a webhook link can post to it anyway, and the Worker only ever posts to
// discord.com webhook links. A message that already has embeds or files is passed on unchanged.
const WEBHOOK_PATH = /^\/api\/webhooks\/(\d{5,25})\/([A-Za-z0-9_\-]{20,120})\/?$/;
const LEAD_SYMBOLS = /^[^\p{L}\p{N}@$#]+/u;                                  // a leading 📣 / 🔥 / ⚡ the Shortcut or app added

export function splitNotification(content) {
  const lines = String(content || '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  while (lines.length > 1 && /^pump test$/i.test(lines[lines.length - 1])) lines.pop();   // the Shortcut's test label
  const title = (lines.shift() || '').replace(LEAD_SYMBOLS, '').trim();
  return { title, body: lines.join('\n') };
}

export async function webhookPassthrough(req, m, f = fetch) {
  const hook = `https://discord.com/api/webhooks/${m[1]}/${m[2]}`;
  const ct = req.headers.get('content-type') || ''; let content = '', raw = null, embeds = false;
  if (ct.includes('multipart/form-data') || ct.includes('application/x-www-form-urlencoded')) {
    const form = await req.formData(); const pj = form.get('payload_json');
    const j = pj ? JSON.parse(pj) : {}; content = form.get('content') || j.content || '';
    embeds = !!((j.embeds && j.embeds.length) || [...form.keys()].some((k) => k.startsWith('file')));
    if (embeds) return new Response('Send messages with pictures straight to Discord.', { status: 400 });
  } else {
    raw = await req.text();
    try { const j = JSON.parse(raw); content = j.content || ''; embeds = !!(j.embeds && j.embeds.length); }
    catch { content = raw; }
  }
  const { title, body } = splitNotification(content);
  const out = embeds || !title ? raw : JSON.stringify(pumpCard(title, body));
  const r = await f(hook + '?wait=true', { method: 'POST', redirect: 'manual', headers: { 'content-type': 'application/json' }, body: out });
  return new Response(await r.text(), { status: r.status, headers: { 'content-type': 'application/json' } });
}

// 📰 Pump feed test page (2026-12-11): does Pump.fun answer this Worker? GitHub's servers get "Client not allowed", so the
// Pump feed (followed callers' Pump.fun posts → #pump-feed) has been off since Dec 8. GET /pumpcheck asks Pump.fun for one
// followed caller's posts and callouts and shows what came back (status and how many posts). Read-only, nothing is posted.
const PUMP_TEST_WALLET = '69z4qTgQ5DBRTJvnQzx2h8jZhNsv5UgADotEwwKUm2JS';   // kryptokingg (built-in followed caller)
export const PUMP_TEST_URLS = [
  ['posts (replies)', 'https://frontend-api-v3.pump.fun/replies/user-replies/%s?limit=20&offset=0'],
  ['posts (v3 replies)', 'https://frontend-api-v3.pump.fun/replies/%s?limit=20&offset=0'],
  ['callouts (advanced)', 'https://advanced-api-v2.pump.fun/callout/list/%s?limit=20&sortBy=createdAt&sortOrder=desc'],
  ['callouts (v3)', 'https://frontend-api-v3.pump.fun/callouts/user/%s?limit=20'],
  ['profile', 'https://frontend-api-v3.pump.fun/users/%s'],
];
function countItems(j) {
  let n = 0; const walk = (o) => { if (Array.isArray(o)) o.forEach(walk); else if (o && typeof o === 'object') {
    if (['text', 'content', 'message', 'mint'].some((k) => typeof o[k] === 'string')) { n++; return; } Object.values(o).forEach(walk); } };
  walk(j); return n;
}
export async function pumpCheck(f = fetch) {
  const lines = ['📰 Pump feed test · does Pump.fun answer this Cloudflare Worker?', ''];
  let ok = 0;
  for (const [label, u] of PUMP_TEST_URLS) {
    try {
      const r = await f(u.replace('%s', PUMP_TEST_WALLET), { redirect: 'manual', headers: { accept: 'application/json', origin: 'https://pump.fun', referer: 'https://pump.fun/',
        'user-agent': 'Mozilla/5.0 (compatible; OddsAndEnds-PumpFeed/1.0)' } });
      const text = await r.text(); let items = null;
      try { items = countItems(JSON.parse(text)); } catch {}
      if (r.ok && items) ok++;
      lines.push(`${r.ok && items ? '✅' : r.ok ? '🟡' : '❌'} ${label}: HTTP ${r.status}${items !== null ? ` · ${items} items` : ` · not JSON (${text.slice(0, 60).replace(/\s+/g, ' ')})`}`);
    } catch (e) { lines.push(`❌ ${label}: ${e.name || 'error'}`); }
  }
  lines.push('', ok ? '✅ Pump.fun answers Cloudflare: the Pump feed can run from this Worker.' : '❌ Pump.fun did not give posts to Cloudflare either.');
  return new Response(lines.join('\n'), { headers: { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store' } });
}

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    if (req.method === 'GET' && url.pathname === '/register') return register(env);
    if (req.method === 'GET' && url.pathname === '/pumpcheck') return pumpCheck();
    if (req.method === 'GET' && url.pathname === '/followed.json') {
      const l = env.FOLLOW ? await getFollow(env) : { add: {}, removed: {} };
      return new Response(JSON.stringify(l), { headers: { 'content-type': 'application/json', 'cache-control': 'no-store' } });
    }
    if (req.method === 'GET' && url.pathname === '/xfeed.json')
      return new Response(JSON.stringify(await xfeedStatus(env)), { headers: { 'content-type': 'application/json', 'cache-control': 'no-store' } });
    if (req.method === 'GET') return new Response('🛡️ Rug Intel /rugcheck is running.', { headers: { 'content-type': 'text/plain; charset=utf-8' } });
    if (req.method !== 'POST') return new Response('Method not allowed', { status: 405 });
    const wh = url.pathname.match(WEBHOOK_PATH);
    if (wh) return webhookPassthrough(req, wh);                                       // 📣 #pump-calls: same link, Worker's domain
    if (url.pathname === '/pump') return pumpRelay(req, env);                         // 📣 #pump-calls relay (iPhone Shortcut)
    const body = await req.text();
    if (!(await verify(req, body, env.DISCORD_PUBLIC_KEY))) return new Response('Bad signature', { status: 401 });
    const i = JSON.parse(body);
    if (i.type === 1) return json({ type: 1 });                                       // Discord's endpoint check
    if (i.type === 2 && i.data && i.data.name === COMMAND.name) {
      const addr = ((i.data.options || []).find((o) => o.name === 'address') || {}).value;
      ctx.waitUntil(answer(addr).then((card) => followUp(env, i.token, card)).catch(() => followUp(env, i.token, errorCard('Something went wrong. Try again in a minute.'))));
      return json({ type: 5 });                                                       // "Rug Intel is thinking…", answered within seconds
    }
    if (i.type === 2 && i.data && i.data.name === FOLLOW.name) {
      try { return json({ type: 4, data: { allowed_mentions: { parse: [] }, ...(await followAnswer(i, env)) } }); }
      catch (e) { return json({ type: 4, data: { ...errorCard('The follow list couldn\'t be saved just now. Try again in a minute.'), flags: 64 } }); }
    }
    if (i.type === 2 && i.data && i.data.name === COPYBOT.name) {
      try { return json({ type: 4, data: { allowed_mentions: { parse: [] }, ...(await copybotAnswer(i, env)) } }); }
      catch (e) { return json({ type: 4, data: { ...errorCard('The copy bot switch couldn\'t be saved just now. Try again in a minute.'), flags: 64 } }); }
    }
    if (i.type === 2 && i.data && i.data.name === XFEED.name) {
      try { return json({ type: 4, data: { allowed_mentions: { parse: [] }, ...(await xfeedAnswer(i, env)) } }); }
      catch (e) { return json({ type: 4, data: { ...errorCard('The X feed list couldn\'t be saved just now. Try again in a minute.'), flags: 64 } }); }
    }
    return json({ type: 4, data: { content: 'Unknown command.', flags: 64 } });
  },
  async scheduled(event, env, ctx) {
    ctx.waitUntil(xfeedTick(env).catch(() => null));                                // 🥃 X feed: every run (every 2 minutes)
    if (new Date(event.scheduledTime || Date.now()).getUTCMinutes() % 10 === 0) ctx.waitUntil(ensureCommands(env).catch(() => false));
  },
};
