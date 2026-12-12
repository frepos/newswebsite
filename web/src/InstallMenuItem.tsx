import {useEffect,useId,useRef} from 'react';
import {Icon} from './sdk';
import {useInstallAction} from './sdk/pwa-install';

export default function InstallMenuItem() {
  const id = useId();
  const helpPanel = useRef<HTMLDivElement>(null);
  const {install,help,busy,instructions} = useInstallAction();
  useEffect(()=>{
    if(help)helpPanel.current?.scrollIntoView({block:'nearest'});
  },[help]);
  return <section className="nr-install-item">
    <button type="button" className="nr-menu-destination" aria-expanded={help} aria-controls={id} disabled={busy} onClick={install}>
      <Icon name="install"/>نصب روی دستگاه
    </button>
    <div id={id} ref={helpPanel} hidden={!help} className="nr-install-help">
      <p>{instructions}</p>
      {!isSecureContext&&<p>نصب برنامه به نشانی HTTPS یا localhost نیاز دارد.</p>}
    </div>
  </section>;
}
