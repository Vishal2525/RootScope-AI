import React,{useState,useEffect,useRef} from 'react';
import {Link} from 'react-router-dom';
import {Activity,ArrowRight,ArrowUpRight,Check,ChevronRight,Database,FileText,GitBranch,Globe,Workflow,ShieldCheck,Search,Camera,ScanLine,Network,Server,Terminal,BookOpen,BrainCircuit,Wrench,LockKeyhole,Users,ChartNoAxesCombined,FolderClock,FileCheck,FileJson,FileArchive,FileSpreadsheet,FileImage,FileCode,HardDrive,Layers,Play,Plus,Menu,X,Sun,Moon,Target,History,Plug,CloudUpload,ClipboardCheck,Route,RotateCcw,Braces,Radio,KeyRound,Eye,ReceiptText} from 'lucide-react';

export function Brand(){
 return <Link to="/" className="brand" aria-label="RootScope AI home"><svg viewBox="0 0 40 40" width="36" height="36" fill="none" aria-hidden="true">
 <path d="M20 3 35 11.5V28.5L20 37 5 28.5V11.5Z" stroke="#5689ff" strokeWidth="3.4" strokeLinejoin="round"/>
 <path d="M6 12 20 20 34 12M20 20V36" stroke="#59e4ff" strokeWidth="3.1"/>
 <circle cx="20" cy="20" r="5" fill="#bcdaff" stroke="#224bce" strokeWidth="2"/><circle cx="20" cy="10" r="2.6" fill="#9880ff"/></svg>RootScope<span>AI</span></Link>
}
export function Theme(){
 const [light,set]=useState(document.documentElement.dataset.theme==='light');
 return <button className="square" aria-label={'Switch to '+(light?'dark':'light')+' theme'} onClick={()=>{document.documentElement.dataset.theme=light?'dark':'light';set(!light)}}>{light?<Moon/>:<Sun/>}</button>
}

export function Signal(){
 return <svg className="signal" viewBox="0 0 1440 670" preserveAspectRatio="none" aria-hidden="true">
 <defs><linearGradient id="pulse"><stop stopColor="#1d68ff"/><stop offset=".24" stopColor="#56d9ff"/><stop offset=".5" stopColor="#4772ff" stopOpacity=".04"/><stop offset=".77" stopColor="#5866ff"/><stop offset="1" stopColor="#ae6aff"/></linearGradient><filter id="halo" x="-150%" y="-150%" width="400%" height="400%"><feGaussianBlur stdDeviation="7"/></filter></defs>
 {Array.from({length:39},(_,i)=><path key={i} d={'M-30 '+(178+i*7)+' C165 '+(172+i*11)+' 215 '+(495-i*4)+' 423 '+(528-i*1.2)+' S775 590 1015 '+(520-i*1.8)+' S1270 '+(120+i*12)+' 1480 '+(174+i*7)} stroke="url(#pulse)" fill="none" opacity={i%8===0?.66:.23} strokeWidth={i%8===0?1.4:.7}/>)}
 {[[93,291],[233,391],[319,439],[1244,365],[1140,415],[1377,303]].map(([x,y],i)=><g key={x} fill={i<3?'#55ccff':'#997aff'}><circle cx={x} cy={y} r="10" filter="url(#halo)"/><circle cx={x} cy={y} r="3" fill="white"/></g>)}
 </svg>
}

const agents=[
 [Network,'Supervisor','#829cff','Assigns evidence to the relevant specialists.','Payment failures after a release','Check traces, database and logs'],
 [Terminal,'Log Analysis','#42dbbf','Finds repeated exceptions and service failures.','payment.log · lines 41–43','Three requests timed out'],
 [Route,'Trace Analysis','#5dc9ff','Follows slow spans across service boundaries.','Trace 7f3a','Database wait accounts for 4.8 s'],
 [Database,'Database Analysis','#b18cff','Examines connection pressure and query delays.','Pool snapshot · 50/50 in use','No connections available'],
 [BookOpen,'Knowledge Retrieval','#ffbd71','Compares retrieved guidance with the incident.','Connection pool runbook','Inspect long-running transactions'],
 [Target,'Root Cause Analysis','#fb879e','Ranks hypotheses against cited observations.','Trace and pool snapshot','Likely pool exhaustion'],
 [Wrench,'Remediation','#76d8ff','Suggests checks and classifies risk.','Likely pool exhaustion','Check connection lifetimes first']
];
const logs=[
 ['12:04:18','WARN','gateway','POST /payments · latency 4.9 s'],
 ['12:04:19','ERROR','payment-api','DB_CONN_TIMEOUT · trace 7f3a'],
 ['12:04:19','ERROR','postgres','Pool exhausted · 50/50 in use'],
 ['12:04:20','ERROR','gateway','POST /payments · HTTP 500']
];
export function Topology({active=2,onPick}){
 const nodes=[[Globe,'Gateway','84 ms'],[Server,'Payment API','4.9 s'],[Database,'PostgreSQL','50/50 busy']];
 return <div className="topology">{nodes.map(([Icon,name,value],i)=><React.Fragment key={name}>{i>0&&<div className="wire"><ChevronRight size={14}/></div>}<button disabled={!onPick} onClick={()=>onPick?.(i)} className={active===i?'focusnode':''}><i><Icon/></i><b>{name}</b><small>{value}</small></button></React.Fragment>)}</div>
}
function Demo(){
 const [tab,setTab]=useState(0),[step,setStep]=useState(7),[picked,pick]=useState(2),[selected,select]=useState(3);
 const running=step<7;
 useEffect(()=>{if(!running)return;const id=setTimeout(()=>{setStep(step+1);select(Math.min(6,step+1));if(step===6)setTab(2)},1050);return()=>clearTimeout(id)},[step]);
 return <div className="demo-frame" id="demo">
 <div className="demo">
 <div className="demo-bar"><span className="traffic" aria-hidden="true"><i/><i/><i/></span><span className="crumb"><Layers/> Investigations <ChevronRight/> <b>INC-2048</b></span><span className="sim"><i/>Synthetic demo</span></div>
 <div className="demo-heading"><div><span className="critical">P1</span><h3>Payment API returning HTTP 500 errors</h3></div><button className="primary" onClick={()=>{setStep(0);select(0);setTab(0)}} disabled={running}>{running?<Activity/>:<Play/>}{running?'Investigating…':'Start investigation'}</button></div>
 <div className="demo-grid">
 <aside><h4><Network/>AI agents <small>{Math.min(step,7)}/7</small></h4>
 {agents.map(([Icon,title,color],i)=><button key={title} aria-label={title+" agent"} className={selected===i?'chosen':''} onClick={()=>{select(i);setTab(0)}}><Icon style={{color}}/>{title}{step>i?<Check className="success"/>:step===i?<Activity className="live"/>:<i/>}</button>)}</aside>
 <div className="demo-main">
 <div className="demo-tabs" role="group" aria-label="Demo views">{['Service map','Logs','Root cause','Remediation'].map((t,i)=><button key={t} aria-pressed={tab===i} onClick={()=>setTab(i)}>{t}</button>)}</div>
 {tab===0?<><Topology active={picked} onPick={pick}/><div className="demo-line"><Activity/>{['Gateway returned HTTP 500','4.8 s spent waiting for a connection','Connection pool at capacity'][picked]}</div><p><strong>{agents[selected][1]}</strong> · {step>selected?agents[selected][5]:agents[selected][3]}</p></>:tab===1?<div className="demo-logs">{logs.map(([t,l,s,m],i)=><div key={i}><code>{t} <b>{l}</b> {s}</code><span>{m}</span></div>)}</div>:<div className="finding">{tab===2?<><Target/><h3>Likely cause · Connection pool exhaustion</h3><p>All 50 connections were occupied when the payment API timed out. Requests waited for 4.8 seconds before the gateway returned HTTP 500.</p><button onClick={()=>setTab(1)}>payment.log · lines 41–43 <ArrowUpRight/></button><button onClick={()=>{pick(1);setTab(0)}}>Trace 7f3a <ArrowUpRight/></button></>:<><ShieldCheck/><h3>Inspect long-running transactions</h3><p>Review connection lifetimes and recent changes to pool settings. Confirm connections are released after requests. Review any capacity change with your team.</p><small>Read-only checks · No changes executed</small></>}</div>}
 </div>
 </div></div></div>
}
const groups=[
 ['Investigate',[[Network,'Multi-agent investigation','Delegate independent checks to specialists, then combine their findings.'],[Terminal,'Intelligent log analysis','Spot exceptions, recurring errors and failing services.'],[Route,'Distributed trace analysis','Follow dependencies and slow spans in submitted trace data.'],[Target,'Root cause analysis','Rank possible causes and inspect the evidence behind each one.'],[Wrench,'AI remediation recommendations','Review risk and suggested troubleshooting steps.'],[ClipboardCheck,'Human approval','Approve or reject a plan. Infrastructure changes stay disabled.']]],
 ['Evidence',[[Search,'Hybrid RAG search','Combine exact keywords and semantic matches within an incident.'],[CloudUpload,'Multi-format file upload','Bring related logs, spreadsheets, documents and archives together.'],[ScanLine,'Screenshot analysis','Read screenshots and scanned pages with Tesseract OCR when installed.'],[History,'Historical incident search','Coming soon · Search across past evidence and resolutions. Today you can filter saved incident titles and services.'],[FolderClock,'Investigation history','Reopen saved analyses and agent runs in your workspace.'],[FileCheck,'Evidence-backed reports','Trace findings back to log entries and extracted page or row references.']]],
 ['Workspace',[[BrainCircuit,'Persistent investigation memory','Resume a paused investigation using its LangGraph checkpoint.'],[LockKeyhole,'Personal workspaces','Separate personal incidents and documents from team data.'],[Users,'Role-based access control','Assign owner, administrator, engineer and viewer responsibilities.'],[ChartNoAxesCombined,'AI evaluation and observability','Inspect recorded timings and evaluation results. Exact token tracking is coming soon.'],[Plug,'MCP tool integration','Read approved diagnostic evidence through scoped tools.'],[HardDrive,'Usage dashboard','Check remaining investigations, upload allowance and storage.']]]
];
const steps=[[CloudUpload,'Upload your evidence','Add logs, traces, screenshots or reports.'],[ScanLine,'Process and understand','Extract text, mask common secrets and prepare search records.'],[Network,'Investigate with AI agents','Run selected specialists on relevant evidence.'],[Target,'Identify the root cause','Compare ranked hypotheses and cited observations.'],[ClipboardCheck,'Review and resolve','Review the plan and decide what your team should do next.']];
const formats=[['PDF','Pages and scanned text'],['LOG','Errors and timestamps'],['TXT','Plain-text events'],['JSON','Events and spans'],['JSONL','One record per line'],['CSV','Rows and fields'],['XLSX','Sheets and cells'],['XML','Structured text'],['YAML','Configuration lines'],['DOCX','Paragraphs and tables'],['PNG','Screenshot OCR'],['JPG','Image OCR'],['ZIP','Supported files'],['GZ','Compressed text']];
const technology=[['React','Renders the dashboard and evidence viewers.'],['Nginx','Serves the app and forwards API requests.'],['FastAPI','Validates requests and enforces workspace permissions.'],['LangGraph','Routes specialist tasks and saves checkpoints.'],['PostgreSQL','Stores incidents, memberships, files and investigation reports.'],['Redis','Supports caching and rate limits.'],['Qdrant','Supports vector similarity search in the retrieval pipeline.'],['Groq','Provides model inference through the backend.'],['MCP','Connects the graph to authorized evidence tools.'],['Sentence Transformers','Embeds text and reranks relevant results.'],['LangSmith','Supports optional tracing when configured.']];
const questions=[
 ['What is RootScope AI?','A workspace for investigating service failures using logs, traces, documents and AI-assisted analysis.'],
 ['How does multi-agent investigation work?','A supervisor delegates work based on available evidence. Specialists return observations, citations and limitations for synthesis.'],
 ['Which file formats are supported?',formats.map(([f])=>f).join(', ')+'. OCR requires Tesseract on the server.'],
 ['Can I upload application logs?','Yes. Paste a raw event or drop files into an incident. The default limit is 20 MB per file and 10 files per batch.'],
 ['How does RootScope AI identify root causes?','Keyword and semantic retrieval select evidence for the model. It ranks possible explanations or reports insufficient evidence. Review citations before taking action.'],
 ['Is my data isolated from other users?','Access is checked against your workspace. Members of a shared team can view its incidents. Remove sensitive information before uploading.'],
 ['Can I investigate previous incidents?','Open a saved incident to search its evidence, review reports or start a new run. Automatic cross-incident retrieval is coming soon.'],
 ['Does RootScope AI automatically execute fixes?','No. Approval records a decision on a proposed plan. Your team controls any infrastructure changes.'],
 ['What are the free usage limits?','Default limits are 5 investigations and 20 uploads per UTC day, 100 MB of storage and 2 simultaneous investigations per user. Administrators can configure these limits.'],
 ['Can my team collaborate?','Yes. Create a team, send invitations and assign roles through Account & teams. Invitations require configured email delivery.']
];
const nav=[['features','Features'],['how','How It Works'],['agents','AI Agents'],['architecture','Architecture'],['faq','FAQ']];
function Heading({label,title}){return <><span className="kicker">{label}</span><h2>{title}</h2></>}
function Features(){
 const [index,change]=useState(0);
 return <section className="block" id="features"><Heading label="Features" title="From raw evidence to a decision."/>
 <div className="switcher">{groups.map(([name],i)=><button key={name} aria-pressed={index===i} onClick={()=>change(i)}>{name}</button>)}</div>
 <div key={index} className="feature-grid">{groups[index][1].map(([Icon,name,text])=><article key={name}><Icon/><div><h3>{name}</h3><p>{text}</p></div></article>)}</div>
 </section>
}
function Agents(){
 const [index,set]=useState(0);
 const [Icon,title,color,desc,input,output]=agents[index];
 return <section id="agents" className="block"><Heading label="AI agents" title="Meet the investigation team."/>
 <div className="split-panel"><div className="agent-tree">{agents.map(([I,name,tint],i)=><button key={name} style={{'--tint':tint}} onClick={()=>set(i)} aria-pressed={i===index}><I/>{name}</button>)}</div>
 <div className="agent-info" key={index}><Icon style={{color}}/><h3>{title} Agent</h3><p>{desc}</p><small>Example input</small><p>{input}</p><small>Example output</small><p>{output}</p></div></div></section>
}
function Architecture(){
 const [idx,set]=useState(3);
 return <section id="architecture" className="block"><Heading label="Architecture" title="Inside RootScope AI."/><div className="architecture">
 {[technology.slice(0,4),technology.slice(4)].map((row,n)=><div key={n}>{row.map(([name],i)=><React.Fragment key={name}>{!n&&i>0&&<ArrowRight/>}<button onClick={()=>set(n*4+i)} aria-pressed={idx===n*4+i}>{name}</button></React.Fragment>)}</div>)}
 <p aria-live="polite"><b>{technology[idx][0]}</b> · {technology[idx][1]}</p></div></section>
}
export default function Public(){
 const [open,set]=useState(false);
 const dialog=useRef(),guide=useRef();
 useEffect(()=>{if(location.hash)document.getElementById(location.hash.slice(1))?.scrollIntoView()},[]);
 return <div className="public">
 <header className="site-header"><div><Brand/><nav className={open?'show':''}>{nav.map(([id,n])=><a key={id} href={'#'+id} onClick={()=>set(false)}>{n}</a>)}</nav>
 <div className="actions"><Theme/><Link className="outline" to="/login">Sign In</Link><Link className="primary" to="/signup">Sign Up <ArrowUpRight/></Link><button className="square hamburger" aria-label="Navigation menu" aria-expanded={open} onClick={()=>set(!open)}>{open?<X/>:<Menu/>}</button></div></div></header>
 <main><section className="hero"><Signal/><div className="hero-copy"><div className="pill"><Radio/>AI-Powered Incident Investigation</div>
 <h1>Find the Root Cause.<br/><span>Resolve Incidents Faster.</span></h1>
 <p>Transform logs, traces and incident reports into <span style={{whiteSpace:"nowrap"}}>evidence-backed</span> root cause investigations using specialized AI agents.</p>
 <div className="actions"><Link className="primary" to="/signup">Get Started Free <ArrowRight/></Link><a className="outline" href="#demo"><Play/>Explore Live Demo</a></div>
 </div><Demo/></section>
 <Features/>
 <section id="how" className="block"><Heading label="How it works" title="One incident, five steps."/><div className="steps">{steps.map(([Icon,title,desc],i)=><article key={title} style={{animationDelay:i+'s'}}><i><Icon/></i><small>0{i+1}</small><h3>{title}</h3><p>{desc}</p></article>)}</div></section>
 <Agents/>
 <section className="block" id="formats"><Heading label="File formats" title="Bring the evidence you have."/><div className="formats">{formats.map(([name,text],i)=>{const Icon=[FileText,Terminal,FileText,FileJson,FileJson,FileSpreadsheet,FileSpreadsheet,FileCode,FileCode,FileText,FileImage,FileImage,FileArchive,FileArchive][i];return <div key={name}><Icon/><b>{name}</b><small>{text}</small></div>})}</div></section>
 <section id="privacy" className="block privacy"><div><Heading label="Security & privacy" title="You control access."/><p>Review uploads before submitting. Common secrets are masked by pattern, which can miss sensitive values. Relevant excerpts may be sent to the configured AI provider.</p></div>
 <div>{[[KeyRound,'Argon2 password hashing and short-lived access tokens'],[Users,'Workspace isolation and role checks on the server'],[ShieldCheck,'Human review before any manual changes'],[ReceiptText,'Stored approval decisions and investigation records']].map(([I,t])=><p key={t}><I/>{t}</p>)}</div></section>
 <Architecture/>
 <section className="block faq" id="faq"><Heading label="FAQ" title="Frequently asked questions"/>{questions.map(([q,a])=><details key={q}><summary>{q}<Plus/></summary><p>{a}</p></details>)}</section>
 <section className="final-cta"><Heading label="Get started" title="Turn Your Next Incident Into an Answer."/><div className="actions"><Link to="/signup" className="primary">Create Free Account <ArrowRight/></Link><Link className="outline" to="/login">Sign In</Link></div></section></main>
 <footer><Brand/><p>Evidence-backed incident investigation.</p><nav><a href="#features">Features</a><button onClick={()=>guide.current.showModal()}>Documentation</button><a href="https://github.com/Vishal2525/RootScope-AI">GitHub</a><a href="#privacy">Privacy</a><button onClick={()=>dialog.current.showModal()}>Terms</button><a href="https://github.com/Vishal2525/RootScope-AI/issues">Contact</a></nav><Theme/></footer>
 <dialog ref={guide}><h3>First investigation</h3><p>1. Create a personal account or enter an organization name to create a team.</p><p>2. Open New Investigation and create an incident. Enter a title, service and severity.</p><p>3. In Timeline, paste a log or upload files. Wait until processing is complete. Check the redacted preview.</p><p>4. Use Evidence search to inspect matches. In Agent runs, select a mode and ask a question. Open History to revisit the run.</p><p>5. Review cited findings. An administrator can accept or reject a plan under Approvals. No infrastructure changes run automatically.</p><button className="outline" onClick={()=>guide.current.close()}>Close</button></dialog>
 <dialog ref={dialog}><h3>Terms of use</h3><p>Only upload data you are authorized to process. Independently verify model recommendations before changing any system. For deployment-specific terms, contact your workspace administrator.</p><button className="outline" onClick={()=>dialog.current.close()}>Close</button></dialog>
 </div>
}
