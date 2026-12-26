import { useEffect, useState } from 'react'
import { getImageProps } from 'next/image'
import { Check, Clock3, Plus, Star, Bike, RefreshCw, Minus, ShoppingBag, Trash2 } from 'lucide-react'
import sheet from './dishes.png'
import type { Cart } from './Chat'

// Keep the 7×7 grid intact and serve an optimized, cacheable 1200px sheet.
const dishSheet = getImageProps({src: sheet, width: 600, alt: ''}).props.src

const dishes = [
  'Aloo Paratha','Bhel Puri','Butter Chicken','Chettinad Chicken','Chicken Kathi Roll','Chilli Paneer','Chocolate Brownie',
  'Chole Bhature','Crab Masala','Dabeli','Dal Makhani','Egg Biryani','Egg Fried Rice','Fish Fry',
  'Fruit Custard','Grilled Chicken Bowl','Gulab Jamun','Hyderabadi Chicken Biryani','Idli Sambar','Jeera Rice','Kadai Paneer',
  'Kung Pao Chicken','Lemon Rice','Masala Dosa','Medu Vada','Millet Khichdi','Mutton Biryani','Mysore Masala Dosa',
  'Paneer Biryani','Paneer Butter Masala','Paneer Tikka Salad','Pani Puri','Pav Bhaji','Peanut Chikki','Prawn Curry',
  'Quinoa Salad','Rasmalai','Rava Upma','Rogan Josh','Schezwan Fried Rice','Sprouts Chaat','Vada Pav',
  'Veg Dum Biryani','Veg Hakka Noodles','Veg Manchurian','Veg Thali'
]

export function Photo({name}:{name:string}){
  const index=dishes.indexOf(name.split(' (')[0])
  if(index<0) return null
  const x=[93,281,462,637,811,984,1163][index%7]
  const y=[96,286,471,654,832,999,1168][Math.floor(index/7)]
  return <div className="photo" aria-hidden style={{
    backgroundImage:'url("'+dishSheet+'")',
    backgroundPosition:((x-80)/1094*100)+'% '+((y-80)/1094*100)+'%'
  }}/>
}

export type Pick = {
  id:string, name:string, price:number, rating:number, restaurant:string, reason:string,
  eta_minutes:number, veg_type:string, spice_level:number, allergens:string[], past_orders:number
}
export type Send = (message:string,label?:string)=>void

export function Picks({items,send,disabled,quantity=1,swap=false}:{items:Pick[],send:Send,disabled:boolean,quantity?:number,swap?:boolean}){
  const action=swap?"Swap":"Add"
  return <div className="picks">{items.map(item=>
    <section className="meal" key={item.id}>
      <div className="picture"><Photo name={item.name}/>
        <span className="rating"><Star size={13} fill="currentColor"/> {item.rating.toFixed(1)}</span>
      </div>
      <div className="mealInfo">
        <small className="reason">{item.past_orders>0 && <RefreshCw size={12}/>} {item.reason}</small>
        <h3><i className={item.veg_type} title={item.veg_type}/> {item.name.replace(' (Regular)','')}</h3>
        <span>{item.restaurant}</span>
        <div className="facts"><Clock3 size={14}/>{item.eta_minutes} min · Spice {item.spice_level}/5</div>
        <small>{item.veg_type==='veg'?'Veg':item.veg_type==='egg'?'Egg':'Non-veg'}{item.allergens.length>0?' · Contains '+item.allergens.join(', ').replaceAll('_',' '):''}</small>
        <div className="buy"><strong>{quantity>1 && quantity+' × '}₹{item.price}</strong>
          <button disabled={disabled} aria-label={action+' '+item.name} onClick={()=>send(action+' '+item.id,action+' '+item.name)}>
            {swap?<RefreshCw size={15}/>:<Plus size={15}/>} {action}</button>
        </div>
      </div>
    </section>
  )}</div>
}

export function Basket({cart,send,busy,confirm}:{cart:Cart,send:Send,busy:boolean,confirm:boolean}){
  return <section className="basket">
    <h2><ShoppingBag size={21}/>Your cart<span>{cart.items.reduce((n,i)=>n+i.quantity,0)}</span></h2>
    {cart.items.length ? <>
      {cart.items.map(line=><div className="line" key={line.id}><Photo name={line.name}/>
        <div><strong>{line.name}</strong>
          <div className="stepper">
            <button disabled={busy} aria-label={'Decrease '+line.name}
              onClick={()=>send('set '+line.id+' '+(line.quantity-1),line.quantity===1?'Remove '+line.name:'One less '+line.name)}>
              {line.quantity===1?<Trash2 size={14}/>:<Minus size={14}/>}
            </button>
            {line.quantity}
            <button disabled={busy||line.quantity>=100} aria-label={'Increase '+line.name}
              onClick={()=>send('set '+line.id+' '+(line.quantity+1),'One more '+line.name)}><Plus size={14}/></button>
          </div>
        </div><b>₹{line.quantity*line.price}</b></div>)}
      <div className="subtotal">Total<strong>₹{cart.total}</strong></div>
      <div className="facts"><Clock3 size={15}/> Estimated delivery in {cart.eta_minutes} min</div>
      <button className="primary" disabled={busy} onClick={()=>confirm?send('yes','Yes, confirm order'):send('cart','Review cart')}>
        {confirm?'Confirm order · ₹'+cart.total:'Review cart'}
      </button>
    </>:<div className="empty"><ShoppingBag size={34}/><strong>Your cart is empty</strong><span>Add a dish to review your order here.</span></div>}
  </section>
}

const stages=['PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED']
const names=['Order placed','Restaurant accepted','Preparing your food','Out for delivery','Delivered']
export type Order=Cart & {order_id:string,status:string}

export function Tracker({token,initial,onDelivered}:{token:string,initial:Order,onDelivered:()=>void}){
  const [order,setOrder]=useState(initial)
  const [offline,setOffline]=useState(false)
  const [retry,setRetry]=useState(0)
  const [error,setError]=useState('')
  const [cancelling,setCancelling]=useState(false)
  const path='/commerce/orders/'+initial.order_id
  const step=stages.indexOf(order.status)
  const finished=step===4 || order.status==='CANCELLED'
  useEffect(()=>{
    if(finished) return
    const controller=new AbortController()
    let timer:number
    async function subscribe(){
      try{
        const response=await fetch(path+'/events',{headers:{Authorization:'Bearer '+token},signal:controller.signal})
        if(!response.ok || !response.body) throw Error()
        const reader=response.body.pipeThrough(new TextDecoderStream()).getReader()
        let buffer=''
        while(true){
          const chunk=await reader.read()
          if(chunk.done) throw Error()
          buffer+=chunk.value
          const events=buffer.split('\n\n')
          buffer=events.pop() || ''
          for(const event of events){
            if(!event.startsWith('data: ')) continue
            const update:Order=JSON.parse(event.slice(6))
            setOffline(false)
            setOrder(update)
            if(update.status==='DELIVERED'){onDelivered();return}
            if(update.status==='CANCELLED') return
          }
        }
      }catch{
        if(!controller.signal.aborted){
          setOffline(true)
          timer=window.setTimeout(()=>setRetry(r=>r+1),5000)
        }
      }
    }
    void subscribe()
    return ()=>{controller.abort();clearTimeout(timer)}
  },[token,path,finished,retry,onDelivered])

  async function cancel(){
    if(!window.confirm('Cancel this order for ₹'+order.total+'?')) return
    setCancelling(true)
    try{
      const result=await fetch(path+'/cancel',{method:'POST',headers:{Authorization:'Bearer '+token}})
      if(!result.ok) throw Error()
      setOrder(await result.json())
    }catch{setError('Could not cancel. Check the latest delivery stage.')}
    finally{setCancelling(false)}
  }
  if(finished) return <section className="tracker history">
    <small><Bike size={17}/> Order #{order.order_id.slice(0,6)} · ₹{order.total}</small>
    <h2 aria-live="polite">{order.status==='DELIVERED'?'Delivered':'Order cancelled'}</h2>
    <div>{order.items.map(i=>i.quantity+' × '+i.name).join(', ')}</div>
  </section>
  return <section className="tracker">
    <small><Bike size={19}/> Order #{order.order_id.slice(0,6)} · ₹{order.total}</small>
    <h2 aria-live="polite">{offline&&!finished?'Reconnecting…':names[step]||'Order cancelled'}</h2>
    <div>{order.items.map(i=>i.quantity+' × '+i.name).join(', ')}</div>
    {step>=0 && <ol>{names.map((name,index)=><li key={name} className={index<=step?'passed':''}>
      <span>{index<=step&&<Check size={11}/>}</span>{name}</li>)}</ol>}
    {step>=0 && step<2 && <button disabled={cancelling} onClick={cancel}>Cancel order</button>}
    {error && <p role="alert">{error}</p>}
  </section>
}
