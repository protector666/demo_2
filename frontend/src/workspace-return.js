// History entries carry UI position only. Never persist query results or DOM selectors.
let cancel = () => {}
history.scrollRestoration = 'manual'

function controls() {
  return [...document.querySelectorAll('.page-content button,.page-content a,.page-content input,.page-content select')]
}
function key(el) {
  return el.dataset.returnKey || el.getAttribute('aria-label') || el.innerText?.trim()
}
function uniqueControl(label) {
  if (!label || label.length>100) return null
  const matches=controls().filter(el=>key(el)===label)
  return matches.length===1 ? matches[0] : null
}
export function rememberPosition(href) {
  cancel()
  const active=document.activeElement
  const label=controls().includes(active) && key(active)
  const unique=uniqueControl(label)===active
  const position={href,y:window.scrollY,label:unique?label:null,top:unique?active.getBoundingClientRect().top:0}
  history.replaceState({...history.state,position},'',href)
}

export function restorePosition() {
  cancel()
  const entry=history.state?.position
  if (!entry || entry.href!==location.hash) return false
  const events=['pointerdown','wheel','keydown','touchstart']
  let frame,timeout,focused
  const observer=new ResizeObserver(schedule)
  const changes=new MutationObserver(schedule)
  function schedule() {
    cancelAnimationFrame(frame)
    frame=requestAnimationFrame(apply)
  }
  function apply() {
    if (entry.href!==location.hash || document.querySelector('[aria-modal="true"]')) return stop()
    const match=uniqueControl(entry.label)
    const target=match && !match.disabled && match.getClientRects().length ? match : null
    if (focused && focused!==target && focused===document.activeElement) focused.blur()
    if (target && target!==document.activeElement) {
      target.focus({preventScroll:true})
      focused=target
    }
    const y=target ? window.scrollY+target.getBoundingClientRect().top-entry.top : entry.y
    window.scrollTo({top:y,behavior:'instant'})
  }
  function stop() {
    observer.disconnect()
    changes.disconnect()
    clearTimeout(timeout)
    cancelAnimationFrame(frame)
    events.forEach(name=>window.removeEventListener(name,stop,true))
    cancel=()=>{}
  }
  cancel=stop
  events.forEach(name=>window.addEventListener(name,stop,true))
  observer.observe(document.body)
  changes.observe(document.body,{subtree:true,childList:true,characterData:true,
    attributeFilter:['disabled','aria-label','data-return-key','aria-modal']})
  timeout=setTimeout(stop,6000)
  schedule()
  return true
}
