// 🥃 X live feed · /xfeed (added 2026-12-11, owner's ask: "a way to add X accounts from the channel").
//
//   /xfeed add account:<name> [only_coins:true]   follow an X account; its new posts go to the channel you typed it in
//   /xfeed remove account:<name>                  stop following it
//   /xfeed list                                   who's followed, where they post, and whether X is letting us read them
//
// Only server admins see and can use the command (default_member_permissions = Administrator, checked again here).
// The list lives in a Durable Object (XFeedStore, declared in wrangler.toml, nothing to set up). The Worker's cron reads each
// account's newest posts from FxTwitter's free API (api.fxtwitter.com/2/profile/<name>/statuses, no key) and the bot posts
// them with DISCORD_TOKEN (already set for /rugcheck). Replies and reposts are skipped; only_coins keeps just posts about
// coins/crypto. A newly added account starts from its next post (no flood of old ones). Read-only: nothing is traded.

const API = 'https://discord.com/api/v10';
const FX = 'https://api.fxtwitter.com/2/profile/%s/statuses?count=20';
const GOLD = 0xF2C230, GREEN = 0x3BA55C, RED = 0xE03C3C, AMBER = 0xE0962B;
const FOOTER = 'Whisk3y · live X feed · not advice';
const HANDLE = /^[A-Za-z0-9_]{1,15}$/;
export const XFEED_MAX = 25;          // accounts
export const XFEED_PER_RUN = 8;       // 8 timeline reads + at most 32 Discord posts per cron run
export const XFEED_PRESET = ["TyrelleAB","treysocial","elonmusk","realDonaldTrump","BillyM2k","toly","Pumpfun","solana","MustStopMurad","blknoiz06","sama","JupiterExchange","Raydium","MeteoraAG","cz_binance","VitalikButerin","frankdegods","cobie","zachxbt","lookonchain","WatcherGuru","CoinDesk","WuBlockchain","unusual_whales"];
export const XFEED_RELEASE = "recovery-v1";
// 2026-12-20 (owner): the dashboard's Live X feed (whisk3y-live-feed) now posts these 24 accounts to #x-feed itself, so this
// bot skips them to avoid double posts. Accounts added with /xfeed that Live X doesn't follow (e.g. a1lon9) still post from here.
export const LIVE_X_COVERS = new Set(XFEED_PRESET.map((h) => h.toLowerCase()));
const PRESET_ALIAS = 'whisk3y-watchlist';
export const XFEED_POSTS_PER_ACCOUNT = 4;
const ADMIN = 8n, VIEW = 1024n, SEND = 2048n, EMBED = 16384n;

export const XFEED = {
  name: 'xfeed', type: 1, contexts: [0], default_member_permissions: '8',
  description: 'Add, remove or list the X accounts in the live X feed',
  options: [
    { type: 1, name: 'add', description: 'Follow an X account; its new posts go to this channel', options: [
      { type: 3, name: 'account', description: 'X username, e.g. elonmusk (no @ needed)', required: true, max_length: 40 },
      { type: 5, name: 'only_coins', description: 'Only post its coin/crypto posts (default: every post)' }] },
    { type: 1, name: 'remove', description: 'Stop following an X account', options: [
      { type: 3, name: 'account', description: 'X username', required: true, max_length: 40 }] },
    { type: 1, name: 'list', description: 'Show the followed X accounts and whether each one is coming through' },
  ],
};

export class XFeedStore {
  constructor(state) { this.state = state; }
  async fetch(req) {
    let s = (await this.state.storage.get('feed')) || { accounts: {}, next: 0 };
    if (req.method === 'POST') {
      const body = await req.json();
      // Reload after parsing so a concurrent cron snapshot cannot erase an import.
      s = (await this.state.storage.get('feed')) || { accounts: {}, next: 0 };
      if (new URL(req.url).pathname === '/import') {
        const result = { added: [], existing: [], full: [] };
        for (const handle of XFEED_PRESET) {
          const k = key(handle);
          if (s.accounts[k]) { result.existing.push(handle); continue; }
          if (Object.keys(s.accounts).length >= XFEED_MAX) { result.full.push(handle); continue; }
          s.accounts[k] = { handle, channel: body.channel, only_coins: !!body.only_coins, by: body.by, at: body.at, status: 'waiting', last_id: null };
          result.added.push(handle);
        }
        await this.state.storage.put('feed', s);
        return Response.json({ ...result, total: Object.keys(s.accounts).length });
      }
      if (new URL(req.url).pathname === '/tick') {
        for (const [k, a] of Object.entries(body.accounts)) {
          const current = s.accounts[k];
          if (current && current.at === a.at && current.channel === a.channel && current.only_coins === a.only_coins) s.accounts[k] = a;
        }
        s.next = body.next;
        s.providerRetryAt = Math.max(s.providerRetryAt || 0, body.providerRetryAt || 0);
        s.discordRetryAt = Math.max(s.discordRetryAt || 0, body.discordRetryAt || 0);
      } else s = body;
      await this.state.storage.put('feed', s);
    }
    return new Response(JSON.stringify(s), { headers: { 'content-type': 'application/json' } });
  }
}
const stub = (env) => env.XFEED.get(env.XFEED.idFromName('main'));
export async function getFeed(env) { const s = await (await stub(env).fetch('https://do/')).json(); s.accounts = s.accounts || {}; return s; }
export async function putFeed(env, s) { await stub(env).fetch('https://do/', { method: 'POST', body: JSON.stringify(s) }); }

export const handleOf = (v) => String(v || '').trim().replace(/^https?:\/\/(www\.)?(x|twitter)\.com\//i, '').replace(/^@/, '').split(/[/?#]/)[0];
const key = (h) => h.toLowerCase();
const note = (title, description, color = GOLD, eph = false) => ({ embeds: [{ title, description, color, footer: { text: FOOTER } }], ...(eph ? { flags: 64 } : {}) });
const has = (perms, bit) => { try { return (BigInt(perms || '0') & bit) === bit; } catch { return false; } };
const RETRY_MIN = 60000;
const retryDelay = (r, now) => {
  const raw = r?.headers?.get('retry-after');
  if (!raw) return 0;
  const n = Number(raw);
  return Number.isFinite(n) ? Math.max(0,n*1000) : Math.max(0,Date.parse(raw)-now)||0;
};
const failDelay = (status, streak) => Math.min(6*60, (status==='not_found'?30:status==='blocked'?15:2)*2**Math.min(8,Math.max(0,streak-1)))*RETRY_MIN;
const STATUS = {
  ok: '✅ coming through', waiting: '⏳ first check in a few minutes', blocked: '🚫 X is blocking reads of this account right now',
  not_found: '❓ X shows no posts for it (wrong name, private, or a new account X hides from logged-out viewers)', no_permission: '⚠️ the bot can\'t post in that channel', error: '⚠️ couldn\'t read it last time', delivery_error: '⚠️ post delivery needs retry',
};

// /xfeed — answered right away (type 4). i = Discord interaction.
export async function xfeedAnswer(i, env) {
  if (!has(i.member && i.member.permissions, ADMIN)) return note('🥃 X feed', 'Only server admins can change the X feed.', AMBER, true);
  const sub = (i.data.options || [])[0] || {}; const opt = (k) => ((sub.options || []).find((o) => o.name === k) || {}).value;
  const who = ((i.member && i.member.user) || {}).username || 'admin';
  const s = await getFeed(env);
  if (sub.name === 'list') {
    const rows = Object.values(s.accounts).sort((a, b) => a.handle.localeCompare(b.handle)).map((a) =>
      `**@${a.handle}** → <#${a.channel}>${a.only_coins ? ' · coin posts only' : ''} · ${STATUS[a.status || 'waiting'] || a.status}`);
    return note(`🥃 X feed · ${rows.length} account${rows.length === 1 ? '' : 's'}`,
      ((rows.join('\n') || 'No accounts yet.') + '\n\nAdd one: `/xfeed add account:<name>` · Bulk: `/xfeed add account:whisk3y-watchlist` in the destination channel.').slice(0, 4000));
  }
  const h = handleOf(opt('account'));
  const preset = sub.name === 'add' && key(h) === PRESET_ALIAS;
  if (!preset && !HANDLE.test(h)) return note('🥃 X feed', 'That doesn\'t look like an X username (letters, numbers and _ only, up to 15).', AMBER, true);
  if (sub.name === 'add') {
    const ap = i.app_permissions;
    if (ap !== undefined && !(has(ap, VIEW) && has(ap, SEND) && has(ap, EMBED)))
      return note('🥃 X feed', `The bot can't post in this channel yet. Channel settings → Permissions → add the bot and allow **View Channel**, **Send Messages** and **Embed Links**, then run this again.`, AMBER, true);
    if (preset) {
      const r = await stub(env).fetch('https://do/import', { method: 'POST', body: JSON.stringify({ channel: i.channel_id, only_coins: !!opt('only_coins'), by: who, at: new Date().toISOString() }) });
      if (!r.ok) throw new Error('X feed import failed');
      const result = await r.json();
      const lines = [`**Added:** ${result.added.length} · **Already followed:** ${result.existing.length} · **Total:** ${result.total}/${XFEED_MAX}`];
      if (result.added.length) lines.push('New accounts: ' + result.added.map(h => '@' + h).join(', '));
      if (result.full.length) lines.push('Skipped (capacity): ' + result.full.map(h => '@' + h).join(', '));
      lines.push('Existing accounts and destinations were preserved. New accounts post here if the provider permits reads. Run `/xfeed list` to check.');
      return note('🥃 Whisk3y watchlist imported', lines.join('\n\n'), GREEN, true);
    }
    const old = s.accounts[key(h)];
    if (!old && Object.keys(s.accounts).length >= XFEED_MAX) return note('🥃 X feed', `The feed is full (${XFEED_MAX} accounts). Remove one first.`, AMBER, true);
    s.accounts[key(h)] = { ...(old || { status: 'waiting', last_id: null }), handle: h, channel: i.channel_id, only_coins: !!opt('only_coins'), by: who, at: new Date().toISOString() };
    await putFeed(env, s);
    return note(`🥃 Now following @${h}`, `Its new posts will show up here within a few minutes${opt('only_coins') ? ' (only the ones about coins/crypto)' : ''}. Replies and reposts are skipped.\nIf X blocks this account, \`/xfeed list\` will say so.`, GREEN);
  }
  if (sub.name === 'remove') {
    const a = s.accounts[key(h)];
    if (!a) return note('🥃 X feed', `@${h} isn't in the feed. \`/xfeed list\` shows who is.`, AMBER, true);
    delete s.accounts[key(h)]; await putFeed(env, s);
    return note(`🚫 Stopped following @${a.handle}`, 'No more posts from this account.', RED);
  }
  return note('🥃 X feed', 'Unknown option.', AMBER, true);
}

const COIN_WORDS = /(\$[A-Za-z][A-Za-z0-9]{1,9}\b)|\b(crypto|coin|coins|memecoin|meme coin|token|tokens|solana|sol|pump\.?fun|pumpfun|bitcoin|btc|ethereum|eth|doge|dogecoin|degen|airdrop|blockchain|onchain|on-chain|dex|ca)\b|\b[1-9A-HJ-NP-Za-km-z]{32,44}\b/i;
export const aboutCoins = (text) => COIN_WORDS.test(text || '');
const bigger = (a, b) => { try { return BigInt(a) > BigInt(b); } catch { return String(a) > String(b); } };

// One account's newest posts from FxTwitter → { status, posts (oldest first, new since last_id) , newest }
export async function readAccount(a, f = fetch) {
  let r;
  try { r = await f(FX.replace('%s', encodeURIComponent(a.handle)), { headers: { 'user-agent': 'OddsAndEnds-XFeed/1.0 (Discord bot)' } }); }
  catch { return { status: 'error' }; }
  if (r.status === 404) return { status: 'not_found' };
  if (r.status === 204) return { status: 'ok', posts: [], newest: null };
  if (r.status === 401 || r.status === 403 || r.status === 429) return { status: 'blocked', http: r.status, delay: retryDelay(r,Date.now()) };
  if (!r.ok) return { status: 'error', http: r.status, delay: retryDelay(r,Date.now()) };
  let j; try { j = await r.json(); } catch { return { status: 'error' }; }
  if (j && j.code && j.code !== 200) return { status: j.code === 404 ? 'not_found' : 'blocked', http: Number(j.code) };
  if (!Array.isArray(j?.results)) return { status: 'error' };
  const all = ((j && j.results) || []).filter((x) => x && x.id && (!x.type || x.type === 'status'));
  const newest = all.reduce((m, x) => (!m || bigger(x.id, m) ? x.id : m), null);
  // First look: post only what was posted after the account was added (no flood of old posts, but a first post made while
  // the timeline was still empty or unreadable isn't lost). Fixed 2026-12-11: it used to skip everything on the first look.
  const added = Date.parse(a.at || '') || Date.now();
  const isNew = (x) => (a.last_id ? bigger(x.id, a.last_id) : (x.created_timestamp || 0) * 1000 > added);
  const own = (x) => !x.reposted_by && !x.replying_to && (!x.author || !x.author.screen_name || key(x.author.screen_name) === key(a.handle));
  const fresh = all.filter((x) => isNew(x) && own(x) && (!a.only_coins || aboutCoins(x.text + ' ' + ((x.quote && x.quote.text) || ''))));
  fresh.sort((x, y) => (bigger(x.id, y.id) ? 1 : -1));
  return { status: 'ok', posts: fresh.slice(-XFEED_POSTS_PER_ACCOUNT), newest };
}

export function xCard(a, x) {
  const lines = [String(x.text || '').slice(0, 1800)];
  if (x.quote && x.quote.text) lines.push('', `> **@${(x.quote.author && x.quote.author.screen_name) || '?'}:** ${String(x.quote.text).replace(/\s+/g, ' ').slice(0, 300)}`);
  const url = x.url || `https://x.com/${a.handle}/status/${x.id}`;
  const e = { title: `🥃 X LIVE FEED · @${(x.author && x.author.screen_name) || a.handle}`, url, color: GOLD,
    description: lines.join('\n').trim().slice(0, 4000) || '(post with media only)',
    fields: [{ name: 'Source', value: `X / @${a.handle}`, inline: false }, { name: 'Original post', value: `[View on X](${url})`, inline: false }],
    footer: { text: FOOTER } };
  const img = ((x.media && (x.media.photos || x.media.all)) || []).find((m) => m && m.url && (!m.type || m.type === 'photo'));
  if (img) e.image = { url: img.url };
  if (x.created_timestamp) e.timestamp = new Date(x.created_timestamp * 1000).toISOString();
  return { embeds: [e], allowed_mentions: { parse: [] }, nonce: 'x'+String(x.id).slice(0,24), enforce_nonce:true };
}

// Cron: check up to XFEED_PER_RUN accounts (round robin) and post their new posts. Returns a small log.
export async function xfeedTick(env, f = fetch, clock = Date.now) {
  if (!env.XFEED || !env.DISCORD_TOKEN) return { skipped: true };
  const s = await getFeed(env); const keys = Object.keys(s.accounts).filter((k)=>env.XFEED_SKIP_LIVE_X==='off'||!LIVE_X_COVERS.has(String(s.accounts[k].handle||k).toLowerCase())).sort(), now=clock();
  if (!keys.length) return { accounts: 0 };
  if (now<(s.providerRetryAt||0)||now<(s.discordRetryAt||0)) return {accounts:keys.length,checked:0,sent:0,skipped:'provider_or_discord_backoff'};
  const start=(s.next||0)%keys.length, pick=[];
  let visited=0;
  while(visited<keys.length&&pick.length<XFEED_PER_RUN){
    const k=keys[(start+visited++)%keys.length];
    if((s.accounts[k].retryAt||0)<=now)pick.push(k);
  }
  let sent=0, checked=0;const updated={};
  for (const k of pick) {
    const a=s.accounts[k], got=await readAccount(a,f), t=clock();checked++;
    updated[k]=a;a.checked_at=new Date(t).toISOString();a.status=got.status;
    if(got.status!=='ok'){
      a.failures=Math.min(20,(a.failures||0)+1);a.retryAt=t+Math.max(failDelay(got.status,a.failures),got.delay||0);
      if(got.http===429){s.providerRetryAt=t+Math.max(15*RETRY_MIN,got.delay||0);break;}
      continue;
    }
    a.failures=0;a.retryAt=0;a.ok_at=a.checked_at;a.lastReadableAt=a.checked_at;
    let deliveryFailed=false;
    for(const x of got.posts){
      const r=await f(`${API}/channels/${a.channel}/messages`,{method:'POST',headers:{'content-type':'application/json',authorization:'Bot '+env.DISCORD_TOKEN},body:JSON.stringify(xCard(a,x))}).catch(()=>null);
      if(!r||!r.ok){
        deliveryFailed=true;a.status=r&&(r.status===403||r.status===404)?'no_permission':'delivery_error';
        a.deliveryFailures=Math.min(20,(a.deliveryFailures||0)+1);a.retryAt=clock()+Math.max(failDelay(a.status==='no_permission'?'not_found':'error',a.deliveryFailures),retryDelay(r,clock()));
        if(r?.status===429)s.discordRetryAt=clock()+Math.max(2*RETRY_MIN,retryDelay(r,clock()));
        break;
      }
      a.last_id=x.id;a.lastDeliveredAt=new Date(clock()).toISOString();a.delivered=(a.delivered||0)+1;a.deliveryFailures=0;sent++;
    }
    // Never move the cursor past a failed first delivery.
    if(!deliveryFailed&&got.newest&&(!a.last_id||!got.posts.length))a.last_id=!a.last_id||bigger(got.newest,a.last_id)?got.newest:a.last_id;
    if(s.discordRetryAt>clock())break;
  }
  if(checked===pick.length)s.next=(start+visited)%keys.length;
  else if(checked)s.next=(keys.indexOf(pick[checked-1])+1)%keys.length;
  const r=await stub(env).fetch('https://do/tick',{method:'POST',body:JSON.stringify({accounts:updated,next:s.next,providerRetryAt:s.providerRetryAt,discordRetryAt:s.discordRetryAt})});
  if(!r.ok)throw new Error('X feed tick save failed');
  return {accounts:keys.length,checked,sent};
}

// GET /xfeed.json — read-only status for the health board (no channel ids).
export async function xfeedStatus(env) {
  const s = env.XFEED ? await getFeed(env) : { accounts: {} };
  return Object.values(s.accounts).map((a) => ({ handle: a.handle, status: a.status || 'waiting', checked_at: a.checked_at || null, ok_at: a.ok_at || null, only_coins: !!a.only_coins, retryAt:a.retryAt||null, failures:a.failures||0, lastDeliveredAt:a.lastDeliveredAt||null, deliveredSinceUpgrade:a.delivered||0, recoveryVersion:XFEED_RELEASE }));
}
