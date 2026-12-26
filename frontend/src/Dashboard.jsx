import React,{useState,useEffect} from 'react';
import {Link,NavLink,Routes,Route,useLocation,useNavigate,Navigate} from 'react-router-dom';
import {Activity,Clock3,FileSearch,Users,Menu,Settings,ChevronDown,Search,ChartNoAxesCombined,LogOut,Plus,Network,FileUp,History,ShieldCheck,LayoutDashboard,Terminal,ArrowUpRight,X} from 'lucide-react';
import {Brand,Theme} from './Public';
import {writable,approver,message} from './api';
import {Overview,IncidentRoute,CreateIncident,Report,Metrics,Account,Usage} from './Workspace';

const links=[['dashboard','Overview',LayoutDashboard],['new','New Investigation',Plus],['incidents','Incidents',Terminal],['upload','Upload Evidence',FileUp],['agents','AI Agents',Network],['history','Investigation History',History],['reports','Reports',FileSearch],['approvals','Approvals',ShieldCheck],['metrics','Observability',ChartNoAxesCombined],['usage','Usage',Activity]];
const display=s=>s.replaceAll('_',' ');
function useActivity(api){
 const [data,set]=useState(null),[error,fail]=useState('');
 useEffect(()=>{
  let alive=true;
  const update=()=>api.account('GET','/workspace/activity').then(x=>{if(alive){set(x);fail('')}}).catch(e=>{if(alive)fail(message(e))});
  update();const timer=setInterval(update,30000);return()=>{alive=false;clearInterval(timer)};
 },[api]);
 return {data,error};
}
function Timeline({items,events}){
 return <div className="events">{events.map(e=><Link key={e.id} to={e.kind==='agent'?'/incidents/'+e.incident_id+'?tab=agents&run='+e.id:'/reports/'+e.id}>
 {e.kind==='agent'?<Network/>:<FileSearch/>}<div><b>{items.find(i=>i.id===e.incident_id)?.title||'Incident'}</b><small>{e.mode||'Report'} · {new Date(e.created).toLocaleString()}</small></div><span>{display(e.status)}</span><ArrowUpRight/></Link>)}
 {!events.length&&<p>No matching activity in the latest 50 records.</p>}</div>
}
export function Snapshot({api,items}){
 const {data,error}=useActivity(api);
 const timings=(data||[]).flatMap(x=>x.timings||[]);
 const avg=timings.length?Math.round(timings.reduce((a,x)=>a+x.ms,0)/timings.length):null;
 return <section className="panel"><div className="panel-title"><div><h2>Investigation timeline</h2><p>Latest 50 reports and agent runs</p></div><Link to="/history">View history →</Link></div>
 {error?<p>Activity unavailable · {error}</p>:!data?<p>Loading activity…</p>:<>
 <div className="summary-grid">{[['Active investigations',['running']],['Completed investigations',['completed','approved','rejected']],['Pending approvals',['awaiting_review']],['Avg. specialist time',null]].map(([label,states])=><div key={label}><small>{label}</small><strong>{states?data.filter(e=>states.includes(e.status)).length:avg===null?'—':avg+' ms'}</strong></div>)}</div>
 <Timeline items={items} events={data.slice(0,3)}/></>}
 <Usage api={api}/></section>
}
function Library({api,page,role}){
 const [items,set]=useState(null),[error,fail]=useState(''),[saved,show]=useState(null);
 const select=['agents','upload','new'].includes(page);
 const history=useActivity(api);
 const nav=useNavigate(),location=useLocation();
 useEffect(()=>{let ok=true;
 api.incidents().then(x=>{if(ok)set(x)}).catch(e=>{if(ok)fail(message(e))});
 if(location.pathname.startsWith('/reports/'))api.account('GET','/workspace'+location.pathname).then(x=>{if(ok)show(x)}).catch(e=>{if(ok)fail(message(e))});
 return()=>{ok=false}},[api,location.pathname]);
 const title=links.find(([p])=>p===page)?.[1];
 return <><header className="page-title"><div><div className="eyebrow">Workspace</div><h1>{title}</h1><p>{select?'Select an incident to continue.':'Latest 50 reports and agent runs in this workspace.'}</p></div>
 {select&&writable(role)&&<button className="button primary" onClick={()=>nav('/new?create=1')}><Plus/>New incident</button>}</header>
 {new URLSearchParams(location.search).has('create')&&writable(role)&&<CreateIncident api={api} close={()=>nav('/new')} success={i=>nav('/incidents/'+i.id)}/>}
 <div className="panel">{error?<p role="alert">{error}</p>:!items?'Loading…':saved?<Report data={saved}/>:select?<div className="events">
 {items.map(i=><Link key={i.id} to={'/incidents/'+i.id+'?tab='+page}><Terminal/><div><b>{i.title}</b><small>{i.service}</small></div><ArrowUpRight/></Link>)}
 {!items.length&&<p>No incidents yet.</p>}</div>:history.error?<p role="alert">{history.error}</p>:history.data?<Timeline items={items} events={history.data.filter(e=>page==='approvals'?e.status==='awaiting_review':page==='reports'?e.kind==='report':true)}/>:'Loading activity…'}</div></>
}
export default function Dashboard({session,api,logout,switchSession}){
 const [open,toggle]=useState(false),[health,setHealth]=useState('checking'),[account,show]=useState(''),[query,set]=useState('');
 const role=session.user.role,props={api,role},loc=useLocation(),nav=useNavigate();
 useEffect(()=>{toggle(false);window.scrollTo(0,0)},[loc]);
 useEffect(()=>{let active=true;function check(){api.health().then(r=>active&&setHealth(r.status==='ok'?'online':'unavailable')).catch(()=>active&&setHealth('unavailable'))}check();const timer=setInterval(check,30000);return()=>{active=false;clearInterval(timer)}},[api]);
 return <div className="shell" onKeyDown={e=>{if(e.key==='Escape')toggle(false)}}>
 {open&&<button className="scrim" aria-label="Close menu" onClick={()=>toggle(false)}/>}
 <aside className={'sidebar '+(open?'open':'')}><Brand/>
 <button className="workspace" onClick={()=>show('Workspaces')}><span className="circle">{session.org[0]?.toUpperCase()}</span><strong>{session.org}</strong><ChevronDown size={16}/></button>
 <nav className="dashnav">{links.filter(([p])=>p==='metrics'?approver(role):['new','upload'].includes(p)?writable(role):true).map(([p,n,Icon])=><NavLink key={p} to={'/'+p}><Icon/>{n}</NavLink>)}
 <button onClick={()=>show('Team Members')}><Users/>Team Members</button><button onClick={()=>show('Settings')}><Settings/>Settings</button></nav>
 <div className="sidebar-bottom"><div className="server"><span className={'dot '+health}/>Backend {health}</div></div></aside>
 <div className="main-shell"><header className="topbar"><button className="mobile-menu icon-btn" aria-label="Menu" onClick={()=>toggle(!open)}><Menu/></button>
 <button className="org-select" onClick={()=>show('Workspaces')}>{session.org}<ChevronDown size={14}/></button>
 <form className="global-search" onSubmit={e=>{e.preventDefault();nav('/incidents?q='+encodeURIComponent(query))}}><Search size={16}/><input type="search" aria-label="Search incidents" placeholder="Search incidents" value={query} onChange={e=>set(e.target.value)}/></form>
 <Theme/><button className="profile" onClick={()=>show('Settings')}><span className="avatar">{session.user.email[0].toUpperCase()}</span><span><strong>{session.user.email}</strong><small>{role}</small></span></button>
 <button className="square" onClick={logout} aria-label="Sign out" title="Sign out"><LogOut/></button></header>
 {account&&<Account session={session} api={api} switchSession={switchSession} logout={logout} title={account} close={()=>show('')}/>}
 <main className="content"><Routes>
 <Route path="/dashboard" element={<Overview Snapshot={Snapshot} {...props}/>}/>
 <Route path="/incidents" element={<Overview {...props} key={loc.search} listing/>}/>
 <Route path="/incidents/:id" element={<IncidentRoute {...props}/>}/>
 <Route path="/metrics" element={approver(role)?<Metrics api={api}/>:<Navigate to="/dashboard" replace/>}/>
 {['new','upload','agents','history','reports','approvals'].map(page=><Route key={page} path={'/'+page+'/*'} element={<Library key={loc.pathname} {...props} page={page}/>}/>)}
 <Route path="/usage" element={<section className="panel"><h1>Usage</h1><p>Daily limits reset at midnight UTC. Storage is shared across your workspaces.</p><Usage api={api}/></section>}/>
 <Route path="*" element={<Navigate to="/dashboard" replace/>}/></Routes></main></div></div>
}