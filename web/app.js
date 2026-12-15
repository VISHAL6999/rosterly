'use strict';
const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;'
} [c]));
const paths = {
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  calendar: 'M4 5h16v16H4z M8 3v4 M16 3v4 M4 10h16 M8 14h2 M14 14h2 M8 18h2',
  people: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2 M16 3a4 4 0 0 1 0 8 M22 21v-2a4 4 0 0 0-3-3.9 M13 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0',
  pin: 'M20 10c0 6-8 11-8 11S4 16 4 10a8 8 0 1 1 16 0 M15 10a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  clock: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M12 6v6l4 2',
  settings: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M9 2h6l1 4 4 1 2 5-3 3v5l-5 2-3-3H6l-4-5 3-4V5z',
  plus: 'M12 5v14 M5 12h14',
  check: 'M5 12l4 4L19 6',
  chevron: 'M9 5l7 7-7 7',
  left: 'M15 5l-7 7 7 7',
  down: 'M6 9l6 6 6-6',
  download: 'M12 3v12 M7 10l5 5 5-5 M4 16v5h16v-5',
  upload: 'M12 16V3 M7 8l5-5 5 5 M4 16v5h16v-5',
  search: 'M21 21l-5-5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
  sparkle: 'm12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z M20 2v4 M18 4h4',
  shield: 'm12 2 9 4v6c0 6-9 10-9 10S3 18 3 12V6z M8 12l3 3 5-6',
  edit: 'm16 3 5 5-12 12H4v-5z M13 6l5 5',
  close: 'M6 6l12 12 M18 6 6 18',
  file: 'M5 2h9l5 5v15H5z M14 2v6h5 M8 13h8 M8 17h6',
  more: 'M5 12h.01 M12 12h.01 M19 12h.01',
  bulb: 'M9 18h6 M10 21h4 M8 15a7 7 0 1 1 8 0l-1 3H9z',
  alert: 'm12 3 10 18H2z M12 9v4 M12 17h.01',
  lock: 'M5 10h14v12H5z M8 10V6a4 4 0 0 1 8 0v4',
  print: 'M6 8V2h12v6 M6 17H3V8h18v9h-3 M6 14h12v8H6z',
  history: 'M3 11a9 9 0 1 1 2 7 M3 4v7h7 M12 7v5l4 2',
  bolt: 'm13 2-9 12h7l-1 8 10-12h-7z',
  building: 'M4 22V4h10v18 M14 10h6v12 M8 8h2 M8 12h2 M8 16h2 M2 22h20',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M9 8a3 3 0 0 1 6 1c0 2-3 2-3 4 M12 17h.01',
  phone: 'M5 3h4l2 5-2.5 1.5a11 11 0 0 0 6 6L16 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 5a2 2 0 0 1 2-2',
  message: 'M4 4h16v12H8l-4 4z',
  mail: 'M3 6h18v12H3z M3 7l9 6 9-6'
};
const icon = name =>
  `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name] || paths.grid}"/></svg>`;
const initials = name => String(name).split(/\s+/).map(x => x[0]).slice(0, 2).join('').toUpperCase();
const avatar = (name, index = 0) => `<span class="avatar a${index%5}">${escape(initials(name))}</span>`;
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const localDate = (d = new Date()) =>
  `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
let authState = {
    user: null,
    csrf: null
  },
  setupToken = new URLSearchParams(location.hash.slice(1)).get('setup') || '';
let verificationToken = new URLSearchParams(location.hash.slice(1)).get('verify') || '';
let joinCompany = new URLSearchParams(location.hash.slice(1)).get('join') || '';
let inviteRef = new URLSearchParams(location.hash.slice(1)).get('id') || '';
let staffTab = 'day', appAccounts = null, staffTimeOffOpen = false;
if (setupToken || verificationToken) history.replaceState(null, '', location.pathname);
let state, view = 'schedule',
  selectedDate = localDate(),
  search = '',
  locationFilter = '',
  boardMode = 'cards',
  toastTimer, busy = false;
const viewNames = {
  schedule: 'Daily schedule',
  employees: 'People',
  locations: 'Locations & shifts',
  history: 'Schedule history',
  settings: 'Workspace settings',
  users: 'Team access',
  audit: 'Audit log',
  revisions: 'Approval revisions',
  reports: 'Reports',
  board: 'Live time clock',
  timecards: 'Time cards',
  setup: 'Get started'
};
const plan = () => state.plans[selectedDate];
const activeShifts = () => plan()?.shifts || state.shifts;
const activePeople = () => plan()?.employees || state.employees;
const activeLocations = () => plan()?.locations || state.locations;
const slots = () => activeShifts().flatMap(s => Array.from({
  length: s.need
}, (_, i) => ({
  ...s,
  key: `${s.id}:${i}`
})));
const assignments = () => plan()?.assignments || {};
// The schedule page can show one shift at a time (each shift is uploaded and
// planned separately). 'all' shows the whole day.
let cardShift = 'all';
const SHIFT_KEYS = {Morning: '06:00-15:00', Afternoon: '14:00-23:00', Night: '22:00-07:00'};
const DEPOT_TYPES = ['RO', 'Validation', 'Tech'];
const STAFF_ROLES = [['l1','L1','L1 Site Coordinator','L1'],['l2','L2','L2 FDS','L2 FDS'],['vo','VO','L2 Vehicle Operator','L2 VO'],['tr','TR','Tech Runner','Tech Runner'],['vc','VC','Vehicle Cleaner','Vehicle Cleaner'],['l3','L3','L3','L3'],['l4','L4','L4','L4'],['l5','L5','L5','L5']];
const SHIFT_PICK = {Morning: ['06:00', '15:00'], Afternoon: ['14:00', '23:00'], Night: ['22:00', '07:00']};
const shiftOf = e => Object.keys(SHIFT_PICK).find(k => SHIFT_PICK[k][0] === e.start && SHIFT_PICK[k][1] === e.end) || 'custom';
const SHIFT_HOURS = {Morning: '6:00am – 3:00pm', Afternoon: '2:00pm – 11:00pm', Night: '10:00pm – 7:00am'};
const shiftKey = s => s.start + '-' + s.end;
const inShift = s => cardShift === 'all' || shiftKey(s) === cardShift;
const inPlace = s => !cardLocation || cardLocation === 'all' || s.location === cardLocation;
const shownShifts = () => activeShifts().filter(s => inShift(s) && inPlace(s));
const shownSlots = () => slots().filter(s => inShift(s) && inPlace(s));
const locationName = (id, snapshot = false) => (snapshot ? activeLocations() : state.locations).find(l => l
  .id === id)?.name || 'Removed location';
const employeeFor = key => activePeople().find(e => e.id === assignments()[key]);
const shortDate = d => new Date(d + 'T12:00:00').toLocaleDateString(undefined, {
  weekday: 'short',
  month: 'short',
  day: 'numeric'
});

function timeWindow(record) {
  const minutes=value=>{const [h,m]=value.split(':').map(Number);return h*60+m};
  const start=minutes(record.start)+(record.start_day||0)*1440;
  let end=minutes(record.end)+(record.end_day||0)*1440;
  if(end<=start)end+=1440;
  return [start,end];
}
function coverageTime(row) {
  return row.start+(row.start_day?' (+1 day)':'')+'–'+row.end+(row.end_day?' (+1 day)':'');
}
function shiftTime(row) {return row.start+'–'+row.end+(row.end<row.start?' (+1 day)':'')}
function eligible(e, s) {
  const weekday = DAYS[(new Date(selectedDate + 'T12:00:00').getDay() + 6) % 7];
  const [a,b]=timeWindow(s),[x,y]=timeWindow(e);
  const next=new Date(selectedDate+'T12:00:00');next.setDate(next.getDate()+1);
  const nextDate=next.getFullYear()+'-'+String(next.getMonth()+1).padStart(2,'0')+'-'+String(next.getDate()).padStart(2,'0');
  return e.active && e.days.includes(weekday) && !e.off.includes(selectedDate) && !(b>1440&&e.off.includes(nextDate)) && x<=a && y>=b && !e.blocked.includes(s.location) && (e.skills.includes(s.role)||(s.role==='Tech Runner'&&(e.skills.includes('L1')||e.skills.includes('L2 VO')))||((s.role==='L2 FDS'||s.role==='L1')&&e.skills.includes('L2 VO'))||(s.role==='L1'&&e.skills.includes('L2 FDS'))||(s.role==='Vehicle Cleaner'&&e.skills.includes('L1')))
}

function toast(message, error = false) {
  clearTimeout(toastTimer);
  $('#toast').textContent = message;
  $('#toast').className = error ? 'error' : '';
  $('#toast').style.display = 'block';
  toastTimer = setTimeout(() => $('#toast').style.display = 'none', 5000)
}
let branchInfo = {branches: [], current: null, all_branches: true};
let currentBranch = (() => { try { return localStorage.getItem('rosterly-branch') || '' } catch (_) { return '' } })();
const branchHeader = () => currentBranch ? {'X-Rosterly-Branch': currentBranch} : {};
const branchQuery = () => currentBranch ? '&b=' + encodeURIComponent(currentBranch) : '';
const branchLabel = () => branchInfo.branches.find(b => b.id === branchInfo.current)?.name || '';
async function load() {
  try { branchInfo = await api('/api/branches') } catch (_) { branchInfo = {branches: [], current: null, all_branches: true} }
  if (branchInfo.current !== currentBranch && currentBranch && !branchInfo.branches.some(b => b.id === currentBranch)) setBranch('');
  state = await api('/api/workspace')
}
function setBranch(id) {
  currentBranch = id || '';
  try { id ? localStorage.setItem('rosterly-branch', id) : localStorage.removeItem('rosterly-branch') } catch (_) {}
  reportCache = null; peopleStatus = null; timecardCache = null; revisionsCache = null;
  reportOpts = {...reportOpts, depots: []};
}
async function api(path, data) {
  const response = await fetch(path, data === undefined ? {headers: branchHeader()} : {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Rosterly-Request': '1',
      'X-CSRF-Token': authState.csrf || '',
      ...branchHeader()
    },
    body: JSON.stringify(data)
  });
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401) {
      authState.user = null;
      stagedDocumentFiles=[];
      renderAuth()
    }
    if (response.status === 428) renderPassword();
    const failure = Error(result.error || 'Request failed.');
    failure.code = result.code; failure.status = response.status; failure.errors = result.errors || [];
    throw failure;
  }
  return result
}
async function act(action, data = {}, message = 'Changes saved') {
  if (busy) return;
  busy = true;
  try {
    const response = await fetch('/api/action', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Rosterly-Request': '1',
        'X-CSRF-Token': authState.csrf || '',
        ...branchHeader()
      },
      body: JSON.stringify({
        version: state.version,
        action,
        data
      })
    });
    const result = await response.json();
    if (!response.ok) {
      if (response.status === 401) {
        authState.user = null;
        renderAuth()
      }
      if (response.status === 409) {
        await load();
        render()
      }
      const failure = Error(result.error || 'Unable to save.'); failure.errors=result.errors||[]; throw failure;
    }
    state = result;
    render();
    if (message) toast(message);
    return true
  } finally {
    busy = false
  }
}

function button(label, action, iconName = '', extra = '') {
  return `<button type="button" data-action="${action}" ${extra}>${iconName?icon(iconName):''}${label}</button>`
}

function heading(kicker, title, subtitle, actions = '') {
  return `<div class="page-heading"><div><div class="eyebrow">${kicker}</div><h1>${title}</h1><p>${subtitle}</p></div><div class="actions">${actions}</div></div>`
}

function shell(content) {
  return `<div class="shell"><aside class="sidebar"><div class="brand"><span class="brandmark">r</span>rosterly<small>COMPANY</small></div><div class="workspace">${avatar(state.company)}<div><strong>${escape(state.company)}</strong><small>${branchInfo.branches.length ? escape(branchLabel()) + ' branch' : 'Company workspace'}</small></div></div>${branchInfo.branches.length > 1 ? `<label class="branch-switch"><span>Branch</span><select id="branch-switch" aria-label="Switch branch">${branchInfo.branches.map(b => `<option value="${escape(b.id)}" ${b.id === branchInfo.current ? 'selected' : ''}>${escape(b.name)}${b.hq ? ' · HQ' : ''}</option>`).join('')}</select></label>` : ''}<div class="nav-label">WORKSPACE</div><nav>${[['schedule','calendar','Daily schedule'],['employees','people','People'],['locations','pin','Locations & shifts'],['history','history','Schedule history'],['reports','grid','Reports'],...(authState.user.sees_flags?[['board','clock','Live time clock']]:[]),...(['admin','scheduler'].includes(authState.user.role)?[['timecards','clock','Time cards']]:[]),...(authState.user.role==='admin'?[['setup','bolt','Get started'],['users','people','Team access'],['audit','shield','Audit log']]:[])].map(([key,i,label])=>`<button data-view="${key}" class="${view===key?'active':''}">${icon(i)}${label}${key==='employees'?`<span class="navcount">${state.employees.length}</span>`:''}</button>`).join('')}</nav><div class="sidebar-bottom"><div class="local-note"><strong>${icon('shield')}Your company, protected</strong>Access is limited to your company’s authorized team.</div><nav><button data-view="settings" class="${view==='settings'?'active':''}">${icon('settings')}Workspace settings</button></nav><div class="profile">${avatar(authState.user.name,3)}<div>${escape(authState.user.name)}<small>${escape(authState.user.role)}${authState.user.effective_level?' · '+escape(authState.user.effective_level):''} · Company edition</small></div></div></div></aside><main class="main"><header class="topbar"><div class="breadcrumbs">${icon('building')}<span>Workspace</span><span>/</span><span>${viewNames[view]}</span></div><div class="top-right"><span class="saved">${icon('check')}Changes saved</span>${button('Account','account','lock')}${button('Sign out','logout')}${button('Quick guide','guide','help')}</div></header><div class="main-content">${authState.trial_mode?'<div class="notice purple trial-banner"><strong>LOCAL TRIAL</strong> Any valid email is accepted. Mailbox ownership is not verified. Use sample data.</div>':''}${content}<footer class="page-footer"><span>${icon('shield')}Company access controlled · Changes saved</span><span>People. Places. A better day.</span></footer></div></main></div>`
}

function empty(title, copy, action = '', label = '') {
  return `<div class="empty"><div class="empty-icon">${icon('grid')}</div><h3>${title}</h3><p>${copy}</p>${action?button(label,action,'plus','class="primary"'):''}</div>`
}

function render() {
  if (authState.user && authState.user.role !== 'admin' && ['setup', 'users', 'audit'].includes(view)) view = 'schedule';
  const content = {
    schedule: renderSchedule,
    employees: renderPeople,
    locations: renderLocations,
    history: renderHistory,
    settings: renderSettings,
    setup: renderSetup,
    users: renderUsers,
    audit: renderAudit,
    revisions: renderRevisions,
    reports: renderReports,
    board: renderBoard,
    timecards: renderTimecards
  } [view]();
  $('#app').innerHTML = shell(content);
  applyRoleControls();
  document.title = `${viewNames[view]} · Rosterly`;
}

function coverageFacts() {
  const p = plan(), ss = shownSlots();
  const filled = ss.filter(x => assignments()[x.key]).length;
  const ids = new Set(shownShifts().map(x => x.id));
  const gaps = (p?.coverage?.gaps || []).filter(g => ids.has(g.shift));
  const open = ss.filter(x => !assignments()[x.key]);
  const zonePeople = new Set(ss.filter(x => x.zone && assignments()[x.key]).map(x => assignments()[x.key]));
  const covers = new Map([...zonePeople].map(id => [id, 0]));
  let last = new Map();
  (p?.coverage?.blocks || []).filter(x => x.kind === 'relief' && ids.has(x.shift)).sort((a, b) => minuteOf(a) - minuteOf(b)).forEach(x => {
    if (last.get(x.slot)?.employee === x.employee && endMinuteOf(last.get(x.slot)) === minuteOf(x)) { last.set(x.slot, x); return }
    last.set(x.slot, x);
    covers.set(x.employee, (covers.get(x.employee) || 0) + 1)
  });
  const counts = [...covers.values()];
  const starts = new Map();
  let together = 0;
  (p?.coverage?.breaks || []).filter(x => !cardLocation || cardLocation === 'all' || x.location === cardLocation).forEach(x => {
    const k = x.location + '|' + x.start_minute;
    if (starts.has(k)) together++;
    starts.set(k, 1)
  });
  return {p, ss, filled, gaps, open, counts, together, low: counts.length ? Math.min(...counts) : 0, high: counts.length ? Math.max(...counts) : 0}
}

function hoverList(items, emptyText) {
  return items.length ? `<div class="hover-detail" role="tooltip"><ul>${items.slice(0, 12).map(x => `<li>${escape(x)}</li>`).join('')}</ul>${items.length > 12 ? `<small>+ ${items.length - 12} more</small>` : ''}</div>` : (emptyText ? `<div class="hover-detail" role="tooltip"><p>${escape(emptyText)}</p></div>` : '')
}

function stats() {
  const f = coverageFacts();
  const generated = f.p?.generated;
  const gapText = f.gaps.map(g => `${locationName(g.location, true)} · ${g.zone || g.role} · ${clock12(g.start)}–${clock12(g.end)}`);
  const openText = f.open.map(x => `${locationName(x.location, true)} · ${x.role}${x.zone ? ' · ' + x.zone : ''} · ${shiftLabel(shiftKey(x)).split(' ')[0]}`);
  const tiles = [
    ['people', 'Positions filled', generated ? f.filled : '—', generated ? '/ ' + f.ss.length : '', f.open.length ? f.open.length + ' open · hover for details' : generated ? 'Every position has a person' : 'Generate to fill positions', f.open.length ? 'warn' : '', hoverList(openText)],
    ['shield', 'Zones covered', !generated ? '—' : f.gaps.length ? f.gaps.length : 'All', !generated ? '' : f.gaps.length ? ' gaps' : '', !generated ? 'Includes break cover' : f.gaps.length ? 'Uncovered times · hover for details' : 'Every zone held, breaks included', f.gaps.length ? 'warn' : '', hoverList(gapText)],
    ['sparkle', 'Break cover shared', generated && f.counts.length ? (f.low === f.high ? f.low : f.low + '–' + f.high) : '—', generated && f.counts.length ? ' each' : '', generated ? (f.high - f.low <= 2 ? 'Everyone covers about the same' : 'Some cover more than others') : 'Zones each person covers on breaks', f.high - f.low > 2 ? 'warn' : '', ''],
    ['clock', 'Breaks staggered', generated ? (f.together ? f.together : 'Yes') : '—', generated && f.together ? ' overlap' : '', generated ? (f.together ? 'Breaks starting at the same time' : 'No two breaks at a depot start together') : 'Break start times are spread out', f.together ? 'warn' : '', '']
  ];
  return `<div class="stats">${tiles.map(([i, label, num, den, foot, tone, hover]) => `<article class="stat ${hover ? 'has-hover' : ''}" ${hover ? 'tabindex="0"' : ''}><div class="stat-top">${label}${icon(i)}</div><div class="stat-number" style="${tone ? 'color:#bc975b' : ''}">${num}<small>${den}</small></div><div class="stat-foot">${foot}</div>${hover}</article>`).join('')}</div>`
}

function weekStrip() {
  const start = new Date(selectedDate + 'T12:00:00');
  start.setDate(start.getDate() - (start.getDay() + 6) % 7);
  const days = Array.from({length: 7}, (_, index) => {
    const day = new Date(start);
    day.setDate(start.getDate() + index);
    const value = localDate(day);
    const record = state.plans[value];
    const selected = value === selectedDate;
    const dotColor = record ? (record.status === 'approved' ? '#80ac94' : '#b29cdd') : '';
    return `<button type="button" class="day ${selected ? 'selected' : ''}" data-date="${value}" aria-label="Select ${shortDate(value)}" ${selected ? 'aria-current="date"' : ''}>
      <span>${DAYS[index]}</span><strong>${day.getDate()}</strong>
      <span class="dot" style="${dotColor ? 'background:' + dotColor : ''}"></span>
    </button>`;
  });
  return `<div class="week-strip">${days.join('')}</div>`;
}

function preferenceDescription(person) {
  return person.preference_rank ? ['','First-choice location','Second-choice location','Third-choice location'][person.preference_rank] || 'Ranked location preference' : 'Outside ranked preferences';
}
async function currentScheduleReview() {
  const review=await api('/api/schedule/review?date='+encodeURIComponent(selectedDate));
  if(review.version!==state.version)throw Error('The workspace changed. Refresh before reviewing or changing this schedule.');
  return review;
}
async function reviewScheduleModal() {
  const review=await currentScheduleReview();
  const cards=review.shifts.map(shift=>{
    const reasons=Object.entries(shift.exclusion_counts).map(([reason,count])=>`<li><span>${escape(reason)}</span><strong>${count}</strong></li>`).join('');
    const assigned=shift.assignments.map(person=>`<div class="fit-person"><strong>${escape(person.name)}</strong><span>${escape(preferenceDescription(person))}</span><small>${person.checks.map(escape).join(' · ')}</small></div>`).join('');
    const candidates=shift.candidates.map(person=>`<li>${escape(person.name)} · ${escape(preferenceDescription(person))}</li>`).join('');
    return `<article class="review-card"><div class="review-card-heading"><div><h3>${escape(shift.location)} · ${escape(shift.zone||'Depot-wide')}</h3><p>${escape(shift.role)} · ${shiftTime(shift)} · ${escape(shift.name)}</p><p>${escape(shift.task||'')}</p></div><span class="badge ${shift.open?'amber':'green'}">${shift.filled}/${shift.need} filled</span></div>${shift.open?`<div class="notice"><strong>${shift.open} open</strong><span>${escape(shift.gap_explanation)}</span></div>`:''}${assigned||'<p>No assignments for this shift.</p>'}<details><summary>Candidate and constraint details</summary><p>${shift.eligible} employee${shift.eligible===1?' meets':'s meet'} this shift’s requirements; ${shift.available} ${shift.available===1?'is':'are'} unassigned. Counts below may overlap.</p>${reasons?`<ul class="constraint-list">${reasons}</ul>`:''}${candidates?`<h4>Eligible unassigned candidates${shift.available>10?' · first 10':''}</h4><ul>${candidates}</ul>`:''}</details></article>`;
  }).join('');
  modal('Understand this schedule', shortDate(review.date)+' · '+(review.status==='approved'?'Approved snapshot':'Current draft'),
    `<div class="notice purple">${icon('help')}Check the required skill, full-shift availability, and location restrictions for each assignment. Preference rankings show how well the location fits each employee’s choices.</div><div class="review-cards">${cards}</div>`,
    '<button type="button" data-close>Close review</button>');
}
// 4.0 live call-outs: called out, running late, or left early during a shift.
const LIVE_KINDS = [['callout','Called out (not coming in)'],['late','Running late'],['left','Left early']];
function liveStatus(id) {
  const p = plan();
  if (!p || !id) return '';
  const notes = (p.unavailable || []).filter(u => u.employee === id).map(u => u.kind === 'late' ? 'Late, arriving ' + clock12(clockOf(u.end_minute)) : 'Left at ' + clock12(clockOf(u.start_minute)));
  return notes.join(' · ');
}
const clockOf = m => String(Math.floor(m % 1440 / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
const nowClock = () => { const d = new Date(); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); };
async function absenceModal() {
  if(viewApproved())throw Error('This shift is approved and locked. Reopen it before recording a call-out.');
  const review=await currentScheduleReview();
  const positions=review.shifts.filter(shift=>cardShift==='all'||shift.start+'-'+shift.end===cardShift).flatMap(shift=>shift.assignments.map(person=>({shift,person}))).filter(({shift})=>!shiftApproved(shift.start+'-'+shift.end));
  if(!positions.length)throw Error('There are no assigned employees in an open shift on this date.');
  modal('Call-out or late arrival', 'Record a live change for '+shortDate(review.date),
    `${selectField('absent_slot','Employee',positions.map(({shift,person})=>[person.slot,person.name+' · '+shift.location+' · '+(shift.zone||'Depot-wide')+' · '+shift.role]),positions[0].person.slot)}${selectField('kind','What happened',LIVE_KINDS,'callout')}${field('time','Time (arriving or leaving)',nowClock(),'time','Used for running late and left early.','')}<p class="help">Breaks and zone cover are re-planned for this shift right away, and the change is saved in the shift change log. No medical details are collected.</p>`,
    '<button type="button" data-close>Cancel</button><button type="submit" class="primary">Continue</button>',
    async form=>{
      const position=positions.find(({person})=>person.slot===form.get('absent_slot'));
      if(!position)throw Error('Choose an assigned employee.');
      const kind=form.get('kind')||'callout', time=form.get('time')||'';
      if(kind!=='callout'&&!/^\d{2}:\d{2}$/.test(time))throw Error('Enter the time.');
      if(kind==='late'){
        if(await act('absence',{date:review.date,slot:position.person.slot,employee:position.person.id,kind,time},position.person.name+' marked late. Zone cover re-planned until they arrive.'))closeModal();
        return;
      }
      replacementModal(review,position,kind,time);
    });
}
function replacementModal(review,{shift,person},kind='callout',time='') {
  const describe=c=>c.name+(c.stands_in?' · stands in ('+(c.title||'other role')+')':'')+' · '+preferenceDescription(c);
  const best=shift.candidates[0];
  const options=[['','Leave this position open'],...shift.candidates.map((c,i)=>[c.id,(i===0?'Best match: ':'')+describe(c)])];
  const details=shift.candidates.map((c,i)=>`<div class="fit-person"><strong>${i===0?'⭐ ':''}${escape(c.name)}</strong><span>${escape((c.stands_in?'Stands in from '+(c.title||'another role')+' · ':'')+preferenceDescription(c))}</span><small>${c.checks.map(escape).join(' · ')} · ${c.previous_approved_assignments} earlier approved assignments</small></div>`).join('');
  const what=kind==='left'?`${escape(person.name)} left early at ${clock12(time)}.`:`${escape(person.name)} called out for this shift.`;
  modal('Choose who covers', person.name+' · '+shortDate(review.date),
    `<div class="notice">${icon('alert')}<div><strong>${what}</strong><p>${escape(shift.location)} · ${escape(shift.zone||'Depot-wide')} · ${escape(shift.role)} · ${shiftTime(shift)}. Other assignments stay in place. No notification is sent.</p></div></div>${selectField('replacement','Cover',options,best?best.id:'')}<div class="replacement-options">${details||'<p>Nobody free can take this position. Save with the position open; zone cover is re-planned from people already on shift.</p>'}</div><p class="help">Ranked by: people who hold the skill first, then stand-ins, then location preference and fewer earlier assignments. ${shift.available>10?'Showing the first 10 of '+shift.available+' candidates. ':''}</p>`,
    '<button type="button" data-close>Cancel</button><button type="submit" class="primary">Save and re-plan</button>',
    async form=>{
      if(state.version!==review.version)throw Error('The workspace changed. Record the change again.');
      if(await act('absence',{date:review.date,slot:person.slot,employee:person.id,replacement:form.get('replacement')||null,kind,time},kind==='left'?'Early departure saved. Cover re-planned.':'Call-out saved. Cover re-planned.'))closeModal();
    });
}

const depotTaskDefaults={L1:'Coordinate site operations and monitor assigned charging/RO area','L2 FDS':'Inspect minor vehicle issues and prepare vehicles for deployment','L2 VO':'Drive and validate vehicles before autonomous deployment','Tech Runner':'Move vehicles and support technical depot operations','Vehicle Cleaner':'Clean vehicles for customer service and provide roving support'};
function taskDefaultsModal(){
  const roles=[...new Set([...Object.keys(depotTaskDefaults),...Object.keys(state.task_defaults||{}),...state.shifts.map(s=>s.role)])];
  modal('Default tasks by role','Company-wide defaults for new schedules; approved snapshots are retained.',
    `<p>Set the work expected from each role. A staffing requirement can override its default task.</p><div class="field">Automatically distribute depot totals into zones on future imports<div class="check-group">${roles.map(role=>`<label class="check-pill"><input type="checkbox" name="zone_roles" value="${escape(role)}" ${(state.zone_roles||['L1','L2 FDS']).includes(role)?'checked':''}>${escape(role)}</label>`).join('')}</div><small>Used when role totals have no explicit zone rows. Round-robin proposals are shown in the import preview. Existing requirements stay unchanged.</small></div>${roles.map((role,i)=>field('task_'+i,escape(role),state.task_defaults?.[role]||depotTaskDefaults[role]||('Perform assigned '+role+' duties'),'text','','required maxlength="500"')).join('')}`,
    '<button type="button" data-close>Cancel</button><button type="submit" class="primary">Save task defaults</button>',
    async form=>{if(await act('task_defaults',{tasks:Object.fromEntries(roles.map((role,i)=>[role,form.get('task_'+i)])),zone_roles:form.getAll('zone_roles')},'Task defaults saved. Generate a new draft to apply them.'))closeModal();});
}
function depotCoverageModal(mode='all',person=''){
  const coverage=plan()?.coverage;if(!coverage)throw Error('Generate a schedule to plan zone and break coverage.');
  const names=Object.fromEntries(activePeople().map(e=>[e.id,e.name]));
  let rows=[...coverage.blocks.map(b=>({...b,activity:b.kind})),...coverage.gaps.map(b=>({...b,activity:'UNFILLED'})),...coverage.breaks.map(b=>({...b,activity:'Break'}))].sort((a,b)=>(a.start_minute??timeWindow(a)[0])-(b.start_minute??timeWindow(b)[0])||String(a.location).localeCompare(String(b.location)));
  if(mode==='relief')rows=rows.filter(row=>row.activity==='relief'||row.activity==='Break');
  if(mode==='gaps')rows=rows.filter(row=>row.activity==='UNFILLED');
  if(mode==='breaks')rows=rows.filter(row=>row.activity==='Break');
  if(person)rows=rows.filter(row=>row.employee===person);
  modal('Zones, tasks and break coverage',shortDate(selectedDate)+' · '+(plan().status==='approved'?'Approved snapshot':'Draft for manager review'),
    `<div class="notice ${coverage.gaps.length?'':'green'}">${icon(coverage.gaps.length?'alert':'check')}<div><strong>${coverage.gaps.length?coverage.gaps.length+' uncovered position/time windows':'All time periods covered'}</strong><p>${coverage.automatic?'Qualified staff retain their own zone and cover one nearby zone during a break. Relief stays within the same depot.':'Relief stays within one depot. Each person covers one position at a time.'}</p></div></div><div class="coverage-filters">${selectField('coverage_view','Show',[['all','All work assignments'],['relief','Breaks and relief'],['breaks','Breaks only'],['gaps','Unfilled coverage']],mode)}${selectField('coverage_person','Employee',[['','All employees'],...Object.entries(names)],person)}</div><div class="table-scroll coverage-table ${mode==='breaks'?'breaks-only':''}"><table><thead><tr><th>Time</th><th>Employee / activity</th><th>Depot / zone</th><th>Role / task</th></tr></thead><tbody>${rows.slice(0,250).map(b=>`<tr class="${b.activity==='UNFILLED'?'coverage-gap':''}"><td>${coverageTime(b)}</td><td><strong>${escape(names[b.employee]||'UNFILLED')}</strong><small>${escape(b.activity==='Break'?(b.label||'Break'):b.activity)}${b.concurrent?' · also covering own zone':''}${b.activity==='Break'&&b.relief?.length?' · covered by '+escape([...new Set(b.relief.map(r=>names[r.employee]||r.employee))].join(', ')):''}${b.relief_for?' · covering '+escape(names[b.relief_for]||'another employee'):''}</small></td><td>${escape(locationName(b.location,true))}<small>${escape(b.activity==='Break'?'Off duty':b.zone||'Depot-wide / roving')}</small></td><td>${escape(b.role||'')}<small>${escape(b.task||'Scheduled break')}</small></td></tr>`).join('')}</tbody></table></div><p class="help">${rows.length>250?'Showing the first 250 rows. Download the full CSV. ':''}${coverage.automatic?'Automatic breaks use the company’s three-shift policy. Explicit employee breaks take precedence. Concurrent relief is zone responsibility, not an extra physical worker.':'Break times follow the employee record.'} Review unfilled periods before approval.${(coverage.warnings||[]).length?'<ul>'+coverage.warnings.map(w=>'<li>'+escape(names[w.employee]||'Employee')+': '+escape(w.message)+'</li>').join('')+'</ul>':''}</p>`,
    '<button type="button" data-close>Close</button><button type="button" data-action="coverage-export">Download coverage CSV</button>');
  $('[name="coverage_view"]').onchange=event=>depotCoverageModal(event.target.value,person);
  $('[name="coverage_person"]').onchange=event=>depotCoverageModal(mode,event.target.value);
}

function renderSchedule() {
  const p = plan(),
    ss = shownSlots(),
    filled = ss.filter(s => assignments()[s.key]).length,
    shownIds = new Set(shownShifts().map(s => s.id)),
    gapCount = (p?.coverage?.gaps || []).filter(g => shownIds.has(g.shift)).length,
    missing = ss.length - filled,
    approved = viewApproved(),
    dayApproved = p?.status === 'approved';
  scheduleAutoApproveRefresh();
  return heading('PLAN WITH CONFIDENCE', 'Good people. In the right places.',
      'Bring your team, locations, and daily operations together.', button('Review schedule','review-schedule','help',!p?.generated?'disabled':'') + button('Export', 'export', 'download', !
        p ? 'disabled' : '') + button('Generate schedule', 'generate', 'sparkle',
        `class="primary" ${approved?'disabled':''}`)) +
    (state.sample ?
      `<div class="sample-banner"><span class="banner-icon">${icon('sparkle')}</span><div><strong>A little inspiration, already in place.</strong><p>Explore with ${state.employees.length} sample employees and ${state.locations.length} locations. Everything is yours to change.</p></div>${button('Set up my company','start-setup')}</div>` :
      '') + stats() +
    `<div class="schedule-layout${boardMode==='cards'?' cards-layout':''}"><div><div class="toolbar"><div class="actions"><div class="date-control">${button('','previous-day','left','aria-label="Previous day"')}<input id="schedule-date" type="date" value="${selectedDate}" aria-label="Schedule date">${button('','next-day','chevron','aria-label="Next day"')}</div></div><div class="segmented">${button('Employee cards','cards-mode','','class="'+(boardMode==='cards'?'selected':'')+'"')}${button('Board','board-mode','','class="'+(boardMode==='board'?'selected':'')+'"')}${button('List','list-mode','','class="'+(boardMode==='list'?'selected':'')+'"')}</div></div>${weekStrip()}${shiftPicker()}

<div class="board-header"><div><h2>Your daily allocation</h2><span>${shortDate(selectedDate)} · ${ss.length} positions${cardShift==='all'?'':' · '+escape(shiftLabel(cardShift))}${cardLocation==='all'?'':' · '+escape(locationName(cardLocation,true))}</span></div><div class="actions">${button('Call-out / late','record-absence','people',approved||!p?.generated?'disabled':'')}${button('Change staffing for this day','daily-needs','settings',dayApproved?'disabled':'')}${approved?button(cardShift==='all'?'Reopen':'Reopen shift','reopen','edit'):button(cardShift==='all'?'Approve':'Approve shift','approve','check',!p||!p.generated?'disabled':'')}</div></div>${renderShiftStatus()}
${!p?`<div class="notice purple">${icon('sparkle')}Press Generate schedule, choose the shift and upload that shift’s employee file. Positions come from Locations & shifts.</div>`:!p.generated?`<div class="notice purple">${icon('settings')}Staffing for this day was changed. Press Generate schedule to fill it.</div>`:missing||gapCount?`<div class="notice">${icon('alert')}<div><strong>${missing?missing+' open position'+(missing===1?'':'s'):''}${missing&&gapCount?' and ':''}${gapCount?gapCount+' uncovered break period'+(gapCount===1?'':'s'):''}.</strong> Hover the tiles above for details, or press Edit on a card to choose someone.</div></div>`:`<div class="notice green">${icon('check')}Fully covered: every zone, every break and every required role. ${approved?'This schedule is approved and locked.':'Approve when ready. Each shift approves itself when it ends.'}</div>`}
<div class="schedule-print">${escape(state.company)} · ${shortDate(selectedDate)} · ${approved?'Approved':'Draft'}</div>${!activeShifts().length?`<div class="panel">${empty('Let’s give your team a place to start.','Add a location and its staffing requirements to build your first schedule.','add-location','Add a location')}</div>`:boardMode==='cards'?renderEmployeeCards():boardMode==='board'?`<div class="board">${shownShifts().map(renderShift).join('')}</div>`:renderScheduleList()}
</div><aside class="right-column">${renderInsights()}${renderCompliance()}${renderShiftLog()}${renderUnassigned()}<div class="tips">${icon('bulb')}<h3>Coverage first, then fairness.</h3><p>Every zone and break is covered first. Break cover is then shared equally, and break start times are spread out so no two breaks at a depot start together.</p></div></aside></div>`
}

function renderShift(s) {
  const l = activeLocations().find(l => l.id === s.location) || {
    name: 'Removed location',
    area: '',
    color: '#888'
  };
  const rows = slots().filter(x => x.id === s.id),
    n = rows.filter(x => assignments()[x.key]).length,
    locked = slotLocked(s);
  return `<article class="location-card" style="--accent:${escape(l.color)}"><div class="location-card-head"><span class="location-pin">${icon('pin')}</span><div><h3>${escape(l.name)}${s.zone?' · '+escape(s.zone):' · Depot-wide'}</h3><p>${escape(l.area)}</p></div><span class="badge ${n===s.need?'green':'amber'}">${n}/${s.need} staffed</span></div><div class="shift-line"><strong>${escape(s.name)} · ${shiftTime(s)}</strong><span>${escape(s.role)}</span></div>${s.task?`<p class="shift-task">${escape(s.task)}</p>`:''}${rows.map((slot,i)=>{const e=employeeFor(slot.key);return `<div class="employee-slot ${e?'':'empty-slot'}">${e?avatar(e.name,activePeople().indexOf(e)):'<span class="avatar">+</span>'}<div><strong>${e?escape(e.name):'Open position'}</strong><small>${e?escape(e.title):plan()?.generated?'Review available candidates':'Generate to assign'}</small></div>${e?.prefs[0]===s.location?`<span class="match-icon" title="First-choice location">${icon('check')}</span>`:''}${!locked&&plan()?.generated?`<button data-assign="${escape(slot.key)}" aria-label="${e?'Change':'Fill'} ${escape(l.name)} ${escape(s.zone||'Depot-wide')} ${escape(s.role)} position ${i+1}">${icon(e?'edit':'plus')}</button>`:''}</div>`}).join('')||'<div class="empty" style="padding:20px">No people requested for this shift.</div>'}<div class="shift-footer"><span>${n===s.need?'Coverage complete':`${s.need-n} position${s.need-n===1?'':'s'} remaining`}</span><span class="bar"><i style="width:${s.need?n/s.need*100:100}%"></i></span></div></article>`
}

function renderScheduleList() {
  const q = cardSearch.trim().toLowerCase();
  return `<div class="panel table-scroll"><table class="view-table"><thead><tr><th>Employee</th><th>Location / shift</th><th>Hours</th><th>Fit</th><th></th></tr></thead><tbody>${shownSlots().filter(s => !q || (employeeFor(s.key)?.name || 'open position').toLowerCase().includes(q) || String(s.zone || '').toLowerCase().includes(q)).map(s=>{let e=employeeFor(s.key);return `<tr><td>${e?`<div class="person-cell">${avatar(e.name)}<strong>${escape(e.name)}</strong></div>`:'<span class="badge amber">Open position</span>'}</td><td>${escape(locationName(s.location,true))}<small>${escape(s.name)} · ${escape(s.role)} · ${escape(s.zone||'Depot-wide')}</small><small>${escape(s.task||'')}</small></td><td>${shiftTime(s)}</td><td>${e?`<span class="badge ${e.prefs[0]===s.location?'green':''}">${e.prefs[0]===s.location?'First choice':e.prefs.includes(s.location)?'Preferred':'Eligible'}</span>`:'—'}</td><td>${!slotLocked(s)&&plan()?.generated?`<button data-assign="${escape(s.key)}">Edit</button>`:''}</td></tr>`}).join('')}</tbody></table></div>`
}

// ---- Employee schedule cards, grouped by location -------------------------
// One card per employee at a location: zone, shift, break schedule, who covers
// their zone while they are on break, and whose zone they cover in return.
let cardLocation = 'all', cardSearch = '';
const naturalCompare = (a, b) => String(a).localeCompare(String(b), undefined, {numeric: true, sensitivity: 'base'});
const minuteOf = row => row.start_minute ?? timeWindow(row)[0];
const endMinuteOf = row => row.end_minute ?? timeWindow(row)[1];
const touches = (a, b) => minuteOf(a) < endMinuteOf(b) && minuteOf(b) < endMinuteOf(a);

function scheduleLocations() {
  const used = new Set(shownShifts().filter(s => s.need).map(s => s.location));
  return activeLocations().filter(l => used.has(l.id)).sort((a, b) => naturalCompare(a.name, b.name));
}

function employeeCardData(locationId) {
  const p = plan(), coverage = p?.coverage || {blocks: [], gaps: [], breaks: []};
  const people = new Map(activePeople().map(e => [e.id, e]));
  const nameOf = id => people.get(id)?.name || 'Unknown employee';
  const breaksBy = new Map(), reliefBy = new Map(), gapsBy = new Map();
  for (const b of coverage.breaks || []) {
    if (!breaksBy.has(b.employee)) breaksBy.set(b.employee, []);
    breaksBy.get(b.employee).push(b);
  }
  for (const b of coverage.blocks || []) {
    if (b.kind !== 'relief' || b.location !== locationId) continue;
    if (!reliefBy.has(b.employee)) reliefBy.set(b.employee, []);
    reliefBy.get(b.employee).push(b);
  }
  for (const g of coverage.gaps || []) {
    if (g.location !== locationId) continue;
    if (!gapsBy.has(g.slot)) gapsBy.set(g.slot, []);
    gapsBy.get(g.slot).push(g);
  }
  const cards = [], seen = new Set();
  const homeZone = new Map();
  for (const slot of slots()) if (assignments()[slot.key]) homeZone.set(assignments()[slot.key], slot.zone || 'Depot-wide');
  const local = slots().filter(s => s.location === locationId);
  for (const slot of local) {
    const id = assignments()[slot.key];
    if (!id) {
      cards.push({open: true, slot, zone: slot.zone || slot.role || 'Depot-wide', gaps: gapsBy.get(slot.key) || []});
      continue;
    }
    seen.add(id);
    cards.push({id, slot, person: people.get(id), zone: slot.zone || slot.role || 'Depot-wide', standby: false});
  }
  // Standby employees who only relieve others at this location.
  for (const [id, rows] of reliefBy) {
    if (seen.has(id)) continue;
    seen.add(id);
    const first = rows[0];
    cards.push({id, slot: {start: first.start, end: rows[rows.length-1].end, end_day: rows[rows.length-1].end_day, role: people.get(id)?.title || first.role, name: 'Standby', zone: ''}, person: people.get(id), zone: 'Standby / relief', standby: true});
  }
  for (const card of cards) {
    if (card.open) continue;
    const own = (breaksBy.get(card.id) || []).slice().sort((a, b) => minuteOf(a) - minuteOf(b));
    const slotGaps = gapsBy.get(card.slot.key) || [];
    card.breaks = own.map(b => {
      const coverers = [];
      const keyed = new Set();
      for (const r of b.relief || []) {
        const k = r.employee + '|' + r.zone;
        if (keyed.has(k)) continue;
        keyed.add(k);
        coverers.push({name: nameOf(r.employee), zone: homeZone.get(r.employee) || 'Standby', time: coverageTime(r), partial: r.start !== b.start || r.end !== b.end});
      }
      return {label: b.label || 'Break', start: b.start, end: b.end, time: coverageTime(b), paid: b.paid, coverers, uncovered: slotGaps.filter(g => touches(g, b)).map(coverageTime)};
    });
    card.covering = (reliefBy.get(card.id) || []).slice().sort((a, b) => minuteOf(a) - minuteOf(b)).map(r => {
      const theirs = (breaksBy.get(r.relief_for) || []).find(b => touches(b, r));
      return {who: nameOf(r.relief_for), zone: r.zone || 'Depot-wide / roving', start: r.start, end: r.end, time: coverageTime(r), reason: theirs ? (theirs.label || 'Break') : 'Absence', concurrent: r.concurrent};
    });
    card.uncovered = slotGaps.filter(g => !own.some(b => touches(g, b))).map(coverageTime);
  }
  const q = cardSearch.trim().toLowerCase();
  return cards
    .filter(c => cardShift === 'all' || c.slot.start + '-' + c.slot.end === cardShift)
    .filter(c => !q || (c.person?.name || 'open position').toLowerCase().includes(q) || c.zone.toLowerCase().includes(q))
    .sort((a, b) => (minuteOf(a.slot) - minuteOf(b.slot)) || (a.open - b.open) || (a.standby - b.standby) || naturalCompare(a.zone, b.zone) || naturalCompare(a.person?.name || '', b.person?.name || ''));
}

const clock12 = value => {
  const [h, m] = String(value).split(':').map(Number);
  return (h % 12 || 12) + ':' + String(m).padStart(2, '0') + (h < 12 ? 'am' : 'pm');
};
const range12 = row => clock12(row.start) + ' - ' + clock12(row.end);

// Fixed salary / package: no break schedule. L4-L6 by default; any employee can be marked.
const isSalaried = e => typeof e?.salaried === 'boolean' ? e.salaried : ['L4', 'L5', 'L6'].includes(String(e?.level || '').toUpperCase());

// Compact card: name, zone, break start times, then the zones and times covered.
function renderEmployeeCard(card) {
  const s = card.slot;
  if (card.open) {
    return `<article class="emp-card open-card"><h3>Open position</h3><p class="emp-zone">${escape(card.zone)}</p><p class="emp-shift">${escape(s.role)} · ${clock12(s.start)} - ${clock12(s.end)}</p><p class="emp-gap">Not assigned</p></article>`;
  }
  const e = card.person || {name: 'Unknown employee'};
  const breaks = card.breaks.length
    ? `<h4>Breaks:</h4><ul>${card.breaks.map(b => `<li${b.uncovered.length ? ' class="emp-gap" title="Zone uncovered during this break"' : ''}><span>${escape(b.label)}</span><b>${clock12(b.start)}</b></li>`).join('')}</ul>`
    : `<p class="emp-muted">${isSalaried(e) ? 'Fixed salary · no break schedule' : plan()?.coverage ? 'No breaks' : 'Generate to plan breaks'}</p>`;
  const zones = new Map();
  for (const c of card.covering) {
    if (!zones.has(c.zone)) zones.set(c.zone, []);
    zones.get(c.zone).push(c);
  }
  const covers = [...zones].map(([zone, rows]) => `<h4>Covers ${escape(zone)}:</h4><ul class="emp-times">${rows.map(c => `<li title="For ${escape(c.who)}'s ${escape(c.reason)}">${range12(c)}</li>`).join('')}</ul>`).join('');
  const gap = card.uncovered.length ? `<p class="emp-gap">Zone uncovered: ${card.uncovered.length}</p>` : '';
  const live = liveStatus(card.id);
  return `<article class="emp-card${card.standby ? ' standby-card' : ''}${live ? ' live-card' : ''}"><h3>${authState.user?.role === 'viewer' ? escape(e.name) : `<button type="button" class="emp-name" data-work="${escape(card.id)}" title="Give work or move">${escape(e.name)}</button>`}</h3>${plan()?.missions?.[card.id] ? `<p class="emp-mission" title="${escape(plan().missions[card.id])}">✎ Work note</p>` : ''}<p class="emp-zone">${escape(card.zone)}</p>${live ? `<p class="emp-live">${escape(live)}</p>` : ''}${breaks}${covers}${gap}</article>`;
}

function renderLocationCards(location) {
  const cards = employeeCardData(location.id);
  const staffed = cards.filter(c => !c.open).length, open = cards.length - staffed;
  const breaks = cards.reduce((n, c) => n + (c.breaks?.length || 0), 0);
  const gaps = cards.reduce((n, c) => n + (c.uncovered?.length || 0) + (c.breaks || []).reduce((m, b) => m + b.uncovered.length, 0), 0);
  const zones = [...new Set(cards.filter(c => c.slot.zone).map(c => c.zone))].sort(naturalCompare);
  return `<section class="location-section" style="--accent:${escape(location.color || '#7661d4')}"><div class="location-section-head"><div><h2>${icon('pin')}${escape(location.name)}</h2><p>${staffed} employee${staffed === 1 ? '' : 's'} · ${zones.length} zone${zones.length === 1 ? '' : 's'} · ${breaks} breaks${open ? ' · ' + open + ' open' : ''}</p></div><span class="badge ${gaps || open ? 'amber' : 'green'}">${gaps || open ? (gaps + open) + ' need attention' : 'Fully covered'}</span></div>${cards.length ? `<div class="emp-grid">${cards.map(renderEmployeeCard).join('')}</div>` : '<p class="help">No employees match this search.</p>'}</section>`;
}

function shiftLabel(key) {
  const name = Object.keys(SHIFT_KEYS).find(k => SHIFT_KEYS[k] === key);
  const [a, b] = key.split('-');
  return (name ? name + ' ' : '') + clock12(a) + ' - ' + clock12(b);
}

// Per-shift approval (3.9): each shift is approved and locked on its own.
const shiftRecord = key => plan()?.shift_status?.[key];
const shiftApproved = key => plan()?.status === 'approved' || shiftRecord(key)?.status === 'approved';
const slotLocked = s => shiftApproved(shiftKey(s));
const planShiftKeys = () => [...new Set((plan()?.shifts || []).filter(s => s.need).map(shiftKey))]
  .sort((a, b) => minuteOf({start: a.split('-')[0], end: a.split('-')[1]}) - minuteOf({start: b.split('-')[0], end: b.split('-')[1]}));
const viewApproved = () => cardShift === 'all' ? plan()?.status === 'approved' : shiftApproved(cardShift);
const timeOf = iso => new Date(iso).toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'}).replace(' ', '').toLowerCase();
const whenOf = iso => {
  const d = new Date(iso);
  return d.toLocaleDateString([], {month: 'short', day: 'numeric'}) + ', ' + timeOf(iso);
};
function shiftEndsAt(key, day = selectedDate) {
  const [a, b] = key.split('-');
  const end = new Date(day + 'T' + b + ':00');
  if (b <= a) end.setDate(end.getDate() + 1);
  return end;
}
function shiftStatusText(key) {
  const r = shiftRecord(key), p = plan();
  if (r?.status === 'approved') return (r.automatic ? 'Approved automatically' : 'Approved by ' + r.by) + ' · ' + whenOf(r.approved_at);
  if (p?.status === 'approved') return 'Approved · ' + (p.approved_at ? whenOf(p.approved_at) : '');
  const made = p?.generated_shifts ? p.generated_shifts.includes(key) : p?.generated;
  if (!made) return 'Not generated';
  return 'Not approved yet · approves itself at ' + timeOf(shiftEndsAt(key).toISOString());
}
function renderShiftStatus() {
  const p = plan();
  if (!p?.shifts?.length) return '';
  const keys = planShiftKeys().filter(k => cardShift === 'all' || k === cardShift);
  return `<div class="shift-status">${keys.map(k => `<span class="badge ${shiftApproved(k) ? 'green' : 'purple'}">${icon(shiftApproved(k) ? 'lock' : 'edit')}<strong>${escape(shiftLabel(k).split(' ')[0])}</strong>&nbsp;${escape(shiftStatusText(k))}</span>`).join('')}</div>`;
}
function describePlace(x) {
  return x ? escape(x.location) + (x.zone ? ' ' + escape(x.zone) : '') + ' (' + escape(x.role) + ')' : '';
}
function describeChange(c) {
  const who = `<strong>${escape(c.name || '')}</strong>`;
  if (c.kind === 'moved') return `${who} moved from ${describePlace(c.source)} to ${describePlace(c.target)}`;
  if (c.kind === 'assigned') return `${who} assigned to ${describePlace(c.target)}${c.note ? ' · ' + escape(c.note) : ''}`;
  if (c.kind === 'removed') return `${who} taken off ${describePlace(c.source)}${c.note ? ' · ' + escape(c.note) : ''}`;
  if (c.kind === 'late' || c.kind === 'left') return `${who} ${escape(c.note || '')} · ${describePlace(c.source)}`;
  return `<strong>${escape(c.shift ? shiftLabel(c.shift).split(' ')[0] : 'Whole day')}</strong> ${escape(c.note || c.kind)}`;
}
function renderShiftLog() {
  const p = plan();
  const all = (p?.changes || []).filter(c => cardShift === 'all' || !c.shift || c.shift === cardShift).slice().reverse();
  if (!p) return '';
  return `<div class="panel shift-log"><div class="panel-heading"><h2>Shift change log</h2><span class="badge">${all.length}</span></div>${all.length ? `<ol>${all.slice(0, 200).map(c => `<li><time>${escape(whenOf(c.at))}</time><span>${describeChange(c)}</span><small>by ${escape(c.by || 'Manager')}</small></li>`).join('')}</ol>` : '<div class="settings-body"><p>Moves, assignments, absences and approvals made during the shift are saved here.</p></div>'}</div>`;
}
// 4.0 break and hours checks (California defaults, editable in settings).
const LABOR_FIELDS = [
  ['first_meal_by_hours','First meal starts before hour',5],['meal_minutes','Meal length (minutes)',30],
  ['second_meal_after_hours','Second meal when work is over (hours)',10],['rest_minutes','Rest length (minutes)',10],
  ['daily_overtime_hours','Daily overtime after (hours)',8],['daily_double_time_hours','Double time after (hours)',12],
  ['weekly_overtime_hours','Weekly overtime after (hours)',40],['max_consecutive_days','Flag work after this many days in a row',6],
  ['min_rest_between_shifts_hours','Minimum hours off between shifts',8]];
const complianceIssues = () => (plan()?.compliance || []).filter(i => cardShift === 'all' || !i.shift || i.shift === cardShift);
function renderCompliance() {
  const p = plan();
  if (!p?.generated) return '';
  const all = complianceIssues();
  const bad = all.filter(i => i.severity === 'violation').length, warn = all.filter(i => i.severity === 'warning').length;
  const tone = bad ? 'amber' : warn ? 'purple' : 'green';
  const rows = all.slice().sort((a, b) => ({violation: 0, warning: 1, info: 2}[a.severity] - {violation: 0, warning: 1, info: 2}[b.severity])).slice(0, 100);
  return `<div class="panel compliance"><div class="panel-heading"><h2>Breaks & hours check</h2><span class="badge ${tone}">${bad ? bad + ' to fix' : warn ? warn + ' to review' : 'All clear'}</span></div>${rows.length ? `<ul>${rows.map(i => `<li class="sev-${escape(i.severity)}"><strong>${escape(i.name)}</strong><span>${escape(i.message)}</span></li>`).join('')}</ul>` : '<div class="settings-body"><p>Meals, rests, overtime, seventh day and time off between shifts all pass for this view.</p></div>'}<p class="help compliance-note">Planning check using ${escape(state.labor_rules ? 'your company rules' : 'California defaults')}. Not legal advice; actual breaks must be provided and recorded.</p></div>`;
}
let autoApproveTimer = null;
function scheduleAutoApproveRefresh() {
  clearTimeout(autoApproveTimer);
  const p = plan();
  if (!p || p.status === 'approved') return;
  const now = Date.now();
  const ends = planShiftKeys().filter(k => !shiftApproved(k)).map(k => shiftEndsAt(k).getTime()).filter(t => t > now);
  if (!ends.length) return;
  const wait = Math.min(...ends) - now + 5000;
  if (wait > 2 ** 31 - 1) return;
  autoApproveTimer = setTimeout(async () => { try { await load(); render(); } catch (_) {} }, wait);
  autoApproveTimer?.unref?.();
}

function shiftPicker() {
  const keys = [...new Set(activeShifts().filter(s => s.need).map(shiftKey))]
    .sort((a, b) => minuteOf({start: a.split('-')[0], end: a.split('-')[1]}) - minuteOf({start: b.split('-')[0], end: b.split('-')[1]}));
  if (cardShift !== 'all' && !keys.includes(cardShift)) cardShift = 'all';
  const places = activeLocations().filter(l => activeShifts().some(s => s.location === l.id && s.need)).sort((a, b) => naturalCompare(a.name, b.name));
  if (cardLocation !== 'all' && !places.some(l => l.id === cardLocation)) cardLocation = 'all';
  return `<div class="filter-bar"><label class="field">Location<select id="card-location"><option value="all">All locations (${places.length})</option>${places.map(l => `<option value="${escape(l.id)}" ${l.id === cardLocation ? 'selected' : ''}>${escape(l.name)}</option>`).join('')}</select></label><label class="field">Shift<select id="card-shift" aria-label="Shift"><option value="all">All shifts</option>${keys.map(k => `<option value="${escape(k)}" ${k === cardShift ? 'selected' : ''}>${escape(shiftLabel(k))}</option>`).join('')}</select></label><label class="field grow">Find an employee<input id="card-search" type="search" value="${escape(cardSearch)}" placeholder="Name or zone"></label>${boardMode === 'cards' ? button('Print cards', 'print-cards', 'print') : ''}</div>`;
}

function renderEmployeeCards() {
  const shown = scheduleLocations();
  if (!shown.length) return '';
  return `${shown.map(renderLocationCards).join('')}`;
}

function renderInsights() {
  const f = coverageFacts();
  if (!f.p?.generated) return `<div class="panel"><div class="panel-heading"><h2>Schedule health</h2>${icon('shield')}</div><div class="insight"><p>Generate the schedule to check that every zone and every break is covered.</p></div></div>`;
  const zoneSlots = f.ss.filter(x => x.zone), held = zoneSlots.filter(x => assignments()[x.key]).length;
  const percent = f.ss.length ? Math.round((f.filled / f.ss.length) * (f.gaps.length ? 0.9 : 1) * 100) : 100;
  const ok = (good, yes, no) => `<div class="${good ? '' : 'rule-bad'}">${icon(good ? 'check' : 'alert')}${good ? yes : no}</div>`;
  const roles = {};
  f.open.forEach(x => roles[x.role] = (roles[x.role] || 0) + 1);
  return `<div class="panel"><div class="panel-heading"><h2>Schedule health</h2>${icon('shield')}</div><div class="insight"><div class="insight-top"><div class="ring" style="--percent:${percent}%"><span>${percent}%</span></div><div><strong>${percent === 100 ? 'Fully covered' : 'Needs attention'}</strong><p>Zones, breaks and required work</p></div></div><div class="rule-list">${ok(held === zoneSlots.length, `All ${zoneSlots.length} zones have a person`, `${zoneSlots.length - held} zone${zoneSlots.length - held === 1 ? '' : 's'} without a person`)}${ok(!f.gaps.length, 'Every break is covered', `${f.gaps.length} break period${f.gaps.length === 1 ? '' : 's'} not covered`)}${ok(!f.open.length, 'All required roles filled', 'Missing: ' + Object.entries(roles).map(([r, n]) => n + ' ' + r).join(', '))}${ok(f.high - f.low <= 2, 'Break cover shared equally', `Cover duty ranges ${f.low}–${f.high} per person`)}</div></div></div>`
}

function renderUnassigned() {
  let used = new Set([...Object.values(assignments()),...(plan()?.coverage?.blocks||[]).map(b=>b.employee)]),
    people = activePeople().filter(e => !used.has(e.id));
  return `<div class="panel"><div class="panel-heading"><div><h2>On the sidelines <span class="badge">${people.length}</span></h2><p>People without primary or relief work</p></div></div>${people.slice(0,6).map((e,i)=>`<div class="available-person">${avatar(e.name,i)}<div><strong>${escape(e.name)}</strong><small>${escape(e.title)}</small></div><span class="badge ${activeShifts().some(s=>eligible(e,s))?'green':''}">${activeShifts().some(s=>eligible(e,s))?'Available':'Off / restricted'}</span></div>`).join('')||'<div class="insight"><p>Everyone has a place today.</p></div>'}${people.length>6?`<div class="insight"><p>+ ${people.length-6} others in People</p></div>`:''}</div>`
}

let roleFilter = '', peopleStatus = null, peopleTimer = null, peopleShow = 'all';
const STATUS_TEXT = {working: ['Working now', 'green'], on_break: ['On break', 'amber'], upcoming: ['Starts later today', 'purple'], done: ['Done for today', 'slate'], not_in: ['Not clocked in', 'red'], no_show: ['Did not clock in', 'red'], off: ['Off today', 'grey'], vacation: ['On vacation', 'blue'], not_scheduled: ['No schedule yet', 'grey']};
const AWAY_TEXT = {Vacation: 'On vacation', Sick: 'On sick leave', Personal: 'Personal time off', Other: 'Time off'};
const PEOPLE_TILES = [['now', 'Working now', 'green', ['working', 'on_break']], ['upcoming', 'Starting later today', 'purple', ['upcoming']], ['done', 'Done for today', 'slate', ['done']], ['off', 'Off today', 'grey', ['off']], ['away', 'On vacation or leave', 'blue', ['vacation']], ['attention', 'Needs attention', 'red', ['not_in', 'no_show']], ['unplanned', 'Shift not scheduled yet', 'grey', ['not_scheduled']]];
const hoursText = m => Math.floor(m / 60) + 'h ' + String(Math.round(m % 60)).padStart(2, '0') + 'm';
const awayOf = (id, day = localDate()) => (state.time_off || []).find(t => t.employee === id && t.start <= day && day <= t.end);
const untilText = d => new Date(d + 'T12:00:00').toLocaleDateString(undefined, {month: 'short', day: 'numeric'});

function personToday(e) {
  const r = peopleStatus?.people?.[e.id];
  const away = r?.away || awayOf(e.id);
  if (away && (!r || r.status === 'vacation' || !['working', 'on_break', 'done'].includes(r.status))) return {status: 'vacation', label: AWAY_TEXT[away.kind] || 'On vacation', detail: away.start === away.end ? 'Today only' : 'Back after ' + untilText(away.end), away};
  if (!r) return {status: 'not_scheduled', label: STATUS_TEXT.not_scheduled[0], detail: ''};
  const where = r.location && r.location !== '—' ? r.location + (r.zone ? ' · ' + r.zone : '') : '';
  const from = (r.planned || '').split(' - ')[0];
  const detail = {
    working: [where, r.worked_minutes ? hoursText(r.worked_minutes) + ' so far' : ''].filter(Boolean).join(' · '),
    on_break: where,
    upcoming: (from ? 'Starts ' + from : '') + (where ? ' at ' + where : ''),
    done: hoursText(r.worked_minutes) + ' worked' + (where ? ' · ' + where : ''),
    not_in: 'Shift ' + (r.planned || '').replace(' - ', '–') + (where ? ' · ' + where : ''),
    no_show: 'Shift ' + (r.planned || '').replace(' - ', '–') + (where ? ' · ' + where : ''),
    off: 'Not on today’s schedule',
    not_scheduled: 'Their shift isn’t scheduled for today yet'
  }[r.status] || '';
  return {status: r.status, label: STATUS_TEXT[r.status]?.[0] || r.status, detail}
}

function nextShiftOf(id) {
  const today = localDate();
  for (const day of Object.keys(state.plans).filter(d => d > today).sort()) {
    const p = state.plans[day];
    const key = Object.entries(p.assignments || {}).find(([, who]) => who === id)?.[0];
    if (!key) continue;
    const shift = (p.shifts || []).find(x => x.id === key.split(':')[0]);
    if (shift) return `${shortDate(day)} · ${clock12(shift.start)}`;
  }
  return ''
}

async function loadPeopleStatus() {
  try { peopleStatus = await api('/api/people/status') } catch (_) { peopleStatus = null }
  try { appAccounts = new Set((await api('/api/people/accounts')).joined) } catch (_) { appAccounts = null }
  clearInterval(peopleTimer);
  peopleTimer = setInterval(async () => {
    if (view !== 'employees' || document.hidden) return;
    try { peopleStatus = await api('/api/people/status'); if (!$('dialog[open]') && document.activeElement?.id !== 'people-search') render() } catch (_) {}
  }, 60000)
}

function renderPeople() {
  const roles = [...new Set(state.employees.map(e => e.title).filter(Boolean))].sort(naturalCompare);
  if (roleFilter && !roles.includes(roleFilter)) roleFilter = '';
  const everyone = state.employees.map(e => [e, personToday(e)]);
  const tile = PEOPLE_TILES.find(t => t[0] === peopleShow);
  const people = everyone.filter(([e, t]) => (e.name + ' ' + e.title + ' ' + (e.external_id || '') + ' ' + e.skills.join(' ')).toLowerCase()
    .includes(search.toLowerCase()) && (!roleFilter || e.title === roleFilter) && (!tile || tile[3].includes(t.status)));
  const counts = Object.fromEntries(PEOPLE_TILES.map(([k, , , st]) => [k, everyone.filter(([, t]) => st.includes(t.status)).length]));
  const onBreak = everyone.filter(([, t]) => t.status === 'on_break').length;
  const pill = t => `<span class="status-pill ${STATUS_TEXT[t.status]?.[1] || 'grey'}"><i></i>${escape(t.label)}</span>${t.detail ? `<small>${escape(t.detail)}</small>` : ''}`;
  return heading('EVERYONE IN YOUR COMPANY', 'Your people, today.',
      'People is your permanent company record: every employee, every shift, every position. Uploading a shift’s file never removes anyone. It only changes who works that day.', button('Upload CSV', 'import',
      'upload') + button('Add employee', 'add-employee', 'plus', 'class="primary"')) +
    `<div class="people-tiles">${PEOPLE_TILES.filter(([k]) => k !== 'unplanned' || counts[k] || peopleShow === k).map(([k, label, tone]) => `<button class="people-tile ${tone} ${peopleShow === k ? 'selected' : ''}" data-people-show="${k}" aria-pressed="${peopleShow === k}"><span class="tile-dot"></span><strong>${counts[k]}</strong><span>${label}</span>${k === 'now' && onBreak ? `<small>${onBreak} on break</small>` : ''}</button>`).join('')}</div>
    <div class="panel"><div class="table-filters"><div class="searchbox">${icon('search')}<input id="people-search" placeholder="Search name or Company ID…" aria-label="Search people" value="${escape(search)}"></div><div class="actions">${tile ? `<button data-people-show="all">${icon('close')}${escape(tile[1])}</button>` : ''}<select id="role-filter" aria-label="Filter by role"><option value="">All roles</option>${roles.map(r=>`<option value="${escape(r)}" ${roleFilter===r?'selected':''}>${escape(r)}</option>`).join('')}</select><span class="badge">${people.length} of ${state.employees.length}</span></div></div><div class="table-scroll"><table class="people-table"><thead><tr><th>Employee</th><th>Role</th><th>Today</th><th>Next shift</th><th>Usual hours</th><th>Phone app</th><th></th></tr></thead><tbody>${people.map(([e, t], i)=>`<tr class="row-${t.status}"><td><div class="person-cell">${avatar(e.name,i)}<div><strong>${escape(e.name)}</strong><small>${e.external_id?'ID '+escape(e.external_id):'No Company ID'}${e.active?'':' · Inactive'}</small></div></div></td><td>${escape(e.title||e.skills.join(', '))}${e.level?`<small>${escape(e.level)}</small>`:''}</td><td>${pill(t)}</td><td>${escape(nextShiftOf(e.id))||'<span class="muted">Not scheduled yet</span>'}</td><td>${clock12(e.start)}–${clock12(e.end)}<small>${e.days.length===7?'Every day':e.days.join(' · ')}</small></td><td>${appCell(e)}</td><td><button data-edit-employee="${e.id}" aria-label="Edit ${escape(e.name)}">${icon('edit')}</button></td></tr>`).join('')}</tbody></table></div>${!people.length?empty(state.employees.length?'Nobody here right now.':'Your team starts here.',state.employees.length?'Try another tile, search or role.':'Add an employee or upload your list from a CSV file.','add-employee','Add employee'):''}<div class="shift-footer"><span>${state.employees.length} employees in your company · uploads add and update, never remove</span><span>Live status refreshes every minute</span></div></div>`
}

function locationStaffing(l) {
  if (l.staffing) return l.staffing;
  const shifts = {};
  state.shifts.filter(s => s.location === l.id).forEach(s => {
    const name = Object.keys(SHIFT_KEYS).find(k => SHIFT_KEYS[k] === shiftKey(s));
    const role = STAFF_ROLES.find(r => r[3] === s.role || (s.role === 'L2' && r[0] === 'l2'));
    if (!name || !role) return;
    shifts[name] = shifts[name] || Object.fromEntries(STAFF_ROLES.map(r => [r[0], 0]));
    shifts[name][role[0]] += s.need
  });
  const types = DEPOT_TYPES.filter(t => String(l.depot_type || '').toLowerCase().includes(t.toLowerCase()));
  return {types: types.length ? types : ['RO'], shifts}
}

function renderLocations() {
  return heading('YOUR PLACES, YOUR WAY', 'Locations and shifts.',
      'Enter each location once: its depot type, zones, shifts and how many people each shift needs. It stays saved until you change it.', button(
        'Add location', 'add-location', 'plus', 'class="primary"')) +
    `<div class="location-grid">${state.locations.map(l=>{const st=locationStaffing(l);const shifts=Object.keys(SHIFT_KEYS).filter(n=>st.shifts?.[n]).map(n=>[n,st.shifts[n]]);return `<article class="location-detail" style="--accent:${escape(l.color)}"><span class="location-pin">${icon('pin')}</span><h2>${escape(l.name)}</h2><p>${escape(l.address||l.area)||'No address yet'}</p><p>${escape((st.types||[]).join(' + ')||l.depot_type||'Depot')} · ${(l.zones||[]).length} zones${l.lat!=null?' · clock-in area set':' · <span class="warn-text">no clock-in area</span>'}</p>${shifts.map(([name,c])=>`<div class="detail-row"><span>${escape(name)} <small>${SHIFT_HOURS[name]||''}</small></span><strong>${Object.values(c).reduce((n,v)=>n+v,0)} people</strong></div><p class="staff-counts">${STAFF_ROLES.filter(r=>c[r[0]]).map(r=>`<span class="badge">${r[1]} ${c[r[0]]}</span>`).join(' ')}</p>`).join('')||'<p class="help">No shifts yet.</p>'}<div class="actions"><button data-edit-location="${l.id}">${icon('edit')}Edit location</button><button data-add-shift="${l.id}">${icon('plus')}Add shift</button></div></article>`}).join('')}</div>${!state.locations.length?`<div class="panel">${empty('Your first location is a fresh start.','Add a location with its zones, shifts and staffing.','add-location','Add location')}</div>`:''}`
}

let historyPeriod = 'month', historyAnchor = '';
const PLAN_STATUS = p => {
  if (!p) return ['', 'No schedule'];
  if (p.status === 'approved') return ['green', 'Approved'];
  const total = new Set((p.shifts || []).filter(x => x.need).map(shiftKey)).size;
  const done = Object.values(p.shift_status || {}).filter(r => r.status === 'approved').length;
  if (done) return ['amber', `Partly approved (${done} of ${total} shifts)`];
  return p.generated ? ['purple', 'Not approved yet'] : ['', 'Not generated'];
};

function historyRange() {
  const at = new Date((historyAnchor || selectedDate) + 'T12:00:00');
  let from = new Date(at), to = new Date(at);
  if (historyPeriod === 'week') { from.setDate(at.getDate() - (at.getDay() + 6) % 7); to = new Date(from); to.setDate(from.getDate() + 6) }
  if (historyPeriod === 'month') { from = new Date(at.getFullYear(), at.getMonth(), 1, 12); to = new Date(at.getFullYear(), at.getMonth() + 1, 0, 12) }
  if (historyPeriod === 'year') { from = new Date(at.getFullYear(), 0, 1, 12); to = new Date(at.getFullYear(), 11, 31, 12) }
  return [localDate(from), localDate(to), at]
}

function historyCalendar(at) {
  const first = new Date(at.getFullYear(), at.getMonth(), 1, 12);
  const lead = (first.getDay() + 6) % 7, days = new Date(at.getFullYear(), at.getMonth() + 1, 0).getDate();
  const cells = Array.from({length: lead}, () => '<span></span>').concat(Array.from({length: days}, (_, i) => {
    const d = localDate(new Date(at.getFullYear(), at.getMonth(), i + 1, 12));
    const [tone, label] = PLAN_STATUS(state.plans[d]);
    return `<button type="button" class="cal-day ${tone} ${d === localDate() ? 'today' : ''}" data-history="${d}" title="${escape(shortDate(d) + ': ' + label)}"><strong>${i + 1}</strong>${state.plans[d] ? `<i></i>` : ''}</button>`
  }));
  return `<div class="calendar"><div class="cal-head">${DAYS.map(d => `<span>${d}</span>`).join('')}</div><div class="cal-grid">${cells.join('')}</div><div class="cal-legend"><span class="green"><i></i>Approved</span><span class="amber"><i></i>Partly approved</span><span class="purple"><i></i>Not approved yet</span></div></div>`
}

function renderHistory() {
  const [from, to, at] = historyRange();
  const approvedCopies = new Map();
  (revisionsCache || []).forEach(r => { if (!approvedCopies.has(r.date)) approvedCopies.set(r.date, r.id) });
  const plans = Object.entries(state.plans).filter(([d]) => d >= from && d <= to).sort(([a], [b]) => b.localeCompare(a));
  const title = historyPeriod === 'day' ? shortDate(from) : historyPeriod === 'year' ? String(at.getFullYear()) : historyPeriod === 'month' ? at.toLocaleDateString(undefined, {month: 'long', year: 'numeric'}) : shortDate(from) + ' – ' + shortDate(to);
  const months = historyPeriod === 'year' ? Array.from({length: 12}, (_, m) => {
    const list = Object.entries(state.plans).filter(([d]) => d.startsWith(at.getFullYear() + '-' + String(m + 1).padStart(2, '0')));
    return `<button type="button" class="month-tile" data-history-month="${at.getFullYear()}-${String(m + 1).padStart(2, '0')}-01"><strong>${new Date(at.getFullYear(), m, 1).toLocaleDateString(undefined, {month: 'short'})}</strong><span>${list.length} day${list.length === 1 ? '' : 's'}</span><small>${list.filter(([, p]) => p.status === 'approved').length} approved</small></button>`
  }).join('') : '';
  return heading('A RECORD OF THE EVERYDAY', 'Schedule history.',
      'Pick a day, week, month or year. Open any day, or view the approved copy exactly as it was approved.') +
    `<div class="history-controls"><div class="segmented">${['day','week','month','year'].map(k => button(k[0].toUpperCase() + k.slice(1), 'history-' + k, '', `class="${historyPeriod === k ? 'selected' : ''}"`)).join('')}</div><div class="date-control">${button('', 'history-prev', 'left', 'aria-label="Earlier"')}<input id="history-date" type="date" value="${escape(localDate(at))}" aria-label="Pick a date">${button('', 'history-next', 'chevron', 'aria-label="Later"')}</div><h2>${escape(title)}</h2></div>${historyPeriod === 'month' ? historyCalendar(at) : ''}${months ? `<div class="month-grid">${months}</div>` : ''}<div class="panel"><div class="panel-heading"><h2>Days</h2><span class="badge">${plans.length} day${plans.length === 1 ? '' : 's'}</span></div><div class="table-scroll"><table><thead><tr><th>Date</th><th>Status</th><th>Positions filled</th><th>Approved</th><th></th></tr></thead><tbody>${plans.map(([d, p]) => { const [tone, label] = PLAN_STATUS(p); return `<tr><td><strong>${shortDate(d)}</strong><small>${d}</small></td><td><span class="badge ${tone}">${label}</span></td><td>${Object.keys(p.assignments).length} / ${p.shifts.reduce((n, x) => n + x.need, 0)}</td><td>${p.approved_at ? new Date(p.approved_at).toLocaleString() : Object.values(p.shift_status || {}).filter(r => r.approved_at).map(r => timeOf(r.approved_at)).join(', ') || '—'}</td><td><button data-history="${d}">Open schedule</button>${approvedCopies.has(d) ? ` <button data-revision="${approvedCopies.get(d)}">View approved copy</button>` : ''}</td></tr>` }).join('')}</tbody></table></div>${!plans.length ? empty('Nothing in this period.', 'Pick another date, or generate a schedule for this day.', 'go-schedule', 'Plan a day') : ''}</div>`
}

function renderSettings() {
  return heading('MAKE ROOM FOR YOUR BUSINESS', 'Your workspace. Your rules.',
      'Company configuration, protected backups, and auditable operations.') +
    `<div class="settings-grid"><div><div class="panel"><div class="panel-heading"><h2>Company details</h2>${icon('building')}</div><form id="company-form" class="settings-body"><label class="field">Company name<input name="company" maxlength="180" required value="${escape(state.company)}"></label>${field('timezone','Company timezone',state.timezone||'UTC','text','IANA name, for example America/Los_Angeles or Europe/London.','required')}<button class="primary" type="submit">Save company details</button></form></div><div class="panel"><div class="panel-heading"><h2>Breaks & hours rules</h2>${icon('clock')}</div><form id="labor-form" class="settings-body"><p>Used by the Breaks & hours check. Defaults follow California meal, rest and overtime rules.</p><div class="labor-grid">${LABOR_FIELDS.map(([k,label,d])=>field(k,label,String(state.labor_rules?.[k]??d),'number','','min="0" max="168" step="0.5" required')).join('')}</div><button class="primary" type="submit">Save rules</button></form></div><div class="panel"><div class="panel-heading"><h2>Workspace data</h2>${icon('shield')}</div><div class="settings-body"><p>Your company has an isolated workspace database. Administrators can download a restorable database backup. Approval revisions and audit records remain available after workspace changes.</p><div class="actions">${button('Download database backup','backup','download')}${button('New company workspace','new-company','plus')}</div><hr><h3>Demo workspace</h3><p>Replace the current workspace with fictional employees, locations, and shifts. Download a snapshot before replacing data.</p>${button('Load sample data','sample','grid')}</div></div></div><div><div class="panel"><div class="panel-heading"><h2>How assignments work</h2>${icon('sparkle')}</div><div class="settings-body"><div class="actions">${button('Configure role tasks','task-defaults','settings')}</div><div class="feature-list"><p><strong>1. Respect the essentials.</strong><br>Availability, time off, required skills, and restricted locations are enforced. Each employee can work one shift per day.</p><p><strong>2. Cover as many positions as possible.</strong><br>A matching algorithm maximizes total staffed positions across locations and shifts.</p><p><strong>3. Consider people’s preferences.</strong><br>Among schedules with the same coverage, ranked location preferences are optimized. Past approved workload provides a secondary tie-breaker.</p><p><strong>4. Keep the manager in control.</strong><br>Adjust individual assignments, review gaps, and approve. The application validates your changes before saving.</p></div><hr><p>Company limits: 5,000 employees, 500 imported locations, 5,000 shift templates, 5,000 daily positions. One primary shift per person per day, with timed relief within a single depot. Automatic breaks support the three standard shifts, including overnight. Payroll and automatic commute mapping are not included.</p></div></div><div class="panel"><div class="panel-heading"><h2>Recent activity</h2>${icon('history')}</div>${state.activity.slice(0,6).map(a=>`<div class="audit-item">${escape(a.message)}<small>${new Date(a.at).toLocaleString()}</small></div>`).join('')||'<div class="settings-body"><p>Your workspace activity will appear here.</p></div>'}</div></div></div>`
}

function renderSetup() {
  const named = !!state.company && state.company !== 'Your company' && !state.sample;
  const staffed = state.locations.filter(l => Object.keys(locationStaffing(l).shifts || {}).length).length;
  const checks = [named && !!state.timezone && state.timezone !== 'UTC', state.locations.length > 0 && staffed === state.locations.length, state.employees.length > 0];
  const tz = state.timezone && state.timezone !== 'UTC' ? state.timezone : (Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC');
  const step = (n, done, title, copy, body) => `<div class="setup-step ${done ? 'complete' : ''}"><span class="step-number">${done ? '✓' : n}</span><div class="setup-body"><h3>${title}</h3><p>${copy}</p>${body}</div></div>`;
  return `<div class="onboarding"><div class="welcome-hero"><div class="hero-orbit"></div><div class="eyebrow">YOUR COMPANY WORKSPACE</div><h1>Set up ${escape(named ? state.company : 'your company')}.</h1><p>${checks.filter(Boolean).length + (branchInfo.branches.length ? 1 : 0)} of 4 done. Everything here can be changed later.</p></div><div class="panel"><div class="settings-body">${state.sample ? `<div class="notice purple">${icon('sparkle')}You’re looking at sample data. Start your own company when you’re ready.</div><div class="actions" style="margin:0 0 20px">${button('Start my own company','new-company','plus','class="primary"')}</div>` : ''}
    ${step(1, checks[0], 'Company information', 'Your company’s name and the time zone your shifts run in.', `<form id="company-form" class="setup-form"><div class="form-grid"><label class="field">Company name<input name="company" maxlength="180" required value="${escape(named ? state.company : '')}"></label>${field('timezone','Time zone',tz,'text','For example America/Los_Angeles.','required')}</div><button class="primary" type="submit">Save company information</button></form>`)}
    ${step(2, branchInfo.branches.length > 0, 'Branches', 'Your city or regional offices, such as Los Angeles, San Francisco or Arizona. Each branch sees only its own depots, people and schedules. The headquarters branch sees every branch.', `<div class="branch-list">${branchInfo.branches.map(b => `<button type="button" class="branch" ${authState.user.role === 'admin' ? `data-edit-branch="${escape(b.id)}"` : 'disabled'}><strong>${escape(b.name)}${b.hq ? ' <span class="badge purple">Headquarters</span>' : ''}${b.id === branchInfo.current ? ' <span class="badge green">Viewing</span>' : ''}</strong><small>${escape(b.area || 'No city or region yet')}</small></button>`).join('') || '<p class="help">No branches yet. With one location only, you can skip this.</p>'}</div>${authState.user.role === 'admin' ? button('Add a branch', 'add-branch', 'plus', 'class="primary"') : ''}`)}
    ${step(3, checks[1], 'Depots' + (branchLabel() ? ' in ' + escape(branchLabel()) : ''), 'The working locations' + (branchLabel() ? ' of this branch' : '') + ': address, depot type, zones, shifts and the people each shift needs. Switch branch in the sidebar to set up another branch’s depots.', `<div class="branch-list">${state.locations.map(l => `<button type="button" class="branch" data-edit-location="${l.id}"><strong>${escape(l.name)}</strong><small>${escape(l.address || 'No address')} · ${(l.zones || []).length} zones · ${Object.keys(locationStaffing(l).shifts || {}).join(', ') || 'no shifts yet'}</small></button>`).join('')}</div>${button('Add a depot','add-location','plus','class="primary"')}`)}
    ${step(4, checks[2], 'Employees', 'Upload your employee CSV, or add people one by one. Each person needs their Company ID so they can sign up on their phone.', `<div class="actions">${button('Upload employee CSV','import','upload','class="primary"')}${button('Add employee','add-employee','plus')}</div>`)}
    ${authState.user.role === 'admin' ? step(5, false, 'Invite your team', 'Send staff the sign-up link from Team access, and add leads and managers there.', button('Open Team access','go-users','people')) : ''}
  </div></div></div>`
}

function modal(title, subtitle, body, footer = '', onSubmit = null) {
  const el = $('#modal');
  el.innerHTML =
    `<form id="modal-form"><div class="modal-head"><div><h2>${escape(title)}</h2><p>${escape(subtitle)}</p></div><button type="button" data-close aria-label="Close dialog">${icon('close')}</button></div><div class="modal-body"><div id="modal-error" role="alert"></div>${body}</div><div class="modal-footer">${footer||'<button type="button" data-close>Cancel</button><button type="submit" class="primary">Save changes</button>'}</div></form>`;
  if (!el.open) el.showModal();
  $('#modal-form').onsubmit = async event => {
    event.preventDefault();
    if (!onSubmit) return;
    const submit = $('[type="submit"]', el);
    if (submit) submit.disabled = true;
    try {
      await onSubmit(new FormData(event.target), event.target)
    } catch (error) {
      $('#modal-error').innerHTML = renderImportErrors(error);
      $('.modal-body', el).scrollTop = 0
    } finally {
      if (submit) submit.disabled = false
    }
  };
}

function closeModal() {
  $('#modal').close()
}

function field(name, label, value = '', type = 'text', help = '', attrs = '') {
  return `<label class="field">${label}<input name="${name}" type="${type}" value="${escape(value)}" ${attrs}>${help?`<small>${help}</small>`:''}</label>`
}

function selectField(name, label, options, value, help = '') {
  return `<label class="field">${label}<select name="${name}">${options.map(([v,l])=>`<option value="${escape(v)}" ${v===value?'selected':''}>${escape(l)}</option>`).join('')}</select>${help?`<small>${help}</small>`:''}</label>`
}
async function confirmAction(title, copy, confirmLabel, callback, danger = false) {
  modal(title, 'Please review before continuing.', `<div class="confirm-copy">${copy}</div>`,
    `<button type="button" data-close>Cancel</button><button type="submit" class="${danger?'danger':'primary'}">${confirmLabel}</button>`,
    async () => {
      if (await callback()) closeModal()
    })
}

function appCell(e) {
  if (!e.external_id) return '<span class="muted">Needs a Company ID</span>';
  if (appAccounts && appAccounts.has(String(e.external_id).toLowerCase())) return '<span class="status-pill green"><i></i>Signed up</span>';
  const canSend = ['admin', 'scheduler'].includes(authState.user?.role);
  if (!e.email) return canSend ? `<button type="button" class="invite-btn needs-email" data-edit-employee="${escape(e.id)}" title="Add their company email so they can sign up">${icon('alert')}Add email to invite</button>` : '<span class="muted">No email yet</span>';
  const sent = state.invites?.[e.id];
  if (sent) {
    const when = new Date(sent.at).toLocaleDateString([], {month: 'short', day: 'numeric'});
    return `<div class="invite-state"><span class="status-pill purple"><i></i>Invitation sent</span><small>${escape(when)}${canSend ? ` · <button type="button" class="link-btn" data-send-invite="${escape(e.id)}">Resend</button>` : ''}</small></div>`;
  }
  return canSend ? `<button type="button" class="invite-btn" data-send-invite="${escape(e.id)}">${icon('mail')}Invite</button>` : '<span class="muted">Not invited yet</span>';
}

function sendInviteModal(id) {
  const e = state.employees.find(x => x.id === id);
  if (!e) return;
  const again = !!state.invites?.[e.id];
  modal(`${again ? 'Resend' : 'Send'} welcome invite to ${e.name}`, 'They get a welcome message with their personal sign-up link.',
    `<div class="invite-to"><div><span>Email</span><strong>${escape(e.email)}</strong></div><div><span>Text</span><strong>${e.work_phone ? escape(e.work_phone) : 'No work phone on People'}</strong>${e.work_phone ? '<small>Sent too when your company has text messages set up.</small>' : ''}</div></div>
     <div class="invite-preview"><div class="invite-subject">Welcome to the ${escape(state.company || 'company')} team</div><p>Hi ${escape(e.name.split(/\s+/)[0])}, welcome to the ${escape(state.company || 'company')} team! Create your Rosterly account to see your upcoming assignments, breaks and who you work with.</p><p class="invite-link-line">${icon('download')}Personal sign-up link · ${escape(state.company || 'Company')} ID ${escape(e.external_id)}</p></div>
     <p class="help">They must sign up with ${escape(e.email)}. Once they do, this row changes to Signed up.</p>`,
    `<button type="button" class="ghost" data-invite="${escape(e.id)}">Copy link instead</button><button type="button" data-close>Cancel</button><button type="submit" class="primary">${icon('mail')}${again ? 'Resend invite' : 'Send invite'}</button>`,
    async () => {
      const r = await api('/api/people/invite', {id: e.id});
      state.invites = r.invites;
      state.version = r.version;
      if (r.trial) {
        modal('Invite ready (local trial)', 'The local trial never sends email or texts. In your company workspace this goes out automatically.',
          `<div class="invite-preview"><div class="invite-subject">${escape(r.message.subject)}</div><pre class="invite-body">${escape(r.message.body)}</pre></div>`,
          `<button type="button" id="invite-copy-message">${icon('file')}Copy message</button><button type="button" class="primary" data-close>Done</button>`);
        $('#invite-copy-message').onclick = async () => { try { await navigator.clipboard.writeText(r.message.body); toast('Message copied.') } catch (_) { toast('Select the message and copy it.') } };
      } else {
        closeModal();
        toast(`Invitation sent to ${r.sent_to.email}${r.sent_to.text ? ' and ' + r.sent_to.text : ''}.`);
      }
      render();
    });
}

function inviteLink(e) {
  return (authState.public_origin || location.origin) + '/#join=' + encodeURIComponent(authState.user.company_id || '') + '&id=' + encodeURIComponent(e.external_id || '');
}

function inviteModal(id) {
  const e = state.employees.find(x => x.id === id);
  if (!e) return;
  const link = inviteLink(e), first = e.name.split(/\s+/)[0];
  const message = `Hi ${first}, ${state.company || 'your company'} uses Rosterly for schedules and clock-in. Create your account here: ${link}`;
  const sms = e.work_phone ? `sms:${encodeURIComponent(e.work_phone.replace(/[^\d+]/g, ''))}?&body=${encodeURIComponent(message)}` : '';
  const mail = e.email ? `mailto:${encodeURIComponent(e.email)}?subject=${encodeURIComponent('Join ' + (state.company || 'your team') + ' on Rosterly')}&body=${encodeURIComponent(message)}` : '';
  modal('Invite ' + e.name, 'Their personal link opens the Rosterly sign-up with their Company ID already filled in.',
    `<div class="invite-box"><label class="field">Personal invite link<input id="invite-link" readonly value="${escape(link)}"></label>
     <div class="invite-actions"><button type="button" class="primary" id="invite-copy">${icon('file')}Copy link</button>${sms ? `<a class="button-link" href="${escape(sms)}">${icon('people')}Send text</a>` : ''}${mail ? `<a class="button-link" href="${escape(mail)}">${icon('file')}Send email</a>` : ''}</div>
     ${!sms && !mail ? '<p class="help">Add a work phone or email to this employee to send the invite from here. You can also copy the link into any message.</p>' : '<p class="help">Text and email open on this computer or phone, from your own account.</p>'}
     <p class="help">Company ID: <b>${escape(e.external_id)}</b>. Only people on your People list can join.</p></div>`,
    '<button type="button" data-close>Done</button>');
  $('#invite-copy').onclick = async () => {
    try { await navigator.clipboard.writeText(link); toast('Invite link copied.') } catch (_) { $('#invite-link').select(); toast('Select the link and copy it.') }
  };
}

let factorLoaded = false;
// L5 and L6 are onboarded only by seniors: the admin or a senior manager (L6) at HQ or in the branch.
const isSenior = () => authState.user.role === 'admin' || (authState.user.role === 'scheduler' && authState.user.effective_level === 'L6');
function editEmployee(id) {
  if (isSenior() && authState.user.employee_ref && !factorLoaded) {
    factorLoaded = true;
    return loadFactor().catch(() => {}).then(() => editEmployee(id));
  }
  const old = state.employees.find(e => e.id === id);
  let e = old || {
    name: '',
    title: 'Team member',
    skills: ['Team member'],
    days: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'],
    start: '06:00',
    end: '15:00',
    prefs: [],
    blocked: [],
    off: [],
    active: true
  };
  const options = [
    ['', 'No preference'], ...state.locations.map(l => [l.id, l.name])
  ];
  modal(old ? 'Edit employee' : 'Meet your next team member',
    old ? 'Changes clear draft schedules.' : 'Who they are, their role, and when and where they work.',
    `<div class="card-kicker">WHO THEY ARE</div><div class="form-grid">${field('name','Full name',e.name,'text','','required maxlength="180"')}${old?.external_id ? `<label class="field">${escape(state.company || 'Company')} ID<input value="${escape(old.external_id)}" readonly><small>Set from the employee list. It can’t be changed here.</small></label>` : field('external_id', `${escape(state.company || 'Company')} ID`, '', 'text', 'Their employee ID. Needed to join the phone app.', 'maxlength="80" autocomplete="off"')}</div><div class="form-grid">${field('email','Company email',e.email||'','email','They sign up with this exact email. The welcome invite goes here.','maxlength="254" autocomplete="off"')}${field('work_phone','Work phone',e.work_phone||'','tel','For the invite text, leaders’ Call button and admin codes.','maxlength="25" autocomplete="off"')}</div>${!old && branchInfo.branches.length ? `<div class="form-grid">${selectField('branch', 'Branch', branchInfo.branches.map(b => [b.id, b.name + (b.hq ? ' (HQ)' : '')]), branchInfo.current || '', branchInfo.branches.length > 1 ? 'Where they were hired. They’ll see this branch’s depots and leaders.' : 'You can add people to your own branch.')}</div>` : old && branchInfo.branches.length ? `<p class="help branch-note">${icon('building')}Branch: <strong>${escape(branchLabel())}</strong></p>` : ''}<div class="card-kicker">ROLE &amp; HOURS</div><div class="form-grid">${field('title','Job title',e.title,'text','','required maxlength="180"')}</div>${field('skills','Skills / roles',e.skills.join('; '),'text','Separate multiple skills with semicolons. Match required shift skills exactly.','required')}${selectField('level','Level',[['','Automatic from role (L1 or L2)'],['L1','L1'],['L2','L2'],['L3','L3'],['L4','L4 · lead'],...(isSenior() || ['L5','L6'].includes(e.level) ? [['L5','L5 · supervisor'],['L6','L6 · manager']] : [])],e.level||'', isSenior() ? 'This decides their access when they sign up: L1 to L3 get the phone app, L4 to L6 get lead or manager access straight away.' : 'L1 to L3 get the phone app when they sign up. L4 asks for manager access and the admin approves it. L5 and L6 are added by the admin or a senior manager (L6).')}<label class="check-pill"><input type="checkbox" name="salaried" data-salaried ${isSalaried(e) ? 'checked' : ''}>Fixed salary / package: no break schedule</label><p class="help" style="margin:6px 0 10px">On by default for L4 to L6. No breaks are planned or checked for them, and they don't get break reminders.</p>${onboardFields(old)}<div class="field">Working days<div class="check-group">${DAYS.map(d=>`<label class="check-pill"><input type="checkbox" name="days" value="${d}" ${e.days.includes(d)?'checked':''}>${d}</label>`).join('')}</div></div><div class="form-grid">${selectField('shift_pick','Shift',[...Object.entries(SHIFT_PICK).map(([k, [a, b]]) => [k, `${k} · ${SHIFT_HOURS[k]}`]), ['custom','Custom hours']], shiftOf(e))}</div><div class="form-grid" data-custom-hours ${shiftOf(e) === 'custom' ? '' : 'hidden'}>${field('start','Starts',e.start,'time','','required')}${field('end','Ends',e.end,'time','','required')}</div><div class="card-kicker">LOCATION PREFERENCES</div><div class="form-grid">${selectField('pref1','First choice',options,e.prefs[0]||'')}${selectField('pref2','Second choice',options,e.prefs[1]||'')}${selectField('pref3','Third choice',options,e.prefs[2]||'')}</div><div class="field">Restricted locations<div class="check-group">${state.locations.map(l=>`<label class="check-pill"><input type="checkbox" name="blocked" value="${l.id}" ${e.blocked.includes(l.id)?'checked':''}>${escape(l.name)}</label>`).join('')||'<p>Add locations to set restrictions.</p>'}</div></div><label class="check-pill"><input type="checkbox" name="active" ${e.active?'checked':''}>Active employee</label>`,
    `${old?'<button type="button" class="danger" data-delete-kind="employees" data-delete-id="'+old.id+'">Remove employee</button>':''}<button type="button" data-close>Cancel</button><button type="submit" class="primary">Save employee</button>`,
    async form => {
      const data = {
        id: old?.id,
        name: form.get('name'),
        title: form.get('title'),
        skills: form.get('skills').split(';').map(x => x.trim()).filter(Boolean),
        days: form.getAll('days'),
        start: SHIFT_PICK[form.get('shift_pick')]?.[0] || form.get('start'),
        end: SHIFT_PICK[form.get('shift_pick')]?.[1] || form.get('end'),
        prefs: [form.get('pref1'), form.get('pref2'), form.get('pref3')].filter(Boolean),
        blocked: form.getAll('blocked'),
        // Not on the onboarding form: kept as they are (time off now has its own requests).
        breaks: old?.breaks || [],
        off: old?.off || [],
        active: form.has('active'),
        level: form.get('level') || '',
        // Only stored when it differs from the level's default (L4-L6 salaried).
        salaried: form.has('salaried') === ['L4', 'L5', 'L6'].includes(form.get('level') || '') ? null : form.has('salaried'),
        work_phone: form.get('work_phone') || '',
        email: form.get('email') || '',
        ...(form.get('external_id') ? {external_id: form.get('external_id').trim()} : {})
      };
      const onboard = $('[data-onboard-confirm]');
      const confirm = onboard && !onboard.hidden ? confirmData(form) : {};
      if (isSenior()) data.all_branches = form.has('all_branches') && !$('[data-onboard-all]')?.hidden;
      if (new Set(data.prefs).size !== data.prefs.length) throw Error(
        'Choose a different location for each preference.');
      if (!old && branchInfo.branches.length) {
        const branch = form.get('branch') || branchInfo.current;
        const result = await api('/api/people/add', {branch, employee: data, ...confirm});
        closeModal();
        if (branch === branchInfo.current) { await load(); render(); toast(`${data.name} added. Draft schedules refreshed.`) }
        else toast(`${data.name} added to the ${result.branch} branch. Switch to that branch to see them.`);
        return;
      }
      if (await act('employee', {...data, ...confirm}, 'Employee saved. Draft schedules refreshed.')) closeModal()
    });
  $$('#modal-form [data-custom-hours] input').forEach(i => i.disabled = $('#modal-form [data-custom-hours]').hidden);
  onboardSync(old)
}

// Access is decided when someone is added (admin only): the level gives L1-L3 the phone app and
// L4-L6 manager access on sign-up; a headquarters leader can be marked to oversee every branch.
function onboardFields(old) {
  if (!isSenior()) return '';
  const many = branchInfo.branches.length > 1 && (authState.user.role === 'admin' || branchInfo.all_branches);
  return `${many ? `<div data-onboard-all hidden><label class="check-pill all-branches-pill"><input name="all_branches" type="checkbox" ${old?.all_branches ? 'checked' : ''}>Oversees operations for all branches</label><p class="help" style="margin:6px 0 10px">For headquarters leaders only. When they sign up they get the Branch picker and can open every branch. Leave it off and they only see the branch they were hired at.</p></div>` : ''}<div data-onboard-access class="help onboard-note" hidden></div><div data-onboard-confirm hidden>${confirmFields()}</div>`;
}
function onboardSync(old) {
  const form = $('#modal-form');
  if (!form || !isSenior()) return;
  const level = form.elements.level?.value || '';
  const manager = ['L4', 'L5', 'L6'].includes(level);
  const branchId = form.elements.branch ? form.elements.branch.value : branchInfo.current;
  const hq = !branchInfo.branches.length || !!branchInfo.branches.find(b => b.id === branchId)?.hq;
  const allBox = $('[data-onboard-all]', form);
  if (allBox) allBox.hidden = !(manager && hq);
  const every = !!(allBox && !allBox.hidden && form.elements.all_branches?.checked);
  const branchName = branchInfo.branches.find(b => b.id === branchId)?.name;
  const note = $('[data-onboard-access]', form);
  note.hidden = false;
  note.innerHTML = `${icon('shield')}<span><strong>Access when they sign up:</strong> ${manager ? `${level} lead or manager access, ${every ? 'all branches (Branch picker)' : branchName ? 'the ' + escape(branchName) + ' branch only' : 'this workspace'}.` : `the phone app${branchName ? ' at the ' + escape(branchName) + ' branch' : ''}.`}</span>`;
  const need = manager && (!old || old.level !== level || !old.access_ok || !!old.all_branches !== every);
  const box = $('[data-onboard-confirm]', form);
  box.hidden = !need;
  $$('input', box).forEach(i => i.disabled = !need);
  $$('button', box).forEach(b => b.disabled = !need);
}

function staffingTable(form) {
  const types = $$('[name="type"]:checked', form).map(x => x.value);
  const shifts = $$('[name="shift"]:checked', form).map(x => x.value);
  const zones = Number($('[name="zone_count"]', form).value || 0);
  const box = $('#staffing-table', form);
  const keep = {};
  $$('input[data-count]', box).forEach(i => keep[i.dataset.count] = i.value);
  const shown = STAFF_ROLES.filter(r => (r[0] !== 'tr' || types.includes('Tech')) && (r[0] !== 'vo' || types.includes('Validation')));
  if (!shifts.length) { box.innerHTML = '<p class="help">Tick at least one shift to enter how many people it needs.</p>'; return }
  const base = box._staffing || {};
  box.innerHTML = `<table class="staffing-table"><thead><tr><th>Role</th>${shifts.map(s=>`<th>${s}<small>${SHIFT_HOURS[s]}</small></th>`).join('')}</tr></thead><tbody>${shown.map(r=>`<tr><td><strong>${r[1]}</strong><small>${r[2]}</small></td>${shifts.map(s=>{const k=s+'_'+r[0];const first=Object.values(base)[0]||{};const v=keep[k]??base[s]?.[r[0]]??(first[r[0]]??0);return `<td><input type="number" min="0" max="200" data-count="${k}" value="${escape(v)}" aria-label="${r[1]} ${s}"></td>`}).join('')}</tr>`).join('')}</tbody><tfoot><tr><td>Zones covered (L1 + L2)</td>${shifts.map(s=>{return `<td data-zone-check="${s}"></td>`}).join('')}</tr></tfoot></table><p class="help">Each zone is held by one L1 or one L2, so L1 + L2 must equal the number of zones (${zones}). VO only at Validation depots, Tech Runner only at Tech depots.</p>`;
  zoneCheck(form)
}

function zoneCheck(form) {
  const zones = Number($('[name="zone_count"]', form).value || 0);
  $$('[data-zone-check]', form).forEach(td => {
    const s = td.dataset.zoneCheck;
    const n = Number($(`[data-count="${s}_l1"]`, form)?.value || 0) + Number($(`[data-count="${s}_l2"]`, form)?.value || 0);
    td.innerHTML = n === zones ? `<span class="badge green">${n} of ${zones} ✓</span>` : `<span class="badge red">${n} of ${zones}</span>`
  })
}

function branchModal(id) {
  const old = branchInfo.branches.find(b => b.id === id);
  modal(old ? 'Edit branch' : 'Add a branch', 'A branch is a city or regional office. Its depots are the working locations in that area.',
    `${field('name', 'Branch name', old?.name || '', 'text', '', 'required maxlength="80" placeholder="For example Los Angeles"')}${field('area', 'City, state or region (optional)', old?.area || '', 'text', '', 'maxlength="120" placeholder="For example Los Angeles, CA"')}${branchInfo.branches.length ? `<label class="check-pill"><input type="checkbox" name="hq" ${old?.hq ? 'checked disabled' : ''}>Headquarters: people here see every branch</label>` : '<p class="help">Your first branch is the headquarters. It keeps everything already in this workspace.</p>'}`,
    `${old ? '<button type="button" class="danger" data-branch-remove="' + escape(old.id) + '">Remove branch</button>' : ''}<button type="button" data-close>Cancel</button><button type="submit" class="primary">Save branch</button>`,
    async form => {
      await api('/api/branches', {action: 'save', id: old?.id, name: form.get('name'), area: form.get('area'), hq: form.get('hq') === 'on'});
      await load(); closeModal(); render(); toast('Branch saved.');
    });
}

function editLocation(id, focusShifts = false) {
  const old = state.locations.find(l => l.id === id),
    l = old || {name: '', area: '', color: '#6475d7', zones: []};
  const st = old ? locationStaffing(old) : {types: ['RO'], shifts: {}};
  modal(old ? 'Edit location' : 'Add a location',
    'Saved until you change it. The daily upload only needs the employee file.',
    `${field('name','Location name',l.name,'text','','required maxlength="180"')}<div class="field address-field"><label for="address-input">Address</label><input id="address-input" name="address" autocomplete="off" maxlength="300" value="${escape(l.address||'')}" placeholder="Start typing the street address"><div id="address-suggestions" class="suggestions" role="listbox"></div><small>Pick a suggestion to also set the clock-in area on the map. Suggestions come from OpenStreetMap.</small></div><fieldset class="choice-group"><legend>Depot type <small>(choose one or more)</small></legend>${DEPOT_TYPES.map(t=>`<label class="chip-check"><input type="checkbox" name="type" value="${t}" ${(st.types||[]).includes(t)?'checked':''}>${t}</label>`).join('')}</fieldset>${field('zone_count','Number of zones',(l.zones||[]).length,'number','','required min="0" max="50"')}<fieldset class="choice-group" id="shift-choices"><legend>Shifts <small>(choose one or more)</small></legend>${Object.keys(SHIFT_KEYS).map(s=>`<label class="chip-check"><input type="checkbox" name="shift" value="${s}" ${st.shifts?.[s]?'checked':''}>${s} <small>${SHIFT_HOURS[s]}</small></label>`).join('')}</fieldset><div class="card-kicker">PEOPLE NEEDED ON EACH SHIFT</div><div id="staffing-table"></div><details class="more-options"><summary>Clock-in area, zone names and colour</summary><p class="help">Staff can clock in and out only inside this circle, using their work phone’s location.</p><div class="form-grid">${field('lat','Latitude',l.lat??'','number','','step="any" min="-90" max="90"')}${field('lon','Longitude',l.lon??'','number','','step="any" min="-180" max="180"')}</div>${field('radius','Radius (metres)',l.radius??150,'number','Include the whole yard and parking. 100–300 m suits most depots.','min="25" max="5000"')}<button type="button" id="use-my-location">${icon('pin')}Use my current location (stand at the depot)</button>${field('zone_names','Zone names',(l.zones||[]).join('; '),'text','Optional, separated by semicolons. Leave blank for Zone 1, Zone 2 and so on.')}${field('color','Board accent colour',l.color,'color')}</details>`,
    `${old?'<button type="button" class="danger" data-delete-kind="locations" data-delete-id="'+old.id+'">Remove location</button>':''}<button type="button" data-close>Cancel</button><button type="submit" class="primary">Save location</button>`,
    async (form, el) => {
      const types = form.getAll('type'), shifts = form.getAll('shift');
      if (!types.length) throw new Error('Choose at least one depot type.');
      if (!shifts.length) throw new Error('Choose at least one shift.');
      const staffing = {types, shifts: Object.fromEntries(shifts.map(s => [s, Object.fromEntries($$(`input[data-count^="${s}_"]`, el).map(i => [i.dataset.count.slice(s.length + 1), Number(i.value || 0)]))]))};
      const zoneCount = Number(form.get('zone_count') || 0);
      const names = String(form.get('zone_names') || '').split(';').map(x => x.trim()).filter(Boolean);
      const data = {id: old?.id, name: form.get('name'), address: form.get('address'), zone_count: zoneCount, staffing, color: form.get('color'), lat: form.get('lat'), lon: form.get('lon'), radius: form.get('radius')};
      if (names.length && names.length === zoneCount) data.zone_names = names;
      if (await act('location', data, 'Location saved.')) closeModal()
    });
  const form = $('#modal-form');
  $('#staffing-table', form)._staffing = st.shifts || {};
  staffingTable(form);
  form.addEventListener('change', e => { if (e.target.matches('[name="type"],[name="shift"]')) staffingTable(form) });
  form.addEventListener('input', e => { if (e.target.matches('[data-count],[name="zone_count"]')) zoneCheck(form); if (e.target.id === 'address-input') addressSearch(e.target) });
  if (focusShifts) $('#shift-choices', form).scrollIntoView({block: 'center'})
}

let addressTimer, addressSeq = 0;
function addressSearch(input) {
  clearTimeout(addressTimer);
  const box = $('#address-suggestions');
  const q = input.value.trim();
  if (q.length < 4) { box.innerHTML = ''; return }
  addressTimer = setTimeout(async () => {
    const seq = ++addressSeq;
    try {
      const r = await fetch('https://photon.komoot.io/api/?limit=5&lang=en&q=' + encodeURIComponent(q));
      const data = await r.json();
      if (seq !== addressSeq) return;
      box.innerHTML = (data.features || []).map(f => {
        const p = f.properties || {};
        const text = [[p.housenumber, p.street].filter(Boolean).join(' ') || p.name, p.city || p.county, [p.state, p.postcode].filter(Boolean).join(' '), p.country].filter(Boolean).join(', ');
        const [lon, lat] = f.geometry?.coordinates || [];
        return `<button type="button" role="option" data-address="${escape(text)}" data-lat="${lat}" data-lon="${lon}">${escape(text)}</button>`
      }).join('')
    } catch (_) { box.innerHTML = '' }
  }, 300)
}

function editShift(id, location) {
  if (!state.locations.length) {
    toast('Add a location before defining a shift.');
    return
  }
  const old = state.shifts.find(s => s.id === id),
    s = old || {
      location: location || state.locations[0].id,
      name: 'Day shift',
      start: '09:00',
      end: '17:00',
      need: 3,
      role: 'Team member'
    };
  modal(old ? 'Edit shift template' : 'A shift with a purpose',
    'Recurring staffing needs are copied into each new day.',
    `${selectField('location','Location',state.locations.map(l=>[l.id,l.name]),s.location)}${field('zone','Zone',s.zone||'','text','Use a declared zone name or leave blank for depot-wide/roving work.')} ${field('task','Task override',s.task||'','text','Leave blank to inherit the company role default.','maxlength="500"')}${field('name','Shift name',s.name,'text','','required maxlength="180"')}<div class="form-grid">${field('start','Starts at',s.start,'time','','required')}${field('end','Ends at',s.end,'time','','required')}</div><div class="form-grid">${field('need','People needed',s.need,'number','','required min="0" max="50" step="1"')}${field('role','Required skill',s.role,'text','Must match an employee skill.','required maxlength="180"')}</div><div class="notice purple">${icon('clock')}One shift per employee daily. Use separate templates for different roles at the same location.</div>`,
    `${old?'<button type="button" class="danger" data-delete-kind="shifts" data-delete-id="'+old.id+'">Remove shift</button>':''}<button type="button" data-close>Cancel</button><button type="submit" class="primary">Save shift</button>`,
    async form => {
      if (await act('shift', {
          id: old?.id,
          ...Object.fromEntries(form),
          need: Number(form.get('need'))
        }, 'Shift template saved.')) closeModal()
    })
}

function editNeeds() {
  if (!activeShifts().length) {
    editShift();
    return
  }
  modal('A day with different needs?',
    `Staffing requirements for ${shortDate(selectedDate)}. Templates stay unchanged.`,
    `<p style="margin-bottom:20px">Set the people needed for each shift today. Saving clears this day’s draft assignments so you can regenerate.</p>${activeShifts().map(s=>field(s.id,`${escape(locationName(s.location,true))} · ${escape(s.name)} · ${escape(s.zone||'Depot-wide')} (${shiftTime(s)})`,s.need,'number',escape(s.role),'required min="0" max="50" step="1"')).join('')}`,
    null, async form => {
      let shifts = activeShifts().map(s => ({
        ...s,
        need: Number(form.get(s.id))
      }));
      if (await act('needs', {
          date: selectedDate,
          shifts
        }, 'Daily staffing saved. Generate to assign your team.')) closeModal()
    })
}

function assignModal(key) {
  const slot = slots().find(s => s.key === key),
    current = assignments()[key];
  if (!slot) return;
  const bySlot = Object.fromEntries(slots().map(s => [s.key, s]));
  const holder = Object.fromEntries(Object.entries(assignments()).filter(([k]) => k !== key).map(([k, v]) => [v, k]));
  const used = new Set(Object.entries(assignments()).filter(([k]) => k !== key && (!bySlot[k] || slotLocked(bySlot[k]))).map(([, v]) => v));
  const people = state.employees.filter(e => eligible(e, slot) && !used.has(e.id));
  const movesFrom = e => holder[e.id] && bySlot[holder[e.id]] ? ' · moves from ' + locationName(bySlot[holder[e.id]].location) + (bySlot[holder[e.id]].zone ? ' ' + bySlot[holder[e.id]].zone : '') : '';
  const reasons = e => {
    let all = [];
    if (!eligible(e, slot)) {
      const day = DAYS[(new Date(selectedDate + 'T12:00:00').getDay() + 6) % 7];
      if (!e.active) all.push('Inactive');
      if (!e.days.includes(day) || e.off.includes(selectedDate)) all.push('Not available today');
      if (e.start > slot.start || e.end < slot.end) all.push('Hours don’t cover this shift');
      if (!e.skills.includes(slot.role)) all.push('Required skill missing');
      if (e.blocked.includes(slot.location)) all.push('Location restricted')
    }
    if (used.has(e.id)) all.push('Works an approved shift');
    return all.join(' · ')
  };
  modal('The right person for this position',
    `${locationName(slot.location,true)} · ${slot.name} · ${slot.start}–${slot.end}`,
    `${selectField('employee','Assign an eligible employee',[['','Leave position unfilled'],...people.map(e=>[e.id,e.name+(e.prefs[0]===slot.location?' · First choice':'')+movesFrom(e)])],current||'')}<p style="font-size:12px;margin-bottom:18px">${people.length} eligible candidate${people.length===1?'':'s'}. Choosing someone who already has a position moves them here and opens their old position. Every change is saved in the shift change log.</p>${state.employees.filter(e=>!people.includes(e)).length?`<h3 style="margin-bottom:12px">Why others aren’t available</h3>${state.employees.filter(e=>!people.includes(e)).map((e,i)=>`<div class="available-person">${avatar(e.name,i)}<div><strong>${escape(e.name)}</strong><small>${escape(reasons(e))}</small></div></div>`).join('')}`:''}`,
    null, async form => {
      if (await act('assign', {
          date: selectedDate,
          slot: key,
          employee: form.get('employee')
        }, 'Assignment updated.')) closeModal()
    })
}

function renderImportErrors(error) {
  let html = `<div class="field-error">${escape(error.message)}</div>`;
  if (error.errors?.length) {
    const rows=error.errors.map(item=>`<tr><td>${escape(item.file)}</td><td>${item.row||'Header / file'}</td><td>${escape(item.message)}</td></tr>`).join('');
    html+=`<div class="table-scroll import-errors"><table><thead><tr><th>File</th><th>Row</th><th>Fix needed</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }
  return html;
}

// Documents remain in this tab until reviewed; only the normal import action writes roster data.
let stagedDocumentFiles = [];
const documentFields = {
  locations: ['Location','Required L1','Required L2','Required L2 FDS','Required L2 VO','Required Tech Runners','Required Vehicle Cleaners','Number of Zones','Zone Names','Depot Type','Scope','Zone','Start','End','Task','Role','Need','Shift'],
  employees: ['employee_id','name','role','skills','days','start','end','preferred_location_1','preferred_location_2','preferred_location_3','blocked','off','active','breaks']
};
function documentHeader(value) {
  const key=String(value).trim().toLowerCase().replace(/[\s-]+/g,'_');
  return ({location_name:'location',number_of_zones:'zone_count',zones:'zone_count',required_fds:'required_l2_fds',required_vo:'required_l2_vo',site:'location',site_name:'location',required_l1:'required_l1',l1:'required_l1',l1_required:'required_l1',required_l2:'required_l2',l2:'required_l2',l2_required:'required_l2',employee_name:'name',full_name:'name',employee_role:'role',available_days:'days',shift_days:'days',start_time:'start',end_time:'end'})[key]||key;
}
function encodeDocumentCsv(rows, spreadsheetSafe=false) {
  return rows.map(row=>row.map(value=>{
    let v=String(value??'');
    if(spreadsheetSafe && /^[\s]*[=+@-]/.test(v))v="'"+v;
    return '"'+v.replace(/"/g,'""')+'"';
  }).join(',')).join('\r\n')+'\r\n';
}
function parseDocumentCsv(text) {
  const rows=[];let row=[],value='',quoted=false,afterQuote=false;
  text=text.replace(/^\uFEFF/,'');
  for(let i=0;i<text.length;i++) {
    const c=text[i];
    if(quoted) {
      if(c==='"'&&text[i+1]==='"'){value+='"';i++;}
      else if(c==='"'){quoted=false;afterQuote=true;}
      else value+=c;
    } else if(c==='"'&&!value&&!afterQuote)quoted=true;
    else if(c===','){row.push(value);value='';afterQuote=false;}
    else if(c==='\r'||c==='\n') {
      if(c==='\r'&&text[i+1]==='\n')i++;
      row.push(value);if(row.some(v=>v.trim()))rows.push(row);
      row=[];value='';afterQuote=false;
    } else {
      if(afterQuote||c==='"')throw Error('Check CSV quoting. Put commas inside double-quoted cells.');
      value+=c;
    }
  }
  if(quoted)throw Error('A CSV cell has an unclosed double quote.');
  row.push(value);if(row.some(v=>v.trim()))rows.push(row);
  if(rows.length<2)throw Error('Include a header and at least one data row.');
  if(rows.some(r=>r.length!==rows[0].length))throw Error('Each CSV row must have the same number of columns as its header.');
  if(rows.length>1001||rows[0].length>40)throw Error('Use at most 1,000 data rows and 40 columns.');
  return rows;
}
function documentUploadModal() {
  modal('Turn documents into usable data', 'Extract locally, match your columns, and review every value.',
    `<div class="document-steps"><span class="active">1 · Upload</span><span>2 · Match columns</span><span>3 · Review CSV</span></div>
    <div class="notice purple">${icon('shield')}Files are processed on this Rosterly server. No external AI service receives them. Extraction does not change your company roster.</div>
    ${selectField('document_kind','What does this document contain?',[['employees','Employees'],['locations','Location requirements — L1 / L2'],['table','Another table — download CSV only']],'locations')}
    <label class="upload-zone import-zone">${icon('download')}<strong>Choose a document</strong><p>Excel, Word, PDF, photo, or text file · up to 4 MB</p><input name="document" type="file" accept=".xlsx,.docx,.pdf,.png,.jpg,.jpeg,.csv,.tsv,.txt" required></label>
    <p class="help">One document at a time. Workbooks and documents with multiple tables let you choose which table to convert. Photos and scanned PDFs need Tesseract OCR installed on the server. Handwriting and complex layouts may need manual transcription.</p>`,
    '<button type="button" data-action="change-import-files">Back to imports</button><button type="submit" class="primary">Extract document</button>',
    async form=>{
      const file=form.get('document');
      if(!file?.name||!file.size||file.size>4000000)throw Error('Choose a nonempty document up to 4 MB.');
      const content=await new Promise((resolve,reject)=>{
        const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(Error('The selected file could not be read.'));reader.readAsDataURL(file);
      });
      const result=await api('/api/documents/extract',{name:file.name,content});
      documentMappingModal(result,form.get('document_kind'));
    });
}
function documentMappingModal(result,kind,tableIndex=0,headerIndex=null) {
  const selected=result.tables[tableIndex];
  const targets=documentFields[kind]||[];
  const wanted=new Set(targets.map(documentHeader));
  if(headerIndex===null) {
    let best=-1;headerIndex=0;
    selected.rows.slice(0,15).forEach((r,i)=>{
      const score=r.filter(v=>wanted.has(documentHeader(v))||(kind==='locations'&&documentHeader(v)==='name')).length;
      if(score>best){best=score;headerIndex=i;}
    });
  }
  const header=selected.rows[headerIndex];
  const preview=selected.rows.slice(headerIndex+1,headerIndex+6);
  const mapping=header.map((value,i)=>{
    let key=documentHeader(value);if(kind==='locations'&&key==='name')key='location';
    const match=targets.find(t=>documentHeader(t)===key)||'';
    return `<tr><td><strong>${escape(value||'Column '+(i+1))}</strong><small>${escape(preview[0]?.[i]||'No sample value')}</small></td><td>${kind==='table'?escape(value||'Column '+(i+1)):selectField('map_'+i,'Column '+(i+1)+' destination',[['','Skip this column'],...targets.map(t=>[t,t])],match)}</td></tr>`;
  }).join('');
  const rows=preview.map(r=>`<tr>${r.map(v=>`<td>${escape(v)}</td>`).join('')}</tr>`).join('');
  const warnings=result.warnings.map(w=>`<li>${escape(w)}</li>`).join('');
  modal('Match the document columns', result.name+' · '+selected.rows.length+' extracted rows in this table',
    `<div class="document-steps"><span>1 · Upload</span><span class="active">2 · Match columns</span><span>3 · Review CSV</span></div>
    ${warnings?`<div class="document-warning"><strong>Check against your original</strong><ul>${warnings}</ul></div>`:''}
    ${selectField('source_table','Choose a table (each is converted separately)',result.tables.map((t,i)=>[String(i),t.label]),String(tableIndex))}
    ${field('header_row','Header row',headerIndex+1,'number','Rows above the header will be excluded. Choose the row containing the column names.','required min="1" max="'+selected.rows.length+'"')}
    <div class="table-scroll document-sample"><table><thead><tr>${header.map(v=>`<th>${escape(v||'Untitled column')}</th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>
    <p class="help">Source preview · first ${preview.length} data rows. Every data row after the chosen header is included in the editable CSV.</p>
    <div class="table-scroll document-mapping"><table><thead><tr><th>Source column / sample</th><th>Use as</th></tr></thead><tbody>${mapping}</tbody></table></div>
    ${kind==='locations'?'<p class="help">Match Location, Required L1, and Required L2. Counts must be explicit, including 0. Shift hours are set when importing.</p>':''}
    ${result.text?`<details class="document-text"><summary>Inspect extracted text</summary><pre>${escape(result.text)}</pre></details>`:''}`,
    '<button type="button" data-action="upload-document">Choose another document</button><button type="submit" class="primary">Create editable CSV</button>',
    async form=>{
      const indices=[],names=[];
      header.forEach((v,i)=>{
        const target=kind==='table'?(v||'Column '+(i+1)):form.get('map_'+i);
        if(target){indices.push(i);names.push(target);}
      });
      if(!names.length)throw Error('Map at least one source column.');
      if(new Set(names).size!==names.length)throw Error('Each destination column can be selected only once.');
      if(kind==='locations'&&(!names.includes('Location')||(!names.some(k=>k.startsWith('Required '))&&!(names.includes('Role')&&names.includes('Need')))))throw Error('Map Location and at least one required-role count. Use the depot template for zones and specialized roles.');
      if(kind==='employees'&&(!['name','days','start','end'].every(k=>names.includes(k))||!names.some(k=>k==='role'||k==='skills')))throw Error('Map name, days, start, end, and role or skills. Missing data must be entered manually in a CSV template.');
      const converted=[names,...selected.rows.slice(headerIndex+1).map(r=>indices.map(i=>r[i]||''))];
      documentCsvModal(result,kind,tableIndex,headerIndex,encodeDocumentCsv(converted));
    });
  $('[name="source_table"]').onchange=event=>documentMappingModal(result,kind,Number(event.target.value));
  $('[name="header_row"]').onchange=event=>{
    const value=Number(event.target.value);
    if(Number.isInteger(value)&&value>=1&&value<=selected.rows.length)documentMappingModal(result,kind,tableIndex,value-1);
  };
}
function documentCsvModal(result,kind,tableIndex,headerIndex,csvText) {
  modal('Review and correct your CSV', 'Nothing is saved until you complete the normal import preview.',
    `<div class="document-steps"><span>1 · Upload</span><span>2 · Match columns</span><span class="active">3 · Review CSV</span></div>
    <p>Compare this CSV with your original document. Correct names, roles, dates, times, location spellings, and staffing counts. Blank values stay blank.</p>
    <label class="field">Editable CSV<textarea name="converted_csv" class="csv-editor" rows="12" spellcheck="false" required>${escape(csvText)}</textarea></label>
    <label class="document-confirm"><input name="reviewed" type="checkbox" required> I checked all rows against the original document.</label>
    <p class="help">CSV downloads neutralize cells beginning with spreadsheet formula characters. Importing still validates the original reviewed values. ${kind==='table'?'This table is for download only.':'Your reviewed file is staged alongside any other converted files for the usual batch import.'}</p>`,
    '<button type="button" id="document-back">Back to columns</button><button type="button" id="document-download">Download CSV</button>'+(kind==='table'?'<button type="submit" class="primary">Done</button>':'<button type="submit" class="primary">Add to import</button>'),
    async form=>{
      const content=form.get('converted_csv');
      parseDocumentCsv(content);
      if(form.get('reviewed')!=='on')throw Error('Check the document and confirm your review.');
      if(kind==='table'){closeModal();return;}
      if(new TextEncoder().encode(content).length>500000)throw Error('Converted CSV exceeds 500 KB. Split it into smaller files.');
      if(stagedDocumentFiles.length>=8)throw Error('Up to 8 converted files can be staged. Import or clear those first.');
      const base=result.name.replace(/\.[^.]+$/,'').slice(0,120);
      stagedDocumentFiles.push({name:base+'-table-'+(tableIndex+1)+'.csv',kind,content});
      importModal();
    });
  $('#document-back').onclick=()=>documentMappingModal(result,kind,tableIndex,headerIndex);
  $('#document-download').onclick=()=>{
    try {
      if(!$('[name="reviewed"]').checked)throw Error('Check the document and confirm your review before downloading.');
      const rows=parseDocumentCsv($('[name="converted_csv"]').value);
      const url=URL.createObjectURL(new Blob(['\uFEFF'+encodeDocumentCsv(rows,true)],{type:'text/csv;charset=utf-8'}));
      const link=document.createElement('a');link.href=url;link.download=result.name.replace(/\.[^.]+$/,'')+'-converted.csv';
      document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
    } catch(error){$('#modal-error').innerHTML=renderImportErrors(error);}
  };
}

function importModal() {
  modal('Upload employees', 'Add or update employees from a CSV, then review before saving.',
    `<p style="margin-bottom:16px">Locations and their staffing are entered on Locations & shifts, so only the employee file is needed here. To upload the daily file for one shift and generate in one step, use Generate schedule on the Daily schedule page.</p>
    <div class="import-template-actions">${button('Employee template','employee-template','download')}${button('Upload documents','upload-document','download')}</div>
    ${stagedDocumentFiles.length?`<div class="document-staged"><strong>${stagedDocumentFiles.length} reviewed document CSV${stagedDocumentFiles.length===1?'':'s'} ready to import</strong><ul>${stagedDocumentFiles.map(f=>`<li>${escape(f.name)} · ${escape(f.kind)}</li>`).join('')}</ul>${button('Clear converted files','clear-documents')}</div>`:''}
    <label class="upload-zone import-zone">${icon('people')}<strong>Employee CSV files</strong><p>Company ID, name, role, available days and hours, and first, second and third location choices.</p><input id="employee-csvs" name="employee_files" type="file" accept=".csv,text/csv" multiple></label>
    <input id="location-csvs" name="location_files" type="file" hidden>
    ${selectField('import_mode','Upload type',[['replace','Daily list: this file is who works its shift (new people added, matching people updated, nobody removed from People)'],['add','Add only: keep everyone and add new people']],state.employees.length?'replace':'add')}
    <div id="import-file-list" class="import-file-list" role="status">Choose one or more CSVs.</div>
    <p class="help">Up to 8 files · 2.5 MB per file · UTF-8 CSV. Use semicolons for multiple days or skills. Column names may use spaces or underscores.</p>`,
    '<button type="button" data-close>Cancel</button><button type="submit" class="primary">Validate & preview files</button>',
    async form => {
      const selected=[];
      for(const [key,kind] of [['location_files','locations'],['employee_files','employees']]) {
        for(const file of form.getAll(key)) {
          if(file && file.name)selected.push({file,kind});
        }
      }
      if(!selected.length&&!stagedDocumentFiles.length)throw Error('Choose CSV files or use Upload documents.');
      if(selected.length+stagedDocumentFiles.length>8)throw Error('Choose no more than 8 files.');
      if(selected.some(({file})=>file.size>2500000))throw Error('Each CSV must be at most 2.5 MB.');
      if(selected.reduce((total,{file})=>total+file.size,0)>6000000)throw Error('Combined CSV files must be at most 6 MB.');
      const replace=form.get('import_mode')==='replace';
      const files=stagedDocumentFiles.map(f=>({...f,replace,keep:replace,...(f.kind==='locations'?{staffing_start:form.get('staffing_start'),staffing_end:form.get('staffing_end'),staffing_shifts:form.get('staffing_shifts')}:{})}));
      for(const {file,kind} of selected) {
        if(!file.name.toLowerCase().endsWith('.csv'))throw Error('Only .csv files are supported.');
        let content;
        try {content=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());}
        catch {throw Error(file.name+': save the file as CSV UTF-8 before uploading.');}
        files.push({name:file.name,kind,content,replace,keep:replace,...(kind==='locations'?{staffing_start:form.get('staffing_start'),staffing_end:form.get('staffing_end'),staffing_shifts:form.get('staffing_shifts')}:{})});
      }
      const preview=await api('/api/import/preview',{version:state.version,files});
      showImportPreview(files,preview);
    });
  const updateList=()=>{
    const entries=[];
    for(const [selector,label] of [['#employee-csvs','Employees'],['#location-csvs','Locations']]) {
      for(const file of $(selector).files)entries.push(`<li><strong>${escape(file.name)}</strong><span>${label} · ${(file.size/1000).toFixed(1)} KB</span></li>`);
    }
    $('#import-file-list').innerHTML=entries.length?`<ul>${entries.join('')}</ul>`:'Choose one or more CSVs in either section.';
    $('#modal-error').innerHTML='';
  };
  $('#employee-csvs').addEventListener('change',updateList);
  $('#location-csvs').addEventListener('change',updateList);
}

function showImportPreview(files,preview) {
  const summary=preview.summary;
  const employeeRows=summary.employees.slice(0,10).map(e=>`<tr><td><strong>${escape(e.name)}</strong><small>${escape(e.role)}</small></td><td>${e.days.join(' · ')}<small>${e.start}–${e.end}</small>${e.breaks?.length?`<small>Breaks: ${escape(e.breaks.join('; '))}</small>`:''}</td><td>${e.preferences.map((p,i)=>escape((i+1)+'. '+p)).join('<br>')||'No preference'}</td></tr>`).join('');
  const locationRows=summary.locations.map(l=>`<li><strong>${escape(l.name)}</strong><span>${escape(l.area)} · ${escape(l.depot_type||'Depot')} · ${(l.zones||[]).length} zones${Object.keys(l.zone_neighbors||{}).length?' · Neighbors: '+escape(Object.entries(l.zone_neighbors).map(([z,ns])=>z+' → '+ns.join(', ')).join(' | ')):''}</span></li>`).join('');
  const shiftRows=summary.shifts.slice(0,10).map(s=>`<tr><td>${escape(s.location)}<small>${escape(s.name)} · ${escape(s.zone||'Depot-wide')}<br>${escape(s.task||'Uses default role task')}</small></td><td>${shiftTime(s)}</td><td>${escape(s.role)}<small>${s.need} people</small></td></tr>`).join('');
  const shiftNote=summary.shift?`<div class="notice green">${icon('clock')}This upload is the <strong>${escape(summary.shift)}</strong> shift. Only ${escape(summary.shift.toLowerCase())} positions${summary.replace?' and staff':''} are ${summary.replace?'replaced':'added'}; other shifts are not touched.</div>`:'';
  const stats=summary.replace?[['Employees in files',summary.employees_added],['Employees updated',summary.employees_updated],['Employees removed',summary.employees_removed||undefined],['Kept in People, not on this list',summary.employees_kept],['Locations in files',summary.locations_added],['Locations removed',summary.locations_removed],['Staffing rows now current',summary.shifts_added]].filter(([,v])=>v!==undefined):[['Employees added',summary.employees_added],['Locations added',summary.locations_added],['Shift templates added',summary.shifts_added],['Existing locations reused',summary.locations_reused]];
  const counts=stats.map(([label,value])=>`<div><strong>${value}</strong><span>${label}</span></div>`).join('');
  let details=summary.employees.length?`<h3>Employee preview${summary.employees.length>10?' · first 10':''}</h3><div class="table-scroll"><table><thead><tr><th>Employee / role</th><th>Availability</th><th>Ranked locations</th></tr></thead><tbody>${employeeRows}</tbody></table></div>`:'';
  if(locationRows)details+=`<h3>New locations</h3><div class="import-file-list"><ul>${locationRows}</ul></div>`;
  if(shiftRows)details+=`<h3>Shift preview${summary.shifts.length>10?' · first 10':''}</h3><div class="table-scroll"><table><thead><tr><th>Location / shift</th><th>Hours</th><th>Requirement</th></tr></thead><tbody>${shiftRows}</tbody></table></div>`;
  modal('Review your CSV import', summary.files+' files validated. No changes have been saved yet.',
    `<div class="import-summary">${counts}</div>${shiftNote}<div class="notice purple">${icon('shield')}${summary.replace?'Daily update: these files replace the current roster'+(summary.shift?' for this shift':'')+' for the kinds uploaded. New people are added and matching people (by Company ID) are updated. Nobody is removed from People. ':''}Importing saves all files together. Unapproved schedules are cleared so you can generate against the updated roster. Approved schedules and their revisions remain intact.</div><div class="import-preview-details">${details}</div>`,
    '<button type="button" data-close>Cancel</button><button type="button" data-action="change-import-files">Choose files again</button><button type="submit" class="primary">Import all files</button>',
    async()=>{
      if(await act('import_batch',{files,preview_version:preview.version,fingerprint:preview.fingerprint},summary.replace?'Roster updated: '+summary.employees_added+' employees and '+summary.locations_added+' locations are current. Generate the schedule next.':'Imported '+summary.employees_added+' employees, '+summary.locations_added+' locations, and '+summary.shifts_added+' shifts.')){stagedDocumentFiles=[];closeModal();if(summary.shift&&SHIFT_KEYS[summary.shift])cardShift=SHIFT_KEYS[summary.shift];if(summary.replace||summary.shift){view='schedule';render();}}
    });
}

function generateModal() {
  const keys = [...new Set([...state.shifts, ...(plan()?.shifts || [])].filter(x => x.need).map(shiftKey))]
    .sort((a, b) => minuteOf({start: a.split('-')[0], end: a.split('-')[1]}) - minuteOf({start: b.split('-')[0], end: b.split('-')[1]}));
  if (!keys.length) { toast('Add a location with its shifts first (Locations & shifts).', true); return }
  const pick = cardShift !== 'all' && keys.includes(cardShift) ? cardShift : keys.find(k => !shiftApproved(k)) || keys[0];
  const onFile = k => state.employees.filter(e => e.start + '-' + e.end === k).length;
  modal('Generate schedule', 'Choose the day and shift, add that shift’s employee file, and generate. All in one step.',
    `${field('date','Day',selectedDate,'date','','required')}<fieldset class="choice-group"><legend>Shift</legend>${keys.map(k=>`<label class="chip-check"><input type="radio" name="shift" value="${escape(k)}" ${k===pick?'checked':''} ${shiftApproved(k)?'disabled':''}>${escape(shiftLabel(k))}${shiftApproved(k)?' <small>approved</small>':''}</label>`).join('')}</fieldset>
    <label class="upload-zone import-zone">${icon('people')}<strong>Employee file for this shift (CSV, optional)</strong><p id="generate-on-file"></p><input id="generate-csv" name="employee_file" type="file" accept=".csv,text/csv"></label>
    <p class="help">This file is who works this shift on this day. New people are added to People and matching people (by Company ID) are updated. Nobody is removed from People. People on approved vacation are never scheduled. Positions come from Locations & shifts.</p>
    <div id="generate-warning"></div>`,
    '<button type="button" data-close>Cancel</button><button type="submit" class="primary">Generate schedule</button>',
    async form => {
      const key = form.get('shift'), day = form.get('date');
      if (!key) throw Error('Choose a shift.');
      const file = form.get('employee_file');
      if (file && file.name) {
        if (!file.name.toLowerCase().endsWith('.csv')) throw Error('Only .csv files are supported.');
        if (file.size > 2500000) throw Error('The CSV must be at most 2.5 MB.');
        let content;
        try { content = new TextDecoder('utf-8', {fatal: true}).decode(await file.arrayBuffer()) }
        catch { throw Error(file.name + ': save the file as CSV UTF-8 before uploading.') }
        const files = [{name: file.name, kind: 'employees', content, replace: true, keep: true}];
        const preview = await api('/api/import/preview', {version: state.version, files});
        const found = preview.summary.shift && SHIFT_KEYS[preview.summary.shift];
        if (found && found !== key) throw Error(`This file is for the ${preview.summary.shift} shift (${SHIFT_HOURS[preview.summary.shift]}), not the shift you chose. Pick ${preview.summary.shift} or choose the right file.`);
        if (!found) throw Error('Everyone in this file must work the same shift hours: Morning 6:00am–3:00pm, Afternoon 2:00pm–11:00pm or Night 10:00pm–7:00am. Use one file per shift.');
        if (!await act('import_batch', {files, preview_version: preview.version, fingerprint: preview.fingerprint, roster: {date: day, shift: key}}, '')) return;
      } else if (!onFile(key)) throw Error('No employees are uploaded for this shift yet. Add the shift’s employee file.');
      selectedDate = day;
      cardShift = key;
      if (await act('generate', {date: day, shift: key}, 'Schedule generated for the ' + shiftLabel(key).split(' ')[0] + ' shift.')) closeModal()
    });
  const form = $('#modal-form');
  const update = () => {
    const key = $('[name="shift"]:checked', form)?.value;
    const n = key ? onFile(key) : 0;
    const day0 = $('[name="date"]', form).value, listed = state.rosters?.[day0]?.[key];
    $('#generate-on-file').textContent = listed ? `${listed.length} people are on this day’s list for this shift. Upload a new file to change the list.` : n ? `No file needed. Generate uses the ${n} people in People who work this shift on this weekday (minus anyone on time off). Upload a file only if today’s list is different.` : 'No employees uploaded for this shift yet.';
    const day = $('[name="date"]', form).value, existing = state.plans[day];
    const done = existing?.generated_shifts?.includes(key) || (existing?.generated && (existing.generated_shifts || []).includes(key));
    $('#generate-warning').innerHTML = done ? `<div class="notice">${icon('alert')}This shift is already generated for this day. Generating again replaces its assignments and manual changes. Approved shifts are never touched.</div>` : '';
  };
  form.addEventListener('change', update);
  update()
}

function newCompany() {
  modal('A workspace that’s truly yours.', 'Start with your company’s own people, places, and requirements.',
    `${field('company','Company name','','text','','required maxlength="180" placeholder="Your company name"')}<div class="notice">${icon('alert')}This resets the current company workspace, including live schedules. It does not create a second company or change your sign-in. Approval revisions and the audit log are retained.</div><div class="actions">${button('Download current snapshot','backup','download')}</div>`,
    `<button type="button" data-close>Cancel</button><button type="submit" class="primary">Reset my workspace</button>`,
    async form => {
      if (await act('reset', {
          company: form.get('company'),
          sample: false
        }, 'Your new workspace is ready.')) {
        closeModal();
        view = 'setup';
        render()
      }
    })
}

function exportModal() {
  if (!plan()) return;
  modal('Ready to share your day?', 'Export your schedule for review or distribution.',
    `<div class="confirm-copy"><strong>${escape(state.company)} · ${shortDate(selectedDate)}</strong><br>${Object.keys(assignments()).length} ${Object.keys(assignments()).length===1?'person':'people'} assigned · ${plan().status==='approved'?'Approved schedule':'Draft schedule'}<br><br>Download a spreadsheet-friendly CSV, or use the print layout to save a PDF from your browser.</div>`,
    `<button type="button" data-close>Close</button>${button('Print / Save PDF','print','print')}${button('Download CSV','download-schedule','download','class="primary"')}`
    )
}
async function perform(action) {
  switch (action) {
    case 'logout':
      await api('/api/auth/logout', {});
      authState.user = null;
      stagedDocumentFiles=[];
      state = null;
      renderAuth();
      break;
    case 'account':
      passwordModal();
      break;
    case 'board-refresh':
      await loadBoard();
      render();
      break;
    case 'board-alerts':
      if (await Notification.requestPermission() === 'granted') toast('New high-priority flags will alert this computer while this page is open.');
      render();
      break;
    case 'link-company-id':
      linkCompanyIdModal();
      break;
    case 'factor-options':
      factorModal();
      break;
    case 'send-confirm-code': {
      const note = $('#code-note'), el = $('[data-action="send-confirm-code"]');
      el.disabled = true;
      try {
        const result = await api('/api/account/second-factor/send', {});
        if (note) note.innerHTML = codeSentNote(result);
      } finally { setTimeout(() => { el.disabled = false }, 30000) }
      break;
    }
    case 'factor-off': {
      const form = $('#modal-form');
      try {
        await api('/api/account/second-factor/off', confirmData(new FormData(form)));
        await loadFactor();
        closeModal();
        render();
        toast('Extra verification is off. Access changes ask for your Company ID and password only.');
      } catch (error) { $('#modal-error').innerHTML = renderImportErrors(error) }
      break;
    }
    case 'add-user':
      createUserModal();
      break;
    case 'reload':
      window.location.reload();
      break;
    case 'depot-coverage':
      depotCoverageModal();break;
    case 'task-defaults':
      taskDefaultsModal();break;
    case 'coverage-export':
      window.location.href='/api/coverage/export?date='+selectedDate+branchQuery();break;
    case 'three-shifts-template':
      window.location.href='/api/template?kind=three-shifts';break;
    case 'three-shift-people-template':
      window.location.href='/api/template?kind=three-shift-employees';break;
    case 'simple-depot-template':
      window.location.href='/api/template?kind=simple-depots';break;
    case 'simple-depot-people-template':
      window.location.href='/api/template?kind=simple-depot-employees';break;
    case 'depot-template':
      window.location.href='/api/template?kind=depots';break;
    case 'review-schedule':
      await reviewScheduleModal();break;
    case 'record-absence':
      await absenceModal();break;
    case 'generate':
      generateModal();
      break;
    case 'approve': {
      const open = slots().filter(s => !shiftApproved(shiftKey(s)) && inShift(s));
      const skip = new Set(slots().filter(s => !open.includes(s)).map(s => s.id));
      let missing = open.filter(s => !assignments()[s.key]).length;
      const timedGaps=(plan()?.coverage?.gaps||[]).filter(g=>!skip.has(g.shift)).length;
      missing=Math.max(missing,timedGaps);
      const what = cardShift === 'all' ? 'this day' : 'the ' + shiftLabel(cardShift).split(' ')[0] + ' shift';
      const violations = complianceIssues().filter(i => i.severity === 'violation').length;
      const breakNote = violations ? `<p class="field-error">${violations} break or meal issue${violations === 1 ? '' : 's'} in Breaks &amp; hours check. Fix them first if you can.</p>` : '';
      confirmAction(missing ? 'Approve with open positions?' : 'Ready to approve ' + what + '?', missing ?
        breakNote + `<strong>${missing} open positions or timed coverage gaps remain. Review Zones & breaks, including break periods.</strong> Confirm that you accept these staffing gaps. Approval locks ${what} and saves a roster snapshot.` :
        breakNote + 'All positions are covered. Approval locks ' + what + ' and preserves the roster, shifts, and location details.',
        missing ? 'Accept gaps & approve' : 'Approve', () => act('approve', {
          date: selectedDate,
          shift: cardShift,
          accept_gaps: !!missing
        }, cardShift === 'all' ? 'Schedule approved and preserved.' : 'Shift approved and preserved.'));
      break
    }
    case 'reopen':
      confirmAction(cardShift === 'all' ? 'Reopen this schedule?' : 'Reopen this shift?',
        'The approved version remains in Approval revisions. Reopening unlocks ' + (cardShift === 'all' ? 'this day' : 'this shift') + ' and clears its assignments so you can regenerate against your current roster.',
        'Reopen', () => act('reopen', {
          date: selectedDate,
          shift: cardShift
        }, 'Reopened. Generate a fresh draft.'));
      break;
    case 'daily-needs':
      editNeeds();
      break;
    case 'print-report':
      window.print();
      break;
    case 'add-employee':
      editEmployee();
      break;
    case 'add-branch':
      branchModal();
      break;
    case 'add-time-off':
      timeOffModal();
      break;
    case 'add-location':
      editLocation();
      break;
    case 'copy-join-link':
      try { await navigator.clipboard.writeText($('#join-link').value); toast('Sign-up link copied.') } catch (_) { $('#join-link').select(); toast('Press Cmd+C to copy the link.') }
      break;
    case 'go-users':
      view = 'users'; await loadExtras(); render(); break;
    case 'history-day': case 'history-week': case 'history-month': case 'history-year':
      historyPeriod = action.slice(8); render(); break;
    case 'history-prev': case 'history-next': {
      const d = new Date((historyAnchor || selectedDate) + 'T12:00:00'), step = action === 'history-next' ? 1 : -1;
      if (historyPeriod === 'day') d.setDate(d.getDate() + step);
      if (historyPeriod === 'week') d.setDate(d.getDate() + 7 * step);
      if (historyPeriod === 'month') d.setMonth(d.getMonth() + step, 1);
      if (historyPeriod === 'year') d.setFullYear(d.getFullYear() + step);
      historyAnchor = localDate(d); render(); break
    }
    case 'add-shift':
      state.locations.length ? editLocation(state.locations[0].id, true) : editLocation();
      break;
    case 'upload-document':
      documentUploadModal(); break;
    case 'clear-documents':
      stagedDocumentFiles=[];importModal();break;
    case 'import':
      importModal();
      break;
    case 'export':
      exportModal();
      break;
    case 'previous-day':
    case 'next-day': {
      let d = new Date(selectedDate + 'T12:00:00');
      d.setDate(d.getDate() + (action === 'next-day' ? 1 : -1));
      selectedDate = localDate(d);
      render();
      break
    }
    case 'print-cards':
      document.body.classList.add('printing-cards');
      window.print();
      document.body.classList.remove('printing-cards');
      break;
    case 'board-mode':
    case 'list-mode':
    case 'cards-mode':
      boardMode = action === 'board-mode' ? 'board' : action === 'cards-mode' ? 'cards' : 'list';
      render();
      break;
    case 'start-setup':
      view = 'setup';
      render();
      break;
    case 'new-company':
      newCompany();
      break;
    case 'go-schedule':
      view = 'schedule';
      render();
      break;
    case 'go-settings':
      view = 'settings';
      render();
      break;
    case 'employee-template':
      window.location.href='/api/template?kind=employees'; break;
    case 'location-template':
      window.location.href='/api/template?kind=locations'; break;
    case 'change-import-files':
      importModal(); break;
    case 'template':
      window.location.href = '/api/template';
      break;
    case 'backup':
      window.location.href = '/api/backup?' + branchQuery().slice(1);
      break;
    case 'download-schedule':
      window.location.href = '/api/export?date=' + selectedDate + branchQuery();
      closeModal();
      break;
    case 'print':
      closeModal();
      window.print();
      break;
    case 'sample':
      confirmAction('Return to the sample workspace?',
        'This replaces the live workspace with fictional samples. Approval revisions and the audit log are retained. Download a database backup first.',
        'Load samples', () => act('reset', {
          sample: true
        }, 'Sample workspace loaded.'), true);
      break;
    case 'guide':
      modal('A calmer way to plan the day.', 'Your quick guide to Rosterly.',
        `<div class="feature-list"><p><strong>Set up the essentials</strong><br>Add locations, define shifts with required skills, then import or add employees.</p><p><strong>Plan your day</strong><br>Select a date. Use Daily needs to change staffing counts for that date. Generate the schedule.</p><p><strong>Review and refine</strong><br>Open positions and edit buttons show eligible candidates. The application explains why others cannot be assigned.</p><p><strong>Approve and share</strong><br>Approve the day to preserve a snapshot. Export CSV, or print the schedule to PDF.</p><p><strong>Know the boundaries</strong><br>Each company has its own roster and schedules. Administrators manage team access; schedulers plan days; viewers can review and export. Employee self-service is not included.</p></div>`,
        `<button type="button" class="primary" data-close>Got it</button>`);
      break;
  }
}
document.addEventListener('click', async event => {
  const el = event.target.closest('button');
  if (!el || el.disabled) return;
  try {
    if (el.hasAttribute('data-close')) {
      closeModal();
      return
    }
    if (el.dataset.view) {
      view = el.dataset.view;
      search = '';
      locationFilter = '';
      await loadExtras();
      render();
      return
    }
    if (el.dataset.date) {
      selectedDate = el.dataset.date;
      render();
      return
    }
    if (el.dataset.historyMonth) {
      historyPeriod = 'month'; historyAnchor = el.dataset.historyMonth; render(); return
    }
    if (el.dataset.history) {
      selectedDate = el.dataset.history;
      view = 'schedule';
      render();
      return
    }
    if (el.hasAttribute('data-report-all')) {
      $$(`#report-form [name="${el.dataset.reportAll}"]`).forEach(b => b.checked = el.dataset.on === '1');
      updateMultiLabels();
      return
    }
    if (el.hasAttribute('data-edit-branch')) { branchModal(el.dataset.editBranch); return }
    if (el.hasAttribute('data-branch-remove')) {
      api('/api/branches', {action: 'remove', id: el.dataset.branchRemove}).then(async () => { await load(); closeModal(); render(); toast('Branch removed.') }).catch(error => { const box = $('#modal-error'); if (box) box.innerHTML = `<div class="field-error">${escape(error.message)}</div>`; else toast(error.message, true) });
      return
    }
    if (el.hasAttribute('data-people-show')) {
      peopleShow = el.dataset.peopleShow === peopleShow ? 'all' : el.dataset.peopleShow;
      render();
      return
    }
    if (el.hasAttribute('data-invite')) {
      inviteModal(el.dataset.invite);
      return
    }
    if (el.hasAttribute('data-send-invite')) {
      sendInviteModal(el.dataset.sendInvite);
      return
    }
    if (el.hasAttribute('data-request-decide')) {
      const [id, decision] = el.dataset.requestDecide.split(':');
      act('time_off_decide', {id, decision}, decision === 'approve' ? 'Time off approved.' : 'Request declined.');
      return
    }
    if (el.hasAttribute('data-time-off-remove')) {
      act('time_off_remove', {id: el.dataset.timeOffRemove}, 'Time off removed.');
      return
    }
    if (el.hasAttribute('data-edit-employee')) {
      editEmployee(el.dataset.editEmployee);
      return
    }
    if (el.hasAttribute('data-edit-location')) {
      editLocation(el.dataset.editLocation);
      return
    }
    if (el.hasAttribute('data-address')) {
      const form = $('#modal-form');
      $('#address-input', form).value = el.dataset.address;
      if (el.dataset.lat && el.dataset.lat !== 'undefined') { $('[name="lat"]', form).value = Number(el.dataset.lat).toFixed(6); $('[name="lon"]', form).value = Number(el.dataset.lon).toFixed(6) }
      $('#address-suggestions').innerHTML = '';
      return
    }
    if (el.hasAttribute('data-add-shift')) {
      editLocation(el.dataset.addShift, true);
      return
    }
    if (el.hasAttribute('data-edit-shift')) {
      editShift(el.dataset.editShift);
      return
    }
    if (el.hasAttribute('data-assign')) {
      assignModal(el.dataset.assign);
      return
    }
    if (el.dataset.deleteKind) {
      const {
        deleteKind,
        deleteId
      } = el.dataset;
      confirmAction('Remove this record?',
        `This clears draft schedules. Approved schedules retain their original snapshots.${deleteKind==='locations'?' Removing a location also removes its shift templates and employee preferences.':''}`,
        'Remove record', () => act('delete', {
          kind: deleteKind,
          id: deleteId
        }, 'Record removed.'), true);
      return
    }
    if (el.dataset.userAccess) {
      editUserAccess(el.dataset.userAccess);
      return
    }
    if (el.dataset.userReset) {
      resetUserPassword(el.dataset.userReset);
      return
    }
    if (el.dataset.revision) {
      await openRevision(el.dataset.revision);
      return
    }
    if (el.dataset.action) await perform(el.dataset.action)
  } catch (error) {
    toast(error.message, true)
  }
});
document.addEventListener('change', event => {
  if (event.target.name === 'shift_pick' && event.target.closest('#modal-form')) { const box = $('#modal-form [data-custom-hours]'); box.hidden = event.target.value !== 'custom'; $$('input', box).forEach(i => i.disabled = box.hidden) }
  if (event.target.name === 'salaried' && event.target.closest('#modal-form')) event.target.dataset.touched = '1';
  if (event.target.name === 'level' && event.target.closest('#modal-form')) { const box = $('#modal-form [data-salaried]'); if (box && !box.dataset.touched) box.checked = ['L4', 'L5', 'L6'].includes(event.target.value) }
  if (['level', 'branch', 'all_branches'].includes(event.target.name) && event.target.closest('#modal-form') && $('[data-onboard-access]')) onboardSync(state.employees.find(e => e.id === $('#modal-form [data-delete-id]')?.dataset.deleteId));
  if (event.target.name === 'role' && event.target.closest('#modal-form')) { const box = $('[data-all-branches-box]'); if (box) box.hidden = !['scheduler', 'viewer'].includes(event.target.value) }
  if (event.target.name === 'method' && event.target.closest('#modal-form')) { const box = $('#factor-phone'); if (box) box.hidden = event.target.value !== 'sms' }
  if (event.target.id === 'schedule-date') {
    if (event.target.value) {
      selectedDate = event.target.value;
      render()
    }
  }
  if (event.target.id === 'card-shift') {
    cardShift = event.target.value;
    render()
  }
  if (event.target.id === 'card-location') {
    cardLocation = event.target.value;
    render()
  }
  if (event.target.id === 'location-filter') {
    locationFilter = event.target.value;
    render()
  }
  if (event.target.id === 'history-date') {
    historyAnchor = event.target.value;
    render()
  }
  if (event.target.id === 'timecard-shift') {
    timecardShift = event.target.value;
    render()
  }
  if (event.target.closest?.('#report-form')) {
    const f = $('#report-form');
    if (event.target.name === 'rtype' || event.target.name === 'rbranch') f.requestSubmit();
    if (event.target.name === 'preset' && event.target.value) {
      const [a, b] = quickRange(event.target.value);
      $('[name="start"]', f).value = a; $('[name="end"]', f).value = b;
    }
    if (['start', 'end'].includes(event.target.name)) $('[name="preset"]', f).value = '';
    if (['depot', 'rshift'].includes(event.target.name)) updateMultiLabels();
  }
  if (event.target.dataset?.userBranch) {
    moveBranchModal(event.target.dataset.userBranch, event.target.value);
    return
  }
  if (event.target.id === 'branch-switch') {
    setBranch(event.target.value);
    load().then(loadExtras).then(render).catch(error => toast(error.message, true));
    return
  }
  if (event.target.id === 'role-filter') {
    roleFilter = event.target.value;
    render()
  }
});
document.addEventListener('input', event => {
  if (event.target.id === 'card-search') {
    cardSearch = event.target.value;
    let at = event.target.selectionStart;
    render();
    $('#card-search').focus();
    $('#card-search').setSelectionRange(at, at)
  }
  if (['report-person', 'timecard-search'].includes(event.target.id)) {
    if (event.target.id === 'report-person') reportPerson = event.target.value; else timecardSearch = event.target.value;
    const id = event.target.id, at = event.target.selectionStart;
    render();
    $('#' + id)?.focus();
    $('#' + id)?.setSelectionRange(at, at)
  }
  if (event.target.id === 'people-search') {
    search = event.target.value;
    let at = event.target.selectionStart;
    render();
    $('#people-search').focus();
    $('#people-search').setSelectionRange(at, at)
  }
});
document.addEventListener('submit', async event => {
  if (event.target.id !== 'report-form') return;
  event.preventDefault();
  const form = new FormData(event.target);
  reportRange = {start: form.get('start'), end: form.get('end')};
  const depots = form.getAll('depot'), shifts = form.getAll('rshift');
  if (!depots.length && form.get('rbranch') !== 'all') { toast('Choose at least one depot.', true); return }
  if (!shifts.length) { toast('Choose at least one shift.', true); return }
  reportOpts = {
    type: form.get('rtype') || 'shift',
    depots: depots.length === state.locations.length || form.get('rbranch') === 'all' ? [] : depots,
    shifts: shifts.length === Object.keys(SHIFT_KEYS).length ? [] : shifts,
    split: form.get('split') === 'on',
    allBranches: form.get('rbranch') === 'all'
  };
  try { await loadReport(); render(); } catch (error) { toast(error.message, true) }
});
document.addEventListener('submit', async event => {
  if (event.target.id !== 'audit-form') return;
  event.preventDefault();
  const form = new FormData(event.target);
  auditFilters = {from: form.get('from') || '', to: form.get('to') || '', type: form.get('type') || '', who: form.get('who') || '', q: (form.get('q') || '').trim()};
  if (auditFilters.from && auditFilters.to && auditFilters.from > auditFilters.to) { toast('The From date must be before the To date.', true); return }
  try { await loadAudit(); render(); } catch (error) { toast(error.message, true) }
});
document.addEventListener('change', event => {
  if (event.target.name !== 'preset' || !event.target.closest('#audit-form')) return;
  const range = auditPresetRange(event.target.value);
  if (!range) return;
  const form = event.target.form;
  $('[name="from"]', form).value = range[0];
  $('[name="to"]', form).value = range[1];
});
document.addEventListener('click', async event => {
  const el = event.target.closest('button[data-action="audit-more"],button[data-action="audit-clear"]');
  if (!el) return;
  try {
    if (el.dataset.action === 'audit-clear') { auditFilters = {from: '', to: '', type: '', who: '', q: ''}; await loadAudit() }
    else { el.disabled = true; await loadAudit(true) }
    render();
  } catch (error) { toast(error.message, true) }
});
document.addEventListener('submit', async event => {
  if (event.target.id !== 'labor-form') return;
  event.preventDefault();
  try {
    const form = new FormData(event.target);
    await act('labor_rules', {rules: Object.fromEntries(LABOR_FIELDS.map(([k]) => [k, Number(form.get(k))]))}, 'Break and hours rules saved.')
  } catch (error) {
    toast(error.message, true)
  }
});
document.addEventListener('submit', async event => {
  if (event.target.id !== 'company-form') return;
  event.preventDefault();
  try {
    await act('company', Object.fromEntries(new FormData(event.target)), 'Company details saved.')
  } catch (error) {
    toast(error.message, true)
  }
});
window.addEventListener('focus', async () => {
  if (!authState.user || !state || busy || $('#modal').open) return;
  try {
    await load();
    render()
  } catch {}
});
initialize();

let usersCache = [],
  auditCache = [],
  revisionsCache = [];
async function initialize() {
  try {
    authState = await api('/api/auth/status');
    if (verificationToken) { renderVerificationLink(); return; }
    if (!authState.user) {
      state = null;
      if (joinCompany) { renderEmployeeSignup(); return }
      startPage();
      return
    }
    if (authState.user.must_change) {
      renderPassword();
      return
    }
    if (authState.user.role === 'staff') {
      state = null;
      await renderStaffApp();
      return
    }
    await load();
    await applyNewCompanyProfile();
    selectedDate = new Intl.DateTimeFormat('en-CA', {
      timeZone: state.timezone || 'UTC',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit'
    }).format(new Date());
    if (!state.locations.length && !state.employees.length && authState.user.role === 'admin') view = 'setup';
    if (['setup', 'users', 'audit'].includes(view) && authState.user.role !== 'admin') view = 'schedule';
    await loadExtras();
    render()
  } catch (error) {
    $('#app').innerHTML =
      `<div class="boot"><div class="brandmark">r</div><h2>We couldn’t connect to your workspace.</h2><p>${escape(error.message)}</p>${button('Try again','reload')}</div>`
  }
}

// First visit: a company creates its workspace before anyone can join it.
function startPage() {
  const initial = authState.setup_required && setupToken && authState.setup_enabled;
  if (initial) return renderAuth('setup');
  if (isPhone()) return renderAuth('login');
  if (!authState.has_companies || !memory.get('rosterly-returning')) return renderWelcome();
  renderAuth('login');
}

// Public pages: welcome, company sign-up, sign-in --------------------------

const BRAND = `<span class="brand pub-brand"><span class="brandmark">r</span>rosterly</span>`;
const INDUSTRIES = ['Transit & mobility', 'Logistics & delivery', 'Retail', 'Healthcare', 'Hospitality & events', 'Security services', 'Facilities & cleaning', 'Manufacturing', 'Other'];
const COMPANY_SIZES = ['1–49 employees', '50–249 employees', '250–999 employees', '1,000–4,999 employees', '5,000+ employees'];
const COMMON_ZONES = ['America/Los_Angeles', 'America/Denver', 'America/Phoenix', 'America/Chicago', 'America/New_York', 'America/Anchorage', 'Pacific/Honolulu'];
let signupDraft = {};

function browserZone() {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC' } catch (_) { return 'UTC' }
}
function zoneOptions(selected) {
  let all = [];
  try { all = Intl.supportedValuesOf('timeZone') } catch (_) {}
  const rest = all.filter(z => !COMMON_ZONES.includes(z));
  if (selected && !COMMON_ZONES.includes(selected) && !rest.includes(selected)) rest.unshift(selected);
  const opt = z => `<option value="${escape(z)}" ${z === selected ? 'selected' : ''}>${escape(z.replace(/_/g, ' '))}</option>`;
  return `<optgroup label="United States">${COMMON_ZONES.map(opt).join('')}</optgroup>${rest.length ? `<optgroup label="All time zones">${rest.map(opt).join('')}</optgroup>` : ''}`;
}
function pubSelect(name, label, options, value, help = '') {
  return `<label class="field">${label}<select name="${name}" required><option value="" disabled ${value ? '' : 'selected'}>Choose…</option>${options.map(o => `<option ${o === value ? 'selected' : ''}>${escape(o)}</option>`).join('')}</select>${help ? `<small>${help}</small>` : ''}</label>`;
}

function pubTopbar(kind) {
  const open = !!authState.has_companies, canCreate = !!authState.signup_enabled;
  let right = '';
  if (kind === 'welcome') right = `${open ? '<button type="button" class="pub-link" data-pub="login">Sign in</button>' : ''}${canCreate ? '<button type="button" class="primary pub-cta" data-pub="company">Set up my company</button>' : ''}`;
  if (kind === 'login') right = isPhone() ? '' : canCreate || open ? '<span class="pub-muted">New to Rosterly?</span><button type="button" class="pub-link strong" data-pub="welcome">Get started</button>' : '';
  if (kind === 'signup') right = open ? '<span class="pub-muted">Already have an account?</span><button type="button" class="pub-link strong" data-pub="login">Sign in</button>' : '';
  return `<header class="pub-top"><button type="button" class="pub-home" data-pub="welcome" aria-label="Rosterly home">${BRAND}</button><nav class="pub-nav">${right}</nav></header>`;
}
function pubFooter() {
  return `<footer class="pub-foot"><div>${BRAND}<p>Workforce scheduling for teams that keep cities moving.</p></div><div class="pub-foot-links"><a href="#trust" data-pub="trust">Privacy &amp; security</a><span>Version 6.0</span><span>© ${new Date().getFullYear()} Rosterly</span></div></footer>`;
}
function bindPublic(root = document) {
  [...root.querySelectorAll('[data-pub]')].forEach(el => el.addEventListener('click', event => {
    const go = el.dataset.pub;
    if (go === 'trust') { event.preventDefault(); return $('#trust')?.scrollIntoView({behavior: 'smooth'}) }
    if (go === 'welcome') return renderWelcome(true);
    if (go === 'login') return renderAuth('login');
    if (go === 'company') return renderCompanySignup(1);
    if (go === 'employee') return renderEmployeeSignup();
  }));
}

function productPreview() {
  const cards = [
    ['Maya Torres', 'Zone 1', '4:00pm · 7:15pm', 'Covers Zone 2:', '5:30pm - 5:45pm'],
    ['Jordan Blake', 'Zone 2', '5:30pm · 8:30pm', 'Covers Zone 1:', '4:00pm - 4:15pm'],
    ['Priya Shah', 'Zone 3', '4:30pm · 7:45pm', 'Covers Zone 4:', '6:00pm - 6:15pm'],
    ['Luis Romero', 'Zone 4', '6:00pm · 9:00pm', 'Covers Zone 3:', '4:30pm - 4:45pm'],
    ['Avery Chen', 'Zone 5', '5:00pm · 8:00pm', 'Covers Zone 6:', '6:30pm - 6:45pm'],
    ['Sam Okafor', 'Zone 6', '6:30pm · 9:30pm', 'Covers Zone 5:', '5:00pm - 5:15pm']
  ];
  return `<div class="preview" aria-label="Example of a Rosterly schedule" role="img">
    <div class="preview-bar"><i></i><i></i><i></i><span>Daily schedule</span></div>
    <div class="preview-body">
      <div class="preview-head"><div><small>AFTERNOON · 2:00PM – 11:00PM</small><strong>Central Depot</strong></div><span class="preview-pill">${icon('check')}Approved</span></div>
      <div class="preview-tiles"><div><b>6/6</b><span>Zones covered</span></div><div><b>12</b><span>Breaks planned</span></div><div><b>0</b><span>Gaps</span></div></div>
      <div class="preview-cards">${cards.map(([n, z, b, c, t]) => `<div class="pcard"><div class="pcard-top"><strong>${n}</strong><em>${z}</em></div><p><span>Breaks:</span> ${b}</p><p><span>${c}</span> ${t}</p></div>`).join('')}</div>
    </div>
    <div class="preview-float">${icon('pin')}<div><strong>Clocked in · 1:58pm</strong><small>Inside Central Depot</small></div></div>
  </div>`;
}

function renderWelcome(force = false) {
  const open = !!authState.has_companies, canCreate = !!authState.signup_enabled;
  if (isPhone() || (!canCreate && open && !force)) return renderAuth('login');
  const role = (id, ic, title, text, cta, main) => `<button type="button" class="role-card${main ? ' role-main' : ''}" id="${id}" data-pub="${id === 'welcome-company' ? 'company' : 'employee'}"><span class="role-icon">${icon(ic)}</span><span class="role-text"><strong>${title}</strong><small>${text}</small></span><span class="role-go">${cta}<b>→</b></span></button>`;
  const features = [
    ['sparkle', 'Automatic break cover', 'Every zone stays covered during breaks, and relief duty is shared equally across the team.'],
    ['pin', 'Phone time clock', 'Staff clock in and take breaks only inside their depot, with reminders before each one.'],
    ['alert', 'Call-outs handled', 'Mark a call-out or late arrival and get ranked replacements in seconds.'],
    ['building', 'Branches kept private', 'Each city office sees only its own depots and people. Headquarters sees all.'],
    ['file', 'Reports & Excel', 'Shift, depot and employee summaries with fill rates, ready to export.'],
    ['history', 'Approvals & change log', 'Each shift is approved on its own, and every move is logged with who, when and where.']
  ];
  const steps = [
    ['Create your workspace', 'The owner or administrator sets up the company in two minutes.'],
    ['Add branches, depots and people', 'Enter staffing once per depot and upload your employee list.'],
    ['Generate, approve, clock in', 'Build each shift in one click. Staff see their assignment on their phone.']
  ];
  const trust = [
    ['shield', 'A private workspace for every company', 'Company data is stored separately and never shared between workspaces.'],
    ['lock', 'Role-based access', 'Employees see only their own day. Leads, supervisors and managers get the tools for their level.'],
    ['building', 'Branch-level boundaries', 'A branch can’t see another branch’s data; only headquarters and the admin can.'],
    ['check', 'Passwords are never stored as text', 'Passwords are hashed, and phones can use Face ID or fingerprint instead.']
  ];
  $('#app').innerHTML = `<div class="pub">
    ${pubTopbar('welcome')}
    <section class="pub-hero">
      <div class="hero-copy">
        <span class="hero-pill">${icon('bolt')}Workforce scheduling for operations teams</span>
        <h1>Every shift covered.<br><span>Every break fair.</span></h1>
        <p class="hero-lead">Rosterly builds the daily schedule for every depot, plans break relief so no zone is left empty, and runs the time clock on your team’s phones, all in one private workspace for your company.</p>
        <div class="hero-roles">
          ${canCreate ? role('welcome-company', 'building', 'Set up my company', open ? 'For owners and administrators. Create a new company workspace.' : 'For owners and administrators. Create the workspace first, then add branches, depots and people.', 'Create workspace', true) : ''}
          ${open ? role('welcome-employee', 'people', 'I’m an employee', 'Your company already uses Rosterly. Join it with your company ID.', 'Join my company') : `<div class="role-note">${icon('people')}<span><strong>Employees:</strong> you can join as soon as your company’s workspace is set up. Your manager will share the sign-up link.</span></div>`}
        </div>
        ${open ? `<p class="hero-signin">Already have an account? <button type="button" class="pub-link strong" id="welcome-login" data-pub="login">Sign in</button></p>` : ''}
      </div>
      <div class="hero-visual">${productPreview()}</div>
    </section>
    <section class="pub-stats">
      <div><b>5,000</b><span>employees per workspace</span></div>
      <div><b>500</b><span>depots and locations</span></div>
      <div><b>3</b><span>shifts a day, each approved on its own</span></div>
      <div><b>100%</b><span>of schedule changes logged</span></div>
    </section>
    <section class="pub-section">
      <div class="section-head"><span class="eyebrow">HOW IT WORKS</span><h2>From sign-up to a covered shift in three steps.</h2></div>
      <ol class="pub-steps">${steps.map(([t, d], i) => `<li><span class="step-no">${i + 1}</span><strong>${t}</strong><p>${d}</p></li>`).join('')}</ol>
    </section>
    <section class="pub-section">
      <div class="section-head"><span class="eyebrow">WHAT YOU GET</span><h2>Everything a depot needs, from planning to payroll.</h2></div>
      <div class="pub-features">${features.map(([ic, t, d]) => `<div class="feature"><span class="role-icon">${icon(ic)}</span><strong>${t}</strong><p>${d}</p></div>`).join('')}</div>
    </section>
    <section class="pub-trust" id="trust">
      <div class="section-head"><span class="eyebrow">PRIVACY & SECURITY</span><h2>Built for your company’s data.</h2></div>
      <div class="trust-grid">${trust.map(([ic, t, d]) => `<div>${icon(ic)}<strong>${t}</strong><p>${d}</p></div>`).join('')}</div>
      ${canCreate ? '<button type="button" class="primary pub-cta big" data-pub="company">Set up my company</button>' : ''}
    </section>
    ${pubFooter()}
  </div>`;
  bindPublic();
}

function signupShell(step, inner) {
  const steps = [['Your company', 'Name, industry and time zone'], ['Your account', 'You become the main admin'], ['Ready', 'Add branches, depots and people']];
  return `<div class="pub signup">${pubTopbar('signup')}<div class="signup-wrap">
    <aside class="signup-side"><span class="eyebrow">CREATE YOUR WORKSPACE</span><h2>Set up ${escape(signupDraft.company || 'your company')} on Rosterly.</h2>
      <ol class="signup-steps">${steps.map(([t, d], i) => `<li class="${i + 1 < step ? 'done' : i + 1 === step ? 'now' : ''}"><span>${i + 1 < step ? icon('check') : i + 1}</span><div><strong>${t}</strong><small>${d}</small></div></li>`).join('')}</ol>
      <div class="signup-note">${icon('shield')}<p>Your workspace is private to your company. Employees can only join it with a company ID from your employee list.</p></div>
    </aside>
    <section class="signup-main"><div class="signup-progress"><i style="width:${Math.round(step / 3 * 100)}%"></i></div><small class="signup-count">Step ${step} of 3</small>${inner}</section>
  </div></div>`;
}

function passwordStrength(value) {
  let score = 0;
  if (value.length >= 12) score++;
  if (value.length >= 16) score++;
  if (/[A-Z]/.test(value) && /[a-z]/.test(value)) score++;
  if (/\d/.test(value) || /[^\w\s]/.test(value) || /\s/.test(value)) score++;
  return value.length < 12 ? 0 : Math.max(1, score);
}

function renderCompanySignup(step = 1, mode = 'register') {
  if (step === 1) {
    if (!signupDraft.timezone) signupDraft.timezone = browserZone();
    $('#app').innerHTML = signupShell(1, `<form id="company-step" class="auth-form signup-form"><h1>Tell us about your company.</h1><p>This is the name your managers and employees will see.</p><div id="auth-error" role="alert"></div>
      ${field('company', 'Company name', signupDraft.company || '', 'text', '', 'required maxlength="180" autocomplete="organization" placeholder="e.g. Veydapure"')}
      <div class="name-row">${pubSelect('industry', 'Industry', INDUSTRIES, signupDraft.industry)}${pubSelect('size', 'Company size', COMPANY_SIZES, signupDraft.size)}</div>
      <label class="field">Time zone<select name="timezone" required>${zoneOptions(signupDraft.timezone)}</select><small>Shift times, reminders and auto-approval use this time zone. Branches can be changed later.</small></label>
      <button class="primary" type="submit">Continue</button></form>`);
    bindPublic();
    $('#company-step').onsubmit = event => {
      event.preventDefault();
      Object.assign(signupDraft, Object.fromEntries(new FormData(event.target)));
      renderCompanySignup(2, mode);
    };
    return;
  }
  if (step === 2) {
    $('#app').innerHTML = signupShell(2, `<form id="auth-form" class="auth-form signup-form"><h1>Create your admin account.</h1><p>You’ll manage ${escape(signupDraft.company)}’s workspace and invite your team.${authState.trial_mode ? ' Local trial: No email verification needed.' : ''}</p><div id="auth-error" role="alert"></div>
      <div class="name-row">${field('first_name', 'First name', signupDraft.first_name || '', 'text', '', 'required maxlength="80" autocomplete="given-name"')}${field('last_name', 'Last name', signupDraft.last_name || '', 'text', '', 'required maxlength="80" autocomplete="family-name"')}</div>
      ${field('email', authState.trial_mode ? 'Work email' : 'Corporate email', signupDraft.email || '', 'email', authState.trial_mode ? '' : 'Approved corporate domains: ' + escape((authState.approved_domains || []).join(', ')) + '. Personal email accounts are not permitted.', 'required autocomplete="username" maxlength="254"')}
      <label class="field">Password<input name="password" type="password" required minlength="12" maxlength="256" autocomplete="new-password"><span class="strength" data-score="0"><i></i><i></i><i></i><i></i></span><small id="strength-text">At least 12 characters. A long, unique passphrase works well.</small></label>
      ${field('confirm', 'Confirm password', '', 'password', '', 'required minlength="12" maxlength="256" autocomplete="new-password"')}
      <div class="signup-actions"><button type="button" class="ghost" id="signup-back">Back</button><button class="primary" type="submit">${authState.trial_mode ? 'Create company workspace' : 'Create workspace & verify email'}</button></div></form>`);
    bindPublic();
    const form = $('#auth-form');
    $('#signup-back').onclick = () => { Object.assign(signupDraft, {first_name: $('[name=first_name]', form).value, last_name: $('[name=last_name]', form).value, email: $('[name=email]', form).value}); renderCompanySignup(1, mode) };
    const pw = $('[name=password]', form);
    pw.addEventListener('input', () => {
      const score = passwordStrength(pw.value);
      $('.strength', form).dataset.score = score;
      $('#strength-text').textContent = pw.value.length < 12 ? 'At least 12 characters. A long, unique passphrase works well.' : ['', 'Okay', 'Good', 'Strong', 'Very strong'][score] + ' password';
    });
    form.onsubmit = async event => {
      event.preventDefault();
      const b = $('[type="submit"]', form);
      b.disabled = true;
      const data = Object.fromEntries(new FormData(form));
      try {
        if (data.password !== data.confirm) throw Error('The passwords do not match.');
        const payload = {company: signupDraft.company, name: `${data.first_name} ${data.last_name}`.trim(), email: data.email, password: data.password};
        if (mode === 'setup') payload.token = setupToken;
        const registration = await api(mode === 'setup' ? '/api/auth/setup' : '/api/auth/register', payload);
        setupToken = ''; authState.setup_required = false; authState.has_companies = true;
        memory.set('rosterly-returning', '1');
        memory.set('rosterly-new-company', JSON.stringify({company: signupDraft.company, timezone: signupDraft.timezone, industry: signupDraft.industry, size: signupDraft.size, email: data.email.toLowerCase()}));
        if (registration.verification_required) { signupDraft = {}; renderVerification(data.email); return; }
        authState = {...authState, ...await api('/api/auth/login', {email: data.email, password: data.password})};
        signupDraft.first_name = data.first_name;
        renderCompanySignup(3, mode);
      } catch (error) {
        if (error.code === 'email_verification_required') { renderVerification(data.email, error.message); return; }
        $('#auth-error').innerHTML = `<div class="field-error">${escape(error.message)}</div>`;
      } finally { b.disabled = false }
    };
    return;
  }
  const next = [['building', 'Add your branches', 'City offices such as Los Angeles or San Francisco. Optional with one location.'], ['pin', 'Add your depots', 'Zones and staffing for each shift, entered once.'], ['people', 'Add your people', 'Upload your employee list, then invite managers.']];
  $('#app').innerHTML = signupShell(3, `<div class="auth-form signup-form ready"><span class="ready-mark">${icon('check')}</span><h1>${escape(signupDraft.company)} is ready.</h1><p>Welcome, ${escape(signupDraft.first_name || '')}. You’re the main admin of this workspace. Here’s what comes next:</p>
    <ul class="ready-list">${next.map(([ic, t, d]) => `<li><span class="role-icon">${icon(ic)}</span><div><strong>${t}</strong><small>${d}</small></div></li>`).join('')}</ul>
    <button class="primary" type="button" id="open-workspace">Open my workspace</button></div>`);
  $('#open-workspace').onclick = async () => {
    signupDraft = {};
    view = 'setup'; usersCache = []; auditCache = []; revisionsCache = [];
    await initialize();
  };
}

// Company details chosen during sign-up are saved the first time the new admin opens the workspace.
async function applyNewCompanyProfile() {
  let saved;
  try { saved = JSON.parse(memory.get('rosterly-new-company') || 'null') } catch (_) { saved = null }
  if (!saved || authState.user?.role !== 'admin' || String(authState.user.email || '').toLowerCase() !== saved.email) return;
  memory.set('rosterly-new-company', '');
  try {
    await api('/api/action', {version: state.version, action: 'company', data: {company: state.company || saved.company, timezone: saved.timezone || state.timezone, industry: saved.industry || '', size: saved.size || ''}});
    await load();
  } catch (_) {}
}

function renderAuth(mode = 'login') {
  const initial = authState.setup_required && setupToken && authState.setup_enabled;
  if (initial) mode = 'setup';
  if (mode === 'register' || mode === 'setup') return renderCompanySignup(1, mode);
  if (mode === 'login' && quickUnlockReady()) return renderQuickUnlock();
  const register = false;
  $('#app').innerHTML =
    `<div class="pub signin">${pubTopbar('login')}<div class="signin-wrap"><section class="signin-card"><form id="auth-form" class="auth-form"><span class="eyebrow">${authState.trial_mode?'LOCAL TRIAL':'WELCOME BACK'}</span><h1>Sign in to your workspace.</h1><p>${authState.trial_mode?'Try the full scheduler using any valid email address. No email verification or email delivery. Trial data stays separate from company data.':'Use your verified corporate email to continue.'}</p><div id="auth-error" role="alert"></div>${field('email',authState.trial_mode?'Email address':'Corporate email','','email','','required autocomplete="username" maxlength="254"')}${field('password','Password','','password','','required minlength="1" maxlength="256" autocomplete="current-password"')}<button class="primary" type="submit">Sign in</button>${!authState.trial_mode?'<button type="button" class="ghost" id="resend-email-link">Verify email / resend verification</button>':''}${passkeysSupported()?'<button type="button" id="passkey-login">Sign in with Face ID or fingerprint</button>':''}<div class="signin-divider"><span>or</span></div><button type="button" class="ghost" id="employee-signup">New employee? Create your account</button><p class="help">${authState.trial_mode?'Local trial only. Use sample data and a password you do not use elsewhere.':'Forgot your password? Contact your company administrator.'}</p>${isPhone()?'<p class="help phone-note">Setting up Rosterly for a company? Use a computer to create the company workspace.</p>':''}</form></section><aside class="signin-side">${productPreview()}<p>Schedules, break cover and the time clock for every depot.</p></aside></div></div>`;
  bindPublic();
  $('#switch-login')?.addEventListener('click', () => {
    setupToken = '';
    renderAuth('login')
  });
  $('#switch-register')?.addEventListener('click', () => renderAuth('register'));
  $('#switch-welcome')?.addEventListener('click', () => { setupToken = ''; renderWelcome() });
  $('#resend-email-link')?.addEventListener('click', () => {setupToken='';renderVerification();});
  $('#auth-form').onsubmit = async event => {
    event.preventDefault();
    let b = $('[type="submit"]', event.target);
    b.disabled = true;
    const data = Object.fromEntries(new FormData(event.target));
    try {
      if (register) {
        if (data.password !== data.confirm) throw Error('The passwords do not match.');
        const payload = {company: data.company, name: `${data.first_name||''} ${data.last_name||''}`.trim(), email: data.email, password: data.password};
        if (mode === 'setup') payload.token = setupToken;
        const registration=await api(mode === 'setup' ? '/api/auth/setup' : '/api/auth/register', payload);
        setupToken=''; authState.setup_required=false; authState.has_companies=true;
        memory.set('rosterly-returning', '1');
        if(!registration.verification_required){
          authState = {...authState, ...await api('/api/auth/login', {email: data.email, password: data.password})};
          view = 'setup'; usersCache = []; auditCache = []; revisionsCache = [];
          await initialize();
          toast(`${data.company} workspace is ready. Start with your branches and depots.`);
          return;
        }
        renderVerification(data.email); return;
      }
      let result = await api('/api/auth/login', {
        email: data.email,
        password: data.password
      });
      authState = {
        ...authState,
        ...result
      };
      memory.set('rosterly-returning', '1');
      setupToken = '';
      view = 'schedule';
      usersCache = [];
      auditCache = [];
      revisionsCache = [];
      await initialize()
    } catch (error) {
      if(error.code==='email_verification_required'||(register&&error.status===503&&authState.email_delivery_configured)){setupToken='';authState.setup_required=false;renderVerification(data.email,error.message);}
      else $('#auth-error').innerHTML = `<div class="field-error">${escape(error.message)}</div>`
    } finally {
      b.disabled = false
    }
  };
}

function renderPassword() {
  state = null;
  $('#app').innerHTML =
    `<div class="boot"><div class="auth-form"><div class="brandmark">r</div><h1 style="margin:22px 0 10px">Make this account yours.</h1><p>Replace your temporary password before opening company data.</p><form id="required-password">${passwordFields()}<div id="password-error" role="alert"></div><button class="primary" type="submit">Save password & sign in again</button></form></div></div>`;
  $('#required-password').onsubmit = async event => {
    event.preventDefault();
    try {
      let data = passwordData(new FormData(event.target));
      await api('/api/auth/password', data);
      authState.user = null;
      stagedDocumentFiles=[];
      renderAuth();
      toast('Password changed. Sign in with your new password.')
    } catch (error) {
      $('#password-error').innerHTML = `<div class="field-error">${escape(error.message)}</div>`
    }
  }
}

function passwordFields() {
  return field('current', 'Current password', '', 'password', '',
    'required autocomplete="current-password" maxlength="256"') + field('password', 'New password', '',
    'password', 'Use at least 12 characters.',
    'required minlength="12" maxlength="256" autocomplete="new-password"') + field('confirm',
    'Confirm new password', '', 'password', '',
    'required minlength="12" maxlength="256" autocomplete="new-password"')
}

function passwordData(form) {
  if (form.get('password') !== form.get('confirm')) throw Error('The new passwords do not match.');
  return {
    current: form.get('current'),
    password: form.get('password')
  }
}

function passwordModal() {
  modal('Your account', `${authState.user.email} · ${authState.user.role}`,
    `<div id="passkey-panel"></div><p style="margin:16px 0">Changing your password signs out all of your sessions.</p>${passwordFields()}`,
    null, async form => {
      await api('/api/auth/password', passwordData(form));
      closeModal();
      authState.user = null;
      stagedDocumentFiles=[];
      state = null;
      renderAuth();
      toast('Password changed. Sign in again.')
    });
  accountPasskeys().then(html => { const panel = $('#passkey-panel'); if (panel) panel.innerHTML = html; }).catch(() => {});
}
async function loadExtras() {
  if (view === 'users') { usersCache = (await api('/api/users')).users; await loadFactor() }
  if (view === 'audit') { await loadAudit(); if (authState.user.role === 'admin' && !usersCache.length) usersCache = (await api('/api/users')).users }
  if (view === 'revisions' || view === 'history') revisionsCache = (await api('/api/revisions')).revisions;
  if (view === 'reports') await loadReport();
  if (view === 'board') await loadBoard();
  if (view === 'timecards') await loadTimecards();
  if (view === 'employees' && authState.user?.role !== 'staff') await loadPeopleStatus();
}

// 4.0 reports: coverage, open positions, live changes and break checks over a date range.
let reportRange = null, reportCache = null, reportOpts = {type: 'shift', depots: [], shifts: [], split: false};
const reportQuery = () => {
  const range = reportRange || defaultRange();
  return 'start=' + encodeURIComponent(range.start) + '&end=' + encodeURIComponent(range.end) +
    (reportOpts.depots.length ? '&depots=' + encodeURIComponent(reportOpts.depots.join(',')) : '') +
    (reportOpts.shifts.length ? '&shifts=' + encodeURIComponent(reportOpts.shifts.join(',')) : '') +
    (reportOpts.type === 'depot' && reportOpts.split ? '&split=1' : '') +
    (reportOpts.allBranches ? '&branch=all' : '') + branchQuery();
};
function updateMultiLabels() {
  const f = $('#report-form');
  if (!f) return;
  const box = (name, all, label) => {
    const boxes = $$(`[name="${name}"]`, f), on = boxes.filter(b => b.checked);
    const text = multiLabel(on.length, boxes.length, all, on[0] ? label(on[0]) : '');
    const t = $(`[data-multi="${name}"] .multi-text`, f); if (t) t.textContent = text;
  };
  box('depot', 'All depots', b => b.closest('label').querySelector('span').firstChild.textContent);
  box('rshift', 'All shifts', b => b.closest('label').querySelector('span').firstChild.textContent);
}
document.addEventListener('click', event => {
  $$('details.multi[open]').forEach(d => { if (!d.contains(event.target)) d.open = false });
});
function quickRange(kind) {
  const iso = x => x.getFullYear() + '-' + String(x.getMonth() + 1).padStart(2, '0') + '-' + String(x.getDate()).padStart(2, '0');
  const today = new Date(); today.setHours(12);
  const add = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x };
  const monday = add(today, -((today.getDay() + 6) % 7));
  return {
    today: [today, today], yesterday: [add(today, -1), add(today, -1)], week: [monday, add(monday, 6)],
    lastweek: [add(monday, -7), add(monday, -1)], month: [new Date(today.getFullYear(), today.getMonth(), 1, 12), new Date(today.getFullYear(), today.getMonth() + 1, 0, 12)],
    last30: [add(today, -29), today]
  }[kind].map(iso);
}
function defaultRange() {
  const d = new Date(selectedDate + 'T12:00:00');
  const monday = new Date(d); monday.setDate(d.getDate() - (d.getDay() + 6) % 7);
  const sunday = new Date(monday); sunday.setDate(monday.getDate() + 6);
  const iso = x => x.getFullYear() + '-' + String(x.getMonth() + 1).padStart(2, '0') + '-' + String(x.getDate()).padStart(2, '0');
  return {start: iso(monday), end: iso(sunday)};
}
async function loadReport() {
  reportRange = reportRange || defaultRange();
  reportCache = await api('/api/reports?' + reportQuery());
}
function reportTable(rows, columns, totals = null) {
  if (!rows.length) return '<div class="report-empty">' + icon('grid') + '<strong>No data for this selection</strong><p>Try a wider date range, or other depots and shifts.</p></div>';
  const cell = (row, k, foot) => {
    const v = row[k];
    if (k === 'fill_rate') {
      const n = Number(v), tone = n >= 98 ? 'good' : n >= 90 ? 'warn' : 'bad';
      return `<td class="num"><span class="fill"><span class="fill-bar ${tone}"><i style="width:${Math.max(0, Math.min(100, n))}%"></i></span>${escape(String(v))}%</span></td>`;
    }
    if (k === 'status') return `<td><span class="status-pill ${String(v).startsWith('Approved') ? 'green' : 'grey'}"><i></i>${escape(v)}</span></td>`;
    const numeric = typeof v === 'number';
    return `<td class="${numeric ? 'num' : ''}">${foot && !numeric ? `<strong>${escape(String(v ?? ''))}</strong>` : escape(String(v ?? ''))}</td>`;
  };
  return `<div class="table-scroll"><table class="report-table"><thead><tr>${columns.map(([k, label]) => `<th class="${typeof rows[0][k] === 'number' || k === 'fill_rate' ? 'num' : ''}">${escape(label)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${columns.map(([k]) => cell(r, k)).join('')}</tr>`).join('')}</tbody>${totals && rows.length > 1 ? `<tfoot><tr>${columns.map(([k]) => totals[k] === undefined ? '<td></td>' : cell(totals, k, true)).join('')}</tr></tfoot>` : ''}</table></div>`;
}
let reportPerson = '';
const REPORT_HELP = {
  shift: 'One row per shift per day: how many positions it needed, how many were filled, minutes a zone had nobody, moves made during the shift, call-outs, late arrivals, early leavers, break problems and whether it was approved.',
  depot: 'One row per depot for the days and shifts you chose (or one row per depot per shift when comparing shifts): positions, fill rate, uncovered zone minutes and stand-ins (people working outside their own role).',
  person: 'One row per employee: shifts worked, hours, stand-in duty, times moved, called out, late, left early and break exceptions.',
  changes: 'Every change made during shifts: who was moved, from where to where, when, and by whom.'
};
const REPORT_TYPES = [
  ['shift', 'Shift summary', 'calendar'],
  ['depot', 'Depot summary', 'pin'],
  ['person', 'Employee summary', 'people'],
  ['changes', 'Change log', 'history']
];
const REPORT_PRESETS = [['', 'Custom range'], ['today', 'Today'], ['yesterday', 'Yesterday'], ['week', 'This week'], ['lastweek', 'Last week'], ['month', 'This month'], ['last30', 'Last 30 days']];
const multiLabel = (on, total, all, one) => on === total ? all : on === 0 ? 'None selected' : on === 1 ? one : on + ' of ' + total;
function renderReports() {
  const r = reportCache, range = reportRange || defaultRange(), o = reportOpts;
  const q = reportQuery();
  const link = (section, label, cls = 'button') => `<a class="${cls}" href="/api/reports/export?${q}&section=${section}">${icon('download')}${label}</a>`;
  const section = {shift: 'days', depot: 'depots', person: 'people', changes: 'changes'}[o.type];
  const top = heading('ANALYTICS', 'Reports',
    'Coverage, staffing and shift performance for any depot, shift and date range.',
    link('xlsx', 'Export to Excel') + button('Print', 'print-report', 'print'));
  const depotOn = l => !o.depots.length || o.depots.includes(l.id);
  const shiftOn = k => !o.shifts.length || o.shifts.includes(k);
  const depotsOn = state.locations.filter(depotOn), shiftsOn = Object.entries(SHIFT_KEYS).filter(([, k]) => shiftOn(k));
  const multi = (name, label, summary, items) => `<div class="rf-field"><span class="rf-label">${label}</span><details class="multi" data-multi="${name}"><summary><span class="multi-text">${escape(summary)}</span>${icon('chevron')}</summary><div class="multi-menu"><div class="multi-actions"><button type="button" class="link-button" data-report-all="${name}" data-on="1">Select all</button><button type="button" class="link-button" data-report-all="${name}" data-on="0">Clear</button></div>${items}</div></details></div>`;
  const item = (name, value, label, sub, on) => `<label class="multi-item"><input type="checkbox" name="${name}" value="${escape(value)}" ${on ? 'checked' : ''}><span>${escape(label)}${sub ? `<small>${escape(sub)}</small>` : ''}</span></label>`;
  const builder = `<form id="report-form" class="panel report-filters">
    <div class="rf-tabs" role="tablist">${REPORT_TYPES.map(([k, label, ic]) => `<label class="rf-tab"><input type="radio" name="rtype" value="${k}" ${o.type === k ? 'checked' : ''}><span>${icon(ic)}${label}</span></label>`).join('')}</div>
    <div class="rf-row">
      <div class="rf-field"><span class="rf-label">Date range</span><div class="rf-dates"><select name="preset" aria-label="Date preset">${REPORT_PRESETS.map(([k, l]) => `<option value="${k}">${k ? l : 'Pick dates'}</option>`).join('')}</select><input type="date" name="start" value="${escape(range.start)}" required aria-label="From"><span class="rf-sep">to</span><input type="date" name="end" value="${escape(range.end)}" required aria-label="To"></div></div>
      ${branchInfo.all_branches && branchInfo.branches.length > 1 ? `<div class="rf-field"><span class="rf-label">Branch</span><select name="rbranch" class="rf-select"><option value="">${escape(branchLabel())}</option><option value="all" ${o.allBranches ? 'selected' : ''}>All branches (${branchInfo.branches.length})</option></select></div>` : ''}
      ${o.allBranches ? '' : multi('depot', 'Depots', multiLabel(depotsOn.length, state.locations.length, 'All depots', depotsOn[0]?.name || ''), state.locations.map(l => item('depot', l.id, l.name, l.depot_type || '', depotOn(l))).join(''))}
      ${multi('rshift', 'Shifts', multiLabel(shiftsOn.length, 3, 'All shifts', shiftsOn[0]?.[0] || ''), Object.entries(SHIFT_KEYS).map(([n, k]) => item('rshift', k, n, SHIFT_HOURS[n], shiftOn(k))).join(''))}
      <label class="rf-toggle" ${o.type === 'depot' ? '' : 'hidden'}><input type="checkbox" name="split" ${o.split ? 'checked' : ''}><span class="switch"></span>Break down by shift</label>
      <button type="submit" class="primary rf-apply">Apply</button>
    </div></form>`;
  if (!r) return top + builder;
  const pq = reportPerson.trim().toLowerCase();
  const mine = rows => !pq ? rows : rows.filter(x => String(x.employee || '').toLowerCase().includes(pq));
  const s = r.summary;
  const list = v => Array.isArray(v) ? v.join(', ') : v;
  const tiles = [
    ['Fill rate', s.fill_rate + '%', s.filled + ' of ' + s.positions + ' positions filled', s.fill_rate >= 98 ? 'good' : s.fill_rate >= 90 ? 'warn' : 'bad'],
    ['Open positions', s.open, 'across ' + s.shifts + ' shift' + (s.shifts === 1 ? '' : 's'), s.open ? 'warn' : 'good'],
    ['Uncovered time', hoursText(s.gap_minutes), 'zone time without cover', s.gap_minutes ? 'warn' : 'good'],
    ['Shift changes', s.moves, s.call_outs + ' call-outs · ' + s.late + ' late · ' + s.left_early + ' left early', ''],
    ['Break exceptions', s.break_issues, 'meal or rest periods to review', s.break_issues ? 'bad' : 'good'],
    ['Auto-approved', s.auto_approved, 'shifts approved at shift end', '']
  ];
  const type = REPORT_TYPES.find(t => t[0] === o.type);
  const search = ['person', 'changes'].includes(o.type) ? `<div class="searchbox">${icon('search')}<input id="report-person" type="search" value="${escape(reportPerson)}" placeholder="Search employee" aria-label="Search employee"></div>` : '';
  const bcol = s.branches_shown ? [['branch', 'Branch']] : [];
  const total = rows => {
    const t = {positions: 0, filled: 0, open: 0, gap_minutes: 0, stand_ins: 0, moves: 0, call_outs: 0, late: 0, left_early: 0, break_issues: 0};
    rows.forEach(x => Object.keys(t).forEach(k => t[k] += Number(x[k] || 0)));
    t.fill_rate = t.positions ? Math.round(1000 * t.filled / t.positions) / 10 : 100;
    return t;
  };
  const table = {
    shift: () => reportTable(r.days.map(x => ({...x, date: shortDate(x.date)})), [...bcol,['date','Date'],['shift','Shift'],['positions','Positions'],['filled','Filled'],['open','Open'],['fill_rate','Fill rate'],['gap_minutes','Uncovered (min)'],['moves','Moves'],['call_outs','Call-outs'],['late','Late'],['left_early','Left early'],['break_issues','Break exceptions'],['status','Status']], {...total(r.days), date: 'Total', shift: r.days.length + ' shifts'}),
    depot: () => reportTable(r.depots, [...bcol,['depot','Depot'],...(o.split ? [['shift','Shift']] : []),['positions','Positions'],['filled','Filled'],['open','Open'],['fill_rate','Fill rate'],['gap_minutes','Uncovered (min)'],['stand_ins','Stand-ins']], {...total(r.depots), depot: 'Total'}),
    person: () => reportTable(mine(r.people), [...bcol,['employee','Employee'],['shifts','Shifts'],['hours','Hours'],['stand_in','Stand-in duty'],['moved','Moved'],['called_out','Called out'],['late','Late'],['left_early','Left early'],['break_issues','Break exceptions']]),
    changes: () => reportTable(mine(r.changes).slice(-500).reverse().map(c => ({...c, at: c.at ? whenOf(c.at) : ''})), [...bcol,['at','Time'],['shift','Shift'],['kind','Change'],['employee','Employee'],['source','From'],['target','To'],['note','Note'],['by','By']])
  }[o.type]();
  const scope = `<div class="report-scope">${s.branches_shown ? `<span>${escape(s.branches_shown.join(', '))}</span>` : branchInfo.branches.length ? `<span>${escape(branchLabel())}</span>` : ''}<span>${escape(shortDate(s.start))}${s.start !== s.end ? ' – ' + escape(shortDate(s.end)) : ''}</span><span>${escape(list(s.depots_shown))}</span><span>${escape(list(s.shifts_shown))}</span></div>`;
  return top + builder +
    `<div class="stats report-tiles">${tiles.map(([a, b, c, tone]) => `<article class="stat kpi ${tone}"><div class="stat-top">${escape(a)}</div><div class="stat-number">${escape(String(b))}</div><div class="stat-foot">${escape(c)}</div></article>`).join('')}</div>` +
    `<div class="panel report-result"><div class="panel-heading"><div><h2>${escape(type[1])}</h2>${scope}</div><div class="actions">${search}${link(section, 'CSV', 'button ghost-button')}</div></div>${table}<p class="report-note">${REPORT_HELP[o.type]}</p></div>`;
}

function renderUsers() {
  const link = (authState.public_origin || location.origin) + '/#join=' + encodeURIComponent(authState.user.company_id || '');
  const refs = new Set(usersCache.map(u => u.employee_ref).filter(Boolean));
  const noAccount = (state?.employees || []).filter(e => e.external_id && !refs.has(e.external_id));
  const waiting = usersCache.filter(u => u.requested_level);
  const rest = usersCache.filter(u => !u.requested_level).sort((a, b) => (a.role === 'staff') - (b.role === 'staff') || naturalCompare(a.name, b.name));
  const branchCell = u => !branchInfo.branches.length ? '' : `<td>${u.role === 'admin' ? '<span class="muted">All branches</span>' : u.role === 'staff' ? `<span>${escape(branchInfo.branches.find(b => b.id === u.branch)?.name || branchInfo.branches.find(b => b.hq)?.name || '')}</span><small>From the employee list</small>` : `<select data-user-branch="${escape(u.id)}" aria-label="Branch for ${escape(u.name)}">${branchInfo.branches.map(b => `<option value="${escape(b.id)}" ${(u.branch || branchInfo.branches.find(x => x.hq)?.id) === b.id ? 'selected' : ''}>${escape(b.name)}${b.hq ? ' (HQ, sees all)' : ''}</option>`).join('')}</select>`}</td>`;
  const row = (u, i) => `<tr class="${u.requested_level ? 'row-waiting' : ''}"><td><div class="person-cell">${avatar(u.name,i)}<div><strong>${escape(u.name)}</strong><small>${escape(u.email)}${u.employee_ref?' · ID '+escape(u.employee_ref):''}</small></div></div></td><td><span class="badge purple">${u.role==='staff'?'Staff app':u.role==='admin'?'Administrator':u.role==='scheduler'?'Lead / manager':'View only'}</span> <span class="badge">${escape(u.effective_level||'')}</span>${u.all_branches && u.role !== 'admin' ? ' <span class="badge green">All branches</span>' : ''}${u.requested_level?`<small class="emp-gap">Asks for ${escape(u.requested_level)} manager access. Approve with Edit access.</small>`:''}</td><td><span class="badge ${u.active?'green':''}">${u.active?'Active':'Disabled'}</span>${authState.trial_mode?'':u.email_verified_at?'<small>Email verified</small>':'<small>Waiting for email verification</small>'}${u.must_change?'<small>Temporary password</small>':''}</td>${branchCell(u)}<td>${u.id===authState.user.id?'<span class="muted">You</span>':`<button data-user-access="${u.id}">Edit access</button> <button data-user-reset="${u.id}">Reset password</button>`}</td></tr>`;
  return heading('THE RIGHT ACCESS', 'Who can sign in, and what they can do.',
      'Staff (L1–L3) see their own assignment and clock in on their phone. Leads and managers (L4–L6) plan days and fix time cards; L5 and L6 also see live flags. Administrators manage the company.', button(
        'Add team member', 'add-user', 'plus', 'class="primary"')) +
    `<div class="panel"><div class="panel-heading"><div><h2>Employee sign-up link</h2><p>Send this link to your staff. It opens the sign-up form with your company already chosen, asking for their ${escape(state?.company || 'company')} ID.</p></div></div><div class="settings-body link-row"><input id="join-link" readonly value="${escape(link)}" aria-label="Employee sign-up link">${button('Copy link', 'copy-join-link', 'download', 'class="primary"')}</div></div>
    <div class="panel admin-id"><div class="panel-heading"><div><h2>Your admin ID</h2><p>${authState.user.employee_ref ? `Linked to Company ID <strong>${escape(authState.user.employee_ref)}</strong>. Every access change, password reset, branch move and new account asks for this ID and your password.` : 'Link your own Company ID. Every access change will then ask for it and your password, so only you can change access, even on an unlocked computer.'}</p></div>${authState.user.employee_ref ? `<span class="badge green">${icon('check')}Protected</span>` : button('Link my Company ID', 'link-company-id', 'shield', 'class="primary"')}</div>${authState.user.employee_ref ? `<div class="settings-body factor-row"><div><strong>Extra verification</strong><span class="badge ${myFactor?.method ? 'green' : ''}">${escape(myFactor?.label || 'Off')}</span>${myFactor?.method ? `<small>${myFactor.method === 'totp' ? 'Code from your authenticator app' : 'Code sent to ' + escape(myFactor.destination)} on every access change.</small>` : '<small>Optional. Add an email, text message or authenticator app code to every access change.</small>'}</div>${button('Advanced options', 'factor-options', 'settings')}</div>` : ''}</div>
    <div class="stats">${[['Accounts', usersCache.length, 'people can sign in'], ['Waiting for approval', waiting.length, 'manager access requests'], ['Staff without an account', noAccount.length, 'on the employee list, not signed up yet'], ['Disabled', usersCache.filter(u => !u.active).length, 'cannot sign in']].map(([l, n, f]) => `<article class="stat"><div class="stat-top">${l}</div><div class="stat-number">${n}</div><div class="stat-foot">${f}</div></article>`).join('')}</div>
    ${waiting.length ? `<div class="panel"><div class="panel-heading"><h2>Waiting for your approval</h2><span class="badge amber">${waiting.length}</span></div><div class="table-scroll"><table><tbody>${waiting.map(row).join('')}</tbody></table></div></div>` : ''}
    <div class="panel table-scroll"><table><thead><tr><th>Team member</th><th>Access</th><th>Status</th>${branchInfo.branches.length ? '<th>Branch</th>' : ''}<th></th></tr></thead><tbody>${rest.map(row).join('')}</tbody></table></div>
    ${noAccount.length ? `<details class="panel more-list"><summary>${noAccount.length} employees have not created an account yet</summary><div class="table-scroll"><table><tbody>${noAccount.slice(0, 200).map(e => `<tr><td><strong>${escape(e.name)}</strong><small>ID ${escape(e.external_id)}</small></td><td>${escape(e.title || '')}</td></tr>`).join('')}</tbody></table></div></details>` : ''}
    <div class="notice purple">${icon('shield')}When someone leaves, disable their account with Edit access. They lose access straight away, and their past time cards and approvals stay on record.</div>`
}

function confirmFields() {
  if (!authState.user.employee_ref) return `<div class="confirm-box missing">${icon('shield')}<div><strong>Link your Company ID first</strong><p>Access changes need your own Company ID and password. Link your ID once on Team access, under Your admin ID.</p></div></div>`;
  const m = myFactor?.method;
  const codeRow = !m ? '' : `<div class="confirm-code">${field('confirm_code', m === 'totp' ? 'Code from your authenticator app' : m === 'sms' ? 'Code from your text message' : 'Code from your email', '', 'text', '', 'required inputmode="numeric" autocomplete="one-time-code" maxlength="7" placeholder="6 digits"')}${m === 'totp' ? '' : button('Send code', 'send-confirm-code', m === 'sms' ? 'message' : 'mail')}</div><p class="code-note" id="code-note">${m === 'totp' ? 'Open the app and type the 6-digit code shown for Rosterly.' : `Click Send code. It goes to ${escape(myFactor.destination)} and works for 10 minutes.`}</p>`;
  return `<fieldset class="confirm-box"><legend>${icon('shield')}Confirm it’s you</legend><p>Every access change needs your own Company ID and password${m ? ', and a code' : ''}.</p><div class="confirm-grid">${field('confirm_id', 'Your Company ID', '', 'text', '', 'required maxlength="64" autocomplete="off"')}${field('confirm_password', 'Your password', '', 'password', '', 'required maxlength="256" autocomplete="current-password"')}</div>${codeRow}</fieldset>`;
}
const confirmData = form => ({confirm_id: form.get('confirm_id') || '', confirm_password: form.get('confirm_password') || '', confirm_code: form.get('confirm_code') || ''});
let myFactor = null;
async function loadFactor() { myFactor = authState.user.employee_ref ? await api('/api/account/second-factor') : null }
const FACTOR_CHOICES = [
  ['email', 'mail', 'Email code', 'A 6-digit code is emailed to your company email (the one on People and your sign-in) each time.'],
  ['sms', 'message', 'Text message code', 'A 6-digit code is texted to your mobile each time.'],
  ['totp', 'shield', 'Authenticator app', 'Google or Microsoft Authenticator shows a new code every 30 seconds. Works offline.']
];
function codeSentNote(result) {
  return result.trial_code ? `Local trial: nothing is sent. Your code is <strong class="trial-code">${escape(result.trial_code)}</strong>` : `Code sent to ${escape(result.sent_to)}. It works for 10 minutes.`;
}
function factorModal() {
  const f = myFactor || {};
  const choice = ([k, i, label, help]) => `<label class="factor-choice ${f.method === k ? 'current' : ''}"><input type="radio" name="method" value="${k}" ${(f.method || 'email') === k ? 'checked' : ''} ${k === 'email' && !f.email_ready || k === 'sms' && !f.sms_ready ? 'disabled' : ''}><span class="factor-icon">${icon(i)}</span><span><strong>${label}${f.method === k ? ' <em>On now</em>' : ''}</strong><small>${help}${k === 'email' && !f.email_ready ? ' Needs company email set up.' : ''}${k === 'sms' && !f.sms_ready ? ' Needs an SMS service set up.' : ''}</small></span></label>`;
  modal('Advanced options: extra verification', 'Add a code to every access change, on top of your Company ID and password.',
    `<div class="factor-choices">${FACTOR_CHOICES.map(choice).join('')}</div><div id="factor-phone" ${(f.method || 'email') === 'sms' ? '' : 'hidden'}>${field('phone', 'Mobile number for codes', f.people_phone || '', 'tel', f.people_phone ? 'Your work phone from People. A code is sent to it to prove it’s yours.' : 'No work phone on your People row yet. Type your mobile, for example (213) 555-0147.', 'maxlength="20" autocomplete="tel"')}</div>${confirmFields()}${f.method ? `<div class="factor-off">${button('Turn off extra verification', 'factor-off', 'close')}</div>` : ''}`,
    '<button type="button" data-close>Cancel</button><button type="submit" class="primary">Continue</button>',
    async form => {
      const method = form.get('method');
      const result = await api('/api/account/second-factor/start', {method, phone: form.get('phone') || '', ...confirmData(form)});
      factorFinishModal(result);
    });
}
function factorFinishModal(r) {
  const label = FACTOR_CHOICES.find(c => c[0] === r.method)[2];
  const body = r.method === 'totp'
    ? `<ol class="factor-steps"><li>Open Google Authenticator, Microsoft Authenticator or any authenticator app on your phone.</li><li>Tap <strong>+</strong> and scan this QR code.</li><li>Type the 6-digit code the app shows.</li></ol><div class="factor-qr">${r.qr}</div><p class="code-note">Can’t scan? Enter this key in the app: <code>${escape(r.secret.match(/.{1,4}/g).join(' '))}</code></p>`
    : `<p class="code-note">${codeSentNote(r)}</p>`;
  modal(`Turn on ${label.toLowerCase()}`, 'Type the code to finish.',
    `${body}${field('code', '6-digit code', '', 'text', '', 'required inputmode="numeric" autocomplete="one-time-code" maxlength="7" placeholder="123456"')}`,
    '<button type="button" data-close>Cancel</button><button type="submit" class="primary">Turn on</button>',
    async form => {
      const done = await api('/api/account/second-factor/finish', {code: form.get('code')});
      await loadFactor();
      closeModal();
      render();
      toast(`${done.label} is on. Every access change will ask for a code.`);
    });
}
function linkCompanyIdModal() {
  modal('Link your Company ID', 'Your ID from the employee list, used to confirm access changes.',
    `${field('work_id', `Your ${escape(state?.company || 'company')} ID`, '', 'text', 'It must match your row on People.', 'required maxlength="64" autocomplete="off"')}${field('password', 'Your password', '', 'password', '', 'required maxlength="256" autocomplete="current-password"')}`,
    null, async form => {
      const result = await api('/api/account/company-id', {work_id: form.get('work_id'), password: form.get('password')});
      authState.user.employee_ref = result.employee_ref;
      await loadFactor();
      closeModal();
      render();
      toast('Company ID linked. You will be asked for it on every access change.');
    });
}
function moveBranchModal(id, branch) {
  const u = usersCache.find(x => x.id === id), b = branchInfo.branches.find(x => x.id === branch);
  if (!u) return;
  modal(`Move ${u.name} to ${b?.name || 'another branch'}`, u.email, confirmFields(), null, async form => {
    if (!authState.user.employee_ref) throw new Error('Link your Company ID first.');
    usersCache = (await api('/api/users/branch', {id, branch, ...confirmData(form)})).users;
    closeModal();
    render();
    toast('Branch updated. They see it next time they sign in.');
  });
  $('#modal').addEventListener('close', () => render(), {once: true});
}

function createUserModal() {
  modal('Bring a colleague into the workspace.',
    authState.trial_mode?'Local trial account. No verification email is sent.':'A verification email will be sent. Share the temporary password through a secure channel.',
    `${field('name','Full name','','text','','required maxlength="180"')}${field('email','Email address','','email','','required maxlength="254"')}${selectField('role','Access level',[['viewer','Viewer — review and export'],['scheduler','Scheduler — manage roster and plans'],['admin','Administrator — full company access']],'viewer')}${selectField('level','Level',[['','Not set'],['L4','L4 · lead'],['L5','L5 · supervisor (sees flags)'],['L6','L6 · manager (sees flags)']],'')}${field('password','Temporary password','','password','The user must change this at first sign-in.','required minlength="12" maxlength="256" autocomplete="new-password"')}${confirmFields()}`,
    null, async form => {
      usersCache = (await api('/api/users', Object.fromEntries(form))).users;
      closeModal();
      render();
      toast(authState.trial_mode?'Trial team account created. No verification email is sent.':'Verification email sent. The account stays locked until verified.')
    })
}

function editUserAccess(id) {
  const u = usersCache.find(x => x.id === id);
  if (!u) return;
  modal('Update team access', u.email,
    `${selectField('role','Access level',[...(u.employee_ref?[['staff','Staff app (L1–L3)']]:[]),['viewer','Viewer'],['scheduler','Scheduler (L4+)'],['admin','Administrator']],u.role==='staff'&&u.requested_level?'scheduler':u.role)}${selectField('level','Level',[['','Not set'],...(u.employee_ref?[['L1','L1'],['L2','L2'],['L3','L3']]:[]),['L4','L4 · lead'],['L5','L5 · supervisor (sees flags)'],['L6','L6 · manager (sees flags)']],u.requested_level||u.level||'')}${u.requested_level?`<p class="help">${escape(u.name)} asked for ${escape(u.requested_level)} from the roster. Choose Scheduler with that level to approve.</p>`:''}${branchInfo.branches.length > 1 ? `<label class="check-pill all-branches-pill" data-all-branches-box ${['scheduler','viewer'].includes(u.role) || u.requested_level ? '' : 'hidden'}><input name="all_branches" type="checkbox" ${u.all_branches?'checked':''}>Can see all branches (Branch picker)</label><p class="help" style="margin:6px 0 10px">Off: they only see the branch they work at. The admin always sees every branch.</p>` : ''}<label class="check-pill"><input name="active" type="checkbox" ${u.active?'checked':''}>Account enabled</label><p style="margin-top:15px">Changing access signs out this user’s sessions immediately.</p>${confirmFields()}`,
    null, async form => {
      usersCache = (await api('/api/users/access', {
        id: u.id,
        role: form.get('role'),
        active: form.has('active'),
        level: form.get('level') || null,
        ...(branchInfo.branches.length > 1 ? {all_branches: form.has('all_branches')} : {}),
        ...confirmData(form)
      })).users;
      closeModal();
      render();
      toast('Team access updated.')
    })
}

function resetUserPassword(id) {
  const u = usersCache.find(x => x.id === id);
  if (!u) return;
  modal('Reset a team member’s password', u.email,
    `${field('password','Temporary password','','password','Existing sessions are revoked. The user must change this password.','required minlength="12" maxlength="256" autocomplete="new-password"')}${confirmFields()}`,
    null, async form => {
      await api('/api/users/reset', {
        id: u.id,
        password: form.get('password'),
        ...confirmData(form)
      });
      usersCache = (await api('/api/users')).users;
      closeModal();
      render();
      toast('Password reset. Share the temporary password securely.')
    })
}

let auditData = null, auditFilters = {from: '', to: '', type: '', who: '', q: ''};
const auditQuery = (extra = {}) => Object.entries({...auditFilters, ...extra}).filter(([, v]) => v).map(([k, v]) => k + '=' + encodeURIComponent(v)).join('&') + branchQuery();
async function loadAudit(more = false) {
  const result = await api('/api/audit?' + auditQuery(more && auditData?.next ? {before: auditData.next} : {}));
  auditData = more && auditData ? {...result, events: auditData.events.concat(result.events)} : result;
  auditCache = auditData.events;
}
function auditWhen(iso, zone) {
  const d = new Date(iso);
  try {
    return {day: d.toLocaleDateString(undefined, {timeZone: zone, weekday: 'short', month: 'short', day: 'numeric', year: 'numeric'}),
      time: d.toLocaleTimeString(undefined, {timeZone: zone, hour: 'numeric', minute: '2-digit'})};
  } catch { return {day: d.toLocaleDateString(), time: d.toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'})} }
}
const auditPresetRange = kind => kind ? quickRange(kind) : null;
function renderAudit() {
  const data = auditData || {events: [], next: null, types: [], timezone: state.timezone || 'UTC'};
  const f = auditFilters, zone = data.timezone || 'UTC';
  const people = [...usersCache].sort((a, b) => a.name.localeCompare(b.name));
  const active = Object.values(f).some(Boolean);
  const exportLink = `<a class="button" href="/api/audit/export?${auditQuery()}">${icon('download')}Export to Excel</a>`;
  const filters = `<form id="audit-form" class="panel audit-filters"><div class="filter-bar">
    <label class="field">Quick range<select name="preset">${REPORT_PRESETS.map(([k, l]) => `<option value="${k}">${k ? l : 'Pick dates'}</option>`).join('')}</select></label>
    <label class="field">From<input type="date" name="from" value="${escape(f.from)}"></label>
    <label class="field">To<input type="date" name="to" value="${escape(f.to)}"></label>
    <label class="field">Type<select name="type"><option value="">All events</option>${data.types.map(t => `<option value="${escape(t.id)}" ${f.type === t.id ? 'selected' : ''}>${escape(t.label)}</option>`).join('')}</select></label>
    <label class="field">Person<select name="who"><option value="">Everyone</option>${people.map(u => `<option value="${escape(u.id)}" ${f.who === u.id ? 'selected' : ''}>${escape(u.name)}</option>`).join('')}<option value="system" ${f.who === 'system' ? 'selected' : ''}>Rosterly (automatic)</option></select></label>
    <label class="field grow">Search<input type="search" name="q" maxlength="100" placeholder="Name, depot, date or action" value="${escape(f.q)}"></label>
    <div class="audit-actions"><button class="primary" type="submit">${icon('search')}Apply</button>${active ? button('Clear', 'audit-clear') : ''}</div></div></form>`;
  let lastDay = '';
  const rows = data.events.map(e => {
    const w = auditWhen(e.at, zone);
    const dayRow = w.day !== lastDay ? `<tr class="audit-day"><td colspan="4">${escape(w.day)}</td></tr>` : '';
    lastDay = w.day;
    return dayRow + `<tr><td class="audit-time">${escape(w.time)}</td><td><div class="audit-person">${/^Rosterly/.test(e.who || '') ? '<span class="avatar audit-bot">r</span>' : avatar(e.who || '?', 3)}<span class="audit-who" title="${escape(e.who || '')}">${escape(e.who || 'Unknown')}</span></div></td><td><span class="audit-pill cat-${escape(e.category)}">${escape(e.category_label)}</span></td><td class="audit-text">${escape(e.text)}</td></tr>`;
  }).join('');
  const count = data.events.length;
  return heading('ACCOUNTABILITY, BUILT IN', 'Audit log',
      'Every sign-in, access change, schedule change, time card edit and time-off decision, in plain English. Records cannot be edited and survive workspace resets.', exportLink) +
    filters +
    `<div class="panel table-scroll"><div class="audit-meta"><span>${count ? `Showing ${count.toLocaleString()} event${count === 1 ? '' : 's'}${data.next ? ', newest first' : ''}` : ''}</span><span>Times in ${escape(zone.replaceAll('_', ' '))}</span></div><table class="audit-table"><thead><tr><th>Time</th><th>Who</th><th>Type</th><th>What happened</th></tr></thead><tbody>${rows}</tbody></table>${count ? '' : empty(active ? 'No events match these filters.' : 'No events yet.', active ? 'Try a wider date range or clear the filters.' : 'Company changes and account activity will appear here.')}${data.next ? `<div class="audit-more">${button('Load older events', 'audit-more', 'history')}</div>` : ''}</div>`;
}

function renderRevisions() {
  return heading('APPROVALS THAT ENDURE', 'Every approved version, preserved.',
      'Reopening a day or resetting the workspace retains these approval snapshots.') +
    `<div class="panel table-scroll"><table><thead><tr><th>Schedule date</th><th>Approved at</th><th>Approved by</th><th></th></tr></thead><tbody>${revisionsCache.map(r=>`<tr><td><strong>${escape(r.date)}</strong></td><td>${new Date(r.at).toLocaleString()}</td><td><small>${escape(r.actor)}</small></td><td><button data-revision="${r.id}">View approval</button></td></tr>`).join('')}</tbody></table>${revisionsCache.length?'':empty('Approvals are kept here.','Approve a schedule to retain its original assignments and roster.')}</div>`
}
async function openRevision(id) {
  const revision = await api('/api/revisions/' + id);
  const record = revision.payload;
  const people = Object.fromEntries(record.employees.map(e => [e.id, e.name]));
  const locations = Object.fromEntries(record.locations.map(l => [l.id, l.name]));
  const rows = record.shifts.flatMap(shift => {
    return Array.from({length: shift.need}, (_, index) => {
      const employee = people[record.assignments[shift.id + ':' + index]] || 'Unfilled';
      return `<tr><td>${escape(locations[shift.location])}<small>${escape(shift.name)}</small></td>
        <td>${shiftTime(shift)}</td><td>${escape(employee)}</td></tr>`;
    });
  });
  const table = `<div class="table-scroll"><table><thead><tr><th>Location</th><th>Hours</th><th>Employee</th></tr></thead><tbody>${rows.join('')}</tbody></table></div>`;
  modal('Approved schedule snapshot', revision.date + ' · Approved ' + new Date(revision.at).toLocaleString(), table,
    '<button type="button" class="primary" data-close>Close snapshot</button>');
}

function applyRoleControls() {
  const role = authState.user.role;
  const adminOnly = new Set(['task-defaults', 'new-company', 'sample', 'backup', 'add-user']);
  const writes = new Set(['add-branch', 'add-time-off', 'generate', 'approve', 'reopen', 'daily-needs', 'add-employee', 'add-location', 'add-shift', 'import', 'template', 'employee-template', 'location-template', 'change-import-files', 'upload-document', 'clear-documents', 'record-absence', 'depot-template', 'simple-depot-template', 'simple-depot-people-template', 'three-shifts-template', 'three-shift-people-template']);
  $$('[data-action]').forEach(button => {
    const unauthorizedAdmin = adminOnly.has(button.dataset.action) && role !== 'admin';
    const unauthorizedWrite = writes.has(button.dataset.action) && role === 'viewer';
    if (unauthorizedAdmin || unauthorizedWrite) button.hidden = true;
  });
  if (role === 'viewer') {
    $$('[data-edit-employee],[data-edit-location],[data-add-shift],[data-edit-shift],[data-assign],[data-work],[data-timecard],#company-form button')
      .forEach(button => button.hidden = true);
  }
  if (role !== 'admin') {
    $$('#company-form input,#company-form button').forEach(input => input.disabled = true);
  }
}


function verificationShell(content) {
  $('#app').innerHTML = `<div class="auth-layout"><section class="auth-story"><div class="brand"><span class="brandmark">r</span>rosterly</div><div><div class="eyebrow">CORPORATE ACCESS ONLY</div><h1>Your mailbox.<br>Your company.</h1><p>A verified address on your company’s approved domain is required before access is granted.</p><div class="auth-points"><span>${icon('shield')}Personal email providers blocked</span><span>${icon('clock')}Verification links expire in 30 minutes</span><span>${icon('check')}Single-use links, no automatic sign-in</span></div></div><small>Company access, verified.</small></section><section class="auth-panel"><div class="auth-form">${content}</div></section></div>`;
}
function renderVerification(email='',notice='') {
  verificationShell(`<div class="eyebrow">VERIFY YOUR CORPORATE EMAIL</div><h1>Check your work inbox.</h1><p>Open the verification link in the email and choose Verify email. Your account remains locked until that step is complete.</p>${notice?`<div class="field-error">${escape(notice)}</div>`:''}<form id="resend-verification-form">${field('email','Corporate email',email,'email','Only your company’s approved domain is accepted.','required autocomplete="email" maxlength="254"')}<div id="verification-status" role="status"></div><button type="submit" class="primary">Resend verification email</button></form><button type="button" class="ghost" id="verification-back">Back to sign in</button>`);
  $('#verification-back').onclick=()=>{setupToken='';renderAuth('login');};
  $('#resend-verification-form').onsubmit=async event=>{
    event.preventDefault();const submit=$('[type="submit"]',event.target);submit.disabled=true;
    try {const result=await api('/api/auth/resend-verification',Object.fromEntries(new FormData(event.target)));$('#verification-status').textContent=result.message;}
    catch(error){$('#verification-status').textContent=error.message;}
    finally {submit.disabled=false;}
  };
}
function renderVerificationLink() {
  verificationShell(`<div class="eyebrow">CONFIRM YOUR CORPORATE MAILBOX</div><h1>One last check.</h1><p>Choose Verify email to confirm access to this mailbox. This does not sign you in. Never share your verification link.</p><div id="verification-status" role="status"></div><button type="button" class="primary" id="confirm-email">Verify email</button><button type="button" class="ghost" id="verification-back">Request a new link</button>`);
  $('#verification-back').onclick=()=>{verificationToken='';setupToken='';renderVerification();};
  $('#confirm-email').onclick=async event=>{
    event.target.disabled=true;
    try {await api('/api/auth/verify',{token:verificationToken});verificationToken='';setupToken='';authState.user=null;authState.setup_required=false;renderAuth('login');toast('Corporate email verified. Sign in to continue.');}
    catch(error){$('#verification-status').textContent=error.message;event.target.disabled=false;}
  };
}

// ---------------------------------------------------------------------------
// Rosterly 5.0: employee app (L1-L3), geofenced time clock, live flags board
// (L5-L6), time cards (L4+), phone reminders, Face ID / fingerprint sign-in.
// ---------------------------------------------------------------------------
const b64u = buffer => btoa(String.fromCharCode(...new Uint8Array(buffer))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const unb64u = text => Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - text.length % 4) % 4)), c => c.charCodeAt(0));
// Face ID / fingerprint is offered on phones and tablets only. On computers the
// browser's own saved password (Chrome, Safari) is the fast way back in.
const isPhone = () => typeof navigator !== 'undefined' && (/iPhone|iPad|iPod|Android|Mobile/i.test(navigator.userAgent || '') || (typeof matchMedia === 'function' && matchMedia('(pointer: coarse)').matches && (navigator.maxTouchPoints || 0) > 0));
const passkeysSupported = () => typeof window !== 'undefined' && !!window.PublicKeyCredential && typeof navigator !== 'undefined' && !!navigator.credentials && isPhone();
const isStaff = () => authState.user?.role === 'staff';
const isManager = () => ['admin', 'scheduler'].includes(authState.user?.role);
const seesFlags = () => !!authState.user?.sees_flags;
const PUNCH_LABEL = {in: 'Clock in', break_start: 'Start break', break_end: 'End break', out: 'Clock out'};
const STATUS_LABEL = {off: 'Off the clock', working: 'Working', on_break: 'On break'};
const memory = {
  get: key => { try { return localStorage.getItem(key); } catch { return null; } },
  set: (key, value) => { try { localStorage.setItem(key, value); } catch {} }
};

function deviceLabel() {
  const agent = typeof navigator !== 'undefined' ? navigator.userAgent : '';
  const kind = /iPhone/.test(agent) ? 'iPhone' : /iPad/.test(agent) ? 'iPad' : /Android/.test(agent) ? 'Android phone' : /Mac/.test(agent) ? 'Mac' : /Windows/.test(agent) ? 'Windows PC' : 'This device';
  return kind + ' · added ' + new Date().toLocaleDateString();
}

async function passkeySignIn() {
  const options = await api('/api/auth/passkey/options', {});
  const credential = await navigator.credentials.get({publicKey: {
    challenge: unb64u(options.challenge), rpId: options.rpId, timeout: options.timeout, userVerification: 'required'
  }});
  const r = credential.response;
  const result = await api('/api/auth/passkey/login', {
    id: credential.id, clientDataJSON: b64u(r.clientDataJSON), authenticatorData: b64u(r.authenticatorData),
    signature: b64u(r.signature), userHandle: r.userHandle ? b64u(r.userHandle) : null
  });
  authState = {...authState, ...result};
  rememberPasskey(result.user);
  view = 'schedule';
  await initialize();
}

// Once Face ID / fingerprint is set up on a phone, opening Rosterly asks for it
// straight away; the password form is one tap away.
function rememberPasskey(user) {
  memory.set('rosterly-passkey', user?.email || '');
  memory.set('rosterly-passkey-name', user?.name || '');
}
let quickUnlockTried = false, quickUnlockSkipped = false;
const quickUnlockReady = () => passkeysSupported() && !!memory.get('rosterly-passkey') && !quickUnlockSkipped;

function renderQuickUnlock() {
  const name = memory.get('rosterly-passkey-name') || '';
  $('#app').innerHTML = `<div class="staff-auth"><div class="auth-form quick-unlock"><div class="brand"><span class="brandmark">r</span>rosterly</div><h1>${name ? 'Welcome back, ' + escape(name.split(' ')[0]) + '.' : 'Welcome back.'}</h1><p>Use Face ID or your fingerprint to open Rosterly.</p><div id="auth-error" role="alert"></div><button type="button" class="primary punch" id="quick-unlock">Unlock with Face ID or fingerprint</button><button type="button" class="ghost" id="quick-password">Use my password instead</button></div></div>`;
  document.title = 'Rosterly';
  const unlock = async () => {
    try {
      await passkeySignIn();
    } catch (error) {
      if (error?.status === 401) {
        memory.set('rosterly-passkey', '');
        quickUnlockSkipped = true;
        renderAuth('login');
        toast('Face ID or fingerprint is not set up for this account any more. Sign in with your password.', true);
        return;
      }
      const box = $('#auth-error');
      if (box) box.innerHTML = `<div class="field-error">${escape(passkeyMessage(error))}</div>`;
    }
  };
  $('#quick-unlock').onclick = unlock;
  $('#quick-password').onclick = () => { quickUnlockSkipped = true; renderAuth('login'); };
  if (!quickUnlockTried) {
    quickUnlockTried = true;
    const timer = setTimeout(() => unlock().catch(() => {}), 250);
    timer?.unref?.();
  }
}

async function passkeySetup() {
  const o = await api('/api/auth/passkey/register-options', {});
  const credential = await navigator.credentials.create({publicKey: {
    challenge: unb64u(o.challenge), rp: o.rp, user: {...o.user, id: unb64u(o.user.id)},
    pubKeyCredParams: o.pubKeyCredParams, authenticatorSelection: o.authenticatorSelection,
    excludeCredentials: o.excludeCredentials.map(c => ({type: c.type, id: unb64u(c.id)})),
    attestation: 'none', timeout: o.timeout
  }});
  const r = credential.response;
  const saved = await api('/api/auth/passkey/register', {
    id: credential.id, clientDataJSON: b64u(r.clientDataJSON), attestationObject: b64u(r.attestationObject), label: deviceLabel()
  });
  rememberPasskey(authState.user);
  return saved.passkeys;
}

function passkeyMessage(error) {
  if (error?.name === 'NotAllowedError') return 'Face ID or fingerprint was cancelled.';
  if (error?.name === 'InvalidStateError') return 'This device is already set up for Face ID or fingerprint sign-in.';
  if (error?.name === 'SecurityError') return 'Face ID and fingerprint need the secure company address (https) or localhost.';
  return error?.message || 'Face ID or fingerprint is not available on this device.';
}

// Employee sign-up -----------------------------------------------------------

function renderEmployeeSignup() {
  $('#app').innerHTML = `<div class="pub join">${pubTopbar('signup')}<div class="staff-auth"><form id="staff-signup" class="auth-form"><div class="brand"><span class="brandmark">r</span>rosterly</div><div class="eyebrow" id="signup-company">${joinCompany ? 'YOUR COMPANY' : 'EMPLOYEE ACCOUNT'}</div><h1>${inviteRef ? 'You’re invited. Join your team.' : 'Create your account.'}</h1><p>For staff who clock in and see their assignment.${isPhone() ? ' You can turn on Face ID or fingerprint after you sign in.' : ''}</p><div id="auth-error" role="alert"></div><div class="form-grid">${field('first_name', 'First name', '', 'text', '', 'required maxlength="80" autocomplete="given-name"')}${field('last_name', 'Last name', '', 'text', '', 'required maxlength="80" autocomplete="family-name"')}</div>${field('email', 'Company email', '', 'email', 'The email your company has on file for you.' + (authState.trial_mode ? '' : ' (' + escape((authState.approved_domains || []).join(', ')) + ')'), 'required autocomplete="username" maxlength="254"')}<label class="field"><span id="ref-label">Company ID</span><input name="company_ref" required maxlength="80" autocapitalize="characters" autocomplete="off" value="${escape(inviteRef)}" ${inviteRef ? 'readonly' : ''}><small id="ref-help">The employee ID your company gave you.</small></label>${field('password', 'Create password', '', 'password', 'At least 12 characters.', 'required minlength="12" maxlength="256" autocomplete="new-password"')}${field('confirm', 'Confirm password', '', 'password', '', 'required minlength="12" maxlength="256" autocomplete="new-password"')}<button class="primary" type="submit">Create my account</button><button type="button" class="ghost" id="switch-login">I already have an account</button></form></div></div>`;
  bindPublic();
  const form = $('#staff-signup');
  let timer, seq = 0;
  const lookup = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const data = Object.fromEntries(new FormData(form)), mine = ++seq;
      if (!joinCompany && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(data.email)) return;
      try {
        const r = await api('/api/auth/staff-company', {join: joinCompany, email: data.email, ref: data.company_ref});
        if (mine !== seq) return;
        if (r.company) {
          $('#ref-label').textContent = r.company + ' ID';
          $('#signup-company').textContent = r.company.toUpperCase();
        }
        $('#ref-help').innerHTML = !data.company_ref ? 'The employee ID your company gave you.' : r.found ? `<span class="ok-text">✓ Company: ${escape(r.company)}</span>` : 'This ID isn’t on your company’s list yet. Check it with your lead.';
      } catch (_) {}
    }, 350)
  };
  form.addEventListener('input', e => { if (['email', 'company_ref'].includes(e.target.name)) lookup() });
  if (joinCompany) lookup();
  $('#switch-login').addEventListener('click', () => { joinCompany = ''; history.replaceState(null, '', location.pathname); renderAuth('login') });
  form.onsubmit = async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.target));
    try {
      if (data.password !== data.confirm) throw Error('The passwords do not match.');
      const result = await api('/api/auth/staff-signup', {first_name: data.first_name, last_name: data.last_name, email: data.email, company_ref: data.company_ref, password: data.password, join: joinCompany});
      joinCompany = ''; inviteRef = ''; history.replaceState(null, '', location.pathname);
      if (result.verification_required) { renderVerification(data.email); return; }
      renderAuth('login');
      toast(`Welcome, ${data.first_name}. Sign in with your email and password.`);
    } catch (error) {
      $('#auth-error').innerHTML = `<div class="field-error">${escape(error.message)}</div>`;
    }
  };
}

// Staff app ------------------------------------------------------------------

let me = null, staffTimer = null, reminderTimers = [];

async function renderStaffApp() {
  try {
    me = await api('/api/me');
  } catch (error) {
    if (error.status === 401) return;
    $('#app').innerHTML = `<div class="staff-app"><header class="staff-top"><span class="brand"><span class="brandmark">r</span>rosterly</span><button type="button" data-staff="logout">Sign out</button></header><section class="staff-card"><h2>We couldn’t load your day.</h2><p>${escape(error.message)}</p><button type="button" data-staff="refresh">Try again</button></section></div>`;
    return;
  }
  $('#app').innerHTML = staffHtml(me);
  bindStaffForms();
  document.title = 'My day · Rosterly';
  scheduleLocalReminders(me);
  clearInterval(staffTimer);
  staffTimer = setInterval(() => { if (isStaff() && !$('#modal').open && !staffTimeOffOpen) renderStaffApp(); }, 60000);
  staffTimer?.unref?.();
}

function bindStaffForms() {
  const form = $('#timeoff-form');
  if (!form) return;
  form.onsubmit = async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    try {
      if (data.end < data.start) throw Error('The last day must be on or after the first day.');
      await api('/api/me/time-off', data);
      staffTimeOffOpen = false;
      toast('Request sent to your supervisor.');
      await renderStaffApp();
    } catch (error) {
      $('#timeoff-error').innerHTML = `<div class="field-error">${escape(error.message)}</div>`;
    }
  };
}

function nextBreakLine(w, now) {
  const list = (w.breaks || []).filter(b => b.starts_at && b.ends_at);
  if (!list.length) return '';
  const on = list.find(b => new Date(b.starts_at) <= now && now < new Date(b.ends_at));
  if (on) return `<div class="next-break on">${icon('clock')}<div><b>On ${escape(on.label)} until ${escape(on.end)}</b>${on.covered_by.length ? `<small>${escape(on.covered_by.map(c => c.name).join(', '))} is covering your zone</small>` : ''}</div></div>`;
  const next = list.find(b => new Date(b.starts_at) > now);
  if (!next) return `<div class="next-break done">${icon('check')}<div><b>All breaks done</b></div></div>`;
  const mins = Math.round((new Date(next.ends_at) - new Date(next.starts_at)) / 60000);
  const soon = Math.round((new Date(next.starts_at) - now) / 60000);
  return `<div class="next-break">${icon('clock')}<div><b>Next break: ${escape(next.label)} at ${escape(next.start)}</b><small>${mins} min${next.paid ? '' : ' · unpaid'}${soon <= 60 ? ` · in ${soon} min` : ''}${next.covered_by.length ? ` · ${escape(next.covered_by.map(c => c.name).join(', '))} covers your zone` : ''}</small></div></div>`;
}

function staffHtml(m) {
  const top = `<header class="staff-top"><span class="brand"><span class="brandmark">r</span>rosterly</span><span class="staff-who">${escape(m.employee?.name || authState.user.name)}<small>${escape(m.employee?.work_id || '')}</small></span><button type="button" data-staff="logout">Sign out</button></header>`;
  if (!m.linked) return `<div class="staff-app">${top}<section class="staff-card"><h2>Your account isn’t linked to a work ID.</h2><p>Ask your lead to link it.</p></section></div>`;
  const w = m.work, now = new Date(m.now);
  const started = w && new Date(w.starts_at) <= new Date(now.getTime() + 3 * 3600e3);
  const when = w ? (w.work_date === localDate(now) ? 'Today' : shortDate(w.work_date)) : '';
  const fenceNote = !w ? '' : w.geofence ? `Clock in and out inside the ${escape(w.location_name)} area.` : `<b>The clock-in area for ${escape(w.location_name)} isn’t set yet.</b> Ask your lead.`;
  const actions = m.next_actions.map(kind => `<button type="button" class="punch ${kind === 'out' ? 'punch-out' : kind === 'in' ? 'primary' : ''}" data-punch="${kind}">${PUNCH_LABEL[kind]}</button>`).join('');
  const assignment = w ? `<section class="staff-card staff-assignment"><div class="eyebrow">${when === 'Today' ? 'TODAY' : 'NEXT SHIFT · ' + escape(when.toUpperCase())}${w.approved ? '' : ' · DRAFT'}</div><h2>${escape(w.start)} – ${escape(w.end)}</h2>${nextBreakLine(w, now)}<dl><dt>Location</dt><dd>${escape(w.location_name)}</dd><dt>Zone</dt><dd>${escape(w.zone)}</dd><dt>Role</dt><dd>${escape(w.title)}</dd><dt>Work</dt><dd>${escape(w.task || '—')}</dd></dl>${w.mission ? `<p class="staff-mission"><b>From your lead:</b> ${escape(w.mission)}</p>` : ''}</section>` : `<section class="staff-card"><h2>No shift scheduled this week.</h2><p>Your next assignment appears here as soon as it’s scheduled.</p></section>`;
  const clock = `<section class="staff-card staff-clock"><div class="staff-status ${m.status}">${STATUS_LABEL[m.status]}</div><div class="punch-row">${started || m.status !== 'off' ? actions : '<p class="help">Clock-in opens 3 hours before your shift.</p>'}</div><p class="help">${fenceNote}</p>${m.punches.length ? `<ul class="punch-list">${m.punches.map(p => `<li><span>${escape(p.label)}</span><b>${escape(p.time)}</b>${p.source === 'manager' ? '<small>edited by lead</small>' : ''}</li>`).join('')}</ul>` : ''}</section>`;
  const breaks = w ? `<section class="staff-card"><h3>Breaks</h3>${w.breaks.length ? `<ul class="staff-breaks">${w.breaks.map(b => `<li><div><b>${escape(b.label)}</b><span>${escape(b.start)} – ${escape(b.end)}${b.paid ? '' : ' · unpaid'}</span></div><small>${b.covered_by.length ? 'Your zone: ' + b.covered_by.map(c => escape(c.name) + ' (' + escape(c.zone) + ')').join(', ') : 'No zone cover needed'}</small></li>`).join('')}</ul>` : '<p class="help">No breaks planned.</p>'}${w.covering.length ? `<h3>You cover</h3><ul class="staff-breaks">${w.covering.map(c => `<li><div><b>${escape(c.zone)}</b><span>${escape(c.start)} – ${escape(c.end)}</span></div><small>For ${escape(c.for_name)}</small></li>`).join('')}</ul>` : ''}</section>` : '';
  const upcoming = m.upcoming.length ? `<section class="staff-card"><h3>Coming up</h3><ul class="staff-breaks">${m.upcoming.map(u => `<li><div><b>${escape(shortDate(u.work_date))}</b><span>${escape(u.start)} – ${escape(u.end)}</span></div><small>${escape(u.location_name)} · ${escape(u.zone)}</small></li>`).join('')}</ul></section>` : '';
  const remindersOn = typeof Notification !== 'undefined' && Notification.permission === 'granted' && memory.get('rosterly-reminders') === authState.user.email;
  const passkeyOn = memory.get('rosterly-passkey') === authState.user.email;
  const setup = `<section class="staff-card staff-setup"><h3>On this phone</h3><button type="button" data-staff="reminders" ${remindersOn ? 'disabled' : ''}>${remindersOn ? '✓ Reminders are on' : 'Turn on reminders'}</button><small>2 minutes before clock-in, each break start and end, and clock-out.</small>${passkeysSupported() ? `<button type="button" data-staff="passkey" ${passkeyOn ? 'disabled' : ''}>${passkeyOn ? '✓ Face ID / fingerprint sign-in is on' : 'Use Face ID or fingerprint to sign in'}</button>` : ''}<button type="button" class="ghost" data-staff="password">Change password</button></section>`;
  const banner = passkeysSupported() && !passkeyOn ? `<section class="staff-card staff-banner"><div><b>Sign in faster</b><small>Turn on Face ID or fingerprint once. After that, Rosterly asks for it every time you open it.</small></div><button type="button" class="primary" data-staff="passkey">Turn on</button></section>` : '';
  const tabs = [['day', 'clock', 'My day'], ['team', 'people', 'Team'], ['timeoff', 'calendar', 'Time off'], ['me', 'settings', 'Account']];
  const pending = (m.time_off?.requests || []).filter(r => r.status === 'pending').length;
  const nav = `<nav class="staff-tabs">${tabs.map(([k, ic, label]) => `<button type="button" class="${staffTab === k ? 'on' : ''}" data-staff="tab-${k}" aria-current="${staffTab === k ? 'page' : 'false'}">${icon(ic)}<span>${label}</span>${k === 'timeoff' && pending ? `<em>${pending}</em>` : ''}</button>`).join('')}</nav>`;
  const body = staffTab === 'team' ? staffTeam(m) : staffTab === 'timeoff' ? staffTimeOff(m) : staffTab === 'me' ? staffAccount(m) + setup :
    `${banner}${assignment}${clock}${breaks}${upcoming}<p class="staff-foot">Times use your company’s clock. Late, early and off-time breaks are shared with your managers.</p>`;
  return `<div class="staff-app tabbed">${top}${body}${nav}</div>`;
}

function staffTeam(m) {
  const leaders = m.leaders || [], team = m.team || [];
  const tel = p => String(p || '').replace(/[^\d+]/g, '');
  const leader = l => `<li class="leader"><span class="lvl ${l.level.toLowerCase()}">${escape(l.level)}</span><div><b>${escape(l.name)}</b><small>${escape(l.title)}${l.start ? ' · ' + escape(l.start) + ' – ' + escape(l.end) : ''}${l.level !== 'L4' ? (l.location_name ? ' · Based at ' + escape(l.location_name) : ' · Branch-wide') : ''}</small>${l.on_now ? '<span class="on-now">On duty now</span>' : l.upcoming ? `<span class="starts-at">Starts at ${escape(l.start)}</span>` : ''}</div>${l.phone ? `<span class="call-row"><a class="call" href="tel:${escape(tel(l.phone))}" aria-label="Call ${escape(l.name)}">${icon('phone')}Call</a><a class="text" href="sms:${escape(tel(l.phone))}" aria-label="Text ${escape(l.name)}">${icon('message')}</a></span>` : '<small class="no-phone">No work phone on file</small>'}</li>`;
  const mate = t => `<li><div><b>${escape(t.name)}</b><span>${escape(t.zone)} · ${escape(t.start)} – ${escape(t.end)}</span></div>${t.on_now ? '<small class="on-now">Working now</small>' : ''}</li>`;
  const where = m.work ? escape(m.work.location_name) : '';
  return `<section class="staff-card"><div class="eyebrow">LEADERS ON DUTY${where ? ' · ' + where.toUpperCase() : ''}</div><h3>Need help? Reach a leader.</h3>${leaders.length ? `<ul class="leader-list">${leaders.map(leader).join('')}</ul>` : `<p class="help">${m.work ? 'No leaders are scheduled with you on this shift.' : 'Leaders appear here when you have a shift.'}</p>`}<p class="help">For emergencies call 911 first.</p></section>
    <section class="staff-card"><div class="eyebrow">MY TEAM ON THIS SHIFT</div><h3>${team.length ? team.length + ' working with you' : 'Your team'}</h3>${team.length ? `<ul class="team-list">${team.map(mate).join('')}</ul>` : `<p class="help">${m.work ? 'Nobody else is scheduled at your location on this shift.' : 'Your team appears here when you have a shift.'}</p>`}</section>`;
}

const REQUEST_STATUS = {pending: ['Waiting', 'amber'], approved: ['Approved', 'green'], declined: ['Declined', 'red'], cancelled: ['Cancelled', 'grey']};
function staffTimeOff(m) {
  const t = m.time_off || {requests: [], approved: []};
  const range = r => r.start === r.end ? shortDate(r.start) : shortDate(r.start) + ' – ' + shortDate(r.end);
  const today = localDate();
  const form = staffTimeOffOpen ? `<form id="timeoff-form" class="timeoff-form">${selectField('kind', 'Type', [['Vacation', 'Vacation'], ['Personal', 'Day off / personal'], ['Sick', 'Sick'], ['Other', 'Other']], 'Vacation')}<div class="form-grid">${field('start', 'First day', today, 'date', '', `required min="${today}"`)}${field('end', 'Last day', today, 'date', '', `required min="${today}"`)}</div>${field('note', 'Note for your supervisor (optional)', '', 'text', '', 'maxlength="200"')}<div id="timeoff-error" role="alert"></div><div class="signup-actions"><button type="button" class="ghost" data-staff="timeoff-close">Cancel</button><button type="submit" class="primary">Send request</button></div></form>`
    : `<button type="button" class="primary wide" data-staff="timeoff-open">${icon('plus')}Request time off</button>`;
  return `<section class="staff-card"><div class="eyebrow">TIME OFF</div><h3>Ask for a day off or vacation.</h3><p class="help">Your Operation Supervisor (L5) approves it. Operations Managers (L6) can see it too.</p>${form}</section>
    <section class="staff-card"><h3>My requests</h3>${t.requests.length ? `<ul class="staff-breaks">${t.requests.map(r => `<li><div><b>${escape(r.kind)}</b><span>${escape(range(r))}</span></div><small><span class="status-pill ${REQUEST_STATUS[r.status][1]}"><i></i>${REQUEST_STATUS[r.status][0]}</span>${r.by && r.status !== 'pending' ? ' by ' + escape(r.by) : ''}${r.reply ? ' · ' + escape(r.reply) : ''}${r.status === 'pending' ? ` <button type="button" class="link" data-staff="timeoff-cancel:${escape(r.id)}">Cancel</button>` : ''}</small></li>`).join('')}</ul>` : '<p class="help">No requests yet.</p>'}</section>
    ${t.approved.length ? `<section class="staff-card"><h3>Coming time off</h3><ul class="staff-breaks">${t.approved.map(a => `<li><div><b>${escape(a.kind)}</b><span>${escape(range(a))}</span></div><small>Approved · you won’t be scheduled</small></li>`).join('')}</ul></section>` : ''}`;
}

function staffAccount(m) {
  const a = m.account || {};
  const leaders = (m.leaders || []).filter(l => l.on_now || l.level !== 'L6').slice(0, 3);
  return `<section class="staff-card account-card"><div class="account-top">${avatar(a.name || '', 1)}<div><h2>${escape(a.name || '')}</h2><small>${escape(a.title || '')}</small></div></div><dl><dt>Company</dt><dd>${escape(m.company || '')}</dd>${a.branch ? `<dt>Branch</dt><dd>${escape(a.branch)}</dd>` : ''}<dt>Company ID</dt><dd>${escape(a.work_id || '')}</dd><dt>Level</dt><dd>${escape(a.level || '')}</dd><dt>Email</dt><dd>${escape(a.email || '')}</dd><dt>Leaders on my shift</dt><dd>${leaders.length ? leaders.map(l => escape(l.name) + ' (' + escape(l.level) + ')').join(', ') : '—'}</dd></dl><button type="button" class="ghost" data-staff="tab-team">See my team and leaders</button></section>`;
}

function currentPosition() {
  return new Promise((resolve, reject) => {
    if (typeof navigator === 'undefined' || !navigator.geolocation) return reject(Error('This browser cannot share your location. Use the Rosterly app on your work phone.'));
    navigator.geolocation.getCurrentPosition(resolve, error => reject(Error(
      error.code === 1 ? 'Allow location for Rosterly in your phone settings, then try again.' :
      error.code === 3 ? 'Finding your location took too long. Step outside and try again.' :
      'Your phone could not find its location. Try again.')), {enableHighAccuracy: true, timeout: 20000, maximumAge: 0});
  });
}

async function staffPunch(kind, buttonEl) {
  buttonEl.disabled = true;
  const original = buttonEl.textContent;
  buttonEl.textContent = 'Checking location…';
  try {
    const position = await currentPosition();
    const result = await api('/api/me/punch', {kind, lat: position.coords.latitude, lon: position.coords.longitude, accuracy: position.coords.accuracy});
    toast(`${PUNCH_LABEL[kind]} saved at ${timeOf(result.at)}.`);
    await renderStaffApp();
  } catch (error) {
    toast(error.message, true);
    buttonEl.disabled = false;
    buttonEl.textContent = original;
  }
}

function scheduleLocalReminders(m) {
  reminderTimers.forEach(clearTimeout);
  reminderTimers = [];
  const now = Date.now();
  for (const r of m?.reminders || []) {
    const delay = new Date(r.remind_at).getTime() - now;
    if (delay < 0 || delay > 24 * 3600e3) continue;
    const timer = setTimeout(() => showReminder(r), delay);
    timer?.unref?.();
    reminderTimers.push(timer);
  }
}

async function showReminder(r) {
  toast(r.title + ': ' + r.body);
  try {
    if (Notification.permission !== 'granted') return;
    const registration = await navigator.serviceWorker.ready;
    await registration.showNotification(r.title, {body: r.body, tag: r.key, icon: '/icon-192.png', vibrate: [200, 100, 200]});
  } catch {}
}

async function enableReminders() {
  if (typeof Notification === 'undefined') throw Error('This browser cannot show reminders. On iPhone, add Rosterly to the Home Screen first.');
  const permission = await Notification.requestPermission();
  if (permission !== 'granted') throw Error('Notifications are blocked. Allow them for Rosterly in your phone settings.');
  memory.set('rosterly-reminders', authState.user.email);
  try {
    const registration = await navigator.serviceWorker.ready;
    const subscription = await registration.pushManager.getSubscription() ||
      await registration.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: unb64u(me.push_key)});
    await api('/api/push/subscribe', subscription.toJSON());
    toast('Reminders are on, even when Rosterly is closed.');
  } catch {
    toast('Reminders are on while Rosterly is open. This browser could not turn on background reminders.');
  }
}

// Leads and managers: work notes ----------------------------------------------

function workModal(employeeId) {
  const person = activePeople().find(e => e.id === employeeId);
  const slot = slots().find(s => assignments()[s.key] === employeeId);
  const note = plan()?.missions?.[employeeId] || '';
  modal('Work for ' + (person?.name || 'this employee'),
    `${shortDate(selectedDate)}${slot ? ' · ' + locationName(slot.location, true) + (slot.zone ? ' · ' + slot.zone : '') : ' · Standby'}`,
    `${slot ? `<p class="help">Task: ${escape(slot.task || slot.role)}</p>` : ''}<label class="field">Work for today (shown in their app)<textarea name="text" maxlength="500" rows="4" placeholder="For example: charge vans 4–9 first, then help Zone 2">${escape(note)}</textarea></label><p class="help">Saved in the shift change log with your name and the time.</p>`,
    `${slot && !slotLocked(slot) ? `<button type="button" data-assign="${escape(slot.key)}">Move to another position</button>` : ''}<button type="button" data-close>Cancel</button><button type="submit" class="primary">Save work</button>`,
    async form => {
      if (await act('mission', {date: selectedDate, employee: employeeId, text: form.get('text')}, 'Work saved. It shows in their app.')) closeModal();
    });
}

// Live flags board (L5-L6) -------------------------------------------------------

let boardCache = null, boardDate = '', boardTimer = null, knownFlags = null;

async function loadBoard() {
  boardDate = boardDate || localDate();
  boardCache = await api('/api/timeclock/board?date=' + boardDate);
  const open = boardCache.people.flatMap(p => p.flags.filter(f => !f.review).map(f => ({...f, name: p.name})));
  if (knownFlags) {
    const fresh = open.filter(f => !knownFlags.has(f.key) && f.severity === 'high');
    if (fresh.length) notifyManager(fresh);
  }
  knownFlags = new Set(open.map(f => f.key));
  clearInterval(boardTimer);
  boardTimer = setInterval(async () => {
    if (view !== 'board' || !authState.user) return clearInterval(boardTimer);
    if ($('#modal').open) return;
    try { await loadBoard(); render(); } catch {}
  }, 30000);
  boardTimer?.unref?.();
}

function notifyManager(flags) {
  toast(flags.length === 1 ? `${flags[0].name}: ${flags[0].message}` : `${flags.length} new time clock flags`);
  try {
    if (Notification.permission === 'granted') new Notification('Rosterly time clock', {body: flags.slice(0, 3).map(f => f.name + ': ' + f.message).join('\n'), tag: 'rosterly-flags'});
  } catch {}
}

const SEVERITY = {high: 'red', medium: 'amber', low: ''};

function renderBoard() {
  if (!boardCache) return heading('LIVE TIME CLOCK', 'Loading…', '');
  const b = boardCache, s = b.summary;
  const open = b.people.flatMap(p => p.flags.filter(f => !f.review).map(f => ({...f, person: p})));
  const reviewed = b.people.flatMap(p => p.flags.filter(f => f.review).map(f => ({...f, person: p})));
  const order = {high: 0, medium: 1, low: 2};
  open.sort((x, y) => order[x.severity] - order[y.severity] || naturalCompare(x.person.name, y.person.name));
  const tiles = [['Scheduled', s.scheduled], ['Working', s.working], ['On break', s.on_break], ['Not in yet', s.not_in], ['Clocked out', s.done], ['Open flags', s.flags]];
  const flagRow = f => `<tr class="flag-${f.severity}"><td><strong>${escape(f.person.name)}</strong><small>${escape(f.person.employee_ref)}</small></td><td>${escape(f.person.location_name)}<small>${escape(f.person.zone)}</small></td><td><span class="badge ${SEVERITY[f.severity]}">${f.severity === 'high' ? 'Needs attention' : f.severity === 'medium' ? 'Check' : 'FYI'}</span> ${escape(f.message)}</td><td>${escape(f.time)}</td><td>${f.review ? `<small>Seen by ${escape(f.review.by)}${f.review.note ? ': ' + escape(f.review.note) : ''}</small>` : `<button data-flag-review="${escape(f.key)}">Mark seen</button>`}</td></tr>`;
  return heading('LIVE TIME CLOCK', 'Who’s in, who’s on break, and what needs a look.',
    `Flags appear when someone is more than ${b.grace} minutes off their plan. This page refreshes every 30 seconds.`,
    `<label class="date-picker">${icon('calendar')}<input id="board-date" type="date" value="${escape(b.date)}"></label>${button('Refresh', 'board-refresh')}${typeof Notification !== 'undefined' && Notification.permission !== 'granted' ? button('Alert me on this computer', 'board-alerts') : ''}`) +
    `<div class="stats report-tiles">${tiles.map(([label, value]) => `<article class="stat"><div class="stat-top">${escape(label)}</div><div class="stat-number">${escape(String(value))}</div></article>`).join('')}</div>` +
    `<div class="panel table-scroll"><h3 class="panel-title">Open flags (${open.length})</h3>${open.length ? `<table><thead><tr><th>Employee</th><th>Depot</th><th>Issue</th><th>Time</th><th></th></tr></thead><tbody>${open.map(flagRow).join('')}</tbody></table>` : '<p class="help">Nothing needs attention right now.</p>'}</div>` +
    `<div class="panel table-scroll"><h3 class="panel-title">Everyone today</h3><table><thead><tr><th>Employee</th><th>Depot · Zone</th><th>Planned</th><th>Status</th><th>Punches</th><th>Flags</th></tr></thead><tbody>${b.people.map(p => `<tr><td><strong>${escape(p.name)}</strong><small>${escape(p.role)}</small></td><td>${escape(p.location_name)}<small>${escape(p.zone)}</small></td><td>${escape(p.planned)}</td><td><span class="badge ${p.status === 'working' ? 'green' : p.status === 'on_break' ? 'amber' : ''}">${STATUS_LABEL[p.status]}</span></td><td><small>${p.punches.map(x => escape(x.label + ' ' + x.time)).join(' · ') || '—'}</small></td><td>${p.flags.filter(f => !f.review).length || ''}</td></tr>`).join('')}</tbody></table></div>` +
    (reviewed.length ? `<div class="panel table-scroll"><h3 class="panel-title">Seen (${reviewed.length})</h3><table><tbody>${reviewed.map(flagRow).join('')}</tbody></table></div>` : '');
}

// Time cards (L4 and up) -----------------------------------------------------------

let timecardCache = null, timecardDate = '';

async function loadTimecards() {
  timecardDate = timecardDate || localDate();
  timecardCache = await api('/api/timecards?date=' + timecardDate);
}

const hhmm = iso => { const d = new Date(iso); return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); };
const hours = minutes => (minutes / 60).toFixed(2);

let timecardShift = 'all', timecardSearch = '';
function renderTimecards() {
  if (!timecardCache) return heading('TIME CARDS', 'Loading…', '');
  const t = timecardCache;
  const planned = p => p.planned && p.planned.includes(' - ') ? p.planned.replace(' - ', '-') : '';
  const shifts = [...new Set(t.people.map(planned).filter(Boolean))].sort();
  if (timecardShift !== 'all' && !shifts.includes(timecardShift)) timecardShift = 'all';
  const q = timecardSearch.trim().toLowerCase();
  const people = t.people.filter(p => (timecardShift === 'all' || planned(p) === timecardShift) && (!q || (p.name + ' ' + p.employee_ref).toLowerCase().includes(q)));
  const cell = (p, kinds) => p.punches.filter(x => kinds.includes(x.kind)).map(x => `${escape(x.time)}${x.source === 'manager' ? '<sup title="Edited">✎</sup>' : ''}`).join(' · ') || '—';
  const describe = side => side ? `${escape(side.label)} ${escape(side.time)}` : '—';
  return heading('TIME CARDS', 'Fix a punch, with the reason on record.',
    'Every change keeps who made it, when, the old and new time, and why.',
    `<label class="date-picker">${icon('calendar')}<input id="timecard-date" type="date" value="${escape(t.date)}"></label>`) + timeOffRequestsPanel() + timeOffPanel() +
    `<div class="filter-bar"><label class="field">Shift<select id="timecard-shift"><option value="all">All shifts</option>${shifts.map(k => `<option value="${escape(k)}" ${k === timecardShift ? 'selected' : ''}>${escape(({'6:00am-3:00pm': 'Morning ', '2:00pm-11:00pm': 'Afternoon ', '10:00pm-7:00am': 'Night '}[k] || '') + k.replace('-', ' – '))}</option>`).join('')}</select></label><label class="field grow">Find an employee<input id="timecard-search" type="search" value="${escape(timecardSearch)}" placeholder="Name or Company ID"></label><span class="badge">${people.length} of ${t.people.length}</span></div><div class="panel table-scroll"><table><thead><tr><th>Employee</th><th>Depot · Zone</th><th>Planned</th><th>Clock in</th><th>Breaks</th><th>Clock out</th><th>Paid hours</th><th></th></tr></thead><tbody>${people.map(p => `<tr><td><strong>${escape(p.name)}</strong><small>${escape(p.employee_ref)}${p.flags.length ? ' · ' + p.flags.length + ' flag' + (p.flags.length === 1 ? '' : 's') : ''}</small></td><td>${escape(p.location_name)}<small>${escape(p.zone)}</small></td><td>${escape(p.planned)}</td><td>${cell(p, ['in'])}</td><td><small>${cell(p, ['break_start', 'break_end'])}</small></td><td>${cell(p, ['out'])}</td><td>${hours(p.worked_minutes)}${p.edits ? `<small>${p.edits} edit${p.edits === 1 ? '' : 's'}</small>` : ''}</td><td><button data-timecard="${escape(p.employee)}">Edit</button></td></tr>`).join('')}</tbody></table>${t.people.length ? '' : empty('No time cards for this day.', 'Scheduled employees and anyone who clocks in appear here.')}</div>` +
    `<div class="panel table-scroll"><h3 class="panel-title">Change history</h3>${t.history.length ? `<table><thead><tr><th>When</th><th>By</th><th>Employee</th><th>Change</th><th>Reason</th></tr></thead><tbody>${t.history.map(h => `<tr><td>${escape(whenOf(h.at))}</td><td>${escape(h.by)}</td><td>${escape(h.name)}</td><td>${h.change === 'add' ? 'Added ' + describe(h.after) : h.change === 'remove' ? 'Removed ' + describe(h.before) : describe(h.before) + ' → ' + escape(h.after?.time || '')}</td><td>${escape(h.reason)}</td></tr>`).join('')}</tbody></table>` : '<p class="help">No changes yet.</p>'}</div>`;
}

function canDecideTimeOff() {
  const u = authState.user || {};
  return u.role === 'admin' || ['L5', 'L6'].includes(u.effective_level);
}

function timeOffRequestsPanel() {
  const names = Object.fromEntries(state.employees.map(e => [e.id, e]));
  const waiting = (state.time_off_requests || []).filter(r => r.status === 'pending').sort((a, b) => a.start.localeCompare(b.start));
  if (!waiting.length) return '';
  const range = t => t.start === t.end ? shortDate(t.start) : shortDate(t.start) + ' – ' + shortDate(t.end);
  const decide = canDecideTimeOff();
  return `<div class="panel table-scroll request-panel"><div class="panel-heading"><div><h2>Time-off requests <span class="badge amber">${waiting.length} waiting</span></h2><p>${decide ? 'Sent from the phone app. Approving adds the time off below, so the person is never scheduled on those days.' : 'An Operation Supervisor (L5) or Operations Manager (L6) approves these.'}</p></div></div><table><thead><tr><th>Employee</th><th>Type</th><th>Dates</th><th>Note</th><th>Asked</th><th></th></tr></thead><tbody>${waiting.map(r => `<tr><td><strong>${escape(names[r.employee]?.name || 'Former employee')}</strong><small>${escape(names[r.employee]?.external_id || '')}</small></td><td><span class="status-pill amber"><i></i>${escape(r.kind)}</span></td><td>${escape(range(r))}</td><td>${escape(r.note || '—')}</td><td>${escape(whenOf(r.at))}</td><td class="row-actions">${decide ? `<button class="primary" data-request-decide="${escape(r.id)}:approve">Approve</button><button data-request-decide="${escape(r.id)}:decline">Decline</button>` : '<span class="muted">Waiting for L5</span>'}</td></tr>`).join('')}</tbody></table></div>`;
}

function timeOffPanel() {
  const today = localDate();
  const names = Object.fromEntries(state.employees.map(e => [e.id, e]));
  const list = (state.time_off || []).filter(t => t.end >= today).sort((a, b) => a.start.localeCompare(b.start));
  const range = t => t.start === t.end ? shortDate(t.start) : shortDate(t.start) + ' – ' + shortDate(t.end);
  const days = t => Math.round((new Date(t.end + 'T12:00:00') - new Date(t.start + 'T12:00:00')) / 86400000) + 1;
  return `<div class="panel table-scroll"><div class="panel-heading"><div><h2>Approved time off <span class="badge blue">${list.length}</span></h2><p>People on approved vacation or leave are never scheduled, and People shows them as away until they return.</p></div>${button('Add time off', 'add-time-off', 'plus')}</div>${list.length ? `<table><thead><tr><th>Employee</th><th>Type</th><th>Dates</th><th>Note</th><th>Approved by</th><th></th></tr></thead><tbody>${list.map(t => `<tr><td><strong>${escape(names[t.employee]?.name || 'Former employee')}</strong><small>${escape(names[t.employee]?.external_id || '')}</small></td><td><span class="status-pill blue"><i></i>${escape(t.kind)}</span>${t.start <= today ? '<small>Away now</small>' : ''}</td><td>${escape(range(t))}<small>${days(t)} day${days(t) === 1 ? '' : 's'}</small></td><td>${escape(t.note || '—')}</td><td>${escape(t.by || '')}<small>${escape(whenOf(t.at))}</small></td><td><button class="danger" data-time-off-remove="${escape(t.id)}">Remove</button></td></tr>`).join('')}</tbody></table>` : '<p class="help" style="padding:16px 20px">No upcoming time off. Add approved vacation here so nobody schedules that person by mistake.</p>'}</div>`;
}

function timeOffModal() {
  const people = [...state.employees].sort((a, b) => naturalCompare(a.name, b.name));
  if (!people.length) { toast('Add employees first.', true); return }
  modal('Add approved time off', 'The person is not scheduled on these days and People shows them as away.',
    `<label class="field">Employee<input name="who" list="time-off-people" required placeholder="Type a name or Company ID" autocomplete="off"><datalist id="time-off-people">${people.map(e => `<option value="${escape(e.name + (e.external_id ? ' · ' + e.external_id : ''))}"></option>`).join('')}</datalist></label>
    ${selectField('kind', 'Type', [['Vacation', 'Vacation'], ['Sick', 'Sick leave'], ['Personal', 'Personal'], ['Other', 'Other']], 'Vacation')}
    <div class="form-grid">${field('start', 'First day off', localDate(), 'date', '', 'required')}${field('end', 'Last day off', localDate(), 'date', '', 'required')}</div>
    ${field('note', 'Note (optional)', '', 'text', '', 'maxlength="200" placeholder="For example: approved by Maria, family trip"')}`,
    '<button type="button" data-close>Cancel</button><button type="submit" class="primary">Save time off</button>',
    async form => {
      const typed = String(form.get('who') || '').trim().toLowerCase();
      const person = people.find(e => (e.name + (e.external_id ? ' · ' + e.external_id : '')).toLowerCase() === typed) || people.find(e => (e.external_id || '').toLowerCase() === typed) || (people.filter(e => e.name.toLowerCase() === typed).length === 1 ? people.find(e => e.name.toLowerCase() === typed) : null);
      if (!person) throw Error('Choose an employee from the list.');
      const from = form.get('start'), to = form.get('end') || from;
      const booked = Object.keys(state.plans).filter(d => d >= from && d <= to && Object.values(state.plans[d].assignments || {}).includes(person.id)).sort();
      const saved = (form.get('kind') === 'Vacation' ? 'Vacation' : 'Time off') + ' saved for ' + person.name + '.' + (booked.length ? ' They are already on the schedule for ' + booked.map(shortDate).join(', ') + ': use Call-out on the Daily schedule to replace them.' : '');
      if (await act('time_off', {employee: person.id, start: from, end: to, kind: form.get('kind'), note: form.get('note')}, saved)) closeModal()
    });
  const form = $('#modal-form');
  form.addEventListener('change', e => { if (e.target.name === 'start' && $('[name="end"]', form).value < e.target.value) $('[name="end"]', form).value = e.target.value });
}

function timecardModal(employeeId) {
  const p = timecardCache.people.find(x => x.employee === employeeId);
  if (!p) return;
  const options = [['add', 'Add a missing punch'], ...p.punches.flatMap(x => [['move:' + x.id, 'Change time: ' + x.label + ' ' + x.time], ['remove:' + x.id, 'Remove: ' + x.label + ' ' + x.time]])];
  modal('Time card · ' + p.name, `${shortDate(timecardCache.date)} · Planned ${p.planned}`,
    `${p.punches.length ? `<ul class="punch-list">${p.punches.map(x => `<li><span>${escape(x.label)}</span><b>${escape(x.time)}</b>${x.reason ? `<small>${escape(x.by)}: ${escape(x.reason)}</small>` : ''}</li>`).join('')}</ul>` : '<p class="help">No punches yet.</p>'}${selectField('change', 'What needs fixing?', options, 'add')}${selectField('kind', 'Punch type (for a new punch)', Object.entries(PUNCH_LABEL).map(([k, v]) => [k, v.replace('Start break', 'Break start').replace('End break', 'Break end')]), 'in')}<div class="form-grid">${field('time', 'Correct time', '', 'time', '', 'required')}<label class="check-pill"><input type="checkbox" name="next_day">After midnight (next day)</label></div><label class="field">Reason (required)<textarea name="reason" required minlength="3" maxlength="500" rows="2" placeholder="For example: phone died, confirmed with supervisor"></textarea></label>`,
    `<button type="button" data-close>Cancel</button><button type="submit" class="primary">Save change</button>`,
    async form => {
      const [change, id] = form.get('change').split(':');
      timecardCache = await api('/api/timecards/edit', {
        date: timecardCache.date, change, id: id ? Number(id) : undefined, employee: employeeId,
        kind: form.get('kind'), time: form.get('time'), next_day: form.has('next_day'), reason: form.get('reason')
      });
      closeModal();
      render();
      toast('Time card updated. The change is logged with your reason.');
    });
}

async function useMyLocation() {
  const position = await currentPosition();
  const form = $('#modal-form');
  form.elements.lat.value = position.coords.latitude.toFixed(6);
  form.elements.lon.value = position.coords.longitude.toFixed(6);
  toast(`Location filled in (accurate to about ${Math.round(position.coords.accuracy)} m).`);
}

async function accountPasskeys() {
  const list = (await api('/api/auth/passkeys')).passkeys;
  return `<div class="card-kicker">FACE ID / FINGERPRINT</div>${list.length ? `<ul class="punch-list">${list.map(k => `<li><span>${escape(k.label)}</span><button type="button" data-passkey-remove="${escape(k.id)}">Remove</button></li>`).join('')}</ul>` : '<p class="help">Not set up on any device yet.</p>'}${passkeysSupported() ? '<button type="button" data-staff="passkey">Set up on this device</button>' : ''}`;
}

document.addEventListener('click', async event => {
  const el = event.target.closest('[data-punch],[data-staff],[data-flag-review],[data-timecard],[data-work],[data-passkey-remove],#use-my-location,#passkey-login,#employee-signup');
  if (!el || el.disabled) return;
  try {
    if (el.id === 'passkey-login') return await passkeySignIn();
    if (el.id === 'employee-signup') return renderEmployeeSignup();
    if (el.id === 'use-my-location') return await useMyLocation();
    if (el.dataset.punch) return await staffPunch(el.dataset.punch, el);
    if (el.dataset.work) return workModal(el.dataset.work);
    if (el.dataset.timecard) return timecardModal(el.dataset.timecard);
    if (el.dataset.flagReview) {
      await api('/api/timeclock/review', {date: boardCache.date, key: el.dataset.flagReview});
      await loadBoard();
      return render();
    }
    if (el.dataset.passkeyRemove) {
      await api('/api/auth/passkey/delete', {id: el.dataset.passkeyRemove});
      memory.set('rosterly-passkey', '');
      quickUnlockSkipped = true;
      closeModal();
      return toast('Face ID / fingerprint removed for that device.');
    }
    const action = el.dataset.staff;
    if (action.startsWith('tab-')) { staffTab = action.slice(4); staffTimeOffOpen = false; $('#app').innerHTML = staffHtml(me); bindStaffForms(); scrollTo?.(0, 0); return; }
    if (action === 'timeoff-open' || action === 'timeoff-close') { staffTimeOffOpen = action === 'timeoff-open'; $('#app').innerHTML = staffHtml(me); bindStaffForms(); return; }
    if (action.startsWith('timeoff-cancel:')) { await api('/api/me/time-off/cancel', {id: action.slice(15)}); toast('Request cancelled.'); return await renderStaffApp(); }
    if (action === 'logout') {
      clearInterval(staffTimer);
      reminderTimers.forEach(clearTimeout);
      await api('/api/auth/logout', {});
      authState.user = null;
      me = null;
      return renderAuth();
    }
    if (action === 'refresh') return await renderStaffApp();
    if (action === 'password') return passwordModal();
    if (action === 'reminders') { await enableReminders(); return isStaff() ? renderStaffApp() : null; }
    if (action === 'passkey') {
      await passkeySetup();
      toast('Done. Next time, sign in with Face ID or fingerprint.');
      if (isStaff()) return renderStaffApp();
      return closeModal();
    }
  } catch (error) {
    toast(el.dataset.staff === 'passkey' || el.id === 'passkey-login' ? passkeyMessage(error) : error.message, true);
  }
});
document.addEventListener('change', async event => {
  try {
    if (event.target.id === 'board-date' && event.target.value) { boardDate = event.target.value; await loadBoard(); render(); }
    if (event.target.id === 'timecard-date' && event.target.value) { timecardDate = event.target.value; await loadTimecards(); render(); }
  } catch (error) { toast(error.message, true); }
});

// Installable app: register the shell service worker (never caches /api/).
if (typeof navigator !== 'undefined' && 'serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === '127.0.0.1' || location.hostname === 'localhost')) {
  window.addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(() => {}));
}
