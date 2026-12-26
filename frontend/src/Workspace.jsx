import React,{useState,useEffect,useMemo,useRef} from 'react';
import {Routes,Route,Navigate,useNavigate,useParams,NavLink} from 'react-router-dom';
import {Activity,AlertTriangle,ArrowRight,ArrowLeft,CheckCircle2,ChevronRight,Clock3,Database,FileSearch,GitBranch,LayoutDashboard,LogOut,Plus,RefreshCw,Search,ShieldCheck,Terminal,Workflow,X,Menu,Copy,ChartNoAxesCombined} from 'lucide-react';
import {BarChart,Bar,ResponsiveContainer,XAxis,YAxis,Tooltip} from 'recharts';
import {http,makeApi,message,writable,approver,newId} from './api';

const severities=['low','medium','high','critical'];
const pretty=s=>String(s??'unknown').replaceAll('_',' ');
const stamp=s=>s ? new Date(s).toLocaleString() : '—';
const ErrorBox=({error})=>error?<div className="notice error" role="alert"><AlertTriangle size={18}/><span>{error}</span></div>:null;
const Empty=({title,children})=><div className="empty"><FileSearch size={30}/><strong>{title}</strong>{children&&<p>{children}</p>}</div>;
const Badge=({value})=><span className={'badge '+String(value).toLowerCase().replaceAll(' ','_')}>{pretty(value)}</span>;
const Panel=({title,subtitle,action,children})=><section className="panel"><header className="panel-title"><div><h2>{title}</h2>{subtitle&&<p>{subtitle}</p>}</div>{action}</header>{children}</section>;
const Button=({children,icon:Icon,kind='primary',...props})=><button className={'button '+kind} {...props}>{Icon&&<Icon size={17}/>} {children}</button>;
const Loading=()=> <div className="loading"><RefreshCw size={17} className="spin"/> Loading…</div>;
function useAction(){
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const guard=useRef(false);
  async function perform(fn){if(guard.current)return;guard.current=true;setBusy(true);setError('');try{return await fn()}catch(e){setError(message(e))}finally{guard.current=false;setBusy(false)}}
  return {busy,error,perform,setError};
}
function Account({api,session,switchSession,logout,title,close}){
 const dialog=useRef(null), action=useAction();
 const [sessions,setSessions]=useState([]),[display,setDisplay]=useState(""),[spaces,setSpaces]=useState([]),[members,setMembers]=useState([]),[notice,setNotice]=useState('');
 const user=session.user, team=!!user.principal&&user.principal!==user.id, base='/workspaces/'+user.organization_id;
 const call=api.account;
 async function reload(){
   const list=await call('GET','/workspaces');
   setSpaces(list);
   setSessions(await call('GET','/auth/sessions'));
   if(list.length)setDisplay((await call('GET','/users/me')).name);
   if(team)setMembers(await call('GET',base+'/members'));
 }
 function form(path,method='POST'){
   return event=>{
     event.preventDefault();
     const el=event.currentTarget, body=Object.fromEntries(new FormData(el));
     action.perform(async()=>{
       const result=await call(method,path,body);
       el.reset();
       setNotice(result.development_code||result.message||'Saved');
       if(path==='/users/change-password')logout();
       else await reload();
     });
   };
 }
 function switchTo(space){
   action.perform(async()=>{
     const {access_token}=await call('POST','/workspaces/'+space.id+'/switch');
     const next=await makeApi(access_token).me();
     switchSession({user:next,org:space.name,token:access_token});
   });
 }
 useEffect(()=>{dialog.current.showModal();action.perform(reload)},[]);
 return <><dialog className="account" ref={dialog} onClose={close}>
   <button style={{float:'right'}} onClick={()=>dialog.current.close()}>Close</button>
   <h2>{title}</h2><p>{user.email}</p>
   {title==='Team Members'&&!team&&<p>Switch to a team or create one below to manage members.</p>}
   <ErrorBox error={action.error}/><p role="status">{notice}</p>
   <h3>Workspaces</h3>
   {spaces.map(w=><button key={w.id} onClick={()=>switchTo(w)} disabled={action.busy||w.id===user.organization_id}>{w.name} ({w.role})</button>)}
   {spaces.length>0&&<>
   <form onSubmit={form('/workspaces')}><label>Team name<input required name="name"/></label><button>Create team</button></form>
   <form onSubmit={form('/workspaces/accept')}><label>Invitation code<input required name="token"/></label><button>Join team</button></form>
   {team&&user.role==='admin'&&<form onSubmit={form(base+'/invite')}><label>Invite by email<input type="email" name="email" required/></label>
     <select name="role"><option>viewer</option><option>engineer</option>{user.owner&&<option>admin</option>}</select><button>Send invitation</button></form>}
   {members.map(m=><div key={m.id}>{m.email} / {m.role}
     {user.role==='admin'&&m.role!=='owner'&&<><select value={m.role} onChange={e=>{
       const role=e.target.value;
       action.perform(async()=>{await call('PATCH',base+'/members/'+m.id,{role});await reload()});
     }}><option>viewer</option><option>engineer</option><option>admin</option></select>
     <button onClick={()=>{if(window.confirm('Remove this member?'))action.perform(async()=>{await call('DELETE',base+'/members/'+m.id);await reload()})}}>Remove</button></>}
   </div>)}
   <h3>Profile / {display}</h3>
   <form onSubmit={form('/users/me','PATCH')}><label>Display name<input required name="name"/></label><button>Update name</button></form>
   <form onSubmit={form('/users/change-password')}><label>Current password<input required name="current" type="password"/></label>
   <label>New password<input name="password" type="password" required minLength={12}/></label><button>Change password</button></form>
   </>}
   <h3>Active sessions in this workspace</h3>
   {sessions.map(s=><p key={s.id}>{stamp(s.created)} <button onClick={()=>action.perform(async()=>{await call('DELETE','/auth/sessions/'+s.id);await reload()})}>Revoke</button></p>)}
   <button onClick={()=>action.perform(async()=>{await call('POST','/auth/logout?everywhere=true');logout()})}>Sign out everywhere</button>
   {!team&&spaces.length>0&&<details><summary>Delete account</summary>
   <p>This permanently removes your login and profile. Shared records remain anonymized. Team owners and accounts with personal incidents cannot be closed.</p>
   <form onSubmit={e=>{
     e.preventDefault();
     const data=Object.fromEntries(new FormData(e.currentTarget));
     action.perform(async()=>{await call('DELETE','/users/me',data);logout()});
   }}>
   <label>Type DELETE {user.email}<input name="confirmation" required/></label>
   <label>Confirm password<input type="password" name="password" required/></label>
   <button disabled={action.busy}>Permanently delete account</button></form></details>}
 </dialog></>;
}

function Usage({api}){
  const [usage,setUsage]=useState(null);
  useEffect(()=>{
    let current=true;
    const load=()=>api.usage().then(data=>{if(current)setUsage(data)}).catch(()=>{if(current)setUsage(null)});
    load();
    const timer=setInterval(load,30000);
    return ()=>{current=false;clearInterval(timer)};
  },[api]);
  return usage?<div className="usage-strip">{[['Investigations left today',usage.investigations],['Available slots',usage.simultaneous],['Uploads left today',usage.uploads],['Storage left',Math.floor(usage.storage_bytes/1048576)+' MB']].map(([l,n])=><div key={l}><b>{n}</b><small>{l}</small></div>)}</div>:<p>Usage unavailable</p>;
}

function Overview({api,role,Snapshot,listing=false}){
  const [items,setItems]=useState(null),[error,setError]=useState(''),[filter,setFilter]=useState('all'),[query,setQuery]=useState(()=>new URLSearchParams(window.location.search).get('q')||''),[show,setShow]=useState(false);
  const nav=useNavigate();
  useEffect(()=>{const c=new AbortController();setError('');api.incidents(c.signal).then(setItems).catch(e=>{if(!c.signal.aborted)setError(message(e))});return()=>c.abort()},[api]);
  const filtered=(items||[]).filter(i=>(filter==='all'||i.severity===filter)&&[i.title,i.service,i.status].join(' ').toLowerCase().includes(query.toLowerCase()));
  const count=s=>(items||[]).filter(i=>i.severity===s).length;
  const refresh=async()=>{setError('');try{setItems(await api.incidents())}catch(e){setError(message(e))}};
  return <><header className="page-title"><div><div className="eyebrow">OPERATIONS / INCIDENTS</div><h1>{listing?'All incidents':'Incident overview'}</h1><p>Monitor service disruptions and investigate the evidence behind them.</p></div>{writable(role)&&<Button icon={Plus} onClick={()=>setShow(true)}>New incident</Button>}</header>
    <ErrorBox error={error}/>{items===null&&!error?<Loading/>:items!==null&&<><div className="stats">{[['Total incidents',items.length,LayoutDashboard,'blue'],['Critical',count('critical'),AlertTriangle,'red'],['High severity',count('high'),Activity,'orange'],['Open incidents',items.filter(i=>i.status==='open').length,Clock3,'green']].map(([label,n,Icon,color])=><div className="stat" key={label}><span className={'stat-icon '+color}><Icon size={20}/></span><span>{label}</span><strong>{n}</strong></div>)}</div>
    {!listing&&<Snapshot api={api} items={items}/>}{!listing&&<Panel title="Severity distribution" subtitle="All incidents in your organization"><div className="chart"><ResponsiveContainer width="100%" height={180}><BarChart data={severities.map(s=>({severity:s,incidents:count(s)}))} margin={{left:-20,right:12,top:5}}><XAxis dataKey="severity" tickLine={false} axisLine={false}/><YAxis allowDecimals={false} tickLine={false} axisLine={false}/><Tooltip cursor={{fill:"#eef2fa"}}/><Bar dataKey="incidents" fill="#4267d6" radius={[5,5,0,0]} maxBarSize={75} isAnimationActive={false}/></BarChart></ResponsiveContainer></div></Panel>}
    <Panel title={listing?"Incidents":"Recent incidents"} subtitle={filtered.length+' matching incidents'} action={<Button icon={RefreshCw} kind="secondary" onClick={refresh}>Refresh</Button>}><div className="filters"><div className="searchbox"><Search size={17}/><input aria-label="Filter incidents" placeholder="Find an incident or service" value={query} onChange={e=>setQuery(e.target.value)}/></div><select aria-label="Severity filter" value={filter} onChange={e=>setFilter(e.target.value)}><option value="all">All severities</option>{severities.map(s=><option key={s}>{s}</option>)}</select></div>
    {filtered.length===0?<Empty title="No matching incidents">{writable(role)?'Create a new incident or change your filters.':'No incidents are available to your role in this organization.'}</Empty>:<div className="table-wrap"><table><thead><tr><th>Incident</th><th>Service</th><th>Severity</th><th>Status</th><th>Created</th><th/></tr></thead><tbody>{[...filtered].sort((a,b)=>new Date(b.created_at)-new Date(a.created_at)).map(i=><tr key={i.id}><td><button className="text-btn" onClick={()=>nav('/incidents/'+i.id)}>{i.title}</button><small className="mono muted">{i.id.slice(0,8)}</small></td><td>{i.service}</td><td><Badge value={i.severity}/></td><td><Badge value={i.status}/></td><td className="muted">{stamp(i.created_at)}</td><td><button className="icon-btn" aria-label={'Open '+i.title} onClick={()=>nav('/incidents/'+i.id)}><ChevronRight size={19}/></button></td></tr>)}</tbody></table></div>}</Panel></>}
    {show&&<CreateIncident api={api} close={()=>setShow(false)} success={i=>{setShow(false);nav('/incidents/'+i.id)}}/>}</>
}
function CreateIncident({api,close,success}){
 const [form,setForm]=useState({title:'',service:'',severity:'high',description:''}),action=useAction();
 const set=(k,v)=>setForm({...form,[k]:v});
 return <div className="overlay"><section role="dialog" aria-modal="true" aria-label="New incident" className="dialog"><header className="panel-title"><h2>New incident</h2><button className="icon-btn" aria-label="Close" onClick={close} disabled={action.busy}><X/></button></header><form onSubmit={e=>{e.preventDefault();action.perform(async()=>success(await api.create(form)))}}><label>Incident title<input required minLength={3} maxLength={255} value={form.title} onChange={e=>set('title',e.target.value)}/></label><label>Service<input required maxLength={100} value={form.service} onChange={e=>set('service',e.target.value)}/></label><label>Severity<select aria-label="Severity" value={form.severity} onChange={e=>set('severity',e.target.value)}>{severities.map(s=><option key={s}>{s}</option>)}</select></label><label>Description<textarea rows="4" maxLength={10000} value={form.description} onChange={e=>set('description',e.target.value)}/></label><ErrorBox error={action.error}/><Button disabled={action.busy} icon={Plus}>{action.busy?'Creating…':'Create incident'}</Button></form></section></div>
}
function IncidentRoute(props){const {id}=useParams();return <Incident key={id} id={id} {...props}/>}
function Incident({id,api,role}){
  const [item,setItem]=useState(null),[error,setError]=useState(''),[tab,setTab]=useState(()=>({agents:'Agent runs',new:'Investigation'})[new URLSearchParams(window.location.search).get('tab')]||'Timeline'),[logs,setLogs]=useState([]),[traces,setTraces]=useState({}),[logError,setLogError]=useState(''),[logBusy,setLogBusy]=useState(true),[description,setDescription]=useState(null);
  const action=useAction(),nav=useNavigate();
  async function refreshLogs(signal){setLogBusy(true);setLogError('');try{const [l,t]=await Promise.all([api.logs(id,signal),api.traces(id,signal)]);if(!signal?.aborted){setLogs(l);setTraces(t)}}catch(e){if(!signal?.aborted)setLogError(message(e))}finally{if(!signal?.aborted)setLogBusy(false)}}
  useEffect(()=>{const c=new AbortController();api.incident(id,c.signal).then(i=>{if(!c.signal.aborted){setItem(i);refreshLogs(c.signal)}}).catch(e=>{if(!c.signal.aborted)setError(message(e))});return()=>c.abort()},[api,id]);
  return <><button className="back text-btn" onClick={()=>nav('/incidents')}><ArrowLeft size={17}/> Back to incidents</button><ErrorBox error={error}/>{!item&&!error?<Loading/>:item&&<><header className="page-title"><div><div className="eyebrow">{item.service} / INCIDENT</div><h1>{item.title}</h1><p className="mono small">{item.id}</p></div><div className="inline"><Badge value={item.severity}/><Badge value={item.status}/></div></header><section className="panel summary"><div><h3>Incident description</h3><p>{item.description||'No description supplied.'}</p><small className="muted">Created {stamp(item.created_at)}</small></div>{writable(role)&&<Button kind="secondary" onClick={()=>setDescription(item.description)}>Edit description</Button>}</section>
  {description!==null&&<Panel title="Edit description"><form onSubmit={e=>{e.preventDefault();action.perform(async()=>{setItem(await api.patch(id,{description}));setDescription(null)})}}><textarea maxLength={10000} value={description} onChange={e=>setDescription(e.target.value)}/><ErrorBox error={action.error}/><div className="inline"><Button disabled={action.busy}>Save description</Button><Button type="button" kind="secondary" onClick={()=>setDescription(null)}>Cancel</Button></div></form></Panel>}
  <div className="tabs" role="tablist">{['Timeline','Evidence search','Investigation','Agent runs'].map(t=><button role="tab" aria-selected={t===tab} className={t===tab?'selected':''} key={t} onClick={()=>setTab(t)}>{t}</button>)}</div>
  {/* Keep visited workspace tabs mounted so a tab switch cannot lose an in-flight request or review. */}
  <div hidden={tab!=='Timeline'}><Files api={api} id={id} role={role} analyze={()=>setTab('Investigation')}/><Timeline logs={logs} traces={traces} error={logError} busy={logBusy} refresh={()=>refreshLogs()} id={id} api={api} role={role}/></div>
  <div hidden={tab!=='Evidence search'}><EvidenceSearch id={id} api={api}/></div>
  <div hidden={tab!=='Investigation'}><Investigation id={id} api={api} role={role} active={tab==='Investigation'}/></div>
  <div hidden={tab!=='Agent runs'}><Agent id={id} api={api} role={role}/></div></>}</>
}
function Files({api,id,role,analyze}){
 const [files,setFiles]=useState([]),[preview,setPreview]=useState(null),[notice,setNotice]=useState(''),action=useAction();
 const pending=files.some(f=>f.status==='processing');
 useEffect(()=>{
   let live=true;
   const refresh=()=>api.files(id).then(data=>{if(live)setFiles(data)}).catch(()=>{if(live)setNotice('Could not refresh files')});
   refresh();
   const timer=pending?setInterval(refresh,2500):null;
   return ()=>{live=false;clearInterval(timer)};
 },[api,id,pending]);
 function change(fn){
   action.perform(async()=>{setPreview(null);await fn();setFiles(await api.files(id))});
 }
 function send(items){
   const batch=Array.from(items);
   if(!writable(role)||action.busy||!batch.length)return;
   if(batch.length>10||batch.some(f=>f.size>20971520)||batch.reduce((s,f)=>s+f.size,0)>52428800){
     setNotice('Limit of 10 files, 20 MB per file and 50 MB total');return;
   }
   const data=new FormData();
   batch.forEach(f=>data.append('files',f));
   change(async()=>{
     const rows=await api.upload(id,data);
     setNotice(rows.some(r=>r.duplicate)?'Duplicate evidence skipped':'Upload received');
   });
 }
 return <Panel title="Evidence files" subtitle="Ready files are included in new searches and investigations">
   {writable(role)&&<label className="inset" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();send(e.dataTransfer.files)}}>
     Drop files here or browse (20 MB each)
     <input type="file" multiple disabled={action.busy} onChange={e=>{send(e.target.files);e.target.value=''}}/>
   </label>}
   <p role="status">{action.busy?'Working...':notice}</p><ErrorBox error={action.error}/>
   {files.map(f=><div key={f.id} className="inline">
     <strong>{f.name}</strong> {Math.ceil(f.size/1024)} KB / {f.status}
     {f.status==='ready'&&<Button kind="secondary" onClick={()=>action.perform(async()=>setPreview(await api.preview(id,f.id)))}>Preview</Button>}
     {writable(role)&&f.status==='failed'&&<Button onClick={()=>change(()=>api.retryFile(id,f.id))}>Retry</Button>}
     {writable(role)&&<Button kind="secondary" onClick={()=>{if(window.confirm('Remove this file from future searches?'))change(()=>api.removeFile(id,f.id))}}>Remove</Button>}
   </div>)}
   {preview&&<div style={{maxHeight:300,overflow:'auto'}}><button onClick={()=>setPreview(null)}>Close preview</button>{preview.map(([pos,text],i)=><p key={i}><strong>{pos}</strong> {text}</p>)}</div>}
   {writable(role)&&files.some(f=>f.status==='ready')&&<Button onClick={analyze}>Analyze uploaded files</Button>}
 </Panel>
}

function Timeline({logs,traces,error,busy,refresh,id,api,role}){
 const [ingest,setIngest]=useState(false),[level,setLevel]=useState('all'),[raw,setRaw]=useState(''),[trace,setTrace]=useState(''),action=useAction();
 const filtered=logs.filter(l=>level==='all'||l.level===level).sort((a,b)=>new Date(a.timestamp)-new Date(b.timestamp));
 return <><Panel title="Event timeline" subtitle={logs.length+' persisted log records'} action={<div className="inline"><Button icon={RefreshCw} kind="secondary" onClick={refresh}>Refresh</Button>{writable(role)&&<Button icon={Plus} onClick={()=>setIngest(!ingest)}>Ingest log</Button>}</div>}>{ingest&&<form className="inset" onSubmit={e=>{e.preventDefault();action.perform(async()=>{await api.addRaw(id,{raw_log:raw,trace_id:trace||null});setRaw('');setIngest(false);await refresh()})}}><label>Raw log<textarea required maxLength={33000} rows="3" placeholder="2026-12-24T10:00:03Z ERROR payment-service DB_CONN_TIMEOUT" value={raw} onChange={e=>setRaw(e.target.value)}/></label><label>Trace ID (optional)<input maxLength={255} value={trace} onChange={e=>setTrace(e.target.value)}/></label><ErrorBox error={action.error}/><Button disabled={action.busy}>Save log</Button></form>}
 <ErrorBox error={error}/>{busy?<Loading/>:!error&&<><div className="filters"><select aria-label="Filter log level" value={level} onChange={e=>setLevel(e.target.value)}>{['all','ERROR','WARN','INFO'].map(l=><option key={l} value={l}>{l==='all'?'All levels':l}</option>)}</select></div>{filtered.length===0?<Empty title="No matching log records">Ingest evidence to begin investigating.</Empty>:<div className="timeline">{filtered.map(l=><article className="event" key={l.id}><span className={'event-dot '+l.level.toLowerCase()}/><div className="event-body"><div className="inline"><Badge value={l.level}/><strong>{l.service}</strong><small className="muted">{stamp(l.timestamp)}</small></div><pre>{l.message}</pre><small className="mono muted">Log: {l.id}{l.trace_id?' · Trace: '+l.trace_id:''}</small></div></article>)}</div>}</>}</Panel>
 {!error&&<Panel title="Trace correlation" subtitle="Server-grouped log records">{Object.keys(traces).length===0?<Empty title="No trace groups"/>:Object.entries(traces).map(([t,arr])=><details className="trace" key={t}><summary>{t} <span className="muted">({arr.length} events)</span></summary>{arr.map(l=><div className="trace-row" key={l.id}><Badge value={l.level}/><span>{l.service}: {l.message}</span></div>)}</details>)}</Panel>}</>
}
function queryPayload(q,top,rerank){return {query:q.trim(),top_k:Number(top),candidate_k:20,rerank}}
function EvidenceSearch({api,id}){
 const [q,setQ]=useState(''),[top,setTop]=useState(5),[rerank,setRerank]=useState(true),[result,setResult]=useState(null),a=useAction();
 return <Panel title="Hybrid evidence search" subtitle="BM25 + semantic retrieval, reciprocal rank fusion and optional reranking"><form onSubmit={e=>{e.preventDefault();setResult(null);a.perform(async()=>setResult(await api.search(id,queryPayload(q,top,rerank))))}}><label>Search query<input required maxLength={500} value={q} onChange={e=>setQ(e.target.value)} placeholder="DB_CONN_TIMEOUT database connection pool"/></label><div className="inline align-end"><label>Top results<select value={top} onChange={e=>setTop(e.target.value)}>{[3,5,8,10].map(n=><option key={n}>{n}</option>)}</select></label><label className="check"><input type="checkbox" checked={rerank} onChange={e=>setRerank(e.target.checked)}/> Rerank results</label><Button disabled={a.busy||!q.trim()} icon={Search}>{a.busy?'Searching…':'Search evidence'}</Button></div></form><ErrorBox error={a.error}/>{result&&(result.results.length?<><p className="muted">{result.results.length} results · {result.total_evidence} evidence documents</p>{result.results.map(h=><article key={h.id} className="evidence-card"><div className="inline"><Badge value={h.source==='log'?'observed log':'reference runbook'}/><small className="mono muted">{h.id}</small></div><pre>{h.text}</pre><small>{h.metadata?.service||'Reference'} {h.metadata?.timestamp&&' · '+stamp(h.metadata.timestamp)}</small><div className="scores">{['bm25_score','vector_score','rrf_score','rerank_score'].map(k=><span key={k}>{k.replace('_score','').toUpperCase()} <b>{typeof h[k]==='number'?h[k].toFixed(4):'—'}</b></span>)}</div></article>)}</>:<Empty title="No evidence returned">Try another query or ingest logs.</Empty>)}</Panel>
}
function Report({data}){
 const [citation,setCitation]=useState(null);
 if(!data)return null;
 const exists=id=>(data.evidence||[]).find(e=>e.id===id);
 const buttons=(ids=[])=>ids.map(id=><button key={id} className="citation" onClick={()=>setCitation(id)}>{id}</button>);
 const selected=citation&&exists(citation);
 return <div className="report"><div className="inline"><Badge value={data.status}/>{data.risk_level&&<Badge value={'Risk: '+data.risk_level}/>}</div><div className="notice"><AlertTriangle size={18}/> AI-generated hypotheses, not confirmed root causes. Verify source records and missing evidence.</div><h3>Summary</h3><p>{data.summary||'No summary returned.'}</p><small className="muted">{data.model_id||'No model call'}{(data.generated_at||data.created_at)?' · '+stamp(data.generated_at||data.created_at):''}{data.prompt_version?' · '+data.prompt_version:''}</small>
 <h3>Ranked hypotheses</h3>{!data.hypotheses?.length?<p className="muted">No grounded hypothesis available.</p>:data.hypotheses.map((h,i)=><article className="hypothesis" key={i}><strong>{i+1}. {h.cause}</strong><p>{h.verification}</p><small>Supporting evidence</small><div className="citations">{buttons(h.evidence_ids)}</div><small>Counterevidence</small><div className="citations">{h.counterevidence_ids?.length?buttons(h.counterevidence_ids):'None returned'}</div></article>)}
 {['missing_evidence','recommended_checks'].map(k=><div key={k}><h3>{pretty(k)}</h3>{data[k]?.length?<ul>{data[k].map((s,i)=><li key={i}>{typeof s==='string'?s:JSON.stringify(s)}</li>)}</ul>:<p className="muted">None returned.</p>}</div>)}
 <h3>Evidence snapshot</h3><div className="citations">{buttons((data.evidence||[]).map(e=>e.id))}</div>{citation&&<section className="evidence-card" role="region" aria-label="Selected citation"><header className="panel-title"><strong>{citation}</strong><button aria-label="Close citation" className="icon-btn" onClick={()=>setCitation(null)}><X size={17}/></button></header>{selected?<><Badge value={selected.source==='log'?'observed log':'reference runbook'}/><pre>{selected.excerpt??selected.text??'No excerpt supplied'}</pre><p className="muted">{selected.service||selected.metadata?.service||''} {stamp(selected.timestamp||selected.metadata?.timestamp)}</p><details><summary>Source metadata</summary><pre>{JSON.stringify(selected.metadata??selected,null,2)}</pre></details></>:<p role="alert">This citation is missing from the returned evidence snapshot.</p>}</section>}</div>
}
function Investigation({api,id,role,active}){
 const [data,setData]=useState(null),[loaded,setLoaded]=useState(false),[q,setQ]=useState(''),a=useAction();
 async function load(signal){try{const result=await api.analysis(id,signal);if(!signal?.aborted){setData(result);a.setError('')}}catch(e){if(!signal?.aborted){if(e.response?.status===404){setData(null);a.setError('')}else a.setError(message(e))}}finally{if(!signal?.aborted)setLoaded(true)}}
 useEffect(()=>{if(!active)return;const c=new AbortController();load(c.signal);return()=>c.abort()},[active,id,api]);
 return <Panel title="Root cause investigation" subtitle="Evidence-grounded analysis saved by the backend" action={<Button icon={RefreshCw} kind="secondary" disabled={a.busy} onClick={()=>load()}>Load latest</Button>}>{writable(role)&&<form onSubmit={e=>{e.preventDefault();a.perform(async()=>{const result=await api.investigate(id,queryPayload(q,5,true));setData(result);setLoaded(true)})}}><label>Investigation question<input required maxLength={500} value={q} onChange={e=>setQ(e.target.value)} placeholder="What caused the payment timeout?"/></label><Button icon={FileSearch} disabled={a.busy||!q.trim()}>{a.busy?'Investigating…':'Run investigation'}</Button></form>}<ErrorBox error={a.error}/>{data?<Report key={data.analysis_id||data.summary} data={data}/>:loaded&&!a.error?<Empty title="No saved investigation">An engineer or admin can request an analysis.</Empty>:!a.error&&active?<Loading/>:null}</Panel>
}
function Agent({api,id,role}){
 const [mode,setMode]=useState('single');
 const [q,setQ]=useState(''),[runId,setRunId]=useState(''),[run,setRun]=useState(null),[request,setRequest]=useState(null),[decision,setDecision]=useState(null),[copyStatus,setCopyStatus]=useState(''),a=useAction();
 function accept(r){if(r.incident_id!==id){setRun(null);a.setError('Run does not belong to this incident.');return}setRun(r);setRunId(r.run_id)}
 async function start(){const payload=request||{request_id:newId(),question:q.trim(),mode};setRequest(payload);await a.perform(async()=>{accept(await api.startRun(id,payload));setRequest(null);setDecision(null)})}
 async function inspect(value){await a.perform(async()=>{setRun(null);setDecision(null);accept(await api.run(value.trim()))})}
 useEffect(()=>{const key=new URLSearchParams(window.location.search).get('run');if(key)inspect(key)},[id]);
 async function choose(choice){const p=run.proposal;if(!p||!run.pending_interrupt)return;const payload=decision||{approval_id:p.approval_id,digest:p.digest,decision_id:newId(),choice};setDecision(payload);await a.perform(async()=>{accept(await api.decide(run.run_id,payload));setDecision(null)})}
 const p=run?.proposal, pending=run?.status==='awaiting_review'&&run?.pending_interrupt&&p;
 return <><Panel title="Agent workflow" subtitle="LangGraph + MCP · backend-reported status only">{writable(role)&&<form onSubmit={e=>{e.preventDefault();start()}}><label>Investigation mode<select disabled={!!request||a.busy} value={mode} onChange={e=>setMode(e.target.value)}><option value="single">Single agent</option><option value="multi">Multi-agent</option></select></label><label>Agent question<input required maxLength={500} value={q} disabled={!!request||a.busy} onChange={e=>setQ(e.target.value)} placeholder="Investigate the payment outage"/></label><div className="inline"><Button icon={Workflow} disabled={a.busy||!q.trim()}>{a.busy?'Request in progress…':request?'Retry same request':'Start agent run'}</Button>{request&&!a.busy&&<Button kind="secondary" type="button" onClick={()=>setRequest(null)}>Discard retry ID</Button>}</div></form>}
 {run?.mode==='multi'&&<section><h3>Supervisor / {run.supervisor_status}</h3>
 {run.findings?.map((f,i)=><article className="inset" key={i}>
 <strong>{f.role} / {f.status} / {f.latency_ms} ms</strong>
 <p>{f.observation}</p><small>{f.limitation}</small><p>{f.citations.join(', ')}</p>
 </article>)}
 {p?.plan?.specialist_advice&&<p>Remediation ({p.plan.specialist_advice.risk}) {p.plan.specialist_advice.checks.join(' ')}</p>}</section>}
 <form className="inset" onSubmit={e=>{e.preventDefault();inspect(runId)}}><label>Load existing run by ID<input value={runId} onChange={e=>setRunId(e.target.value)} required placeholder="Paste a run UUID from your organization"/></label><Button kind="secondary" icon={RefreshCw} disabled={a.busy||!runId.trim()}>Load run</Button></form><ErrorBox error={a.error}/>{!run&&!a.error&&<Empty title="No agent run loaded">Start a run or load an existing ID. An admin can sign in and review the same run.</Empty>}</Panel>
 {run&&<><Panel title="Run status" action={<Button kind="secondary" icon={RefreshCw} disabled={a.busy} onClick={()=>inspect(run.run_id)}>Refresh run</Button>}><div className="inline"><Badge value={run.status}/><span>{run.attempts??0} retrieval attempts</span></div><p>{run.question}</p><div className="id-row"><code>{run.run_id}</code><Button kind="secondary" icon={Copy} onClick={async()=>{try{await navigator.clipboard.writeText(run.run_id);setCopyStatus('Copied')}catch{setCopyStatus('Select and copy the ID manually')}}}>Copy run ID</Button><small aria-live="polite">{copyStatus}</small></div><h3>Tool ledger</h3>{run.ledger?.length?<div className="table-wrap"><table><thead><tr><th>Tool</th><th>Result</th><th>Attempt</th></tr></thead><tbody>{run.ledger.map((l,i)=><tr key={i}><td>{l.tool}</td><td><Badge value={l.result}/></td><td>{l.attempt??'—'}</td></tr>)}</tbody></table></div>:<p className="muted">No tool events returned.</p>}</Panel>
 {(run.analysis||run.report?.analysis)&&<Panel title="Agent analysis"><Report key={run.run_id} data={run.analysis||run.report.analysis}/></Panel>}
 {p&&<Panel title="Human review" subtitle="Approve or reject this read-only plan document. No remediation is executed."><div className="notice"><ShieldCheck size={18}/>{pending?'Awaiting human approval':'Proposal recorded'} · expires {stamp(p.expires_at)}</div><h3>Proposed checks</h3><ul>{(p.plan?.read_only_checks||[]).map((x,i)=><li key={i}>{typeof x==='string'?x:JSON.stringify(x)}</li>)}</ul><details><summary>Full proposal and digest</summary><pre>{JSON.stringify(p,null,2)}</pre></details>{pending&&(approver(role)?<div className="inline"><Button icon={CheckCircle2} disabled={a.busy||(decision&&decision.choice!=='approve')} onClick={()=>choose('approve')}>{decision?.choice==='approve'?'Retry approval':'Approve plan'}</Button><Button kind="danger" disabled={a.busy||(decision&&decision.choice!=='reject')} onClick={()=>choose('reject')}>{decision?.choice==='reject'?'Retry rejection':'Reject plan'}</Button></div>:<p className="muted">Only an admin may approve or reject. Copy the run ID before switching accounts.</p>)}{decision&&<p className="muted">If the request failed, retry the same decision or refresh to inspect the saved state.</p>}</Panel>}
 {run.report&&<Panel title="Final report"><Badge value={run.report.outcome}/><p>{run.report.reason||'Review result recorded by the backend.'}</p><p>Remediation executed: <strong>{String(run.report.remediation_executed)}</strong></p></Panel>}</>}</>
}
function Metrics({api}){
 const [data,setData]=useState(null),a=useAction();
 return <><header className="page-title"><div><div className="eyebrow">OPERATIONS / OBSERVABILITY</div><h1>Backend metrics</h1><p>Admin-only tenant-scoped metrics from Day 5.</p></div><Button icon={RefreshCw} disabled={a.busy} onClick={()=>a.perform(async()=>setData(await api.metrics()))}>Load metrics</Button></header><ErrorBox error={a.error}/><Panel title="Recorded spans">{data?<pre>{JSON.stringify(data,null,2)}</pre>:<Empty title="Load tenant metrics"/>}</Panel></>
}

export {Overview,IncidentRoute,CreateIncident,Report,Metrics,Account,Usage};
