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

const LIST_URL = 'https://raw.githubusercontent.com/WhiskeyGinger/meme-radar/wallets-data/flagged.json';
const RUGCHECK_API = 'https://api.rugcheck.xyz/v1/tokens/%s/report';
const API = 'https://discord.com/api/v10';
const RED = 0xE03C3C, AMBER = 0xF2C230, GREEN = 0x3BA55C;
const FOOTER = 'Rug Intel · on-chain track records, not accusations · research only · not advice';
const BASE58 = /^[1-9A-HJ-NP-Za-km-z]{32,44}$/;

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

async function register(env, f = fetch) {
  if (!env.DISCORD_TOKEN || !env.DISCORD_APPLICATION_ID) return new Response('Set DISCORD_TOKEN and DISCORD_APPLICATION_ID first.', { status: 400 });
  const r = await f(`${API}/applications/${env.DISCORD_APPLICATION_ID}/commands`, {
    method: 'PUT', headers: { 'content-type': 'application/json', authorization: 'Bot ' + env.DISCORD_TOKEN }, body: JSON.stringify([COMMAND]),
  });
  return new Response(r.ok ? '✅ /rugcheck is registered. Now set the Interactions Endpoint URL in the Developer Portal.' : '❌ Discord said ' + r.status + ': ' + (await r.text()).slice(0, 300),
    { status: r.ok ? 200 : 502, headers: { 'content-type': 'text/plain; charset=utf-8' } });
}

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    if (req.method === 'GET' && url.pathname === '/register') return register(env);
    if (req.method === 'GET') return new Response('🛡️ Rug Intel /rugcheck is running.', { headers: { 'content-type': 'text/plain; charset=utf-8' } });
    if (req.method !== 'POST') return new Response('Method not allowed', { status: 405 });
    const body = await req.text();
    if (!(await verify(req, body, env.DISCORD_PUBLIC_KEY))) return new Response('Bad signature', { status: 401 });
    const i = JSON.parse(body);
    if (i.type === 1) return json({ type: 1 });                                       // Discord's endpoint check
    if (i.type === 2 && i.data && i.data.name === COMMAND.name) {
      const addr = ((i.data.options || []).find((o) => o.name === 'address') || {}).value;
      ctx.waitUntil(answer(addr).then((card) => followUp(env, i.token, card)).catch(() => followUp(env, i.token, errorCard('Something went wrong. Try again in a minute.'))));
      return json({ type: 5 });                                                       // "Rug Intel is thinking…", answered within seconds
    }
    return json({ type: 4, data: { content: 'Unknown command.', flags: 64 } });
  },
};
