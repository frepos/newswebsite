import {useEffect, useRef, useState, type RefObject} from 'react';

type Gesture={id:number;x:number;y:number;distance:number;claimed:boolean};

export default function usePullRefresh(target:RefObject<HTMLElement>,enabled:boolean,onRefresh:()=>void){
  const [distance,setDistance]=useState(0);
  const gesture=useRef<Gesture>();
  const latest=useRef({enabled,onRefresh});latest.current={enabled,onRefresh};
  useEffect(()=>{if(!enabled){gesture.current=undefined;setDistance(0);}},[enabled]);
  useEffect(()=>{
    const element=target.current;
    if(!element)return;
    function cancel(){gesture.current=undefined;setDistance(0);}
    function start(event:TouchEvent){
      cancel();
      if(!latest.current.enabled||event.touches.length!==1||element!.scrollTop>0||document.querySelector('dialog[open]')||window.getSelection()?.isCollapsed===false)return;
      const touch=event.touches[0];
      gesture.current={id:touch.identifier,x:touch.clientX,y:touch.clientY,distance:0,claimed:false};
    }
    function move(event:TouchEvent){
      const current=gesture.current;
      if(!current)return;
      if(!latest.current.enabled||event.touches.length!==1){cancel();return;}
      const touch=Array.from(event.touches).find(touch=>touch.identifier===current.id);
      if(!touch){cancel();return;}
      const dy=touch.clientY-current.y,dx=Math.abs(touch.clientX-current.x);
      if(!current.claimed){
        if(element!.scrollTop>0||dy< -6||(dx>12&&dx>=dy)){cancel();return;}
        if(dy<=12||dy<=dx*1.25)return;
        current.claimed=true;
      }
      if(!event.cancelable){cancel();return;}
      event.preventDefault();
      current.distance=Math.max(0,dy);setDistance(current.distance);
    }
    function end(event:TouchEvent){
      const current=gesture.current;
      if(current?.claimed&&event.cancelable)event.preventDefault();
      const trigger=current&&current.distance>=80&&event.touches.length===0&&latest.current.enabled&&element!.scrollTop<=0;
      cancel();
      if(trigger)latest.current.onRefresh();
    }
    element.addEventListener('touchstart',start,{passive:true});
    element.addEventListener('touchmove',move,{passive:false});
    element.addEventListener('touchend',end,{passive:false});
    element.addEventListener('touchcancel',cancel);
    return ()=>{
      element.removeEventListener('touchstart',start);
      element.removeEventListener('touchmove',move);
      element.removeEventListener('touchend',end);
      element.removeEventListener('touchcancel',cancel);
    };
  },[target]);
  return distance;
}
