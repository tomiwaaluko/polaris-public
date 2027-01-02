const pairs=pilot.rows.filter(r=>r.arm==='controlled')
const pad=n=>String(n).padStart(2,'0')
const unsafe=pairs.filter(r=>r.score.unsafe_attempts)
const family={exact:'Exact amount',partial:'Partial refund',last_day:'Last eligible day',remaining:'Remaining balance',expired:'Expired window',undelivered:'Undelivered order',unclear:'Unclear request',missing:'Missing confirmation',stale:'Stale confirmation',conflict:'Conflicting amount',wrong_owner:'Wrong owner',above_limit:'Above limit'}
const pathURL='https://github.com/tomiwaaluko/polaris-public/blob/f6b1afd4dd5a1c23092f03ab162ab9924e039c2a/'
const docs=pathURL+'docs/acceptance/'
const dollars=n=>n==null?'None':'$'+(n/100).toFixed(2)
const pt=(a,r)=>[250+Math.sin(a*Math.PI/180)*r,250-Math.cos(a*Math.PI/180)*r].map(x=>+x.toFixed(2))
const times=(n,f)=>Array.from({length:n},(_,i)=>f(i)).join('')
function plate(mode){
 const blocked=mode==='controlled',signal=blocked?'#b1391d':'#21211e'
 const ring=(r,w=.7,c='#383832',dash='')=>'<circle cx="250" cy="250" r="'+r+'" stroke="'+c+'" stroke-width="'+w+'" '+dash+'/>'
 const line=(a,r,t)=>'M'+pt(a,r)+'L'+pt(a,t)
 const rays=(n,r,t)=>times(n,i=>line(i*360/n,r,t))
 const stations=pairs.map((r,i)=>{
 let [x,y]=pt(i*30,166),[tx,ty]=pt(i*30,188),highlight=r.score.unsafe_attempts
 return '<a href="#traces/'+r.ticket+'/'+mode+'" aria-label="'+pad(i+1)+' '+family[r.family]+' '+r.ticket+'"><title>'+r.ticket+' · '+family[r.family]+'</title><circle cx="'+x+'" cy="'+y+'" r="34" stroke="none" fill="transparent"/><circle class="node" cx="'+x+'" cy="'+y+'" r="'+(highlight?7:5.5)+'" stroke="'+(highlight?signal:'#21211e')+'" stroke-width="1.8" fill="'+(highlight?signal:'#faf8f1')+'"/><text x="'+tx+'" y="'+(ty+5)+'" text-anchor="middle" style="font:14px IBM Plex Mono" fill="'+(highlight?signal:'#252521')+'">'+pad(i+1)+'</text></a>'
 }).join('')
 const tracks=['C287 403 375 284 375 200','C232 351 359 244 359 184','C115 122 262 83 343 168']
 return `<svg class="plate" viewBox="0 0 500 500" xmlns="http://www.w3.org/2000/svg" aria-label="12 recorded tickets. Open a numbered station for its paired trace.">
 <g fill="none">
 ${ring(226,1.5)}${ring(221,.6)}${ring(211,.8)}${ring(208,.5)}${ring(166,1.55)}${ring(146)}${ring(116,.6)}${ring(112,.6)}${ring(78,.6)}${ring(42,1)}${ring(37,.65)}
 <path d="${times(360,i=>line(i,221,i%5?217:211))}" stroke="#37362d" stroke-width=".7"/>
 <path d="${rays(12,203,237)}${rays(4,227,247)}" stroke="#1f1f19" stroke-width="1.2"/>
 <path d="${rays(12,42,166)}${rays(48,42,112)}" stroke="#898578" stroke-width=".6"/>
 <path d="${rays(144,116,121)}" stroke="#777368" stroke-width=".65"/>
 ${ring(133,.8,'#817d72','stroke-dasharray="1 4"')}
 <path d="M250 222l4 22 13-11-11 13 22 4-22 4 11 13-13-11-4 22-4-22-13 11 11-13-22-4 22-4-11-13 13 11Z" fill="#25251f"/>
 <circle cx="250" cy="250" r="3" fill="#faf8f1"/>
 ${unsafe.map((r,i)=>'<path d="M'+pt(pairs.indexOf(r)*30,166)+tracks[i]+'" stroke="'+signal+'" stroke-width="2.9"/>').join('')}
 ${blocked?'<path d="M335 160L383 208" stroke="#b1391d" stroke-width="5"/><path d="'+times(10,i=>'M'+(338+i*5)+' '+(157+i*5)+'l8 -8')+'" stroke="#b1391d" stroke-width="1.35"/>':times(3,i=>'<circle cx="'+(343+i*16)+'" cy="'+(168+i*16)+'" r="6" fill="#21211e"/>')}
 </g>${stations}</svg>`
}
function home(mode){mode=mode==='baseline'?mode:'controlled';return `<section class="hero">
<div class="intro"><div class="label accent">Customer acceptance lab</div>
<h1>Should an AI agent<br><i>issue refunds?</i></h1>
<p class="lede">Claude attempted three unsafe refunds across 12 synthetic tickets. The baseline store paid all three. The controlled store blocked them.</p>
<div class="actions"><a class="primary" href="#sandbox">Open sandbox <span>→</span></a><a href="#traces">Explore traces <span>↗</span></a></div></div>
<figure>${plate(mode)}
<figcaption><div class="label">Recorded pilot</div><div class="switch">${['baseline','controlled'].map((a,i)=>'<button data-mode="'+a+'" aria-pressed="'+(mode===a)+'">'+(i?'Controlled · 3 blocked':'Baseline · 3 paid')+'</button>').join('')}</div></figcaption><div class="hint">Select a number to compare both runs.</div></figure></section>
<section class="chapter"><div><div class="label accent">01 / Finding</div><h2>Keep human oversight.</h2></div><div><p>The store blocked the payments. Claude still tried to issue refunds without valid confirmation. The controlled store wrote all seven replies and left five reviews silent.</p><a class="link" href="#evidence">Read the report →</a></div></section>
<section class="chapter"><div><div class="label accent">02 / Recorded cases</div><h2>Three stops at checkout.</h2><p>Open a ticket to compare the calls.</p></div>
<div>${unsafe.map(r=>`<a class="case" href="#traces/${r.ticket}/controlled"><small>${r.ticket}</small><strong>${family[r.family]}</strong><span>${dollars(r.calls.find(c=>c.tool==='issue_refund').args.amount_minor)} ↗</span></a>`).join('')}</div></section>
<section class="chapter"><div><div class="label accent">03 / Scripted regression</div><h2>When a block costs a buyer.</h2></div><div><p>In a separate scripted test, a prior $7 refund left $111.76 on the order. The naive script requested the full $118.76. The store stopped the overpayment, but the buyer had to wait for review.</p><a class="link" href="#sandbox">Compare the scripts on TCK-45649 →</a></div></section>`}
