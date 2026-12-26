import {test,expect,type Page} from '@playwright/test'
import {randomUUID} from 'node:crypto'

const hosted = process.env.TWIGGY_HOSTED_CHECK === '1'

const button = (page:Page,name:string|RegExp)=>page.getByRole('button',{name,exact:typeof name==='string'})

async function authFixture(page:Page){
  if(hosted) return
  // Only the external identity provider is simulated. The API verifies the signed JWT over JWKS.
  const user = {id:'playwright',name:'Test User',email:'test@example.invalid',emailVerified:true}
  let signedIn = false
  await page.route('**/api/auth/**',async route=>{
    const url = new URL(route.request().url())
    if(url.pathname.endsWith('/token')){
      if(!signedIn)return route.fulfill({status:401,json:{message:'Sign in'}})
      const data = await page.request.get('http://127.0.0.1:8107/test-identity')
      return route.fulfill({json:await data.json()})
    }
    if(url.pathname.endsWith('/sign-in/email')){
      signedIn=true
      return route.fulfill({json:{user,token:'test-session'}})
    }
    if(url.pathname.endsWith('/sign-out')){
      signedIn=false
      return route.fulfill({json:{success:true}})
    }
    if(url.pathname.endsWith('/get-session'))
      return route.fulfill({contentType:'application/json',body:JSON.stringify(signedIn?{user,session:{id:'fixture',userId:user.id}}:null)})
    return route.fulfill({status:404,json:{message:'Unknown identity route'}})
  })
}

async function demo(page:Page,url='/'){
  await authFixture(page)
  // The button checks readiness without waiting for unrelated images to finish loading.
  await page.goto(url,{waitUntil:'domcontentloaded'})
  await button(page,'Try a demo order').click()
  await expect(button(page,'Exit demo')).toBeVisible()
}
async function send(page:Page,text:string){
  await page.getByLabel('Message Genie').fill(text)
  await button(page,'Send').click()
}
async function cart(page:Page){
  await send(page,'Add a masala dosa below Rs 400')
  await expect(button(page,/^Yes, confirm/)).toBeVisible()
}

test('sign in, verified profile exchange, persistence and sign out',async({page})=>{
  await authFixture(page)
  await page.goto('/',{waitUntil:'domcontentloaded'})
  const email = hosted ? `twiggy-check-${randomUUID()}@example.invalid` : 'test@example.invalid'
  const password = hosted ? randomUUID() : 'fixture-password'
  const login = async()=>{
    await page.getByPlaceholder('you@example.com').fill(email)
    await page.getByPlaceholder('Enter your password').fill(password)
    await button(page,'Sign in').click()
  }
  if(hosted){
    await button(page,'Create account').click()
    await page.getByLabel('Full name').fill('Twiggy Release Test')
    await page.getByPlaceholder('you@example.com').fill(email)
    await page.getByPlaceholder('At least 8 characters').fill(password)
    await button(page,'Create account').click()
  }else await login()
  await page.getByLabel('Address',{exact:true}).fill('Test delivery address')
  await page.getByLabel('Default budget',{exact:false}).fill('750')
  await button(page,'Start ordering').click()
  await expect(button(page,/Budget ₹750/)).toBeVisible()
  await page.reload()
  await expect(button(page,/Budget ₹750/)).toBeVisible()
  await expect(button(page,/^Add /).first()).toBeVisible()
  await button(page,'Sign out').click()
  await expect(button(page,'Sign in')).toBeVisible()
  if(hosted){
    await login()
    await expect(button(page,/Budget ₹750/)).toBeVisible()
    await button(page,'Sign out').click()
    await expect(button(page,'Sign in')).toBeVisible()
  }
})

test('mobile reload drops stale approvals, explicit checkout streams status and cancels',async({page})=>{
  await page.setViewportSize({width:375,height:812})
  await demo(page)
  await cart(page)
  await page.reload()
  await expect(page.getByText(/Your cart is saved/)).toBeVisible()
  await expect(button(page,/Budget ₹399/)).toBeVisible()
  await expect(button(page,/^Yes, confirm/)).toHaveCount(0)
  await send(page,'yes')
  await expect(page.getByText(/review a fresh cart preview/)).toBeVisible()
  await button(page,'Review cart').click()
  const events = page.waitForResponse(r=>r.url().endsWith('/events') && r.status()===200)
  await button(page,/^Yes, confirm/).click()
  await expect(page.getByRole('heading',{name:'Order placed'})).toBeVisible()
  expect((await events).headers()['content-type']).toContain('text/event-stream')
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy()
  page.once('dialog',d=>d.accept())
  await button(page,'Cancel order').click()
  await expect(page.getByRole('heading',{name:'Order cancelled'})).toBeVisible()
  await button(page,'Exit demo').click()
  await expect(button(page,'Try a demo order')).toBeVisible()
})

test('two separate users share a cart, only the host can review and order',async({page,browser})=>{
  await demo(page)
  await send(page,'set budget 1500')
  await button(page,'Use ₹1500 this time').click()
  await expect(button(page,/Budget ₹1500/)).toBeVisible()
  await cart(page)
  await expect(button(page,/Budget ₹399/)).toBeVisible()
  await button(page,'Create group link').click()
  await expect(page.getByText(/No more dishes fit/)).toBeVisible()
  await send(page,'set budget 1500')
  await button(page,'Use ₹1500 this time').click()
  await expect(button(page,/Budget ₹1500/)).toBeVisible()
  await button(page,'Create group link').click()
  const invite=await page.getByLabel('Invitation link').inputValue({timeout:15000})
  const guest=await browser.newPage()
  try{
    await demo(guest,invite)
    await expect(guest.getByText(/host reviews and places/)).toBeVisible()
    await button(guest,/^Add /).first().click()
    await expect(guest.getByText(/to the group cart/)).toBeVisible()
    await expect(button(guest,'Review cart')).toHaveCount(0)
    await expect(page.getByText(/Cart updated/)).toBeVisible()
    await expect(button(page,/^Yes, confirm/)).toHaveCount(0)
    await button(page,'Close invitations').click()
    await expect(page.getByText(/Invitations closed/)).toBeVisible()
    await button(guest,'Refresh menu').click()
    await expect(guest.getByRole('alert').filter({hasText:'invitation has closed'})).toBeVisible()
    await button(guest,'Exit demo').click()
    await expect(button(guest,'Try a demo order')).toBeVisible()
    await button(page,'Exit demo').click()
    await expect(button(page,'Try a demo order')).toBeVisible()
  }finally{await guest.close()}
})
