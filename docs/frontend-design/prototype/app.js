const main=document.querySelector('main'),header=document.querySelector('header'),menu=document.querySelector('#menu')
function toggle(open){header.classList.toggle('open',open);menu.setAttribute('aria-expanded',open);menu.textContent=open?'Close':'Menu'}
menu.onclick=()=>toggle(!header.classList.contains('open'))
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&header.classList.contains('open')){toggle(false);menu.focus()}})
header.addEventListener('click',e=>{
 const a=e.target.closest('a')
 if(!a)return
 toggle(false)
 if(a.hash===location.hash){main.focus({preventScroll:true});window.scrollTo(0,0)}
})
const announcer=document.createElement('div')
announcer.setAttribute('role','status')
announcer.className='sr-only'
document.body.append(announcer)
function render(reset=true){
 let [page,id,arm,step]=location.hash.slice(1).split('/')
 let views={home,sandbox,traces,evidence,architecture}
 if(!Object.hasOwn(views,page))page='home'
 toggle(false)
 document.querySelectorAll('nav a').forEach(a=>a.hash==='#'+page?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'))
 main.innerHTML=views[page](id,arm,step)
 document.title='Polaris — '+(page==='home'?'Customer acceptance lab':main.querySelector('h1').innerText)
 if(!reset){
 const get=q=>main.querySelector(q)?.textContent||''
 announcer.textContent=[get('select option:checked'),get('[aria-pressed=true]'),get('.summary h3'),...Array.from(main.querySelectorAll('.outcome small'),n=>n.textContent)].filter(Boolean).join('. ')
 }
 if(reset){window.scrollTo(0,0);main.focus({preventScroll:true})}
}
function change(hash,selector){let y=scrollY;history.pushState(null,'','#'+hash);render(false);window.scrollTo(0,y);main.querySelector(selector)?.focus({preventScroll:true})}
main.addEventListener('click',async e=>{
 let b=e.target.closest('button');if(!b)return
 if(b.dataset.mode)change('home/'+b.dataset.mode,'[data-mode="'+b.dataset.mode+'"]')
 if(b.dataset.hash)change(b.dataset.hash,'[data-hash="'+b.dataset.hash+'"]')
 if(b.dataset.copy){try{await navigator.clipboard.writeText(b.previousElementSibling.textContent);b.textContent='Copied';setTimeout(()=>b.textContent='Copy',1500)}catch{b.textContent='Select text';let s=window.getSelection();s.selectAllChildren(b.previousElementSibling)}}
})
main.addEventListener('change',e=>{if(e.target.tagName==='SELECT')change(e.target.value,'select')})
window.addEventListener('hashchange',()=>render())
render()
