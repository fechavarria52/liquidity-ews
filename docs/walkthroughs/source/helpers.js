const $=id=>document.getElementById(id);
const fmt=n=>Math.round(n).toLocaleString('en-US');
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// Horizontal bars: rows of [label, value]; negative values are drawn by size and labelled with a minus sign.
const bars=(id,rows,unit,hot)=>{const max=Math.max(...rows.map(r=>Math.abs(r[1])))||1;$(id).innerHTML=rows.map(([l,v])=>`<div class="row${hot&&hot(l,v)?' hot':''}"><span>${esc(l)}</span><i style="width:${(100*Math.abs(v)/max).toFixed(1)}%"></i><em>${esc(unit(v))}</em></div>`).join('')};
// Table body from rows; columns listed in codeCols are shown as code.
const tbody=(id,rows,codeCols=[],boldFirst=true)=>{$(id).innerHTML=rows.map(r=>'<tr>'+r.map((c,i)=>`<td>${i===0&&boldFirst?'<b>'+esc(c)+'</b>':codeCols.includes(i)?'<code>'+esc(c)+'</code>':esc(c)}</td>`).join('')+'</tr>').join('')};
// Simple line chart into an <svg>: series is a list of {name, values, hot}; x labels are day numbers starting at x0.
function lineChart(svg,series,opts={}){
  const draw=()=>{const W=svg.clientWidth,H=svg.clientHeight;if(!W)return;const m={l:66,r:16,t:16,b:30};
    const flat=series.flatMap(s=>s.values);let lo=Math.min(0,...flat),hi=Math.max(0,...flat);const pad=(hi-lo)*.08||1;lo-=pad;hi+=pad;
    const n=series[0].values.length,x0=opts.x0??0,x=i=>m.l+(W-m.l-m.r)*i/(n-1),y=v=>m.t+(H-m.t-m.b)*(1-(v-lo)/(hi-lo));
    let g='';for(let k=0;k<=4;k++){const v=lo+(hi-lo)*k/4;g+=`<line x1="${m.l}" x2="${W-m.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${m.l-8}" y="${y(v)+4}" text-anchor="end" font-size="13" fill="var(--soft)">${fmt(v)}</text>`}
    if(lo<0&&hi>0)g+=`<line x1="${m.l}" x2="${W-m.r}" y1="${y(0)}" y2="${y(0)}" stroke="var(--ink)" opacity=".5"/>`;
    const step=opts.xstep||Math.max(1,Math.round(n/8));for(let i=0;i<n;i+=step)g+=`<text x="${x(i)}" y="${H-8}" text-anchor="middle" font-size="13" fill="var(--soft)">${opts.xlabel?opts.xlabel(i+x0):i+x0}</text>`;
    (opts.marks||[]).forEach(([i,label])=>{g+=`<line x1="${x(i)}" x2="${x(i)}" y1="${m.t}" y2="${H-m.b}" stroke="var(--pink)" stroke-dasharray="4 4"/><text x="${x(i)+6}" y="${m.t+14}" font-size="13" fill="var(--pinkink)">${esc(label)}</text>`});
    const path=a=>a.map((v,i)=>(i?'L':'M')+x(i).toFixed(1)+' '+y(v).toFixed(1)).join('');
    series.forEach(s=>{g+=`<path d="${path(s.values)}" fill="none" stroke="${s.hot?'var(--pink)':'var(--ink)'}" stroke-width="${s.hot?3:1.6}" opacity="${s.hot?1:.55}" stroke-linejoin="round"/>`});
    svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.innerHTML=g};
  if(svg._ro)svg._ro.disconnect();svg._ro=new ResizeObserver(draw);svg._ro.observe(svg);draw();
}
document.addEventListener('click',e=>{const b=e.target.closest('.copy');if(!b)return;const t=b.nextElementSibling.textContent;navigator.clipboard?.writeText(t).then(()=>{b.textContent='Copied';setTimeout(()=>b.textContent='Copy',1500)}).catch(()=>{b.textContent='Select and copy'})});
