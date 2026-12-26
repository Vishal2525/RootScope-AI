import React,{useState} from 'react';
import {Link,useNavigate,useLocation} from 'react-router-dom';
import {Activity,Eye,EyeOff,ArrowRight} from 'lucide-react';
import {Brand,Signal,Topology,Theme} from './Public';
import {makeApi,http,message} from './api';

export function Auth({onLogin,Registration,notice}){
 const {pathname,state}=useLocation(),nav=useNavigate();
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[show,setShow]=useState(false);
 const reset=pathname==='/reset-password',forgot=pathname==='/forgot-password';
 async function submit(e){
  e.preventDefault();
  const fields=Object.fromEntries(new FormData(e.currentTarget));
  setBusy(true);setError('');
  try{
   if(forgot){
    const {data}=await http.post('/auth/forgot-password',fields);
    nav('/reset-password',{state:{notice:data.development_code||data.message}});
   }else if(reset){
    if(fields.password!==fields.confirmation){setError('Passwords do not match.');return}
    await http.post('/auth/reset-password',{token:fields.token.trim(),password:fields.password});
    nav('/login',{state:{notice:'Password updated. Sign in to continue.'}});
   }else{
    const {access_token}=await makeApi().login(fields);
    const user=await makeApi(access_token).me();
    onLogin({token:access_token,user,org:fields.organization_slug||'Personal'});
   }
  }catch(err){setError(err.response?.status===400?'Invalid or expired reset code.':message(err))}
  finally{setBusy(false)}
 }
 const title=forgot?'Forgot password?':reset?'Reset password':'Sign in';
 return <main className="auth">
 <aside className="auth-visual"><Brand/><Signal/><div><span className="kicker">Incident intelligence</span><h2>Follow the evidence.</h2><p>Trace a failing request across services. Inspect the logs, compare hypotheses and review a plan with your team.</p>
 <div className="auth-map"><small>Sample investigation · Payment timeout</small><Topology/><div className="demo-line"><Activity/>Connection pool at capacity</div></div></div><small>RootScope AI / Incident investigation</small></aside>
 <section className="login-form"><Theme/>{pathname==='/signup'?<Registration back={()=>nav('/login')} onLogin={onLogin}/>:<div>
 <h1>{title}</h1><p>{state?.notice||notice||(forgot?'Enter your account email to request a reset code.':reset?'Enter your code and choose a new password.':'Welcome back to your workspace.')}</p>
 <form onSubmit={submit}>
 {!forgot&&!reset&&<label>Organization slug (legacy accounts only)<input name="organization_slug" placeholder="Optional" autoComplete="organization"/></label>}
 {reset?<label>Reset code<input required name="token" autoComplete="one-time-code"/></label>:<label>Email address<input name="email" required type="email" autoComplete="username" placeholder="you@company.com"/></label>}
 {!forgot&&<><div className="inline"><label htmlFor="secret">{reset?'New password':'Password'}</label><button type="button" aria-label={show?'Hide credentials':'Reveal credentials'} onClick={()=>setShow(!show)}>{show?<EyeOff size={18}/>:<Eye size={18}/>}</button></div>
 <input type={show?'text':'password'} id="secret" required name="password" minLength={reset?12:1} autoComplete={reset?'new-password':'current-password'}/>
 {reset?<label>Confirm password<input name="confirmation" required type={show?'text':'password'} autoComplete="new-password"/></label>:<Link to="/forgot-password">Forgot password?</Link>}</>}
 {error&&<div className="notice error" role="alert">{error}</div>}
 <button className="button primary" disabled={busy}>{busy?'Please wait…':forgot?'Send reset code':title}<ArrowRight size={17}/></button>
 </form><p className="auth-end">{forgot||reset?<Link to="/login">Back to sign in</Link>:<>New here? <Link to="/signup">Create an account</Link></>}</p>
 </div>}</section></main>
}