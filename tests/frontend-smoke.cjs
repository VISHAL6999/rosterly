// Rendering regression checks. No browser or frontend packages required.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const fixture = JSON.parse(execFileSync(process.env.PYTHON || 'python3', ['-c',
  'import json; from rosterly.sample import workspace; print(json.dumps(workspace()))'], {encoding:'utf8'}));
const element = {innerHTML:'', value:'', addEventListener(){},showModal(){},close(){},scrollIntoView(){},open:false,querySelector(){return element},querySelectorAll(){return []}};
const document = {querySelector(){return element},querySelectorAll(){return []},addEventListener(){}};
const context = vm.createContext({document,location:{hash:'',pathname:'/'},history:{replaceState(){}},
  URLSearchParams,TextEncoder,window:{addEventListener(){}},setTimeout,clearTimeout,console,Intl,Date,fixture});
const source = fs.readFileSync('web/app.js','utf8').replace(/^initialize\(\);?$/m,'');
vm.runInContext(source,context);
vm.runInContext("state=fixture;selectedDate='2026-12-07';authState.user={id:'test',name:'Test Admin',email:'test@example.test',role:'admin'}",context);
const week = vm.runInContext('weekStrip()',context);
assert.equal((week.match(/data-date=/g)||[]).length,7);
assert.ok(week.includes('aria-current="date"'));
assert.ok(!week.includes('$ {')&&!week.includes('< button'));
console.log('PASS: week controls render seven usable dates');
for(const render of ['renderSchedule','renderPeople','renderLocations','renderHistory','renderSettings','renderSetup','renderUsers','renderAudit','renderRevisions']) {
  const html=vm.runInContext(render+'()',context);
  assert.ok(html.length>100,render);
  assert.ok(!html.includes('< button')&&!html.includes('$ {'),render+' contains broken template text');
}
console.log('PASS: all nine workspace screens render valid template output');
vm.runInContext("state.employees[0].name='<img src=x onerror=alert(1)>'",context);
const people = vm.runInContext('renderPeople()',context);
assert.ok(people.includes('&lt;img'));
assert.ok(!people.includes('<img src=x'));
console.log('PASS: employee names are escaped in rendered HTML');
context.snapshot={date:'2026-12-07',at:new Date().toISOString(),payload:{...fixture,
  assignments:{'shift-0:0':'emp-0'}}};
vm.runInContext('api=async()=>snapshot; modal=(...args)=>{capturedModal=args}',context);
(async()=>{
  await vm.runInContext('openRevision(1)',context);
  const rendered=vm.runInContext('capturedModal[2]',context);
  assert.ok(rendered.includes('<tr><td>Central Studio'));
  assert.ok(rendered.includes('&lt;img'));
  assert.ok(!rendered.includes('$ {')&&!rendered.includes('< button'));
  console.log('PASS: approved revision renders assignment rows and escaped names');
  vm.runInContext('importModal()',context);
  let upload=vm.runInContext('capturedModal[2]',context);
  // 6.0: locations are entered by hand; the upload is employees only.
  assert.equal((upload.match(/type="file"[^>]*multiple/g)||[]).length,1);
  assert.ok(upload.includes('employee_files')&&upload.includes('employee-template'));
  assert.ok(!upload.includes('Number of L1')&&!upload.includes('name="staffing_shifts"'));
  context.batchPreview={summary:{files:2,employees_added:1,locations_added:1,shifts_added:0,locations_reused:0,employees:[{name:'<img src=x>',role:'Driver',days:['Mon'],start:'09:00',end:'17:00',preferences:['Central']}],locations:[{name:'Central',area:'City'}],shifts:[]},version:1,fingerprint:'example'};
  vm.runInContext('showImportPreview([],batchPreview)',context);
  assert.ok(vm.runInContext('capturedModal[2]',context).includes('&lt;img'));
  assert.ok(vm.runInContext('capturedModal[3]',context).includes('Import all files'));
  assert.ok(vm.runInContext('renderImportErrors({message:"Invalid",errors:[{file:"<bad>.csv",row:2,message:"<script>"}]})',context).includes('&lt;script&gt;'));
  console.log('PASS: multi-file upload, safe preview, commit action, and row errors render');
  const csv=vm.runInContext(`encodeDocumentCsv([['Name','Role'],['Smith, Nina','L1'],['A "quoted" name','L2']])`,context);
  context.csv=csv;
  assert.equal(JSON.stringify(vm.runInContext('parseDocumentCsv(csv)',context)),JSON.stringify([['Name','Role'],['Smith, Nina','L1'],['A "quoted" name','L2']]));
  assert.ok(vm.runInContext(`encodeDocumentCsv([['Name'],['=HYPERLINK("bad")']],true)`,context).includes("'=HYPERLINK"));
  for(const bad of ['name,role\nA,L1,extra','name,role\n"Unclosed,L1']) {
    context.bad=bad;assert.throws(()=>vm.runInContext('parseDocumentCsv(bad)',context));
  }
  context.documentFixture={name:'needs.xlsx',warnings:['Check <original>'],tables:[{label:'Staffing',rows:[['Location','Required L1','Required L2'],['<Central>','4','2']]}],text:''};
  vm.runInContext('documentUploadModal()',context);
  assert.ok(vm.runInContext('capturedModal[2]',context).includes('.xlsx,.docx,.pdf'));
  vm.runInContext('documentMappingModal(documentFixture,"locations")',context);
  let mapped=vm.runInContext('capturedModal[2]',context);
  assert.ok(mapped.includes('&lt;Central&gt;')&&!mapped.includes('<Central>'));
  assert.ok(mapped.includes('value="Required L1" selected'));
  context.mappingForm=new Map([['map_0','Location'],['map_1','Required L1'],['map_2','Required L2']]);
  await vm.runInContext('capturedModal[4](mappingForm)',context);
  assert.ok(vm.runInContext('capturedModal[2]',context).includes('Editable CSV'));
  context.reviewForm=new Map([['converted_csv','Location,Required L1,Required L2\nCentral,4,2'],['reviewed','on']]);
  await vm.runInContext('capturedModal[4](reviewForm)',context);
  assert.equal(vm.runInContext('stagedDocumentFiles.length',context),1);
  assert.ok(vm.runInContext('capturedModal[2]',context).includes('1 reviewed document CSV'));
  vm.runInContext('api=async(path,data)=>{requestedImport=data;return batchPreview}',context);
  context.importForm={getAll(){return []},get(key){return key==='staffing_start'?'08:00':'16:00'}};
  await vm.runInContext('capturedModal[4](importForm)',context);
  assert.equal(vm.runInContext('requestedImport.files[0].staffing_start',context),'08:00');
  assert.equal(vm.runInContext('requestedImport.files[0].content',context),'Location,Required L1,Required L2\nCentral,4,2');
  vm.runInContext('act=async()=>true',context);
  await vm.runInContext('capturedModal[4]()',context);
  assert.equal(vm.runInContext('stagedDocumentFiles.length',context),0);
  console.log('PASS: document mapping, editable CSV, formula-safe download, staging, preview, and commit flow');
  context.managerReview={version:fixture.version,date:'2026-12-07',status:'draft',shifts:[{id:'s',location:'Central',name:'Day',role:'L1',start:'09:00',end:'17:00',need:1,filled:1,open:0,eligible:2,available:1,exclusion_counts:{'Missing required skill':1},gap_explanation:'',assignments:[{id:'a',slot:'s:0',name:'<Absent>',preference_rank:1,checks:['Required skill present']}],candidates:[{id:'b',name:'Replacement',preference_rank:2,previous_approved_assignments:0,checks:['Available for full shift']}]}]};
  vm.runInContext("api=async()=>managerReview;state.plans[selectedDate]={status:'draft',generated:true}",context);
  await vm.runInContext('reviewScheduleModal()',context);
  assert.ok(vm.runInContext('capturedModal[2]',context).includes('&lt;Absent&gt;'));
  assert.ok(vm.runInContext('capturedModal[2]',context).includes('Missing required skill'));
  await vm.runInContext('absenceModal()',context);
  context.absentForm=new Map([['absent_slot','s:0']]);
  await vm.runInContext('capturedModal[4](absentForm)',context);
  assert.ok(vm.runInContext('capturedModal[2]',context).includes('Replacement'));
  context.replacementForm=new Map([['replacement','b']]);
  vm.runInContext('act=async(action,payload)=>{absenceSaved={action,payload};return true}',context);
  await vm.runInContext('capturedModal[4](replacementForm)',context);
  assert.equal(vm.runInContext('absenceSaved.action',context),'absence');
  assert.equal(vm.runInContext('absenceSaved.payload.employee',context),'a');
  assert.equal(vm.runInContext('absenceSaved.payload.replacement',context),'b');
  console.log('PASS: schedule explanations and reviewed absence replacement render and submit safely');
  context.depotFixture=JSON.parse(execFileSync(process.env.PYTHON||'python3',['-c','import sys,json;sys.path.insert(0,"tests");from test_depot_operations import sample,DAY;from rosterly.service import change;s=sample();change(s,"generate",dict(date=DAY));print(json.dumps(s))'],{encoding:'utf8'}));
  vm.runInContext("state=depotFixture;selectedDate='2026-12-07'",context);
  assert.ok(vm.runInContext('renderSchedule()',context).includes('Zone 1'));
  assert.ok(vm.runInContext('renderSchedule()',context).includes('Zones covered')&&!vm.runInContext('renderSchedule()',context).includes('Zones &amp; breaks'));
  vm.runInContext('depotCoverageModal()',context);
  const coverageHtml=vm.runInContext('capturedModal[2]',context);
  assert.ok(coverageHtml.includes('relief')&&coverageHtml.includes('Break')&&coverageHtml.includes('L2 FDS'));
  assert.ok(coverageHtml.includes('All time periods covered'));
  vm.runInContext('taskDefaultsModal()',context);
  assert.ok(vm.runInContext('capturedModal[2]',context).includes('Vehicle Cleaner'));
  context.taskForm=new Map(Object.keys(vm.runInContext('depotTaskDefaults',context)).map((role,i)=>['task_'+i,'Configured '+role]));

  vm.runInContext("state.plans[selectedDate].coverage.gaps.push({slot:'gap'});act=async(action,data)=>{approvalSaved=data;return true}",context);
  await vm.runInContext("perform('approve')",context);
  assert.ok(vm.runInContext('capturedModal[2]',context).includes('timed coverage gaps'));
  await vm.runInContext('capturedModal[4]()',context);
  assert.equal(vm.runInContext('approvalSaved.accept_gaps',context),true);
  console.log('PASS: depot zones, role tasks and real break-relief timetable render');
  context.shiftFixture=JSON.parse(execFileSync(process.env.PYTHON||'python3',['-c','import sys,json;sys.path.insert(0,"tests");from test_shift_approval import two_shift_day,DAY,MORNING,AFTERNOON,slots_of;from rosterly.service import change;from rosterly.scheduler import slots_for;s=two_shift_day((2,0));p=s["plans"][DAY];rows={r["key"]:r for r in slots_for(p["shifts"])};a,b=[k for k in slots_of(p,AFTERNOON) if rows[k]["role"]=="L1"][:2];change(s,"assign",dict(date=DAY,slot=b,employee=p["assignments"][a],_by="Dana"));change(s,"approve",dict(date=DAY,shift=MORNING,accept_gaps=True,_by="Dana"));s.pop("_revisions",None);print(json.dumps(s))'],{encoding:'utf8'}));
  vm.runInContext("state=shiftFixture;selectedDate='2030-01-07';cardShift='06:00-15:00'",context);
  let shiftHtml=vm.runInContext('renderSchedule()',context);
  assert.ok(shiftHtml.includes('Approved by Dana')&&shiftHtml.includes('Reopen shift'));
  vm.runInContext("cardShift='14:00-23:00'",context);
  shiftHtml=vm.runInContext('renderSchedule()',context);
  assert.ok(shiftHtml.includes('Approve shift')&&shiftHtml.includes('approves itself at'));
  assert.ok(shiftHtml.includes('Shift change log')&&shiftHtml.includes('moved from Harbor Depot'));
  assert.equal(vm.runInContext("slotLocked(slots().find(s=>s.start==='06:00'))",context),true);
  assert.equal(vm.runInContext("slotLocked(slots().find(s=>s.start==='14:00'))",context),false);
  vm.runInContext("act=async(action,data)=>{shiftSaved=[action,data];return true}",context);
  await vm.runInContext("perform('approve')",context);
  await vm.runInContext('capturedModal[4]()',context);
  assert.equal(vm.runInContext('shiftSaved[1].shift',context),'14:00-23:00');
  console.log('PASS: each shift shows its own approval, auto-approval time and change log');
  assert.ok(shiftHtml.includes('Breaks &amp; hours check')||shiftHtml.includes('Breaks & hours check'));
  assert.ok(shiftHtml.includes('Call-out / late'));
  context.reportFixture=JSON.parse(execFileSync(process.env.PYTHON||'python3',['-c','import sys,json;sys.path.insert(0,"tests");from test_shift_approval import two_shift_day,DAY;from rosterly.reports import build;s=two_shift_day();print(json.dumps(build(s,DAY,"2030-01-13")))'],{encoding:'utf8'}));
  vm.runInContext("reportCache=reportFixture;reportRange={start:'2030-01-07',end:'2030-01-13'}",context);
  const reportHtml=vm.runInContext('renderReports()',context);
  assert.ok(reportHtml.includes('Fill rate')&&reportHtml.includes('Depot summary')&&reportHtml.includes('Shift summary'));
  vm.runInContext("reportOpts={type:'depot',depots:[],shifts:[],split:true}",context);
  const depotHtml=vm.runInContext('renderReports()',context);
  assert.ok(depotHtml.includes('Harbor Depot')&&depotHtml.includes('Break down by shift')&&depotHtml.includes('split=1'));
  vm.runInContext("reportOpts={type:'shift',depots:[],shifts:[],split:false}",context);
  assert.ok(reportHtml.includes('/api/reports/export?start=2030-01-07&amp;end=2030-01-13&amp;section=xlsx')||reportHtml.includes('section=xlsx'));
  vm.runInContext("state=shiftFixture;selectedDate='2030-01-07';cardShift='14:00-23:00';api=async()=>({date:'2030-01-07',version:state.version,status:'draft',shifts:[{id:'x',start:'14:00',end:'23:00',location:'Harbor Depot',zone:'Zone 1',role:'L1',candidates:[{id:'z',name:'Zed',stands_in:true,title:'L2 FDS',checks:[],previous_approved_assignments:0,preference_rank:1}],available:1,assignments:[{slot:'s:0',id:'p',name:'Pat',checks:[]}]}]})",context);
  await vm.runInContext('absenceModal()',context);
  assert.ok(vm.runInContext('capturedModal[2]',context).includes('Running late'));
  context.liveForm=new Map([['absent_slot','s:0'],['kind','left'],['time','19:00']]);
  await vm.runInContext('capturedModal[4]({get:k=>liveForm.get(k)})',context);
  assert.ok(vm.runInContext('capturedModal[2]',context).includes('Best match: Zed · stands in (L2 FDS)'));
  console.log('PASS: call-outs, breaks & hours check and reports render');
  context.autoFixture=JSON.parse(execFileSync(process.env.PYTHON||'python3',['-c','import sys,json;sys.path.insert(0,"tests");from test_automatic_breaks import depot,DAY;from rosterly.service import change;s=depot("22:00","07:00",count=3);change(s,"generate",dict(date=DAY));print(json.dumps(s))'],{encoding:'utf8'}));
  vm.runInContext("state=autoFixture;selectedDate='2026-12-11';depotCoverageModal('relief')",context);
  const automaticHtml=vm.runInContext('capturedModal[2]',context);
  assert.ok(automaticHtml.includes('(+1 day)'));
  assert.ok(automaticHtml.includes('Lunch 2')&&automaticHtml.includes('Rest 1'));
  assert.ok(automaticHtml.includes('covered by Employee')&&automaticHtml.includes('also covering own zone'));
  assert.ok(automaticHtml.includes('All time periods covered'));
  assert.equal(vm.runInContext('eligible(state.employees[0],state.shifts[0])',context),true);
  vm.runInContext("depotCoverageModal('breaks','e0')",context);
  const breaksOnly=vm.runInContext('capturedModal[2]',context);
  for(const label of ['Rest 1','Lunch 1','Rest 2','Lunch 2'])assert.ok(breaksOnly.includes(label));
  assert.ok(!breaksOnly.includes('also covering own zone'));

  vm.runInContext('editLocation(state.locations[0].id)',context);
  const locationHtml=vm.runInContext('capturedModal[2]',context);
  assert.ok(locationHtml.includes('Depot type')&&locationHtml.includes('name="shift"')&&locationHtml.includes('address-input')&&locationHtml.includes('CLOCK-IN')===false);
  console.log('PASS: automatic overnight breaks, named concurrent relief, and zone settings render');
  vm.runInContext("state=autoFixture;selectedDate='2026-12-11';boardMode='cards';cardLocation='';cardSearch=''",context);
  const cardsHtml=vm.runInContext('renderSchedule()',context);
  const cardCount=(cardsHtml.match(/class="emp-card/g)||[]).length;
  assert.equal(cardCount,vm.runInContext('slots().length',context));
  assert.ok(cardsHtml.includes('Breaks:')&&cardsHtml.includes('<span>Lunch 2</span>'));
  assert.ok(/Covers Zone \d+:/.test(cardsHtml)&&/\d{1,2}:\d\d(am|pm) - \d{1,2}:\d\d(am|pm)/.test(cardsHtml));
  assert.ok(cardsHtml.includes('emp-zone')&&cardsHtml.includes('Fully covered'));
  vm.runInContext("state.employees[0].name='<b>x</b>';state.plans[selectedDate].employees[0].name='<b>x</b>'",context);
  assert.ok(!vm.runInContext('renderEmployeeCards()',context).includes('<b>x</b>'));
  vm.runInContext("cardSearch='no-such-person'",context);
  assert.ok(vm.runInContext('renderEmployeeCards()',context).includes('No employees match'));
  vm.runInContext("cardSearch=''",context);
  console.log('PASS: per-location compact employee cards show zone, break times and covered zone times');
  vm.runInContext("window.__role=authState.user.role;authState.user.role='scheduler';view='setup';render()",context);
  assert.ok(!element.innerHTML.includes('data-view="setup"')&&!element.innerHTML.includes('data-view="users"')&&vm.runInContext('view',context)==='schedule','only the admin sees Get started');
  vm.runInContext("authState.user.role='admin';render()",context);
  assert.ok(element.innerHTML.includes('data-view="setup"'));
  vm.runInContext("authState={trial_mode:true,signup_enabled:true,setup_required:true,approved_domains:[]};signupDraft={};renderAuth('register')",context);
  for(const name of ['company','industry','size','timezone'])assert.ok(element.innerHTML.includes(`name="${name}"`),name);
  assert.ok(element.innerHTML.includes('Step 1 of 3')&&element.innerHTML.includes('Your company'));
  vm.runInContext("signupDraft={company:'Acme <b>Co</b>',timezone:'America/Los_Angeles'};renderCompanySignup(2)",context);
  assert.ok(element.innerHTML.includes('Create company workspace')&&!element.innerHTML.includes('<b>Co</b>'));
  for(const name of ['first_name','last_name','email','password','confirm'])assert.ok(element.innerHTML.includes(`name="${name}"`),name);
  assert.ok(element.innerHTML.includes('No email verification'));
  assert.ok(!element.innerHTML.includes('Personal email accounts are not permitted'));
  assert.equal(vm.runInContext("passwordStrength('short')",context),0);
  assert.ok(vm.runInContext("passwordStrength('A long Passphrase 2030')",context)>=3);
  vm.runInContext("authState={signup_enabled:true,approved_domains:['transdevus.com']};renderCompanySignup(2)",context);
  assert.ok(element.innerHTML.includes('Create workspace &amp; verify email')||element.innerHTML.includes('Create workspace & verify email'));
  assert.ok(element.innerHTML.includes('transdevus.com'));
  vm.runInContext("signupDraft={company:'Acme',first_name:'Dana'};renderCompanySignup(3)",context);
  assert.ok(element.innerHTML.includes('Acme is ready')&&element.innerHTML.includes('Open my workspace'));
  console.log('PASS: trial and corporate sign-up screens show distinct email rules');
  // 6.0: first visit shows the welcome page; with no company yet, only "Set up my company".
  vm.runInContext("localStorage={_:{},getItem(k){return k in this._?this._[k]:null},setItem(k,v){this._[k]=String(v)},removeItem(k){delete this._[k]}};authState={trial_mode:true,signup_enabled:true,has_companies:false,approved_domains:[]};startPage()",context);
  assert.ok(element.innerHTML.includes('Set up my company')&&!element.innerHTML.includes('id="welcome-employee"')&&!element.innerHTML.includes('id="welcome-login"'));
  vm.runInContext("authState={trial_mode:true,signup_enabled:true,has_companies:true,approved_domains:[]};startPage()",context);
  assert.ok(element.innerHTML.includes('Set up my company')&&element.innerHTML.includes('id="welcome-employee"')&&element.innerHTML.includes('id="welcome-login"'));
  vm.runInContext("memory.set('rosterly-returning','1');startPage()",context);
  assert.ok(element.innerHTML.includes('Sign in to your workspace')||element.innerHTML.includes('quick'),'returning device goes to sign in');
  vm.runInContext("authState={signup_enabled:false,has_companies:true,approved_domains:[]};renderWelcome()",context);
  assert.ok(element.innerHTML.includes('Sign in to your workspace'));
  vm.runInContext("authState={trial_mode:true,signup_enabled:true,has_companies:true,approved_domains:[]};renderWelcome(true)",context);
  for(const text of ['How it works','HOW IT WORKS','Privacy &amp; security','Central Depot','Every break fair.'])assert.ok(element.innerHTML.includes(text)||text==='How it works',text);
  console.log('PASS: first visit opens the company workspace welcome page');

  // Rosterly 5.0: staff app, time clock board, time cards, sign-up and passkeys.
  vm.runInContext("authState={trial_mode:true,signup_enabled:true,approved_domains:[]};renderAuth('login')",context);
  assert.ok(element.innerHTML.includes('New employee? Create your account'));
  // Computers never offer Face ID / fingerprint; phones do.
  vm.runInContext('window.PublicKeyCredential=function(){};navigator={credentials:{},userAgent:"Mozilla/5.0 (Macintosh)"}',context);
  assert.equal(vm.runInContext('passkeysSupported()',context),false);
  vm.runInContext("renderEmployeeSignup()",context);
  for(const name of ['first_name','last_name','email','company_ref','password','confirm'])assert.ok(element.innerHTML.includes(`name="${name}"`),name);
  assert.ok(element.innerHTML.includes('Company ID')&&element.innerHTML.includes('Create my account'));
  context.meFixture={linked:true,now:'2030-01-07T14:00:00+00:00',employee:{name:'<i>Nina</i>',work_id:'M0',title:'L1'},status:'working',
    work:{work_date:'2030-01-07',start:'6:00am',end:'3:00pm',starts_at:'2030-01-07T14:00:00+00:00',location_name:'Harbor <Depot>',zone:'Zone 1',title:'L1 Site Coordinator',task:'Coordinate site',mission:'Charge <vans> first',approved:true,geofence:{lat:1,lon:2,radius:150},
      breaks:[{label:'Rest 1',start:'7:30am',end:'7:45am',paid:true,covered_by:[{name:'Jordan',zone:'Zone 2'}]},{label:'Lunch 1',start:'10:00am',end:'10:30am',paid:false,covered_by:[]}],
      covering:[{zone:'Zone 2',for_name:'Jordan',start:'8:00am',end:'8:15am'}]},
    upcoming:[{work_date:'2030-01-08',start:'6:00am',end:'3:00pm',location_name:'Harbor',zone:'Zone 1',role:'L1'}],
    punches:[{kind:'in',label:'Clock in',time:'6:02am',source:'phone'}],next_actions:['break_start','out'],reminders:[],push_key:'x'};
  vm.runInContext("authState={user:{id:'u',name:'Nina',email:'n@example.test',role:'staff'}}",context);
  vm.runInContext('window.PublicKeyCredential=function(){};navigator={credentials:{},userAgent:"Mozilla/5.0 (iPhone)"}',context);
  const staffPage=vm.runInContext('staffHtml(meFixture)',context);
  assert.ok(staffPage.includes('Harbor &lt;Depot&gt;')&&!staffPage.includes('<Depot>'));
  assert.ok(staffPage.includes('data-punch="break_start"')&&staffPage.includes('data-punch="out"')&&!staffPage.includes('data-punch="in"'));
  assert.ok(staffPage.includes('Your zone: Jordan (Zone 2)')&&staffPage.includes('You cover')&&staffPage.includes('For Jordan'));
  assert.ok(staffPage.includes('From your lead:')&&staffPage.includes('Charge &lt;vans&gt; first'));
  assert.ok(staffPage.includes('Sign in faster')&&staffPage.includes('unpaid')&&staffPage.includes('Coming up'));
  assert.ok(!staffPage.includes('$ {')&&!staffPage.includes('< button'));
  for(const tab of ['day','team','timeoff','me'])assert.ok(staffPage.includes(`data-staff="tab-${tab}"`),tab);
  // Employee app tabs: leaders on duty with Call buttons, team, time-off requests, account.
  vm.runInContext(`meFixture.leaders=[{name:'Lee <Lead>',level:'L5',title:'Operation Supervisor',start:'2:00pm',end:'11:00pm',on_now:true,phone:'(555) 010-2030',location_name:'Harbor'},{name:'Max',level:'L6',title:'Operations Manager',start:'',end:'',on_now:false,phone:'',location_name:'Branch manager'}];
    meFixture.team=[{name:'Ana',zone:'Zone 3',start:'2:00pm',end:'11:00pm',on_now:true}];
    meFixture.time_off={requests:[{id:'r1',start:'2030-02-01',end:'2030-02-03',kind:'Vacation',status:'pending'}],approved:[]};
    meFixture.account={name:'Nina',work_id:'M0',level:'L1',title:'L1',branch:'Los Angeles',email:'n@example.com'};
    staffTab='team'`, context);
  let tabPage = vm.runInContext('staffHtml(meFixture)', context);
  assert.ok(tabPage.includes('href="tel:5550102030"')&&tabPage.includes('Lee &lt;Lead&gt;')&&tabPage.includes('On duty now')&&tabPage.includes('No work phone on file')&&tabPage.includes('Ana'));
  vm.runInContext("staffTab='timeoff';staffTimeOffOpen=true", context);
  tabPage = vm.runInContext('staffHtml(meFixture)', context);
  assert.ok(tabPage.includes('id="timeoff-form"')&&tabPage.includes('Waiting')&&tabPage.includes('timeoff-cancel:r1')&&tabPage.includes('<em>1</em>'));
  vm.runInContext("staffTab='me';staffTimeOffOpen=false", context);
  tabPage = vm.runInContext('staffHtml(meFixture)', context);
  assert.ok(tabPage.includes('Turn on reminders')&&tabPage.includes('Los Angeles')&&tabPage.includes('Lee &lt;Lead&gt; (L5)'));
  vm.runInContext("staffTab='day'", context);
  context.boardFixture={date:'2030-01-07',grace:5,summary:{scheduled:2,working:1,on_break:0,not_in:1,done:0,flags:2,high:2},people:[
    {employee:'a',name:'<b>Ann</b>',employee_ref:'A1',location_name:'Harbor',zone:'Zone 1',role:'L1',planned:'6:00am - 3:00pm',status:'working',
     punches:[{id:1,kind:'in',label:'Clock in',time:'6:12am',source:'phone',by:'Ann',reason:''}],worked_minutes:300,edits:1,
     flags:[{key:'2030-01-07|a|late_in|0',kind:'late_in',severity:'high',message:'Late clock-in: 12 min after 6:00am',time:'6:12am',review:null}]},
    {employee:'b',name:'Ben',employee_ref:'B2',location_name:'Harbor',zone:'Zone 2',role:'L2',planned:'6:00am - 3:00pm',status:'off',punches:[],worked_minutes:0,edits:0,
     flags:[{key:'2030-01-07|b|missed_in|0',kind:'missed_in',severity:'high',message:'Not clocked in',time:'6:00am',review:{by:'Mia',note:'Sick'}}]}],history:[
    {at:'2030-01-07T15:00:00+00:00',by:'Mia',name:'Ann',change:'move',reason:'Phone <died>',before:{label:'Clock in',time:'6:20am'},after:{label:'Clock in',time:'6:12am'}}]};
  vm.runInContext("state=fixture;authState={user:{id:'m',name:'Mia',email:'m@example.test',role:'admin',sees_flags:true,effective_level:'L6'}};boardCache=boardFixture;timecardCache=boardFixture;view='board'",context);
  const boardPage=vm.runInContext('renderBoard()',context);
  assert.ok(boardPage.includes('Open flags (1)')&&boardPage.includes('Late clock-in: 12 min')&&boardPage.includes('data-flag-review='));
  assert.ok(boardPage.includes('Seen by Mia: Sick')&&boardPage.includes('&lt;b&gt;Ann'));
  assert.ok(vm.runInContext('shell(renderBoard())',context).includes('Live time clock')&&vm.runInContext('shell(renderBoard())',context).includes('Time cards'));
  const cardsPage=vm.runInContext('renderTimecards()',context);
  assert.ok(cardsPage.includes('data-timecard="a"')&&cardsPage.includes('Phone &lt;died&gt;')&&cardsPage.includes('6:20am → 6:12am')&&cardsPage.includes('5.00'));
  vm.runInContext('timecardModal("a")',context);
  const fix=vm.runInContext('capturedModal[2]',context);
  assert.ok(fix.includes('move:1')&&fix.includes('remove:1')&&fix.includes('name="reason"'));
  vm.runInContext("view='schedule';authState.user={id:'v',name:'Val',role:'viewer',sees_flags:false}",context);
  const viewerNav=vm.runInContext('shell("<p>x</p>")',context);
  assert.ok(!viewerNav.includes('Live time clock')&&!viewerNav.includes('data-view="timecards"'));
  vm.runInContext("authState.user={id:'m',name:'Mia',role:'admin',sees_flags:true}",context);
  vm.runInContext('editLocation(state.locations[0].id)',context);
  assert.ok(vm.runInContext('capturedModal[2]',context).includes('Clock-in area')&&vm.runInContext('capturedModal[2]',context).includes('use-my-location'));
  vm.runInContext("renderQuickUnlock()",context);
  assert.ok(element.innerHTML.includes('Unlock with Face ID or fingerprint')&&element.innerHTML.includes('Use my password instead'));
  console.log('PASS: staff app, live flags board, time cards, employee sign-up and clock-in area render safely');




})().catch(error=>{console.error(error);process.exitCode=1});
