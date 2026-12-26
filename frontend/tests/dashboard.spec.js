import {test,expect} from '@playwright/test';

// Deterministic browser contract tests. No real database/LLM or credentials.
const A='11111111-1111-4111-8111-111111111111', B='22222222-2222-4222-8222-222222222222';
const I='33333333-3333-4333-8333-333333333333', L='44444444-4444-4444-8444-444444444444', R='55555555-5555-4555-8555-555555555555';
const time='2026-12-24T10:00:03Z';
function mock(){
 const users={engineer:{id:'eng',organization_id:A,email:'engineer@example.com',role:'engineer'},viewer:{id:'view',organization_id:A,email:'viewer@example.com',role:'viewer'},admin:{id:'admin',organization_id:A,email:'admin@example.com',role:'admin'},other:{id:'other',organization_id:B,email:'admin@example.com',role:'admin'}};
 let items=[],logs=[],report=null,run=null,failSearch=false;
 async function setup(page){
 await page.route('**/api/**',async route=>{
  const req=route.request(),p=new URL(req.url()).pathname.replace(/^\/api/,''),m=req.method(),payload=req.postDataJSON(),who=users[(req.headers().authorization||'').replace('Bearer ','')];
  const send=(status,data)=>route.fulfill({status,json:data});
  const denied=()=>send(403,{detail:'Insufficient permissions'});const missing=()=>send(404,{detail:'Incident not found'});
  if(p==='/workspace/activity')return send(200,[]);
  if(p==='/auth/usage')return send(200,{investigations:5,simultaneous:2,uploads:20,storage_bytes:104857600});
  if(p==='/health')return send(200,{status:'ok'});
  if(p==='/auth/signup'){
    expect(payload.organization).toBe('Demo team');
    expect(payload.password).toBe(payload.confirmation);
    return send(201,{access_token:'admin'});
  }
  if(p==='/auth/login') {
    const k=payload.organization_slug==='other-team'?'other':payload.email.split('@')[0];
    return users[k]&&payload.password==='test-password'?send(200,{access_token:k,token_type:'bearer'}):send(401,{detail:'Invalid credentials'});
  }
  if(!who)return send(401,{detail:'Invalid credentials'});
  if(p==='/auth/me')return send(200,who);
  if(p==='/incidents'&&m==='GET')return send(200,who.organization_id===A?items:[]);
  if(p==='/incidents'&&m==='POST'){if(who.role==='viewer')return denied();const item={...payload,id:I,created_at:time,status:'open'};items=[item];return send(201,item)}
  if(p==='/day5/metrics')return who.role==='admin'?send(200,{search_request:{count:1}}):denied();
  if(who.organization_id!==A)return missing();
  if(p.startsWith('/incidents/')&&!items.length)return missing();
  const base='/incidents/'+I;
  if(p===base&&m==='GET')return send(200,items[0]);
  if(p===base&&m==='PATCH'){if(who.role==='viewer')return denied();items[0]={...items[0],...payload};return send(200,items[0])}
  if(p===base+'/logs/raw'&&m==='POST'){if(who.role==='viewer')return denied();const l={id:L,incident_id:I,timestamp:time,service:'payment-service',level:'ERROR',message:payload.raw_log.split(' ').slice(3).join(' '),trace_id:payload.trace_id};logs=[l];return send(201,l)}
  if(p===base+'/logs')return send(200,logs);
  if(p===base+'/traces')return send(200,logs.length?{T1:logs}:{});
  const evidence={id:'log:'+L,source:'log',excerpt:'ERROR payment-service: DB_CONN_TIMEOUT',metadata:{log_id:L,incident_id:I,service:'payment-service',timestamp:time}};
  const buildReport=()=>({status:logs.length?'needs_verification':'insufficient_evidence',summary:logs.length?'A database timeout was observed.':'Insufficient evidence.',incident_id:I,analysis_id:'analysis-1',model_id:logs.length?'fixture-model':null,prompt_version:'rootscope-investigator-v1',hypotheses:logs.length?[{cause:'Connection pool exhaustion',evidence_ids:[evidence.id],counterevidence_ids:[],verification:'Inspect pool usage.'}]:[],missing_evidence:['Pool metrics'],recommended_checks:['Inspect database metrics'],risk_level:'unknown',evidence:logs.length?[evidence]:[]});
  if(p===base+'/search'){if(failSearch)return send(503,{detail:'Evidence service unavailable'});return send(200,{incident_id:I,query:payload.query,total_evidence:1,results:logs.length?[{...evidence,text:evidence.excerpt,bm25_score:1,vector_score:.8,rrf_score:.03,rerank_score:.9}]:[]})}
  if(p===base+'/analysis')return report?send(200,report):missing();
  if(p===base+'/investigate'){if(who.role==='viewer')return denied();report=buildReport();return send(200,report)}
  if(p===base+'/agent-runs'){if(who.role==='viewer')return denied();expect(payload.request_id).toMatch(/^[0-9a-f-]{36}$/);run={run_id:R,incident_id:I,organization_id:A,question:payload.question,status:'awaiting_review',attempts:1,pending_interrupt:true,analysis:buildReport(),ledger:[{tool:'search_incident_logs',result:'ok',attempt:1}],proposal:{approval_id:'approval-1',digest:'a'.repeat(64),expires_at:'2099-01-01T00:00:00Z',plan:{read_only_checks:['Inspect database metrics']}}};return send(200,run)}
  if(p==='/agent-runs/'+R&&m==='GET')return run?send(200,run):missing();
  if(p==='/agent-runs/'+R+'/decision'){if(who.role!=='admin')return denied();expect(payload.digest).toBe(run.proposal.digest);expect(payload.approval_id).toBe(run.proposal.approval_id);expect(payload.decision_id).toMatch(/^[0-9a-f-]{36}$/);run={...run,status:payload.choice==='approve'?'approved':'rejected',pending_interrupt:false,report:{outcome:payload.choice==='approve'?'approved':'rejected',remediation_executed:false}};return send(200,run)}
  return send(404,{detail:'Not found'});
 });
 }
 return {setup,fail:()=>{failSearch=true},seed:()=>{items=[{id:I,title:'Payment failure',service:'payment-service',severity:'critical',description:'Timeout',status:'open',created_at:time}];logs=[{id:L,incident_id:I,timestamp:time,service:'payment-service',level:'ERROR',message:'DB_CONN_TIMEOUT',trace_id:'T1'}]}};
}
async function login(page,role='engineer',org='rootscope'){
 await page.goto('/login');await page.getByLabel('Organization slug').fill(org);await page.getByLabel('Email address').fill((role==='other'?'admin':role)+'@example.com');await page.getByLabel('Password').fill('test-password');await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page.getByRole('heading',{name:'Incident overview'})).toBeVisible();
}
test('engineer creates, ingests, searches, investigates and admin approves',async({page})=>{
 const fixture=mock();await fixture.setup(page);await login(page);
 await page.getByRole('button',{name:'New incident'}).click();
 await page.getByLabel('Incident title').fill('Payment failure');await page.getByLabel('Service',{exact:true}).fill('payment-service');await page.getByLabel('Severity',{exact:true}).selectOption('critical');await page.getByLabel('Description',{exact:true}).fill('Payment timeout');await page.getByRole('button',{name:'Create incident'}).click();
 await expect(page.getByRole('heading',{name:'Payment failure'})).toBeVisible();
 await page.getByRole('button',{name:'Ingest log'}).click();await page.getByLabel('Raw log').fill(time+' ERROR payment-service DB_CONN_TIMEOUT');await page.getByLabel('Trace ID (optional)').fill('T1');await page.getByRole('button',{name:'Save log'}).click();await expect(page.getByText('DB_CONN_TIMEOUT',{exact:true})).toBeVisible();
 await page.getByRole('tab',{name:'Evidence search'}).click();await page.getByLabel('Search query').fill('DB_CONN_TIMEOUT');await page.getByRole('button',{name:'Search evidence'}).click();await expect(page.getByText('1 results · 1 evidence documents')).toBeVisible();
 await page.getByRole('tab',{name:'Investigation'}).click();await page.getByLabel('Investigation question').fill('Why timeout?');await page.getByRole('button',{name:'Run investigation'}).click();await expect(page.getByText('1. Connection pool exhaustion')).toBeVisible();await page.getByRole('button',{name:'log:'+L,exact:true}).first().click();await expect(page.getByRole('region',{name:'Selected citation'})).toContainText('DB_CONN_TIMEOUT');
 await page.getByRole('tab',{name:'Agent runs'}).click();await page.getByLabel('Agent question').fill('Why timeout?');await page.getByRole('button',{name:'Start agent run'}).click();await expect(page.getByText('awaiting review',{exact:true})).toBeVisible();await expect(page.getByRole('button',{name:'Approve plan'})).toHaveCount(0);
 await page.getByRole('button',{name:'Sign out'}).click();await login(page,'admin');await page.getByRole('button',{name:'Payment failure',exact:true}).click();await page.getByRole('tab',{name:'Agent runs'}).click();await page.getByLabel('Load existing run by ID').fill(R);await page.getByRole('button',{name:'Load run',exact:true}).click();await page.getByRole('button',{name:'Approve plan'}).click();await expect(page.getByText('Remediation executed:')).toContainText('false');await expect(page.getByText('approved',{exact:true})).toHaveCount(2);
});
test('viewer cannot write; other tenant sees no incidents and direct URL is denied',async({page})=>{
 const f=mock();f.seed();await f.setup(page);await login(page,'viewer');
 await expect(page.getByRole('button',{name:'New incident'})).toHaveCount(0);await page.getByRole('button',{name:'Payment failure',exact:true}).click();await expect(page.getByRole('button',{name:'Ingest log'})).toHaveCount(0);
 await page.getByRole('tab',{name:'Investigation'}).click();await expect(page.getByRole('button',{name:'Run investigation'})).toHaveCount(0);
 await page.getByRole('button',{name:'Sign out'}).click();await login(page,'other','other-team');await expect(page.getByText('No matching incidents')).toBeVisible();
 // navigate inside current SPA: a full page reload intentionally clears token.
 await page.evaluate(id=>{history.pushState({},'', '/incidents/'+id);window.dispatchEvent(new PopStateEvent('popstate'))},I);
 await expect(page.getByRole('alert')).toContainText('Resource not found');await expect(page.getByRole('heading',{name:'Payment failure'})).toHaveCount(0);
});
test('service failure is visible rather than a false empty result',async({page})=>{
 const f=mock();f.seed();f.fail();await f.setup(page);await login(page);await page.getByRole('button',{name:'Payment failure',exact:true}).click();await page.getByRole('tab',{name:'Evidence search'}).click();await page.getByLabel('Search query').fill('timeout');await page.getByRole('button',{name:'Search evidence'}).click();await expect(page.getByRole('alert')).toContainText('Evidence service unavailable');await expect(page.getByText('No evidence returned')).toHaveCount(0);
});
test('login handles invalid credentials and does not persist the token',async({page})=>{
 const f=mock();await f.setup(page);await page.goto('/login');await page.getByLabel('Email address').fill('engineer@example.com');await page.getByLabel('Password').fill('wrong');await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page.getByRole('alert')).toContainText('Invalid credentials');await login(page);await page.reload();await expect(page.getByRole('heading',{name:'Sign in'})).toBeVisible();expect(await page.evaluate(()=>Object.keys(localStorage))).toEqual([]);
});

test('empty evidence abstains and admin can reject a review',async({page})=>{
 const f=mock();await f.setup(page);await login(page,'admin');
 await page.getByRole('button',{name:'New incident'}).click();await page.getByLabel('Incident title').fill('Empty incident');await page.getByLabel('Service',{exact:true}).fill('payment-service');await page.getByRole('button',{name:'Create incident'}).click();
 await page.getByRole('tab',{name:'Investigation'}).click();await page.getByLabel('Investigation question').fill('What failed?');await page.getByRole('button',{name:'Run investigation'}).click();await expect(page.getByText('insufficient evidence',{exact:true})).toBeVisible();await expect(page.getByText('No grounded hypothesis available.')).toBeVisible();
 // Seed the test fixture before exercising the separate review path.
 f.seed();await page.getByRole('tab',{name:'Agent runs'}).click();await page.getByLabel('Agent question').fill('Investigate timeout');await page.getByRole('button',{name:'Start agent run'}).click();await page.getByRole('button',{name:'Reject plan'}).click();await expect(page.getByText('Remediation executed:')).toContainText('false');await expect(page.getByText('rejected',{exact:true})).toHaveCount(2);
});

test('signup opens the new organization immediately',async({page})=>{
 await mock().setup(page);
 await page.goto('/login');
 await page.getByRole('link',{name:'Create an account'}).click();
 await page.getByLabel('Full name').fill('Demo Owner');
 await page.getByLabel('Email address').fill('owner@example.test');
 await page.getByLabel('Organization (optional)').fill('Demo team');
 await page.locator('#new-password').fill('Example!only123');
 await page.getByLabel('Confirm password').fill('wrong');
 const submit=page.getByRole('button',{name:'Create account'});
 await expect(submit).toBeDisabled();
 await page.getByLabel('Confirm password').fill('Example!only123');
 await submit.click();
 await expect(page.getByRole('heading',{name:'Incident overview'})).toBeVisible();
 await expect(page.locator('.workspace strong')).toHaveText('Demo team');
});

test('workspace navigation and responsive layout',async({page})=>{
 const fixture=mock();fixture.seed();await fixture.setup(page);await login(page,'admin');
 for(const width of [1440,1280,768,390]){
   await page.setViewportSize({width,height:900});
   await expect(page.locator('.stats')).toBeVisible();
   expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
   if(process.env.CAPTURE)await page.screenshot({path:'../screenshots/dashboard-'+width+'.png'});
 }
 await page.setViewportSize({width:1440,height:900});
 for(const path of ['new','incidents','upload','agents','history','reports','approvals','usage','metrics','dashboard']){
   await page.locator('.dashnav a[href="/'+path+'"]').click();
   await expect(page).toHaveURL(new RegExp('/'+path+'$'));
 }
 for(const name of ['Team Members','Settings']){
   await page.getByRole('button',{name,exact:true}).click();
   await expect(page.getByRole('dialog')).toBeVisible();
   await page.getByRole('button',{name:'Close',exact:true}).click();
 }
});
