import {useEffect, useState} from 'react'
import {Users, Copy, RefreshCw, Plus} from 'lucide-react'
import type {Cart} from './Chat'
import {Photo} from './Meals'

async function request(token:string,path:string,method:string,body?:object){
  const res=await fetch('/commerce/group'+path,{method,cache:'no-store',
    headers:{Authorization:'Bearer '+token,...(body?{'Content-Type':'application/json'}:{})},
    body:body?JSON.stringify(body):undefined})
  if(!res.ok){
    const data=await res.json().catch(()=>({}))
    throw Error(typeof data.detail==='string'?data.detail:'Unable to connect. Try again.')
  }
  return res.json()
}

function until(expires:number){
  return new Date(expires*1000).toLocaleTimeString('en-IN',{hour:'numeric',minute:'2-digit',timeZone:'Asia/Kolkata'})+' IST'
}

export function Host({token,cart,busy,changed}:{token:string,cart:Cart,busy:boolean,changed:(cart:Cart)=>void}){
  const [link,setLink]=useState('')
  const [expires,setExpires]=useState(0)
  const [waiting,setWaiting]=useState(false)
  const [notice,setNotice]=useState('')
  const [copied,setCopied]=useState(false)
  const hasFood=!!cart.items.length
  useEffect(()=>{
    if(!hasFood){setExpires(0);setLink('');setNotice('');return}
    if(busy||waiting) return
    let active=true, timer:number
    async function refresh(){
      try{
        const state=await request(token,'','GET')
        if(!active) return
        setExpires(state.expires||0)
        if(!state.expires) setLink('')
        if(JSON.stringify(cart)!==JSON.stringify(state.cart)){
          setNotice('Cart updated. Review the new total before confirming.')
          changed(state.cart)
        }
        if(state.expires) timer=window.setTimeout(refresh,5000)
        setNotice(value=>value.startsWith('Reconnecting')?'':value)
      }catch{
        if(active&&expires){
          setNotice('Reconnecting to your group…')
          timer=window.setTimeout(refresh,7000)
        }
      }
    }
    void refresh()
    return ()=>{active=false;clearTimeout(timer)}
  },[token,busy,waiting,cart,hasFood,expires,changed])

  async function manage(open:boolean){
    setWaiting(true);setNotice('');setCopied(false)
    try{
      const data=await request(token,'',open?'POST':'DELETE')
      setLink(open?location.origin+'/#join='+data.invite:'')
      setExpires(data.expires||0)
      changed(open?cart:data)
      if(!open)setNotice('Invitations closed. Review the cart when ready.')
    }catch(e){setNotice(e instanceof Error?e.message:'Try again.')}
    finally{setWaiting(false)}
  }
  if(!hasFood)return null
  return <section className="basket group">
    <h2><Users size={20}/>Group order</h2>
    <p>{expires?'Friends can add dishes until '+until(expires)+'. Only you can check out.':'Invite friends to add dishes from this kitchen for 30 minutes. You review the final bill.'}</p>
    {link&&<><input aria-label="Invitation link" value={link} readOnly onFocus={e=>e.target.select()}/>
      <button onClick={async()=>{try{await navigator.clipboard.writeText(link);setCopied(true)}catch{setNotice('Select and copy the link above.')}}}><Copy size={15}/>{copied?'Copied':'Copy link'}</button></>}
    {!link&&<button disabled={busy||waiting} onClick={()=>manage(true)}>{expires?'Replace invitation':'Create group link'}</button>}
    {expires>0&&<button className="closeGroup" disabled={busy||waiting} onClick={()=>manage(false)}>Close invitations</button>}
    {notice&&<div role="status">{notice}</div>}
  </section>
}

type Dish={id:string,name:string,allergens:string[],price:number,max_quantity:number,veg_type:string}
type Menu={restaurant:string,city:string,expires:number,dishes:Dish[]}

export function Guest({token,invite,leave}:{token:string,invite:string,leave:()=>void}){
  const [menu,setMenu]=useState<Menu>()
  const [notice,setNotice]=useState('')
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [counts,setCounts]=useState<Record<string,number>>({})
  async function refresh(){
    setBusy(true);setError('')
    try{setMenu(await request(token,'/menu','POST',{invite}));setCounts({})}
    catch(e){setMenu(undefined);setError(e instanceof Error?e.message:'Unable to load this group.')}
    finally{setBusy(false)}
  }
  useEffect(()=>{void refresh()},[token,invite])
  async function add(item:Dish){
    setBusy(true);setError('');setNotice('')
    try{
      const res=await request(token,'/add','POST',{invite,dish_id:item.id,quantity:counts[item.id]||1,expected_price:item.price})
      setNotice('Added '+res.added+' × '+res.name+' to the group cart.')
      await refresh()
    }catch(e){setError(e instanceof Error?e.message:'Refresh the menu.')}
    finally{setBusy(false)}
  }
  return <section className="guest">
    <div className="actions"><button onClick={leave}>Back to my cart</button>
      <button disabled={busy} onClick={refresh}><RefreshCw size={15}/>Refresh menu</button></div>
    <h1>{menu?.restaurant||'Group order'}</h1>
    {menu&&<p>Delivery in {menu.city} · Add until {until(menu.expires)}. The host reviews and places the order.</p>}
    <div role="status">{notice|| (busy?'Updating menu…':'')}</div>
    {error&&<p role="alert">{error}</p>}
    {menu&&!menu.dishes.length&&<p>No more dishes fit both profiles and the remaining budget.</p>}
    <div className="guestMenu">{menu?.dishes.map(item=><div className="guestDish" key={item.id}>
      <Photo name={item.name}/><div><strong>{item.name}</strong>
        <small>{item.veg_type} · ₹{item.price}{item.allergens.length?' · Contains '+item.allergens.join(', ').replaceAll('_',' '):''}</small></div>
      <select aria-label={'Portions of '+item.name} value={counts[item.id]||1} disabled={busy}
        onChange={e=>setCounts({...counts,[item.id]:Number(e.target.value)})}>
        {Array.from({length:item.max_quantity},(_,i)=><option key={i}>{i+1}</option>)}</select>
      <button disabled={busy} onClick={()=>add(item)} aria-label={'Add '+item.name}><Plus size={15}/>₹{item.price*(counts[item.id]||1)}</button>
    </div>)}</div>
  </section>
}
