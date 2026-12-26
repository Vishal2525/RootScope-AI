import React,{useState,useMemo,useRef,lazy,Suspense} from 'react';
import {useNavigate,useLocation,Navigate} from 'react-router-dom';
import {ArrowRight,AlertTriangle} from 'lucide-react';
import {makeApi,http,message} from './api';
import Public from './Public';
import {Auth} from './Auth';
const Dashboard=lazy(()=>import('./Dashboard'));
const ErrorBox=({error})=>error?<div className="notice error" role="alert"><AlertTriangle size={18}/><span>{error}</span></div>:null;
const Button=({children,icon:Icon,kind='primary',...props})=><button className={'button '+kind} {...props}>{Icon&&<Icon size={17}/>} {children}</button>;
function useAction(){
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const guard=useRef(false);
  async function perform(fn){if(guard.current)return;guard.current=true;setBusy(true);setError('');try{return await fn()}catch(e){setError(message(e))}finally{guard.current=false;setBusy(false)}}
  return {busy,error,perform,setError};
}
function Registration({back,onLogin}){
  const [password,setPassword]=useState('');
  const [confirm,setConfirm]=useState('');
  const [visible,setVisible]=useState(false);
  const [organization,setOrganization]=useState('');
  const action=useAction();
  const long=password.length>=12, varied=new Set(password).size>=6;
  const mismatch=confirm.length>0 && confirm!==password;
  function submit(event){
    event.preventDefault();
    const fields=Object.fromEntries(new FormData(event.currentTarget));
    action.perform(async()=>{
      const {data:{access_token}}=await http.post('/auth/signup',fields);
      const user=await makeApi(access_token).me();
      onLogin({token:access_token,user,org:organization.trim()||'Personal'});
    });
  }
  return <div className="signup">
    <div className="eyebrow">Join RootScope AI</div>
    <h1>Create your account</h1>
    <p>Start investigating in your own private workspace.</p>
    <form onSubmit={submit}>
      <label>Full name<input name="full_name" autoComplete="name" placeholder="Alex Morgan" required pattern=".*\S.*" maxLength={100}/></label>
      <label>Email address<input type="email" name="email" autoComplete="email" placeholder="alex@example.com" maxLength={255} required/></label>
      <label>Organization (optional)
        <input name="organization" autoComplete="organization" value={organization} onChange={e=>setOrganization(e.target.value)} maxLength={100} placeholder="Organization name"/>
        <small>Enter a name to create a new team. Leave blank for personal use.</small>
      </label>
      <div className="signup-password">
        <label htmlFor="new-password">Password</label>
        <button type="button" aria-pressed={visible} onClick={()=>setVisible(!visible)}>{visible?'Hide':'Show'} passwords</button>
      </div>
      <input id="new-password" name="password" type={visible?'text':'password'} autoComplete="new-password" required minLength={12} maxLength={128} value={password} onChange={e=>setPassword(e.target.value)}/>
      <small className="requirements"><span className={long?'met':''}>{long?'\u2713 ':''}12+ characters</span><span className={varied?'met':''}>{varied?'\u2713 ':''}6+ different characters</span></small>
      <label>Confirm password<input type={visible?'text':'password'} required name="confirmation" autoComplete="new-password" value={confirm} onChange={e=>setConfirm(e.target.value)} aria-invalid={mismatch}/></label>
      {mismatch&&<span role="alert">Passwords do not match.</span>}
      <ErrorBox error={action.error}/>
      <Button disabled={action.busy||!long||!varied||password!==confirm} icon={ArrowRight}>{action.busy?'Creating account...':'Create account'}</Button>
    </form>
    <p className="signup-back">Already have an account? <button onClick={back}>Sign in</button></p>
  </div>
}

export default function App(){
  const [session,setSession]=useState(null),nav=useNavigate(),sessionRef=useRef(null);
  const [notice,setNotice]=useState('');
  function login(s){sessionRef.current=s;setSession(s);setNotice('');nav('/dashboard',{replace:true})}
  function logout(reason=''){sessionRef.current=null;setSession(null);setNotice(reason);nav('/login',{replace:true})}
  const token=session?.token;
  const api=useMemo(()=>makeApi(token,()=>{if(sessionRef.current?.token===token)logout('Your session expired. Sign in again.')}),[token]);
  const {pathname}=useLocation();
  React.useEffect(()=>{window.scrollTo({top:0,behavior:'instant'})},[pathname]);
  if(pathname==='/')return <Public/>;
  if(['/login','/signup','/forgot-password','/reset-password'].includes(pathname))
    return session?<Navigate to="/dashboard" replace/>:<Auth key={pathname} Registration={Registration} onLogin={login} notice={notice}/>;
  if(!session)return <Navigate to="/login" replace/>;
  return <Suspense fallback={<p className="loading">Opening workspace...</p>}><Dashboard switchSession={login} key={session.user.id} session={session} api={api} logout={()=>{api.logout().catch(()=>{});logout()}}/></Suspense>;
}
