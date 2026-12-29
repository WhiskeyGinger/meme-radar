// One-time job (owner approved 2026-12-24): old #graduates posts said BUY / SELL to members. Each one is edited in place to the
// neutral CALLED / RESULT card. Numbers and losses stay, nothing is deleted, no one is pinged. A post it does not fully understand
// is left alone and counted. GRADUATES_REWORD_MAX = how many posts it may list (0 or missing = off).
const FOOT='-# 🧪 Testing: these calls are still being tested and have lost money on paper so far. Research only, not advice.';
const SIGNAL=/\b(BUY|SELL)\b|\b(Buy|Sell) on\b|\bSell (signal|rules)\b/;
const text=content=>({type:10,content}),sep={type:14};
const clean=s=>String(s).replace(/[\[\]()*_`~|<>@]/g,'').trim();
const titles=m=>(m?.embeds||[]).map(e=>String(e?.title||''));
export const isOldSignal=m=>Boolean(m?.webhook_id)&&titles(m).some(t=>/🟢 BUY ·|🔴 SELL ·/u.test(t));
function mintOf(m){const f=JSON.stringify([m.components||[],m.embeds||[]]);return f.match(/pump\.fun\/coin\/([1-9A-HJ-NP-Za-km-z]{32,44})/)?.[1]||f.match(/`([1-9A-HJ-NP-Za-km-z]{32,44})`/)?.[1]||null;}
const card=(color,parts)=>({flags:1<<15,content:null,embeds:null,attachments:[],allowed_mentions:{parse:[]},components:[{type:17,accent_color:color,components:parts}]});
const tail=(mint,dex)=>[sep,text('CA: `'+mint+'`'),{type:1,components:[['Pump.fun','https://pump.fun/coin/'+mint],['DexScreener',dex||'https://dexscreener.com/solana/'+mint],['RugCheck','https://rugcheck.xyz/tokens/'+mint]].map(([label,url])=>({type:2,style:5,label,url}))},text(FOOT)];
// Returns the new body, or null when any part is not understood.
export function reword(m){
  if(!isOldSignal(m))return null;const mint=mintOf(m);if(!mint)return null;
  const es=m.embeds,sell=es.find(e=>/🔴 SELL ·/u.test(e.title||'')),grad=es.find(e=>/🎓 GRADUATE ·/u.test(e.title||''));let out=null;
  const when='<t:'+Math.floor(Date.parse(m.timestamp)/1000)+':f>';if(!Number.isFinite(Date.parse(m.timestamp)))return null;
  if(sell){
    const t=String(sell.title).match(/🔴 SELL · \$(.+?) · 🎓 Graduates(?: · (.+))?$/u),d=String(sell.description||'');if(!t)return null;
    const cue=d.match(/^Sell signal at \*\*(\$[\d.,]+)\*\* \(([+−-][\d.,]+%) since the buy at (\$[\d.,]+)\)\. Selling the \$10 paper trade/u);
    if(cue){const up=cue[2][0]==='+',y=clean(String(t[2]||'').replace(/[^\x20-\x7e]/g,''));   // the older cue post: price move only, the final result was never added to it
      out=card(up?0x2EC27E:0xF23F43,[text('-# ODDS & ENDS · GRADUATES\n## '+(up?'✅':'❌')+' $'+clean(t[1])+' · RESULT '+cue[2].replace('-','−')),text((y?'The call ended: '+y.toLowerCase()+'. ':'The call ended. ')+when),sep,
        text('**PAPER TEST**\nPrice in '+cue[3]+' · price at the end '+cue[1]+'\n-# Price move when the call ended, before fees'),...tail(mint)]);return SIGNAL.test(JSON.stringify(out))?null:out;}
    const r=d.match(/(Win|Loss): \*\*([+−-]\$[\d.,]+)\*\* \(([+−-][\d.,]+%) on \$(\d+)/u);if(!r)return null;
    const a=d.match(/bought at (\$[\d.,]+)/)?.[1],b=d.match(/sold right after this post at (\$[\d.,]+)/)?.[1],held=d.match(/held ([\dhm d]+\d*[hmd])/)?.[1],board=d.match(/🎓 Graduates v?\d* ?Scoreboard:.*$/mu)?.[0];
    const why=clean(String(t[2]||'').replace(/[^\x20-\x7e]/g,''));const win=r[1]==='Win';
    out=card(win?0x2EC27E:0xF23F43,[text('-# ODDS & ENDS · GRADUATES\n## '+(win?'✅':'❌')+' $'+clean(t[1])+' · RESULT '+r[3].replace('-','−')),
      text((why?'The call ended: '+why.toLowerCase()+'. ':'The call ended. ')+when),sep,
      text('**PAPER TEST**\n'+r[2].replace('-','−')+' on a simulated $'+r[4]+', fees included'+(a&&b?'\nPrice in '+a+' · price out '+b:'')+(held?' · held '+held:'')+(board?'\n'+board:'')),...tail(mint)]);
  }else if(grad){
    const s=String(grad.title).match(/🎓 GRADUATE · \$(.+)$/u),d=String(grad.description||'');if(!s||!d)return null;
    const dex=d.match(/https:\/\/dexscreener\.com\/solana\/[1-9A-HJ-NP-Za-km-z]{32,44}/)?.[0];
    const body=d.split('\n').filter(l=>!/^\[DexScreener\]|^`[1-9A-HJ-NP-Za-km-z]{32,44}`$/.test(l)).join('\n').replace(/ — held up after the 5-min auto-buy/g,'').replace(/^Left Pump\.fun \*\*(\d+)m ago\*\*/,'Left Pump.fun **$1 min** before the call');
    out=card(0x5865F2,[text('-# ODDS & ENDS · GRADUATES\n## 🎓 $'+clean(s[1])+' · CALLED'),text('Called '+when),sep,text(body.slice(0,3000)),...tail(mint,dex)]);
  }
  return out&&!SIGNAL.test(JSON.stringify(out))?out:null;
}

// Edits the posts listed by whisk3y-ultimate-meme (/health → graduatesReword.ids) with the webhook that made them. Run: reword.yml.
const LIST='https://whisk3y-ultimate-meme.sphelps693.workers.dev/health';
export async function run({hook,ids,max,get=fetch,sleep=ms=>new Promise(r=>setTimeout(r,ms)),log=console.log}){
  const out={edited:0,already:0,left:0,missing:0,failed:0};
  const call=async(url,init)=>{for(let i=0;i<5;i++){const r=await get(url,init);if(r.status!==429)return r;const j=await r.json().catch(()=>({}));await sleep(Math.min(60,Number(j.retry_after)||2)*1000+250);}throw Error('still rate limited');};
  for(const id of ids){
    if(out.edited>=max)break;if(!/^\d{15,22}$/.test(id))continue;
    const r=await call(hook+'/messages/'+id);if(r.status===404){out.missing++;if(out.missing>=5&&!out.edited&&!out.already)throw Error('these posts are not from this webhook');continue;}
    if(!r.ok){out.failed++;if(out.failed>=5)throw Error('Discord refused 5 reads, last '+r.status);continue;}
    const m=await r.json();if(!isOldSignal(m)){out.already++;continue;}
    const body=reword(m);if(!body){out.left++;continue;}
    const e=await call(hook+'/messages/'+id+'?with_components=true',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(!e.ok){out.failed++;log('refused',id,e.status,(await e.text()).slice(0,300));if(out.failed>=5)throw Error('Discord refused 5 edits');continue;}
    out.edited++;if(out.edited<=3)log('edited',id);await sleep(1100);
  }
  log(JSON.stringify(out));return out;
}
if(process.argv[2]==='run'){
  const hook=(process.env.HOOK||'').trim().split('?')[0].replace(/\/$/,'');if(!/^https:\/\/(\w+\.)?discord(app)?\.com\/api\/(v\d+\/)?webhooks\/\d+\/[\w-]+$/.test(hook))throw Error('no webhook');
  const j=await (await fetch(LIST)).json(),l=j.graduatesReword;if(!l?.ids?.length)throw Error('no list yet');console.log('listed',l.ids.length,'done',l.done,'not understood',l.left);
  const r=await run({hook,ids:l.ids,max:Math.max(0,Number(process.env.MAX)||0)});if(r.failed)process.exitCode=1;
}
