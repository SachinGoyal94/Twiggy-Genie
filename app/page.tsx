'use client'

import { useState, useEffect, FormEvent } from 'react'
import { createAuthClient } from '@neon/auth/next'
import Image from 'next/image'
import { ArrowRight, Soup, Eye, EyeOff, LockKeyhole, Mail, LogOut, MapPin, Settings2 } from 'lucide-react'
import Chat, { type Cart, type Message } from './Chat'
import {Guest} from './Group'
import photo from './biryani.png'

const auth = createAuthClient()
const demoEnabled = process.env.NEXT_PUBLIC_TWIGGY_DEMO === 'true'
const cities = ['Bengaluru','Chennai','Delhi','Hyderabad','Mumbai','Pune']
const allergies = ['peanut','tree_nut','soy','egg','dairy','gluten','shellfish']
type Preferences={city:string,address:string,diet:string,budget:number,allergens:string[]}
async function request(path:string, token:string, body?:object, method='POST') {
  const response = await fetch('/commerce/'+path, {
    method, cache:'no-store', headers:{Authorization:'Bearer '+token,...(body?{'Content-Type':'application/json'}:{})},
    body:body ? JSON.stringify(body) : undefined
  })
  if(!response.ok){
    const data=await response.json().catch(()=>({}))
    throw Error(response.status===401?'Session expired. Reload to sign in again.':
      typeof data.detail==='string'?data.detail:'Could not reach Twiggy. Please check your connection and try again.')
  }
  return response.json()
}

export default function Page() {
  const [mode,setMode] = useState<'login'|'register'|'verify'|'profile'|'chat'>('login')
  const [show,setShow] = useState(false)
  const [busy,setBusy] = useState(true)
  const [restoring,setRestoring] = useState(true)
  const [error,setError] = useState('')
  const [email,setEmail] = useState('')
  const login = mode === 'login'
  const [token,setToken] = useState('')
  const [cart,setCart] = useState<Cart>()
  const [historyRows,setHistoryRows] = useState<Message[]>([])
  const [profile,setProfile]=useState<Preferences>()
  const [orderBudget,setOrderBudget]=useState<number>()
  const [chatBusy,setChatBusy]=useState(false)
  const [editing,setEditing]=useState(false)
  const [mustClear,setMustClear]=useState(false)
  async function restore(key:string){
    const session=await request('session',key,undefined,'GET')
    setHistoryRows(session.messages)
    setProfile(session.profile)
    setOrderBudget(session.active_limit)
    setCart(session.cart)
    setCity(session.profile.city)
  }
  const [city,setCity] = useState('')
  const [demo,setDemo] = useState(false)
  const [invite,setInvite] = useState('')
  useEffect(()=>{
    function readInvite(){setInvite(/^#join=([a-zA-Z0-9_-]{43})$/.exec(location.hash)?.[1]||'')}
    readInvite()
    window.addEventListener('hashchange',readInvite)
    return ()=>window.removeEventListener('hashchange',readInvite)
  },[])

  async function openDemo(saved?:string) {
    setBusy(true)
    try {
      const demoToken=saved || (await request('eval/token','',{city:'Bengaluru',budget:500,diet:'veg',allergens:['peanut']})).token
      await restore(demoToken)
      sessionStorage.setItem('twiggy-demo',demoToken)
      setToken(demoToken)
      setDemo(true)
      setError('')
      setMode('chat')
    } catch {
      sessionStorage.removeItem('twiggy-demo')
      setError('Please start a new demo session.')
    } finally {setBusy(false)}
  }

  async function connect(profile?:object) {
    const jwt = await auth.token({})
    if (!jwt.data?.token) throw Error('Please sign in to continue.')
    const session = await request('profile', jwt.data.token, profile)
    if (session.needs_profile) return setMode('profile')
    setToken(session.token)
    await restore(session.token)
    setMode('chat')
  }

  useEffect(()=>{
    let active = true
    const saved=demoEnabled && sessionStorage.getItem('twiggy-demo')
    if(saved){void openDemo(saved).finally(()=>setRestoring(false));return}
    auth.getSession({}).then(async result=>{
      if(active && result.data?.user) await connect()
    }).catch(()=>setError('Could not restore your session. Please sign in.'))
      .finally(()=>{if(active){setBusy(false);setRestoring(false)}})
    return ()=>{ active=false }
  },[])

  async function logout(){
    setBusy(true)
    try {
      if(token) await request('session', token, undefined, 'DELETE')
      if(demo){
        sessionStorage.removeItem('twiggy-demo')
        setDemo(false)
      }else{
        const result = await auth.signOut({})
        if(result.error) throw Error('Sign-out failed. Please try again.')
      }
      setToken(''); setCart(undefined); setProfile(undefined);setHistoryRows([]);setMode('login'); setEmail(''); setError('')
      setEditing(false);setChatBusy(false);setShow(false)
    } catch {setError('Sign-out failed. Please try again.')}
    finally {setBusy(false)}
  }

  async function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if(busy) return
    const form = event.currentTarget
    const data = new FormData(form)
    const value = (key:string)=>String(data.get(key) || '').trim()
    const password = String(data.get('password') || '')
    setBusy(true); setError('')
    try {
      if(mode==='profile'){
        const next={city:value('city'),diet:value('diet'),address:value('address'),
          budget:Number(value('budget')),allergens:data.getAll('allergens')}
        if(!next.address)throw Error('Enter your delivery address.')
        if(editing){
          await request('profile?clear_cart='+data.has('clear'),token,next,'PUT')
          await restore(token)
          setEditing(false);setMode('chat')
        }else await connect(next)
        return
      }
      if(mode==='register'){
        const result = await auth.signUp.email({email,password,name:value('name')})
        if(result.error) throw Error(result.error.message)
        if(!result.data.token){ setMode('verify'); return }
      } else if(mode==='verify'){
        const result = await auth.emailOtp.verifyEmail({email,otp:value('otp')})
        if(result.error) throw Error(result.error.message)
        if(!(await auth.getSession({})).data?.user){ setMode('login'); return }
      } else {
        const result = await auth.signIn.email({email,password})
        if(result.error){
          if(result.error.code==='EMAIL_NOT_VERIFIED'){
            const sent=await auth.emailOtp.sendVerificationOtp({email,type:'email-verification'})
            if(sent.error) throw Error(sent.error.message)
            setMode('verify'); return
          }
          throw Error(result.error.message)
        }
      }
      await connect()
    } catch(e){setError(e instanceof Error ? e.message : 'Please try again.')}
    finally {setBusy(false)}
  }

  const brand = <div className="brand"><span><Soup size={26}/></span>Twiggy <em>Genie</em></div>
  if(restoring) return <main className="restoring">{brand}<p role="status">Checking your session…</p></main>
  if(mode==='chat') return <main className="workspace">
    <header>{brand}<span><MapPin size={16}/>{city}</span>
      {!invite&&<button disabled={busy||chatBusy} onClick={async()=>{
        setBusy(true);setError('')
        try{
          const data=await request('session',token,undefined,'GET')
          setProfile(data.profile);setCart(data.cart);setHistoryRows(data.messages);setOrderBudget(data.active_limit)
          setMustClear(data.cart.items.length>0);setEditing(true);setMode('profile')
        }catch{setError('Could not load your preferences. Try again.')}finally{setBusy(false)}
      }}><Settings2 size={17}/>Profile</button>}
      <button disabled={busy} onClick={logout}><LogOut size={17}/>{demo?'Exit demo':'Sign out'}</button></header>
    {error && <p role="alert">{error}</p>}
    {invite?<Guest token={token} invite={invite} leave={()=>{history.replaceState(null,'',location.pathname);setInvite('')}}/>:
      cart && profile && <Chat token={token} initialCart={cart} historyRows={historyRows} onHistory={setHistoryRows} defaultBudget={profile.budget} orderBudget={orderBudget} onBusy={setChatBusy}/>}
    </main>

  return <main className="auth"><div className="hero"><Image src={photo} alt="Paneer biryani with mint and lime" fill priority sizes="(max-width: 760px) 100vw, 50vw"/></div>
    <section className="panel">{brand}
      <form key={mode} onSubmit={submit}>
        {invite&&<p>Join a group order. Sign in to see dishes that fit your preferences.</p>}
        <h1>{{login:'Welcome back',register:'Create your account',verify:'Check your email',profile:'Your preferences'}[mode]}</h1>
        <p>{{login:'Sign in to find your next meal.',register:'Get started with Twiggy Genie.',verify:'Enter the verification code sent to '+email+'.',profile:'Genie uses these details to find meals for you.'}[mode]}</p>
        {mode==='profile' ? <>
          <label>Delivery city<select name="city" defaultValue={profile?.city}>{cities.map(c=><option key={c}>{c}</option>)}</select></label>
          <label>Address<input required name="address" defaultValue={profile?.address} autoComplete="street-address" maxLength={400}/></label>
          <label>Diet<select name="diet" defaultValue={profile?.diet}><option value="veg">Vegetarian</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option><option value="nonveg">Non-vegetarian</option></select></label>
          <label>Default budget per order (₹)<input name="budget" type="number" min={1} max={1000000} defaultValue={profile?.budget??500} required/></label>
          <fieldset><legend>Allergies</legend>{allergies.map(a=><label key={a}><input type="checkbox" name="allergens" value={a} defaultChecked={profile?.allergens.includes(a)}/>{a.replace('_',' ')}</label>)}</fieldset>
          {editing&&mustClear&&<label className="consent"><input type="checkbox" name="clear" required/>Clear my cart and close group invitations when saving changes</label>}
        </> : mode==='verify' ? <label>Verification code<input name="otp" autoComplete="one-time-code" required/></label> : <>
          {!login && <label>Full name<input name="name" autoComplete="name" required/></label>}
          <label>Email address<div className="field"><Mail/><input name="email" autoComplete="email" required type="email" placeholder="you@example.com" value={email} onChange={e=>setEmail(e.target.value)}/></div></label>
          <label>Password<div className="field"><LockKeyhole/><input type={show?'text':'password'} name="password" minLength={8} required autoComplete={login?'current-password':'new-password'} placeholder={login?'Enter your password':'At least 8 characters'}/><button type="button" aria-label={show?'Hide password':'Show password'} onClick={()=>setShow(!show)}>{show?<EyeOff/>:<Eye/>}</button></div></label>
        </>}
        {error && <p role="alert">{error}</p>}
        <button className="primary" disabled={busy}>{busy?'Please wait…':editing?'Save preferences':{login:'Sign in',register:'Create account',verify:'Verify email',profile:'Start ordering'}[mode]}<ArrowRight size={19}/></button>
        <footer>{editing?<button type="button" disabled={busy} onClick={()=>{setEditing(false);setError('');setMode('chat')}}>Back to chat</button>:mode==='profile'?<button type="button" onClick={logout}>Sign out</button>:<>{login?'New to Twiggy Genie?':'Already have an account?'} <button type="button" onClick={()=>{setError('');setShow(false);setMode(login?'register':'login')}}>{login?'Create account':'Sign in'}</button></>}</footer>
        {demoEnabled && login && <button type="button" disabled={busy} className="demo" onClick={()=>openDemo()}>Try a demo order <ArrowRight size={15}/></button>}
      </form>
    </section></main>
}

