import {Basket, Picks, Tracker, type Pick, type Order} from './Meals'
import {Host} from './Group'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Mic, Send, Sparkles, Flame, Clock3, Wallet, RotateCcw, Square, Volume2, ChevronDown, Check, Trash2 } from 'lucide-react'

export type Cart = {
  items: {id:string,name:string,quantity:number,price:number}[]
  total:number
  eta_minutes:number
}
export type Message = {question:string, reply:string, trace:string[],picks?:Pick[],quantity?:number,swap?:boolean,confirm?:boolean,proposal?:number,failed?:boolean}
type Props = {token:string, initialCart:Cart, historyRows:Message[], onHistory:(rows:Message[])=>void, defaultBudget:number, orderBudget?:number, onBusy:(value:boolean)=>void}
type EventData =
  | {type:'tool',name:string}
  | {type:'preview',text:string,cart:Cart}
  | {type:'done',reply:string,trace:string[],cart:Cart,picks?:Pick[],quantity?:number,swap?:boolean,confirm?:boolean,receipt?:Order,proposal?:number,order_budget?:number,active_limit?:number}
  | {type:'error',message:string}

const labels:Record<string,string> = {
  view_cart:'Checking your cart', search_restaurants:'Finding nearby restaurants',
  get_menu:'Checking menus', add_to_cart:'Updating your cart', preview_order:'Confirming the total',
  place_order:'Placing your order', track_order:'Checking delivery status'
}

async function* readEvents(response:Response):AsyncGenerator<EventData>{
  if(!response.body) throw Error('Chat stream unavailable.')
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  try {
    while(true){
      const part = await reader.read()
      if(part.done) break
      buffer += part.value
      const frames = buffer.split('\n\n')
      buffer = frames.pop() || ''
      for(const frame of frames){
        if(frame.startsWith('data: ')) yield JSON.parse(frame.slice(6))
      }
    }
  } finally {await reader.cancel()}
}

export default function Chat({token,initialCart,historyRows,onHistory,defaultBudget,orderBudget,onBusy}:Props){
  const [limit,setLimit]=useState(orderBudget||defaultBudget)
  const [changing,setChanging]=useState(false)
  const [past,setPast]=useState(historyRows)
  async function clearHistory(){
    if(!window.confirm('Delete your saved chat? Your cart and order history will stay available.'))return
    silence()
    setStatus('clearing')
    setError('')
    try{
      const response=await fetch('/commerce/history',{method:'DELETE',headers:{Authorization:'Bearer '+token}})
      if(!response.ok)throw Error()
      setPast([]);onHistory([]);setMessages([])
    }catch{setError('Could not clear chat. Please try again.')}
    finally{setStatus('idle')}
  }
  const [cart,setCart] = useState(initialCart)
  const [messages,setMessages] = useState<Message[]>([])
  const groupChanged=useCallback((next:Cart)=>{
    setCart(next)
    setMessages(all=>all.map((m,i)=>i!==all.length-1?m:{
      ...m,confirm:false,picks:undefined,proposal:undefined,
      reply:m.confirm?'This preview has expired. Review the current cart before ordering.':m.reply
    }))
  },[])
  const [orders,setOrders] = useState<Order[]>([])
  const [remembered,setRemembered] = useState(false)
  const started = useRef(false)
  const bottom = useRef<HTMLDivElement>(null)
  const onDelivered = useCallback(()=>setRemembered(true),[])
  const [draft,setDraft] = useState('')
  const [spoken,setSpoken] = useState(false)
  const [status,setStatus] = useState<'idle'|'requesting'|'recording'|'transcribing'|'sending'|'clearing'>('idle')
  const [playing,setPlaying] = useState(false)
  const [error,setError] = useState('')
  const recorder = useRef<MediaRecorder|null>(null)
  const player = useRef<HTMLAudioElement|null>(null)
  const speech = useRef<AbortController|null>(null)
  const timer = useRef<number|undefined>(undefined)
  const alive = useRef(true)
  const input = useRef<HTMLInputElement>(null)
  const recording = status==='recording'
  const busy = status!=='idle'
  useEffect(()=>{onBusy(busy)},[busy,onBusy])

  function silence(){
    speech.current?.abort()
    const audio = player.current
    if(audio){
      audio.pause()
      URL.revokeObjectURL(audio.src)
      player.current=null
    }
    setPlaying(false)
  }

  function discard(){
    clearTimeout(timer.current)
    const mic=recorder.current
    if(mic){
      mic.onstop=null
      mic.stream.getTracks().forEach(track=>track.stop())
      recorder.current=null
    }
    setStatus('idle')
  }

  useEffect(()=>{
    alive.current=true
    return ()=>{alive.current=false; discard(); silence()}
  },[])

  async function post(path:string, body?:Blob|string, signal?:AbortSignal){
    const response=await fetch('/commerce/'+path,{
      method:'POST', body, signal,
      headers:{Authorization:'Bearer '+token,'Content-Type': body instanceof Blob ? body.type : 'application/json'}
    })
    if(!response.ok){
      if(response.status===401) throw Error('Session expired. Reload to sign in again.')
      const detail=await response.json().catch(()=>({}))
      throw Error(typeof detail.detail==='string' ? detail.detail : 'Please try again.')
    }
    return response
  }

  async function listen(){
    silence()
    const controller=new AbortController()
    speech.current=controller
    setPlaying(true)
    try{
      const response=await post('voice/reply',undefined,controller.signal)
      const blob=await response.blob()
      if(controller.signal.aborted) return
      const audio=new Audio(URL.createObjectURL(blob))
      player.current=audio
      audio.onended=silence
      audio.onerror=silence
      await audio.play()
    }catch{
      if(controller.signal.aborted) return
      silence()
      setError('Audio unavailable. Tap Listen to try again.')
    }
  }

  async function record(){
    if(recording){recorder.current?.stop(); return}
    silence()
    setError('')
    setStatus('requesting')
    let stream:MediaStream|undefined
    try{
      const mime=['audio/webm;codecs=opus','audio/mp4','audio/ogg;codecs=opus'].find(t=>MediaRecorder.isTypeSupported(t))
      if(!mime) throw Error()
      stream=await navigator.mediaDevices.getUserMedia({audio:true})
      if(!alive.current){stream.getTracks().forEach(t=>t.stop());return}
      const mic=new MediaRecorder(stream,{mimeType:mime})
      recorder.current=mic
      const chunks:Blob[]=[]
      mic.ondataavailable=e=>{if(e.data.size) chunks.push(e.data)}
      mic.onerror=()=>{discard();setError('Recording failed. Please try again.')}
      mic.onstop=async()=>{
        discard()
        setStatus('transcribing')
        try{
          const result=await post('voice/transcribe',new Blob(chunks,{type:mime}))
          setDraft((await result.json()).text)
          setSpoken(true)
        }catch(e){setError(e instanceof Error?e.message:'Please record again.')}
        finally {setStatus('idle');requestAnimationFrame(()=>input.current?.focus())}
      }
      mic.start()
      setStatus('recording')
      timer.current=window.setTimeout(()=>{if(mic.state==='recording') mic.stop()},30000)
    }catch{
      stream?.getTracks().forEach(t=>t.stop())
      discard()
      setError('Microphone unavailable. Allow microphone access or type your order.')
    }
  }

  async function send(question:string,label=question){
    if(busy || !question) return
    silence()
    setStatus('sending'); setError(''); setDraft('')
    const turn:Message={question:label,reply:'',trace:[]}
    const update=()=>setMessages([...messages,{...turn}])
    update()
    try{
      const response=await post('chat?stream=true',JSON.stringify({message:question,fresh_view:!messages.length||!!messages.at(-1)?.failed}))
      for await(const event of readEvents(response)){
        if(event.type==='error') throw Error(event.message)
        if(event.type==='tool') turn.trace=[...turn.trace,event.name]
        if(event.type==='preview'){turn.reply=event.text;setCart(event.cart)}
        if(event.type==='done'){
          setCart(event.cart)
          turn.reply=event.reply
          turn.trace=event.trace
          turn.picks=event.picks
          turn.confirm=event.confirm
          turn.proposal=event.proposal
          const active=event.active_limit??event.order_budget
          if(active)setLimit(active)
          if(event.receipt||(!event.cart.items.length&&cart.items.length))setLimit(defaultBudget)
          turn.quantity=event.quantity
          turn.swap=event.swap
          const placed=event.receipt
          if(placed) setOrders(old=>[placed,...old.filter(o=>o.order_id!==placed.order_id && !['CANCELLED','DELIVERED'].includes(o.status))])
          update()
          if(spoken && alive.current) void listen()
          return
        }
        update()
      }
      throw Error('Connection interrupted. Check your cart before retrying.')
    }catch(e){
      turn.failed=true
      turn.reply=e instanceof TypeError?'Connection lost. Check your cart and recent orders before trying again.':
        e instanceof Error ? e.message : 'Please review your cart.'
      update()
    }finally{setStatus('idle');setSpoken(false)}
  }

  useEffect(()=>{
    if(started.current) return
    started.current=true
    fetch('/commerce/orders',{headers:{Authorization:'Bearer '+token},cache:'no-store'})
      .then(async res=>{
        if(!res.ok) throw Error()
        const history:Order[]=await res.json()
        const active=history.filter(o=>!['CANCELLED','DELIVERED'].includes(o.status))
        setOrders(current=>current.length?current:active.length?active:history.slice(0,1))
        setRemembered(history.some(o=>o.status==='DELIVERED'))
      }).catch(()=>setError('Order history unavailable. Refresh to reconnect.'))
    if(!initialCart.items.length)void send('show picks','')
  },[token,initialCart])

  const last=messages.at(-1)
  const lastTool=last?.trace.at(-1)
  useEffect(()=>{
    if(last?.question) bottom.current?.scrollIntoView({block:'nearest',behavior:'smooth'})
  },[last?.question,last?.reply])
  const confirm=Boolean(last?.confirm)
  const shortcuts=[
    {text:'Spicy picks',icon:Flame},{text:'Quick meals',icon:Clock3},
    {text:'Under ₹250',icon:Wallet},{text:'My usual',icon:RotateCcw}
  ]
  return <section className="grid"><article>
    <div className="intro">
      <h1>What are you <em>craving?</em></h1>
      <p>Tell me your budget, a favourite dish or how soon you want to eat.</p>
      <div className="shortcuts">{shortcuts.map(({text,icon:Icon})=>
        <button key={text} disabled={busy} onClick={()=>send(text)}><Icon size={16}/>{text}</button>)}
        <button disabled={busy} onClick={()=>setChanging(!changing)} aria-expanded={changing}><Wallet size={16}/>Budget ₹{limit}</button></div>
      {changing&&<form className="budgetForm" onSubmit={e=>{
        e.preventDefault()
        const value=new FormData(e.currentTarget).get('amount')
        setChanging(false);void send('set budget '+value,'Change this order’s limit to ₹'+value)
      }}>
        <label>Limit for this order (₹)<input required name="amount" type="number" min={Math.max(1,cart.total)} max={1000000} defaultValue={limit}/></label>
        <button disabled={busy}>Review change</button>
      </form>}
    </div>
    {past.length>0&&<details className="past">
      <summary>Previous conversation · {past.length} {past.length===1?'message':'messages'}</summary>
      <small>Saved for this account. Review the current cart for a new quote.</small>
      {past.map((m,i)=><div className="turn" key={i}><p className="question">{m.question}</p><p>{m.reply}</p></div>)}
    </details>}
    {!messages.length && cart.items.length>0 && <div className="resume">
      <strong>Your cart is saved · ₹{cart.total}</strong>
      <p>{cart.items.map(item=>item.quantity+' × '+item.name).join(' · ')}</p>
      <div className="actions"><button className="accept" disabled={busy} onClick={()=>send('cart','Review saved cart')}>Check total and delivery time</button>
        <button disabled={busy} onClick={()=>send('show picks','Show more dishes')}>Add more</button></div>
    </div>}
    {status==='sending'&&!last?.question&&!last?.reply&&<div className="loadingPicks" aria-hidden="true"><span/><span/><span/></div>}
    {messages.map((m,i)=>{
      const latest=i===messages.length-1
      if(!m.question && !latest) return null
      return <div key={i} className="turn">
        {m.question && <p className="question">{m.question}</p>}
        {(m.reply||m.picks) && <div className="bot"><Sparkles size={17}/>
          {m.question||!m.picks?.length?'Genie':m.swap?'Swap your current dish':cart.items.length?'From the same kitchen':m.picks.some(p=>p.past_orders)?'Picked from your history':'Picks for you'}
        </div>}
        {(m.question||!m.picks?.length) && <p aria-live="polite" role={m.failed?'alert':undefined}>{m.reply}</p>}
        {m.failed&&latest&&<div className="actions"><button disabled={busy} onClick={()=>window.location.reload()}>Reload cart and orders</button></div>}
        {latest && m.picks && <Picks items={m.picks} send={send} quantity={m.quantity} swap={m.swap} disabled={busy}/>}
        {!latest && m.picks && <small>{m.picks.map(p=>p.name).join(' · ')}</small>}
        {latest && m.proposal && <div className="actions">
          <button className="accept" disabled={busy} onClick={()=>send('approve budget '+m.proposal,'Use ₹'+m.proposal+' for this order')}>Use ₹{m.proposal} this time</button>
          <button disabled={busy} onClick={()=>send('no','Keep current budget')}>Keep current budget</button>
        </div>}
        {latest && confirm && <div className="actions">
          <button className="accept" disabled={busy} onClick={()=>send('yes','Yes, confirm order')}>Yes, confirm ₹{cart.total}</button>
          <button disabled={busy} onClick={()=>send('no','No, keep my cart')}>Keep in cart</button>
        </div>}
        <div className="meta">
          {m.trace.length>0 && <details><summary><ChevronDown size={15}/>{m.trace.length} tool {m.trace.length===1?'call':'calls'}</summary>
            {m.trace.map((tool,j)=><div key={j}>{labels[tool]} · {tool}</div>)}</details>}
          {latest && !busy && !m.failed && m.reply && m.question &&
            <button onClick={playing?silence:listen}>{playing?<Square size={15}/>:<Volume2 size={15}/>}{playing?'Stop audio':'Listen'}</button>}
        </div>
      </div>
    })}
    {remembered && !cart.items.length && !busy && !last?.picks?.some(p=>p.past_orders) &&
      <button className="memory" onClick={()=>send('My usual')}><RotateCcw size={15}/> See past favourites</button>}
    {(past.length>0||messages.some(m=>m.question))&&<button className="clearChat" disabled={busy} onClick={clearHistory}><Trash2 size={14}/>Clear chat</button>}
    <div ref={bottom} className="anchor"/>
    <div className="dock">
      {error && <p role="alert">{error}</p>}
      <div role="status">{status==='clearing'?'Clearing chat…':status==='sending'?(lastTool?labels[lastTool]:'Reading your request…'):
        recording?'Listening… Tap stop when finished.':status==='transcribing'?'Transcribing…':
        status==='requesting'?'Waiting for microphone…':spoken?'Review your transcript before sending.':''}</div>
      <form onSubmit={event=>{event.preventDefault();void send(draft.trim())}} className="composer">
        <input ref={input} required maxLength={800} aria-label="Message Genie" value={draft}
          onChange={e=>setDraft(e.target.value)} placeholder="Ask Genie…" disabled={busy}/>
        {recording && <button type="button" onClick={discard} aria-label="Discard recording"><Trash2 size={18}/></button>}
        <button type="button" className={recording?'recording':'mic'} onClick={record}
          disabled={busy&&!recording} aria-label={recording?'Stop recording':'Record voice message'}>
          {recording?<Square size={18}/>:<Mic size={20}/>}</button>
        {!recording && <button disabled={busy||!draft.trim()} aria-label="Send">{spoken?<Check size={20}/>:<Send size={20}/>}</button>}
      </form>
    </div>
  </article><aside>
    {orders.map(order=><Tracker key={order.order_id} initial={order} token={token} onDelivered={onDelivered}/>)}
    <Basket cart={cart} send={send} busy={busy} confirm={confirm}/>
    <Host cart={cart} token={token} busy={busy} changed={groupChanged}/>
  </aside></section>
}
