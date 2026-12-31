/* Local UI. Credentials stay on the server; only scoped session tokens reach the browser. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const workerPortal = document.body?.dataset?.portal === 'asha';
  const paths = {
    grid:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    people:'<circle cx="9" cy="8" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3M16 5a3 3 0 0 1 0 6m2 4a5 5 0 0 1 3 5"/>',
    phone:'<path d="m5 3 4 1 1 5-2 2a15 15 0 0 0 5 5l2-2 5 1 1 4c-1 3-5 3-9 1S4 14 3 10 2 5 5 3Z"/>',
    leaf:'<path d="M5 16C5 6 12 3 21 3c0 10-4 17-13 15L3 22m5-8 8-7"/>',
    chevron:'<path d="m8 10 4 4 4-4"/>', arrow:'<path d="M4 12h15m-5-5 5 5-5 5"/>',
    refresh:'<path d="M20 8a8 8 0 1 0 0 8m0-13v5h-5"/>',
    activity:'<path d="M2 12h5l3-8 4 16 3-8h5"/>',
    calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 11h18m-13 5h2m4 0h2"/>',
    flag:'<path d="M5 22V4m0 0c5-4 9 4 15 0v11c-6 4-10-4-15 0"/>',
    clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    search:'<circle cx="10" cy="10" r="6"/><path d="m15 15 6 6"/>',
    headphones:'<path d="M3 15v-3a9 9 0 0 1 18 0v3M3 13h3v8H3zm15 0h3v8h-3z"/>',
    mic:'<rect x="8" y="2" width="8" height="13" rx="4"/><path d="M5 10v2a7 7 0 0 0 14 0v-2m-7 9v3m-4 0h8"/>',
    volume:'<path d="m3 9 4 0 5-5v16l-5-5H3Zm13-1a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14"/>',
    upload:'<path d="M12 16V3m-5 5 5-5 5 5M3 15v6h18v-6"/>',
    chat:'<path d="M21 11a9 9 0 0 1-13 8l-5 2 1-5a9 9 0 1 1 17-5Z"/><path d="M8 10h8m-8 4h5"/>',
    lock:'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2"/>',
    check:'<path d="m5 12 4 4L20 5"/>', close:'<path d="m6 6 12 12M6 18 18 6"/>',
    shield:'<path d="m12 2 8 4v7c0 5-8 9-8 9s-8-4-8-9V6Z"/><path d="m8 12 3 3 5-6"/>',
    stop:'<rect x="6" y="6" width="12" height="12" rx="1"/>',
  };
  const icon = (name) => `<svg viewBox="0 0 24 24" aria-hidden="true">${paths[name] || paths.leaf}</svg>`;
  document.querySelectorAll('[data-icon]').forEach(el => el.innerHTML = icon(el.dataset.icon));
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const clean = (value) => (value || '').replace(' (fictional)', '').replace(/^Demo /, '');
  const initials = (name) => clean(name).split(/\s+/).slice(0,2).map(x => x[0]).join('');
  const state = {anm:null, worker:null, overview:null, workers:[], health:{}, examples:{}, period:'today', peoplePage:1, page:'overview', busy:false, recording:false, capture:null, draft:null, replyAudio:null, audioURL:null, speechSequence:0, reviewId:null, handsFree:false, conversationRun:0, finishPlayback:null, resumeTimer:null};
  const storage = {
    get(name) {try{return JSON.parse(sessionStorage.getItem(name));}catch{return null;}},
    set(name,value) {try{sessionStorage.setItem(name,JSON.stringify(value));}catch{/* memory-only fallback */}},
    remove(name) {try{sessionStorage.removeItem(name);}catch{/* memory-only fallback */}},
  };
  const dateLabel = (date, opts={day:'numeric',month:'short'}) => date ? new Intl.DateTimeFormat('en-IN',opts).format(new Date(date+'T12:00:00')) : 'Not scheduled';
  const nextDate = (date) => {const d = new Date(date+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+1);return d.toISOString().slice(0,10);};
  const categoryLabel = (value) => ({pregnancy:'Maternal care',postnatal:'Postnatal care',child:'Child care',adolescent:'Adolescent health',family_planning:'Family planning',tb_support:'TB treatment support',ncd_followup:'NCD follow-up',community_health:'Community health'}[value] || 'Community care');
  const workTypes={anc:'ANC & birth preparedness',postnatal:'Postnatal care',child:'Newborn & child care',immunization:'Immunization support',nutrition:'Nutrition & growth checks',family_planning:'Family planning',tb_support:'TB treatment support',ncd_followup:'NCD screening & follow-up',adolescent:'Adolescent health',community_health:'Sanitation & community health',referral:'Referral & access support',other:'Other visits'};
  const workLabel=value=>workTypes[value]||'Visit';
  const careKey=p=>['newborn','infant','child'].includes(p.life_stage)?p.life_stage:p.category;
  function personSummary(p) {
    const stage={pregnancy:'Pregnant woman',postnatal:'Postnatal mother',newborn:'Newborn',infant:'Infant',child:'Child',adolescent:'Adolescent',older_adult:'Older adult',adult:'Adult'}[p.life_stage];
    if(!stage)return 'Community member';
    if(p.gestational_weeks)return `${stage} · ${p.gestational_weeks} weeks at registration`;
    if(!p.birth_date||!state.health.today)return stage;
    const birth=new Date(p.birth_date+'T12:00:00Z'),now=new Date(state.health.today+'T12:00:00Z');
    const days=Math.floor((now-birth)/86400000);
    if(days<0)return stage;
    if(days<28)return `${stage} · ${days} days`;
    let months=(now.getUTCFullYear()-birth.getUTCFullYear())*12+now.getUTCMonth()-birth.getUTCMonth()-(now.getUTCDate()<birth.getUTCDate()?1:0);
    return `${stage} · ${months<24?months+' months':Math.floor(months/12)+' years'}`;
  }

  function notice(id,text,error=false) {const el=$(id);el.textContent=text;el.hidden=!text;el.classList.toggle('error',error);}
  async function request(path,{session=null,json=null,...options}={}) {
    const headers = {...options.headers};
    if(session) headers.Authorization = 'Bearer '+session.token;
    if(json!==null){headers['Content-Type']='application/json';options.body=JSON.stringify(json);}
    const response=await fetch(path,{...options,headers,cache:'no-store'});
    if(!response.ok){let detail;try{detail=(await response.json()).detail;}catch{detail='The request could not be completed.';}
      const error=new Error(typeof detail==='string'?detail:'Please check the entered details and try again.');error.status=response.status;throw error;}
    if(response.headers.get('content-type')?.includes('application/json')) return response.json();
    return response.blob();
  }
  const workerById = id => state.workers.find(w=>w.id===id) || {};
  const patientById = id => state.overview?.patients.find(p=>p.id===id) || {};
  function scopedData() {
    const o=state.overview || {patients:[],tasks:[],flags:[],visits:[]};
    const village=$('village-filter').value, worker=$('worker-filter').value;
    const allowed=new Set(state.workers.filter(w=>(!village||w.village===village)&&(!worker||w.id===worker)).map(w=>w.id));
    return Object.fromEntries(['patients','tasks','flags','visits'].map(k=>[k,o[k].filter(row=>allowed.has(row.worker_id))]));
  }
  let overviewVersion=0;
  function canPoll(){
    return state.anm && state.page==='overview' && !document.hidden &&
      !document.querySelector('dialog[open], #signals details[open]');
  }
  async function loadOverview(background=false) {
    if(workerPortal) {
      if(!state.worker)return;
      const records=await request(`/sessions/${state.worker.session_id}/records`,{session:state.worker});
      state.overview={patients:records.patients,tasks:records.tasks,visits:records.visits,flags:records.flags||[]};
      const worker=records.worker||workerById(state.worker.worker_id);
      $('overview-title').textContent=`Hello, ${clean(worker.name).split(' ')[0]}.`;
      $('overview-description').textContent='Here is what needs your attention in your area today.';
      $('area-village').textContent=clean(worker.village);
      const households=new Set(records.patients.map(p=>p.household)).size;
      $('area-description').textContent=`${records.patients.length} ${records.patients.length===1?'person':'people'} · ${households} ${households===1?'household':'households'} · ${clean(worker.name)}`;
      $('account-label').textContent=clean(worker.name);$('account-avatar').textContent=initials(worker.name);
      const person=records.patients[0],language=state.worker.language;
      const name=person?.names?.[language==='gu-IN'?2:language==='hi-IN'?1:0]||person?.name;
      const example=person?({'hi-IN':`आज ${name} के घर ${person.household} पर विजिट की।`,'en-IN':`I visited ${person.name}, household ${person.household}, today.`,'gu-IN':`આજે ${name}ના ઘર ${person.household} પર મુલાકાત લીધી.`}[language]):'';
      $('conversation-examples').innerHTML=`<summary>What can I say?</summary><p>Ask about your visits, report a visit, or tell us about a new person in your area.</p><p>“${esc(state.examples[language]?.schedule||'Who should I visit today?')}”</p>${example?`<p>“${esc(example)}”<br>Then describe what happened during the visit.</p>`:''}<p>Check the read-back, then say “सही है” / “Yes” / “હા” to save, or “रद्द कर दो” / “Cancel it” / “રદ કરો” to discard.</p>`;
      renderDashboard();renderPeople();return;
    }
    if(!state.anm) return;
    const session=state.anm, version=++overviewVersion;
    const next=await request(`/anm/${session.session_id}/overview`,{session});
    if(version!==overviewVersion || session!==state.anm || (background && !canPoll()))return;
    if(background && JSON.stringify(next.flags)===JSON.stringify(state.overview?.flags)
        && JSON.stringify(next.tasks)===JSON.stringify(state.overview?.tasks)) return;
    state.overview=next;
    state.overview.visits=state.overview.visits.map(v=>({...v,payload:typeof v.payload==='string'?JSON.parse(v.payload):v.payload}));
    renderDashboard();renderPeople();
  }
  if(!workerPortal) window.setInterval?.(async()=>{
    if(!canPoll() || !state.overview)return;
    try {await loadOverview(true);}
    catch {notice('global-error','Could not update the review queue. Refresh to retry.',true);}
  },30000);
  let queueFilter = 'open';
  let trendType = null;
  function renderWarnings(data, today) {
    const day = value => Date.parse(value) / 86400000;
    const age = value => day(today) - day(value);
    const overdue = new Map();
    for (const task of data.tasks) {
      if (task.status === 'pending' && task.due_date < today) {
        overdue.set(task.patient_id, Math.max(overdue.get(task.patient_id)||0, age(task.due_date)));
      }
    }
    const groups = new Map();
    const open = new Map();

    for (const f of data.flags) {
      const days = age(f.visit_date);
      if (days >= 0 && days < 14) {
        const key = JSON.stringify([f.village, f.visit_type]);
        if (!groups.has(key)) groups.set(key, {village:f.village, type:f.visit_type, now:new Set(), prior:new Set()});
        const group = groups.get(key);
        (days < 7 ? group.now : group.prior).add(f.patient_id);
      }
      if (f.status === 'reviewed') continue;
      if (!open.has(f.patient_id)) open.set(f.patient_id, []);
      open.get(f.patient_id).push(f);
    }
    const queue = Array.from(open, ([id, reports])=>{
      const count = new Set(reports.map(f=>f.visit_id)).size;
      const days = Math.max(...reports.map(f=>age(f.visit_date)));
      const late = overdue.get(id)||0;
      const reasons = [];
      if(count>1) reasons.push(count+' open visits');
      if(late) reasons.push('Visit overdue by '+late+'d');
      if(days>=2) reasons.push('Oldest open visit '+days+'d ago');
      return {reports,days,reasons};
    }).sort((a,b)=>b.reasons.length-a.reasons.length||b.days-a.days);
    const trends = [...groups.values()].sort((a,b)=>
      (b.now.size-b.prior.size)-(a.now.size-a.prior.size)||b.now.size-a.now.size);
    const rising = trends.filter(g=>g.now.size>g.prior.size);
    const counts = {};
    for(const key of ['pending','follow_up','reviewed']) counts[key]=data.flags.filter(f=>f.status===key).length;
    const first = data.flags.filter(f=>f.priority_reason && f.status!=='reviewed');
    const filters = [['open','Open',queue.length],['priority','Review first',first.length],['pending','Pending',counts.pending],
      ['follow_up','Follow-up',counts.follow_up],['reviewed','Reviewed',counts.reviewed]];
    const visible = trendType ? data.flags.filter(f=>f.visit_type===trendType && age(f.visit_date)>=0 && age(f.visit_date)<14)
      : queueFilter==='priority' ? first
      : queueFilter==='open' ? queue.flatMap(item=>item.reports)
      : queueFilter==='reviewed' ? data.flags.filter(f=>f.status==='reviewed')
      : queue.flatMap(item=>item.reports.filter(f=>f.status===queueFilter));
    // Stable sort preserves the workload order for all other reports.
    const urgentTime = f=>f.priority_reason && f.status!=='reviewed' ? f.reported_at || 1 : 0;
    visible.sort((a,b)=>urgentTime(b)-urgentTime(a));
    const trendRow = g=>{
      const diff=g.now.size-g.prior.size;
      return `<button class="trend-line" data-area="${esc(g.village)}" data-care="${esc(g.type)}">
        <span><b>${esc(clean(g.village))}</b> · ${esc(workLabel(g.type))}</span>
        <span>${g.prior.size} → ${g.now.size}</span><strong>${diff>0?'+':''}${diff}</strong></button>`;
    };
    const panel=$('signals');
    panel.hidden=false;
    panel.innerHTML=`<div class="signal-layout"><section><div class="eyebrow">ANM REVIEW · ${esc(dateLabel(today))}</div>
      <h2>${queue.length} people need review</h2>
      <p>Serious concerns appear first, newest report first. Other reports move up for repeated visits, overdue tasks or visits open for 2+ days.</p>
      <div class="queue-switch">${filters.map(([key,label,n])=>`<button aria-pressed="${!trendType && queueFilter===key}" data-queue="${key}">${label} · ${n}</button>`).join('')}</div>
      </section><section><div class="eyebrow">VILLAGE TRENDS</div><h2>${rising.length} care groups with rising counts</h2>
      <p>People with reported concerns, including reviewed visits. Previous 7 days → last 7 days including today.</p>
      ${trends.slice(0,3).map(trendRow).join('')||'No reports in the last 14 days.'}
      ${trends.length>3?`<details><summary>See all ${trends.length} village and care groups</summary>${trends.slice(3).map(trendRow).join('')}</details>`:''}
      </section></div>`;
    $('reports-title').textContent=trendType ? workLabel(trendType)+' · 14 days' : queueFilter==='open'?'Priority queue':filters.find(x=>x[0]===queueFilter)[1]+' reports';
    $('review-label').textContent='Reports';
    $('flag-count').textContent=visible.length;
    const byPerson=new Map(queue.map(item=>[item.reports[0].patient_id,item]));
    $('concerns').innerHTML=visible.length?`<div class="flag-list">${visible.map(f=>{
      const item=byPerson.get(f.patient_id);
      const reasons=f.status==='reviewed'?[]:item.reasons;
      return `<article class="flag-card${urgentTime(f)?' review-first':''}">
      ${urgentTime(f)?`<div class="urgent-label">Review first · ${esc(f.priority_reason)}</div>`:''}
      <div class="flag-card-head"><strong>${esc(f.name)} · House ${esc(f.household)}</strong>
      <span class="flag-chip">${({pending:'Pending',follow_up:'Follow-up',reviewed:'Reviewed'})[f.status]}</span></div>
      <div class="flag-meta">${esc(clean(f.village))} · ${esc(clean(workerById(f.worker_id).name))} · ${esc(dateLabel(f.visit_date))}</div>
      ${reasons.length?`<div class="priority-note">${esc(reasons.join(' · '))}</div>`:''}
      <p>${esc(f.reason)}</p><blockquote>“${esc(f.evidence_quote)}”</blockquote>
      ${f.review_note?`<p>ANM note: ${esc(f.review_note)}</p>`:''}
      <div class="queue-switch"><button data-review="${esc(f.id)}">${f.status==='pending'?'Review report':'Update review'}</button>
      <button data-patient="${esc(f.patient_id)}">Visit history</button></div></article>`;
    }).join('')}</div>`:'<p class="flag-card">No matching reports in this area.</p>';
  }

  function renderDashboard() {
    const data=scopedData(), today=state.health.today;
    const pending=data.tasks.filter(t=>t.status==='pending');
    const due=pending.filter(t=>t.due_date===today), overdue=pending.filter(t=>t.due_date<today);
    const flags=data.flags.filter(f=>f.status==='pending');
    const stats=workerPortal?[['People in my area',data.patients.length,'Your assigned community','people'],['Visits due today',due.length,'Your next doorstep visits','calendar'],['With the ANM',flags.length,'Reports awaiting review','flag'],['Overdue visits',overdue.length,'Follow-ups to catch up on','clock']]:[['People in your care',data.patients.length,'Across the selected communities','people'],['Visits due today',due.length,'One doorstep at a time','calendar'],['Reports for review',flags.length,'Reported concerns for your attention','flag'],['Overdue follow-ups',overdue.length,'Help keep the next step visible','clock']];
    $('stats').innerHTML=stats.map((s,i)=>`<article class="stat ${i===1?'highlight':''}"><span class="stat-label">${s[0]}</span><span class="stat-icon">${icon(s[3])}</span><strong>${s[1]}</strong><small>${s[2]}</small></article>`).join('');
    const villages=new Set(data.patients.map(p=>workerById(p.worker_id).village)).size;
    const selectedWorkers=state.workers.filter(w=>(!$('village-filter').value||w.village===$('village-filter').value)&&(!$('worker-filter').value||w.id===$('worker-filter').value));
    $('coverage-label').textContent=workerPortal?`${data.patients.length} people · ${villages} ${villages===1?'village':'villages'}`:`${selectedWorkers.length} ASHA ${selectedWorkers.length===1?'worker':'workers'} · ${villages} ${villages===1?'village':'villages'} · ${data.patients.length.toLocaleString('en-IN')} people`;
    if(!workerPortal) {
      const communities=[...new Set(selectedWorkers.map(w=>w.village))];
      $('network-summary').innerHTML=`<div class="panel-header"><div><div class="eyebrow">CARE ACROSS COMMUNITIES</div><h2>Village coverage</h2></div><span class="outline-pill">${selectedWorkers.length} ASHA workers</span></div><div class="table-wrap"><table><thead><tr><th>VILLAGE</th><th>ASHA WORKERS</th><th>PEOPLE</th><th>PREGNANCY CARE</th><th>NEWBORNS & INFANTS</th></tr></thead><tbody>${communities.map(v=>{const assigned=new Set(selectedWorkers.filter(w=>w.village===v).map(w=>w.id));const people=data.patients.filter(p=>assigned.has(p.worker_id));return `<tr><td><strong>${esc(clean(v))}</strong></td><td>${assigned.size}</td><td>${people.length.toLocaleString('en-IN')}</td><td>${people.filter(p=>p.category==='pregnancy').length}</td><td>${people.some(p=>p.life_stage)?people.filter(p=>['newborn','infant'].includes(p.life_stage)).length:'—'}</td></tr>`;}).join('')}</tbody></table></div>`;
    }
    $('flag-count').textContent=flags.length;
    if(!workerPortal) renderWarnings(data,today);
    else if(!data.flags.length) $('concerns').innerHTML=`<div class="empty-reviews"><div class="empty-illustration">${icon('shield')}</div><h3>A clearer view of who needs help.</h3><p>No reports are awaiting review. Confirm a concern report in the voice workspace to see it here.</p><button class="text-button" data-action="voice">Try a concern report ${icon('arrow')}</button></div>`;
    else $('concerns').innerHTML=`<div class="flag-list">${data.flags.map(f=>`<article class="flag-card"><div class="flag-card-head"><strong>${esc(f.name)}</strong><span class="flag-chip ${f.status==='reviewed'?'reviewed':''}">${f.status==='pending'?(workerPortal?'Awaiting ANM':'Needs review'):f.status==='follow_up'?'Follow-up needed':'Reviewed'}</span></div><div class="flag-meta">${esc(clean(f.village))} · House ${esc(f.household)}${workerPortal?'':' · '+esc(clean(workerById(f.worker_id).name))}</div><p>${esc(f.reason)}</p><blockquote>“${esc(f.evidence_quote)}”</blockquote>${f.review_note?`<p>ANM note: ${esc(f.review_note.replace(/^Synthetic demo:\s*/i,''))}</p>`:''}${workerPortal?'':`<button class="text-button" data-review="${esc(f.id)}">${f.status==='pending'?'Review report':'Update review'} ${icon('arrow')}</button>`}</article>`).join('')}</div>`;
    const recent=data.visits.slice(0,4);
    $('activity').innerHTML=recent.length?`<div class="activity-list">${recent.map(v=>{const p=patientById(v.patient_id),w=workerById(v.worker_id);return `<div class="activity-row"><span class="activity-avatar">${esc(initials(w.name))}</span><div class="activity-copy"><strong>${esc(clean(w.name))} recorded a visit</strong><p>${esc(p.name)} · ${esc(clean(w.village))}</p><small>${esc(workLabel(v.payload.visit_type))} · Confirmed</small></div><span class="activity-time">${esc(dateLabel(v.payload.visit_date))}</span></div>`;}).join('')}</div>`:'<div class="activity-placeholder">Confirmed visits will appear here.</div>';
    const target=state.period==='tomorrow'?nextDate(today):today;
    const program=$('work-type-filter').value;
    const horizon=new Date(today+'T12:00:00Z');horizon.setUTCDate(horizon.getUTCDate()+14);
    const tasks=pending.filter(t=>(!program||(t.work_type||'other')===program)&&(state.period==='overdue'?t.due_date<today:state.period==='upcoming'?t.due_date>today&&t.due_date<=horizon.toISOString().slice(0,10):t.due_date===target)).sort((a,b)=>a.due_date.localeCompare(b.due_date));
    $('schedule-body').innerHTML=tasks.length?tasks.map(t=>{const p=patientById(t.patient_id),w=workerById(t.worker_id);return `<tr><td><div class="person-cell"><span class="person-avatar">${esc(initials(p.name))}</span><div><strong>${esc(p.name)}</strong><small>${esc(categoryLabel(p.category))}</small></div></div></td><td>${esc(clean(w.village))} · House ${esc(p.household)}</td><td>${esc(clean(w.name))}</td><td>${esc(t.reason)}</td><td><span class="date-chip ${t.due_date<today?'overdue':''}">${t.due_date===today?'Today':esc(dateLabel(t.due_date))}</span></td><td><button class="row-link" data-patient="${esc(p.id)}" aria-label="View ${esc(p.name)}'s record">${icon('arrow')}</button></td></tr>`;}).join(''):'<tr><td colspan="6" class="empty-table">No pending visits in this view.</td></tr>';
  }
  function renderPeople() {
    if(!state.overview)return;
    const search=$('people-search').value.toLowerCase(),care=$('care-group-filter').value;
    const people=scopedData().patients.filter(p=>(!care||careKey(p)===care)).filter(p=>`${p.name} ${p.household} ${clean(workerById(p.worker_id).name)} ${clean(workerById(p.worker_id).village)}`.toLowerCase().includes(search));
    $('people-count').textContent=people.length;
    const pages=Math.max(1,Math.ceil(people.length/50));state.peoplePage=Math.min(state.peoplePage,pages);
    const start=(state.peoplePage-1)*50,visible=people.slice(start,start+50);
    $('people-range').textContent=people.length?`Showing ${start+1}–${Math.min(start+50,people.length)} of ${people.length.toLocaleString('en-IN')} people`:'No matching people';
    $('people-prev').disabled=state.peoplePage===1;$('people-next').disabled=state.peoplePage===pages;
    $('people-body').innerHTML=people.length?visible.map(p=>{const w=workerById(p.worker_id);return `<tr><td><div class="person-cell"><span class="person-avatar">${esc(initials(p.name))}</span><div><strong>${esc(p.name)}</strong><small>${esc(personSummary(p))}</small></div></div></td><td>${esc(categoryLabel(p.category))}</td><td>${esc(clean(w.village))} · House ${esc(p.household)}</td><td>${esc(clean(w.name))}</td><td><button class="row-link" data-patient="${esc(p.id)}">View record ${icon('arrow')}</button></td></tr>`;}).join(''):'<tr><td colspan="5" class="empty-table">No people match your search.</td></tr>';
  }
  async function showPatient(id) {
    const p=patientById(id), w=workerById(p.worker_id);
    if(!p.id)return;
    let source=state.overview.visits;
    if(workerPortal){try{source=await request(`/sessions/${state.worker.session_id}/patients/${encodeURIComponent(id)}/visits`,{session:state.worker});}catch(error){notice('global-error',error.message,true);return;}}
    if(!workerPortal){try{source=await request(`/anm/${state.anm.session_id}/patients/${encodeURIComponent(id)}/visits`,{session:state.anm});source=source.map(v=>({...v,payload:typeof v.payload==='string'?JSON.parse(v.payload):v.payload}));}catch(error){notice('global-error',error.message,true);return;}}
    const visits=source.filter(v=>v.patient_id===id).sort((a,b)=>b.payload.visit_date.localeCompare(a.payload.visit_date)||b.created-a.created);
    const tasks=state.overview.tasks.filter(t=>t.patient_id===id&&t.status==='pending');
    $('patient-detail').innerHTML=`<div class="eyebrow">COMMUNITY RECORD</div><h2>${esc(p.name)}</h2><div class="record-meta"><span>${esc(personSummary(p))}</span><span>${esc(categoryLabel(p.category))}</span><span>${esc(clean(w.village))} · House ${esc(p.household)}</span><span>ASHA: ${esc(clean(w.name))}</span></div><div class="record-section">UPCOMING & PENDING FOLLOW-UPS</div>${tasks.length?`<ul class="record-tasks">${tasks.map(t=>`<li>${esc(dateLabel(t.due_date))} · ${esc(t.reason)}</li>`).join('')}</ul>`:'<p>No follow-up has been scheduled.</p>'}<div class="record-section">CONFIRMED VISIT HISTORY</div>${visits.length?visits.map(v=>`<article class="record-visit"><strong>${esc(dateLabel(v.payload.visit_date,{day:'numeric',month:'long',year:'numeric'}))}</strong><p>${esc(v.payload.observations)}</p><small>${v.payload.bp_systolic!=null?`BP ${esc(v.payload.bp_systolic)}/${esc(v.payload.bp_diastolic??'—')} · `:''}${v.payload.weight_kg!=null?`Weight ${esc(v.payload.weight_kg)} kg · `:''}Confirmed by ${esc(clean(w.name))}</small></article>`).join(''):'<p>No confirmed visits yet.</p>'}`;
    $('record-dialog').showModal();
  }
  function navigate(page) {
    page=['overview','people','voice'].includes(page)?page:'overview';
    if(!workerPortal&&page==='voice'){window.location.href='/asha#voice';return;}
    if(workerPortal&&!state.worker){$('worker-login-dialog').showModal();return;}
    if(!workerPortal&&!state.anm){$('login-dialog').showModal();return;}
    if(page!=='voice'&&state.handsFree)endHandsFree();
    state.page=page;window.location.hash=page;
    for(const id of ['overview','people','voice']) $(id+'-page').hidden=id!==page;
    if(page==='voice')$('conversation').scrollTop=$('conversation').scrollHeight;
    document.querySelectorAll('[data-page]').forEach(el=>el.classList.toggle('active',el.dataset.page===page));
    $('breadcrumb').textContent=(workerPortal?{overview:'My area',people:'My people',voice:'Speak or write'}:{overview:'Overview',people:'People & records',voice:'Voice workspace'})[page];
    notice('global-error','');
    if(page!=='voice') {
      if(state.draft)notice('global-error','Your visit report is still a draft and is not in the ANM review queue. Return to Voice workspace to check and confirm it.');
      if(state.anm||(workerPortal&&state.worker))loadOverview().catch(error=>notice('global-error',error.message,true));
    }
  }
  function addMessage(role,text,status='') {
    const box=$('conversation');box.querySelector('.conversation-empty')?.remove();
    const message=document.createElement('article');message.className='chat-message '+role;
    const label=document.createElement('div');label.className='chat-label';label.textContent=role==='user'?clean(workerById(state.worker?.worker_id).name)||'You':'AshaSathi';
    const bubble=document.createElement('div');bubble.className='chat-bubble';bubble.textContent=text;
    message.append(label,bubble);
    if(status){const badge=document.createElement('span');badge.className='message-status';badge.textContent=status==='confirmed'?'Confirmed & saved':status==='cancelled'?'Cancelled · no visit saved':status==='awaiting_confirmation'?'Please check and confirm':status==='collecting'?'Collecting visit details':'Reply';message.append(badge);}
    box.append(message);box.scrollTop=box.scrollHeight;
  }
  function setVoiceState(type,label) {$('voice-orb').className='orb '+type;$('voice-state').textContent=label;}
  function controls() {
    const available=!!state.worker, locked=state.busy||state.recording||state.handsFree;
    $('hands-free').disabled=!state.handsFree&&(!available||state.busy||state.recording);
    $('hands-free').setAttribute('aria-pressed',String(state.handsFree));
    $('hands-free-label').textContent=state.handsFree?'End conversation':'Start hands-free';
    $('continue-visits').disabled=locked;
    $('record').disabled=!available||state.busy||state.handsFree;
    $('send-turn').disabled=!available||locked;
    $('utterance').disabled=!available||locked;
    $('audio-file').disabled=!available||locked;
    $('connect-voice').disabled=state.busy;
    $('voice-worker').disabled=locked||!!state.draft;
    $('voice-language').disabled=locked||!!state.draft;
    $('confirm-draft').disabled=locked||state.draft?.state==='collecting';
    $('cancel-draft').disabled=locked;
    $('worker-signout').disabled=state.busy;
    document.querySelectorAll('[data-sample]').forEach(el=>{el.disabled=locked;el.hidden=el.dataset.sample!=='schedule'&&(workerPortal||$('voice-worker').value!=='asha-01');});
  }
  function stopPlayback() {
    state.speechSequence++;state.replyAudio?.pause();state.finishPlayback?.();
  }
  async function speak(text,waitForEnd=false) {
    if(!state.worker)return;
    stopPlayback();
    const sequence=++state.speechSequence;
    try{
      const blob=await request(`/sessions/${state.worker.session_id}/speech`,{method:'POST',session:state.worker,json:{text:text.slice(0,3000)}});
      if(sequence!==state.speechSequence)return false;
      if(state.audioURL)URL.revokeObjectURL(state.audioURL);
      state.audioURL=URL.createObjectURL(blob);state.replyAudio=new Audio(state.audioURL);$('play-reply').disabled=false;
      const audio=state.replyAudio;
      if(waitForEnd)setVoiceState('thinking','AshaSathi is speaking · microphone paused');
      let finish;
      const ended=new Promise(resolve=>{
        const timeout=setTimeout(()=>finish(false),180000);
        finish=(ok=false)=>{clearTimeout(timeout);audio.removeEventListener('ended',onEnd);audio.removeEventListener('error',onError);if(state.finishPlayback===finish)state.finishPlayback=null;resolve(ok);};
        const onEnd=()=>finish(true),onError=()=>finish(false);
        audio.addEventListener('ended',onEnd,{once:true});audio.addEventListener('error',onError,{once:true});
      });
      state.finishPlayback=finish;
      try{await audio.play();return waitForEnd?await ended:true;}
      catch{finish(false);if(sequence===state.speechSequence)notice('voice-notice','Your reply is ready. Tap “Play last reply” to hear it.');return false;}
    }catch(error){if(sequence===state.speechSequence)notice('voice-notice','Your text reply is ready. Audio could not be played: '+error.message,true);return false;}
  }
  function renderDraft(result) {
    if(['awaiting_confirmation','collecting'].includes(result?.state))state.draft=result;
    else if(['confirmed','cancelled'].includes(result?.state))state.draft=null;
    $('draft-panel').hidden=!state.draft;
    if(!state.draft){controls();return;}
    const collecting = state.draft.state === 'collecting';
    $('draft-status').textContent = collecting ? 'In progress · unsaved' : 'Awaiting confirmation';
    const p=state.draft.proposed, visit=p.visit;
    const nextField = {
      concern: 'More about the concern', observations: 'Visit observations', blood_pressure: 'Blood pressure', repeat_bp: 'Repeat both BP numbers',
      bp_systolic: 'Upper BP number', bp_diastolic: 'Lower BP number', weight_kg: 'Weight in kg'
    }[state.draft.asked_field];
    const progress = collecting && nextField
      ? `<div class="draft-next" role="status"><small>Next detail</small><strong>${nextField}</strong></div>` : '';
    if(visit){
      const person=state.overview?.patients.find(item=>item.id===p.patient_id);
      const previous=(state.overview?.visits||[]).filter(v=>v.patient_id===p.patient_id&&v.payload.visit_date<visit.visit_date&&(v.payload.bp_systolic!=null||v.payload.bp_diastolic!=null||v.payload.weight_kg!=null)).sort((a,b)=>b.payload.visit_date.localeCompare(a.payload.visit_date)||b.created-a.created)[0];
      const prior=previous?`<section class="previous-measurements"><small>PREVIOUS RECORDED DAY · ${esc(dateLabel(previous.payload.visit_date,{day:'numeric',month:'long',year:'numeric'}))}</small><div><span>BP <b>${esc(previous.payload.bp_systolic??'—')}/${esc(previous.payload.bp_diastolic??'—')}</b></span><span>Weight <b>${previous.payload.weight_kg!=null?esc(previous.payload.weight_kg)+' kg':'Not reported'}</b></span></div></section>`:'';
      $('draft-content').innerHTML=`<div class="draft-content"><div class="draft-person">${p.new_patient?'New patient · ':''}${esc(p.new_patient?.name || person?.name || (p.patient_id==='p-01'?'Reena Devi':p.patient_id==='p-04'?'Asha Parmar':'Visit record'))}${p.new_patient?' · House '+esc(p.new_patient.household):''}</div>${progress}${prior}<div class="record-section">${collecting ? 'THIS VISIT SO FAR' : 'THIS VISIT · CHECK BEFORE SAVING'}</div><div class="draft-fields"><div><small>Visit date</small><b>${esc(dateLabel(visit.visit_date))}</b></div><div><small>Blood pressure</small><b>${visit.bp_systolic!=null||visit.bp_diastolic!=null?`${esc(visit.bp_systolic??'—')}/${esc(visit.bp_diastolic??'—')}`:'Not reported'}</b></div><div><small>Weight</small><b>${visit.weight_kg!=null?esc(visit.weight_kg)+' kg':'Not reported'}</b></div>${visit.gestational_weeks!=null?`<div><small>Pregnancy weeks</small><b>${esc(visit.gestational_weeks)}</b></div>`:""}${visit.hemoglobin_g_dl!=null?`<div><small>Hemoglobin</small><b>${esc(visit.hemoglobin_g_dl)} g/dL</b></div>`:""}<div><small>Next visit</small><b>${visit.next_visit_date?esc(dateLabel(visit.next_visit_date)):'Not scheduled'}</b></div></div><p class="draft-observation">${esc(visit.observations)}</p>${visit.flags.map(f=>`<div class="notice">For ANM review: ${esc(f.reason)}</div>`).join('')}</div>`;
    }else $('draft-content').innerHTML=`<div class="draft-content"><p class="draft-observation">${p.intent==='complete_task'?'Mark the selected follow-up complete.':'Move the selected follow-up to '+esc(dateLabel(p.target_date))+'.'}</p></div>`;
    controls();
  }
  async function acceptReply(result,{speakReply=true,waitForEnd=false,speechRun=null}={}) {
    if(result.limited_mode)notice('voice-notice','Limited mode · Local commands only. Check the reply before continuing.');
    addMessage('assistant',result.text,result.state);renderDraft(result);
    const refresh=result.state==='confirmed'&&(state.anm||workerPortal)
      ? loadOverview().catch(()=>notice('voice-notice','Your visit was saved. Refresh the dashboard to reload the records.'))
      : null;
    setVoiceState('','Reply ready');$('voice-title').innerHTML=result.state==='awaiting_confirmation'?'A moment to check.<br>Then we remember.':'One less thing<br>to keep in your head.';
    $('voice-caption').textContent=result.state==='awaiting_confirmation'?'Check the record, then confirm or tell us what to change.':'Ask another question, or report your next visit.';
    if(result.state==='collecting'){
      $('voice-title').textContent='A few details to complete.';
      $('voice-caption').textContent=result.text;
    }
    const playback=speakReply&&(speechRun===null||(state.handsFree&&speechRun===state.conversationRun))
      ? speak(result.text,waitForEnd) : false;
    const [played]=await Promise.all([playback,refresh]);
    return played;
  }
  async function submitText(text) {
    if(!text?.trim()||!state.worker||state.busy||state.recording)return;
    notice('voice-notice','');state.busy=true;controls();state.replyAudio?.pause();
    addMessage('user',text);setVoiceState('thinking','Listening to your words…');
    try{const result=await request(`/sessions/${state.worker.session_id}/turn`,{method:'POST',session:state.worker,json:{text}});$('utterance').value='';await acceptReply(result);}
    catch(error){notice('voice-notice',error.message,true);setVoiceState('','Please try again');}
    finally{state.busy=false;controls();}
  }
  async function submitAudio(blob) {
    if(!state.worker||state.busy)return;
    const run=state.handsFree?state.conversationRun:null;
    let resume=false,completed=false;
    state.busy=true;controls();notice('voice-notice','');setVoiceState('thinking','Turning your words into a reply…');
    const form=new FormData();form.append('file',blob,'voice-turn.wav');
    try{const result=await request(`/sessions/${state.worker.session_id}/audio`,{method:'POST',session:state.worker,body:form});if(result.transcript?.trim())addMessage('user',result.transcript);
      const active=run===null||(state.handsFree&&run===state.conversationRun);
      resume=await acceptReply(result,{speakReply:active,waitForEnd:run!==null,speechRun:run});completed=result.state==='cancelled'||(result.state==='confirmed'&&!$('continue-visits').checked);
    }
    catch(error){notice('voice-notice',error.message,true);setVoiceState('','Please try again');}
    finally{state.busy=false;
      if(run!==null&&state.handsFree&&run===state.conversationRun){
        if(completed||!resume)endHandsFree(completed?'Conversation finished':'Hands-free paused · check the reply');
        else state.resumeTimer=setTimeout(()=>{if(state.handsFree&&run===state.conversationRun)listenHandsFree();},450);
      }
      controls();}
  }
  function wavBlob(chunks,inputRate) {
    const count=chunks.reduce((sum,chunk)=>sum+chunk.length,0), input=new Float32Array(count);let offset=0;
    for(const chunk of chunks){input.set(chunk,offset);offset+=chunk.length;}
    const rate=16000, ratio=inputRate/rate, length=Math.floor(input.length/ratio);
    const buffer=new ArrayBuffer(44+length*2), view=new DataView(buffer);
    const str=(position,value)=>{for(let i=0;i<value.length;i++)view.setUint8(position+i,value.charCodeAt(i));};
    str(0,'RIFF');view.setUint32(4,36+length*2,true);str(8,'WAVE');str(12,'fmt ');view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,1,true);view.setUint32(24,rate,true);view.setUint32(28,rate*2,true);view.setUint16(32,2,true);view.setUint16(34,16,true);str(36,'data');view.setUint32(40,length*2,true);
    for(let i=0;i<length;i++){const start=Math.floor(i*ratio),end=Math.min(input.length,Math.max(start+1,Math.floor((i+1)*ratio)));let sum=0;for(let j=start;j<end;j++)sum+=input[j];const value=Math.max(-1,Math.min(1,sum/(end-start)));view.setInt16(44+i*2,value<0?value*32768:value*32767,true);}
    return new Blob([buffer],{type:'audio/wav'});
  }
  function releaseCapture(capture) {
    if(!capture)return;
    clearTimeout(capture.timeout);capture.node.port.onmessage=null;
    capture.stream.getTracks().forEach(track=>track.stop());
    capture.source.disconnect();capture.node.disconnect();capture.mute.disconnect();
    capture.context.close().catch(()=>{});
  }
  function endHandsFree(label='Conversation ended · microphone off') {
    $('continue-visits').checked=false;
    state.handsFree=false;state.conversationRun++;state.recording=false;
    clearTimeout(state.resumeTimer);stopPlayback();
    if(state.capture?.handsFree){const capture=state.capture;state.capture=null;releaseCapture(capture);}
    setVoiceState('',state.draft?label+' · report not saved':label);
    if(state.draft)$('voice-caption').textContent='This report is still a draft. Start hands-free, wait for “Listening”, then say “सही है” / “Yes” / “હા”, or use Confirm & save.';
    controls();
  }
  function listenHandsFree() {
    const capture=state.capture;
    if(!state.handsFree||!capture?.handsFree||state.busy)return;
    capture.vad.reset();state.recording=true;
    clearTimeout(capture.timeout);
    capture.timeout=setTimeout(()=>endHandsFree('Paused after a minute without speech · microphone off'),60000);
    setVoiceState('listening','Listening · pause to send');
    $('voice-caption').textContent='Speak naturally, then pause for about 1.3 seconds. Wait for AshaSathi’s reply before your next turn.';
    controls();
  }
  async function startHandsFree() {
    if(!state.worker||state.busy||state.recording)return;
    if(!navigator.mediaDevices?.getUserMedia||!window.AudioWorkletNode){notice('voice-notice','Hands-free is unavailable in this browser. You can type or upload WAV audio.',true);return;}
    state.handsFree=true;const run=++state.conversationRun;state.busy=true;
    stopPlayback();controls();notice('voice-notice','');setVoiceState('','Waiting for microphone access…');
    let stream,context;
    try {
      stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true}});
      if(!state.handsFree||run!==state.conversationRun){stream.getTracks().forEach(track=>track.stop());return;}
      context=new AudioContext();await context.audioWorklet.addModule('/assets/recorder-worklet.js');await context.resume();
      if(!state.handsFree||run!==state.conversationRun){stream.getTracks().forEach(track=>track.stop());await context.close();return;}
      const source=context.createMediaStreamSource(stream),node=new AudioWorkletNode(context,'pcm-capture'),mute=context.createGain();mute.gain.value=0;
      const capture={stream,context,source,node,mute,rate:context.sampleRate,handsFree:true,vad:new VoiceActivityDetector(context.sampleRate)};
      state.capture=capture;
      node.port.onmessage=event=>{
        if(!state.handsFree||!state.recording||state.busy||state.capture!==capture)return;
        const chunks=capture.vad.push(event.data);
        if(chunks){state.recording=false;clearTimeout(capture.timeout);submitAudio(wavBlob(chunks,capture.rate));}
      };
      stream.getAudioTracks().forEach(track=>track.addEventListener('ended',()=>{if(state.capture===capture)endHandsFree('Microphone disconnected · conversation paused');},{once:true}));
      source.connect(node);node.connect(mute);mute.connect(context.destination);
    } catch(error) {
      stream?.getTracks().forEach(track=>track.stop());if(context)await context.close().catch(()=>{});
      endHandsFree();notice('voice-notice',error.name==='NotAllowedError'?'Allow microphone access to use hands-free. You can still type a message.':'Could not start hands-free. Try again, or record one message.',true);
    } finally {state.busy=false;if(state.handsFree&&run===state.conversationRun)listenHandsFree();controls();}
  }
  async function startRecording() {
    if(!navigator.mediaDevices?.getUserMedia||!window.AudioWorkletNode){notice('voice-notice','Microphone recording is unavailable in this browser. You can type a message or upload a WAV recording.',true);return;}
    state.busy=true;controls();state.replyAudio?.pause();notice('voice-notice','');setVoiceState('','Waiting for microphone access…');
    let stream,context;
    try{
      stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true}});
      context=new AudioContext();await context.audioWorklet.addModule('/assets/recorder-worklet.js');await context.resume();
      const source=context.createMediaStreamSource(stream),node=new AudioWorkletNode(context,'pcm-capture'),mute=context.createGain();mute.gain.value=0;
      const chunks=[];node.port.onmessage=event=>{if(state.recording)chunks.push(event.data);};source.connect(node);node.connect(mute);mute.connect(context.destination);
      state.recording=true;state.capture={stream,context,source,node,mute,chunks,rate:context.sampleRate,timeout:setTimeout(stopRecording,28000)};
      $('record-label').textContent='Stop & send';$('record').querySelector('[data-icon]').innerHTML=icon('stop');setVoiceState('listening','Listening · up to 28 seconds');$('voice-caption').textContent='Speak your visit details or question. Tap “Stop & send” when you finish.';
    }catch(error){stream?.getTracks().forEach(track=>track.stop());if(context)await context.close().catch(()=>{});notice('voice-notice',error.name==='NotAllowedError'?'Microphone access was not granted. You can still type a message or upload WAV audio.':'Could not start recording. Try again, or type your message.',true);setVoiceState('','Ready when you are');}
    finally{state.busy=false;controls();}
  }
  async function stopRecording() {
    if(!state.recording||!state.capture)return;
    const capture=state.capture;state.recording=false;state.capture=null;clearTimeout(capture.timeout);
    capture.stream.getTracks().forEach(track=>track.stop());capture.source.disconnect();capture.node.disconnect();capture.mute.disconnect();await capture.context.close();
    $('record-label').textContent='Record one message';$('record').querySelector('[data-icon]').innerHTML=icon('mic');
    if(!capture.chunks.length){notice('voice-notice','No audio was captured. Please try again.',true);controls();return;}
    await submitAudio(wavBlob(capture.chunks,capture.rate));
  }
  async function connectVoice() {
    if(state.busy)return;state.busy=true;controls();notice('voice-notice','');
    try{
      const workerId=$('voice-worker').value, language=$('voice-language').value;
      const result=await request('/sessions',{method:'POST',json:{worker_id:workerId,pin:$('worker-pin').value,language}});
      stopPlayback();$('play-reply').disabled=true;
      $('conversation').innerHTML='<div class="conversation-empty"></div>';
      state.worker={...result,worker_id:workerId};storage.set('asha-worker',state.worker);state.draft=null;$('voice-connect-box').hidden=true;$('draft-panel').hidden=true;
      if(workerPortal){state.overview=null;for(const id of ['stats','schedule-body','people-body','concerns','activity'])$(id).innerHTML='';$('overview-title').textContent='Your area';$('area-village').textContent=clean(workerById(workerId).village);$('area-description').textContent='Loading your area…';$('coverage-label').textContent='';$('account-label').textContent=clean(workerById(workerId).name);$('account-avatar').textContent=initials(workerById(workerId).name);}
      $('session-badge').textContent='Session ready';$('session-badge').title=clean(workerById(workerId).name);
      const greeting={'hi-IN':'नमस्ते। आप आज की विजिट पूछ सकती हैं या किसी घर की विजिट के बारे में बता सकती हैं।','en-IN':'Hello. Ask about your visits, or tell me what happened during a home visit.','gu-IN':'નમસ્તે. તમે આજની મુલાકાતો વિશે પૂછી શકો છો અથવા ઘરની મુલાકાતની વિગતો જણાવી શકો છો.'}[language];
      addMessage('assistant',greeting);setVoiceState('','Ready to listen');$('voice-caption').textContent='Speak, type, or choose an example below to begin.';
      $('main').hidden=false;
      return true;
    }catch(error){notice('voice-notice',error.message,true);return false;}
    finally{state.busy=false;controls();}
  }
  function changeVoiceSettings() {
    if(state.handsFree)endHandsFree();
    state.worker=null;storage.remove('asha-worker');state.draft=null;stopPlayback();$('play-reply').disabled=true;
    $('voice-connect-box').hidden=false;$('session-badge').textContent='Not connected';$('draft-panel').hidden=true;
    $('conversation').innerHTML='<div class="conversation-empty"><span>'+icon('chat')+'</span><h3>A fresh conversation.</h3><p>Start a session for this worker and language.</p></div>';
    const language=$('voice-language').value;$('utterance').placeholder=state.examples[language]?.schedule||'Ask about today’s visits.';controls();
  }
  async function restoreVoiceSession() {
    const saved=storage.get('asha-worker');
    if(!saved||!state.workers.some(w=>w.id===saved.worker_id))return;
    try {
      const [draft,conversation]=await Promise.all([
        request(`/sessions/${saved.session_id}/draft`,{session:saved}),
        request(`/sessions/${saved.session_id}/conversation`,{session:saved}),
      ]);
      state.worker=saved;$('voice-worker').value=saved.worker_id;$('voice-language').value=saved.language;
      if(workerPortal){$('worker-login-id').value=saved.worker_id;$('worker-login-language').value=saved.language;}
      $('main').hidden=false;
      $('voice-connect-box').hidden=true;$('session-badge').textContent='Session restored';
      for(const message of conversation)addMessage(message.role,message.text,message.role==='assistant'?message.state:'');
      if(draft) {
        if(!conversation.length)addMessage('user',draft.transcript);
        renderDraft({state:draft.stage||'awaiting_confirmation',draft_id:draft.id,revision:draft.revision,proposed:draft.payload,asked_field:draft.asked_field});
        const text={'hi-IN':'यह रिपोर्ट अभी सेव नहीं हुई है। विवरण जाँचें। सही हो तो “सही है” कहें, या सुधार बताएं।','en-IN':'This report has not been saved. Check the details, then confirm or tell me a correction.','gu-IN':'આ અહેવાલ હજી સાચવાયો નથી. વિગતો તપાસો, પછી પુષ્ટિ કરો અથવા સુધારો જણાવો.'}[saved.language];
        addMessage('assistant',draft.prompt||text,draft.stage||'awaiting_confirmation');setVoiceState('','Unfinished report · not saved');
        $('voice-caption').textContent=draft.prompt||'Your draft has been restored. Start hands-free to confirm it by voice, or use Confirm & save.';
      } else {setVoiceState('','Session restored · microphone off');$('voice-caption').textContent='Start hands-free to continue your conversation.';}
    } catch(error) {
      if(error.status===401||error.status===403)storage.remove('asha-worker');
      else notice('voice-notice','Could not restore your session. '+error.message,true);
    }
  }
  async function login(event) {
    event.preventDefault();$('login-button').disabled=true;notice('login-error','');
    try{state.anm=await request('/anm/sessions',{method:'POST',json:{pin:$('anm-pin').value}});storage.set('asha-anm',state.anm);await loadOverview();$('login-dialog').close();$('account-label').textContent='ANM workspace';navigate('overview');}
    catch(error){state.anm=null;storage.remove('asha-anm');notice('login-error',error.message,true);}
    finally{$('login-button').disabled=false;}
  }
  function configureWorkerPortal() {
    document.title='AshaSathi · My area';
    for(const [id,text] of Object.entries({'nav-label':'ASHA WORKSPACE','nav-overview':'My area','nav-people':'My people','nav-voice':'Speak or write','workspace-label':'ASHA workspace','account-label':'ASHA workspace','account-avatar':'AS','open-voice-label':'Speak or write a report','reports-title':'My reports & ANM updates','review-label':'Report status','activity-title':'My recent visits','schedule-title':'My visit schedule','people-title':'People in my area.','people-description':'Find a person, check their visits, and see the next follow-up.','people-list-title':'My people'}))$(id).textContent=text;
    $('worker-login-id').innerHTML=state.workers.map(w=>`<option value="${esc(w.id)}">${esc(clean(w.name))} · ${esc(clean(w.village))}</option>`).join('');
  }
  async function workerLogin(event) {
    event.preventDefault();if(state.busy||state.recording||state.handsFree)return;
    $('worker-login-submit').disabled=true;notice('worker-login-error','');
    try {
      const id=$('worker-login-id').value;
      $('voice-worker').value=id;$('voice-language').value=$('worker-login-language').value;$('worker-pin').value=$('worker-login-pin').value;
      if(!await connectVoice())throw new Error($('voice-notice').textContent||'Please check your PIN.');
      await loadOverview();$('worker-login-dialog').close();navigate(window.location.hash.slice(1)||'overview');
    } catch(error) {if(state.worker){$('voice-worker').value=state.worker.worker_id;$('voice-language').value=state.worker.language;}notice('worker-login-error',error.message,true);}
    finally {$('worker-login-submit').disabled=false;}
  }
  function workerSignOut() {
    if(state.busy)return;
    if(state.handsFree)endHandsFree();
    if(state.capture){const capture=state.capture;state.capture=null;state.recording=false;releaseCapture(capture);$('record-label').textContent='Record one message';$('record').querySelector('[data-icon]').innerHTML=icon('mic');}
    changeVoiceSettings();state.overview=null;$('main').hidden=true;
    $('account-label').textContent='ASHA workspace';$('account-avatar').textContent='AS';
    $('worker-login-dialog').showModal();
  }
  document.querySelectorAll('[data-page]').forEach(button=>button.addEventListener('click',()=>navigate(button.dataset.page)));
  $('open-voice').addEventListener('click',()=>navigate('voice'));
  document.addEventListener('click',event=>{
    const compose=event.target.closest('[data-compose]');if(compose){navigate('voice');if(compose.dataset.compose==='text'){$('utterance').focus();$('utterance').scrollIntoView({block:'center',behavior:'smooth'});}else startHandsFree();}
    const action=event.target.closest('[data-action]');if(action?.dataset.action==='voice')navigate('voice');
    const patient=event.target.closest('[data-patient]');if(patient)showPatient(patient.dataset.patient);
    const review=event.target.closest('[data-review]');if(review){const f=state.overview.flags.find(f=>f.id===review.dataset.review);state.reviewId=f.id;$('review-person').textContent=f.name+' · '+clean(f.village);$('review-note').value=f.review_note||'';$('review-status').value=f.status==='reviewed'?'reviewed':'follow_up';$('review-form').querySelector('.notice')?.remove();$('review-dialog').showModal();}
  });
  document.querySelectorAll('[data-period]').forEach(button=>button.addEventListener('click',()=>{state.period=button.dataset.period;document.querySelectorAll('[data-period]').forEach(el=>el.classList.toggle('active',el===button));renderDashboard();}));
  function refreshScope(){trendType=null;state.peoplePage=1;renderDashboard();renderPeople();}
  if(!workerPortal) $('signals').addEventListener('click',event=>{
    const filter=event.target.closest('[data-queue]');
    const area=event.target.closest('[data-area]');
    if(filter) {trendType=null;queueFilter=filter.dataset.queue;}
    else if(area){
      $('village-filter').value=area.dataset.area;
      $('village-filter').dispatchEvent(new Event('change'));
      trendType=area.dataset.care;
    }else return;
    renderDashboard();
    $('reports-title').scrollIntoView({block:'center'});
  });
  $('village-filter').addEventListener('change',()=>{const village=$('village-filter').value;const options=state.workers.filter(w=>!village||w.village===village);$('worker-filter').innerHTML='<option value="">All ASHA workers</option>'+options.map(w=>`<option value="${esc(w.id)}">${esc(clean(w.name))}</option>`).join('');refreshScope();});
  $('worker-filter').addEventListener('change',refreshScope);
  $('people-search').addEventListener('input',()=>{state.peoplePage=1;renderPeople();});
  $('care-group-filter').addEventListener('change',()=>{state.peoplePage=1;renderPeople();});
  $('people-prev').addEventListener('click',()=>{state.peoplePage=Math.max(1,state.peoplePage-1);renderPeople();});
  $('people-next').addEventListener('click',()=>{state.peoplePage++;renderPeople();});
  $('work-type-filter').addEventListener('change',renderDashboard);
  $('login-form').addEventListener('submit',login);
  $('worker-login-form').addEventListener('submit',workerLogin);$('worker-signout').addEventListener('click',workerSignOut);
  $('account').addEventListener('click',()=>{if(workerPortal){if(state.busy||state.recording||state.handsFree)return;if(state.draft){notice('global-error','Please finish or cancel the current report before switching workers.');return;}$('worker-login-dialog').showModal();}else $('login-dialog').showModal();});
  $('refresh').addEventListener('click',async()=>{try{await loadOverview();notice('global-error','');}catch(error){notice('global-error',error.message,true);}});
  document.querySelector('.close-dialog').addEventListener('click',()=>$('record-dialog').close());$('cancel-review').addEventListener('click',()=>$('review-dialog').close());
  $('review-form').addEventListener('submit',async event=>{event.preventDefault();const button=event.submitter;button.disabled=true;try{await request(`/anm/${state.anm.session_id}/flags/${state.reviewId}/review`,{method:'POST',session:state.anm,json:{status:$('review-status').value,note:$('review-note').value}});await loadOverview();$('review-dialog').close();}catch(error){let note=$('review-form').querySelector('.notice');if(!note){note=document.createElement('div');note.className='notice error';$('review-form').append(note);}note.textContent=error.message;}finally{button.disabled=false;}});
  $('connect-voice').addEventListener('click',connectVoice);$('voice-worker').addEventListener('change',changeVoiceSettings);$('voice-language').addEventListener('change',changeVoiceSettings);
  $('send-turn').addEventListener('click',()=>submitText($('utterance').value));$('utterance').addEventListener('keydown',event=>{if(event.key==='Enter'&&(event.metaKey||event.ctrlKey)){event.preventDefault();submitText($('utterance').value);}});
  document.querySelectorAll('[data-sample]').forEach(button=>button.addEventListener('click',()=>{$('utterance').value=state.examples[$('voice-language').value]?.[button.dataset.sample]||'';$('utterance').focus();}));
  $('record').addEventListener('click',()=>state.recording?stopRecording():startRecording());
  $('hands-free').addEventListener('click',()=>state.handsFree?endHandsFree():startHandsFree());
  $('audio-file').addEventListener('change',event=>{const file=event.target.files[0];if(file)submitAudio(file);event.target.value='';});
  $('play-reply').addEventListener('click',()=>{if(state.handsFree)endHandsFree();if(state.replyAudio){state.replyAudio.currentTime=0;state.replyAudio.play().catch(()=>notice('voice-notice','Playback could not start. Please try again.',true));}});
  $('confirm-draft').addEventListener('click',async()=>{if(!state.draft||state.busy)return;state.busy=true;controls();try{const result=await request(`/sessions/${state.worker.session_id}/drafts/${state.draft.draft_id}/confirm`,{method:'POST',session:state.worker,json:{revision:state.draft.revision}});await acceptReply(result);}catch(error){notice('voice-notice',error.message,true);}finally{state.busy=false;controls();}});
  $('cancel-draft').addEventListener('click',()=>submitText('cancel'));
  window.addEventListener('beforeunload',()=>{state.capture?.stream.getTracks().forEach(track=>track.stop());if(state.audioURL)URL.revokeObjectURL(state.audioURL);});
  document.addEventListener('visibilitychange',()=>{if(document.hidden&&state.handsFree)endHandsFree('Conversation paused · microphone off');if(!document.hidden&&(state.anm||(workerPortal&&state.worker))&&state.page!=='voice')loadOverview().catch(error=>notice('global-error',error.message,true));});
  window.addEventListener('hashchange',()=>{const page=window.location.hash.slice(1);if(page!==state.page)navigate(page);});
  async function init() {
    try{
      const [health,workers,examples]=await Promise.all([request('/health'),request('/demo/workers'),request('/examples')]);
      state.health=health;state.workers=workers;state.examples=examples.examples;
      $('work-type-filter').innerHTML='<option value="">All work types</option>'+Object.entries(workTypes).map(([value,label])=>`<option value="${value}">${esc(label)}</option>`).join('');
      $('today-label').textContent=dateLabel(health.today,{weekday:'long',day:'numeric',month:'long',year:'numeric'}).toUpperCase();
      $('voice-worker').innerHTML=workers.map(w=>`<option value="${esc(w.id)}">${esc(clean(w.name))} · ${esc(clean(w.village))}</option>`).join('');
      $('worker-filter').innerHTML='<option value="">All ASHA workers</option>'+workers.map(w=>`<option value="${esc(w.id)}">${esc(clean(w.name))}</option>`).join('');
      $('village-filter').innerHTML='<option value="">All villages</option>'+[...new Set(workers.map(w=>w.village))].map(v=>`<option value="${esc(v)}">${esc(clean(v))}</option>`).join('');
      if(workerPortal) {
        configureWorkerPortal();await restoreVoiceSession();
        if(state.worker){await loadOverview();navigate(window.location.hash.slice(1)||'overview');}
        else {$('main').hidden=true;$('worker-login-dialog').showModal();}
      } else {
        state.anm=storage.get('asha-anm');
        if(state.anm){try{await loadOverview();}catch{state.anm=null;storage.remove('asha-anm');}}
        if(state.anm)navigate(window.location.hash.slice(1)||'overview');else{$('login-dialog').showModal();renderDashboard();}
      }
      controls();
    }catch(error){notice('global-error','The local service could not be reached. '+error.message,true);}
  }
  init();
})();
