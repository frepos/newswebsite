import {useEffect, useRef, type ReactNode} from 'react';
import {Icon} from './sdk';

export default function ReaderDialog({title,headerAction,className,onClose,children}:{
  title:string; headerAction?:ReactNode; className?:string; onClose:()=>void; children:ReactNode;
}){
  const ref=useRef<HTMLDialogElement>(null);
  useEffect(()=>{
    const dialog=ref.current!;
    const trigger=document.activeElement;
    dialog.showModal();
    return ()=>{
      dialog.close();
      if(trigger instanceof HTMLElement&&trigger.isConnected)trigger.focus({preventScroll:true});
    };
  },[]);
  return <dialog ref={ref} className={'nr-dialog '+(className??'')} aria-label={title} dir="rtl"
    onCancel={e=>{e.preventDefault();onClose();}}
    onClick={e=>{
      if(e.target!==e.currentTarget)return;
      const {left,right,top,bottom}=e.currentTarget.getBoundingClientRect();
      if(e.clientX<left||e.clientX>right||e.clientY<top||e.clientY>bottom)onClose();
    }}>
    <header><h2>{title}</h2>{headerAction}<button className="icon-btn" aria-label="بستن" onClick={onClose}><Icon name="close"/></button></header>
    <div className="nr-dialog-body">{children}</div>
  </dialog>;
}
