import { watch, nextTick, onBeforeUnmount } from 'vue'

export function useDialogFocus(open, close, selector = '.drawer[role="dialog"]') {
  let dialog, previous, listening=false
  const focusable = () => [...dialog.querySelectorAll('button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex="0"]')].filter(el => el.getClientRects().length)
  function keydown(event) {
    if(event.key === 'Escape') {event.preventDefault();event.stopPropagation();close();return}
    if(event.key !== 'Tab' || !dialog) return
    const elements=focusable(), first=elements[0], last=elements.at(-1)
    if(!first){event.preventDefault();dialog.focus();return}
    if(event.shiftKey && (document.activeElement===first || document.activeElement===dialog)){event.preventDefault();last.focus()}
    else if(!event.shiftKey && (document.activeElement===last || !dialog.contains(document.activeElement))){event.preventDefault();first.focus()}
  }
  function cleanup(){if(listening){document.removeEventListener('keydown',keydown,true);listening=false;previous?.isConnected&&previous.focus()}dialog=null}
  watch(open, async active => {
    if(!active){cleanup();return}
    previous=document.activeElement
    await nextTick()
    if(!open())return
    dialog=[...document.querySelectorAll(selector)].at(-1)
    if(!dialog)return
    dialog.setAttribute('tabindex','-1');(focusable()[0]||dialog).focus()
    document.addEventListener('keydown',keydown,true);listening=true
  })
  onBeforeUnmount(cleanup)
}
