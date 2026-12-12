import {useId, useLayoutEffect, useRef, useState, type KeyboardEvent} from 'react';
import {Icon} from './sdk';
import {FIRST_DAY, LAST_DAY, calendarParts, dateLabel, firstOfMonth, isoDay, parseDay, tehranDay, type Calendar} from './calendar';

type Endpoint = 'from' | 'to';
type Props = {
  calendar: Calendar;
  onCalendar: (calendar: Calendar) => void;
  from: string;
  to: string;
  onDate: (endpoint: Endpoint, value: string) => void;
};
const labels = {from: 'از', to: 'تا'};
const months = {
  persian: ['فروردین','اردیبهشت','خرداد','تیر','مرداد','شهریور','مهر','آبان','آذر','دی','بهمن','اسفند'],
  gregory: ['ژانویه','فوریه','مارس','آوریل','مه','ژوئن','ژوئیه','اوت','سپتامبر','اکتبر','نوامبر','دسامبر'],
};
const weekdays = ['یکشنبه','دوشنبه','سه‌شنبه','چهارشنبه','پنجشنبه','جمعه','شنبه'];
const digits = new Intl.NumberFormat('fa-IR', {useGrouping: false});
const clampDay = (day: number) => Math.min(LAST_DAY, Math.max(FIRST_DAY, day));
function latinDigits(value: string) {
  return value.trim().replace(/[۰-۹]/g, digit => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit)))
    .replace(/[٠-٩]/g, digit => String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit)));
}

export default function DateRange({calendar,onCalendar,from,to,onDate}:Props) {
  const [endpoint,setEndpoint] = useState<Endpoint>();
  const [cursor,setCursor] = useState(FIRST_DAY);
  const pickerId = useId();
  const trigger = useRef<HTMLButtonElement>();
  const dayButton = useRef<HTMLButtonElement>(null);
  const focusDay = useRef(false);
  const values = {from,to};
  const {year,month,day} = calendarParts(cursor, calendar);
  const first = cursor - day + 1;
  const next = first + 33 - calendarParts(first + 32, calendar).day;
  const weekStart = calendar === 'persian' ? 6 : 0;
  const offset = ((first + 4 - weekStart) % 7 + 7) % 7;
  const selectedDay = endpoint ? parseDay(values[endpoint]) : undefined;
  const minimumDay = endpoint === 'from' ? FIRST_DAY + 1 : FIRST_DAY;
  const displayNumber = (n: number) => calendar === 'persian' ? digits.format(n) : String(n);

  useLayoutEffect(() => {
    if (endpoint && focusDay.current) {
      dayButton.current?.focus({preventScroll: true});
      focusDay.current = false;
    }
  }, [endpoint,cursor,calendar]);

  function close() {
    setEndpoint(undefined);
    trigger.current?.focus({preventScroll: true});
  }

  function open(field: Endpoint, button: HTMLButtonElement) {
    if (endpoint === field) {
      close();
      return;
    }
    const today = parseDay(tehranDay(String(Date.now() / 1000))) ?? FIRST_DAY;
    const other = field === 'from' ? to : from;
    trigger.current = button;
    focusDay.current = true;
    setCursor(Math.max(field === 'from' ? FIRST_DAY + 1 : FIRST_DAY, parseDay(values[field]) ?? parseDay(other) ?? today));
    setEndpoint(field);
  }

  function move(day: number, focus = false) {
    const nextDay = Math.max(minimumDay, clampDay(day));
    if (nextDay === cursor) return;
    focusDay.current = focus;
    setCursor(nextDay);
  }

  function moveYear(input: HTMLInputElement, focus = false) {
    const value = latinDigits(input.value);
    const target = Number(value);
    const lower = calendarParts(FIRST_DAY, calendar).year;
    const upper = calendarParts(LAST_DAY, calendar).year;
    input.value = displayNumber(year);
    if (/^\d{4}$/.test(value) && target >= lower && target <= upper && target !== year) {
      move(firstOfMonth(target, month, calendar), focus);
    } else if (focus) {
      dayButton.current?.focus();
    }
  }

  function onDayKey(event: KeyboardEvent<HTMLButtonElement>) {
    const delta: Record<string,number> = {ArrowLeft: 1, ArrowRight: -1, ArrowUp: -7, ArrowDown: 7};
    if (!Object.hasOwn(delta, event.key)) return;
    event.preventDefault();
    move(cursor + delta[event.key], true);
  }

  return <>
    <div className="nr-date-heading">
      <h3>تاریخ‌ها</h3>
      <div className="nr-calendar-toggle" role="group" aria-label="نوع تقویم">
        <button type="button" aria-pressed={calendar==='persian'} onClick={()=>onCalendar('persian')}>شمسی</button>
        <button type="button" aria-pressed={calendar==='gregory'} onClick={()=>onCalendar('gregory')}>میلادی</button>
      </div>
    </div>
    <p className="muted">پیش‌فرض: ۴۸ ساعت گذشته · روزها به وقت تهران</p>
    <div className="nr-dates">
      {(['from','to'] as const).map(field => {
        const selected = parseDay(values[field]);
        const caption = selected === undefined ? 'انتخاب تاریخ' : dateLabel(selected, calendar);
        return <button type="button" key={field} className="nr-date-field"
          aria-label={labels[field]+'، '+caption} aria-expanded={endpoint===field}
          aria-controls={endpoint===field ? pickerId : undefined} onClick={e=>open(field,e.currentTarget)}>
          <span>{labels[field]}</span><strong>{caption}</strong>
        </button>;
      })}
    </div>
    {endpoint && <div id={pickerId} className="nr-calendar" role="group" aria-label={endpoint==='from'?'تقویم آغاز':'تقویم پایان'}
      onKeyDown={e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close();}}}>
      <div className="nr-calendar-nav">
        <button type="button" aria-label="ماه قبل" disabled={first<=minimumDay} onClick={()=>move(first-1)}><Icon name="back" size={18}/></button>
        <select aria-label="ماه" value={month} onChange={e=>move(firstOfMonth(year, Number(e.target.value), calendar))}>
          {months[calendar].map((name,index)=><option key={name} value={index+1}>{name}</option>)}
        </select>
        <input key={calendar+year} type="text" inputMode="numeric" maxLength={4} aria-label="سال" dir="ltr"
          defaultValue={displayNumber(year)} onBlur={e=>moveYear(e.currentTarget)}
          onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();moveYear(e.currentTarget,true);}}}/>
        <button type="button" aria-label="ماه بعد" disabled={next>LAST_DAY} onClick={()=>move(next)}><Icon name="back" size={18}/></button>
      </div>
      <div className="nr-calendar-days">
        {Array.from({length:7},(_,i)=><span key={i} className="nr-calendar-weekday">{weekdays[(weekStart+i)%7]}</span>)}
        {Array.from({length:offset},(_,i)=><span key={'blank'+i}/>)}
        {Array.from({length:next-first},(_,i)=>{
          const date = first+i;
          return <button type="button" key={date} ref={date===cursor?dayButton:null} tabIndex={date===cursor?0:-1}
            aria-label={dateLabel(date,calendar)} aria-pressed={date===selectedDay} disabled={date<minimumDay||date>LAST_DAY}
            onFocus={()=>setCursor(date)} onKeyDown={onDayKey} onClick={()=>{onDate(endpoint,isoDay(date));close();}}>{displayNumber(i+1)}</button>;
        })}
      </div>
      {values[endpoint] && <button type="button" className="link" onClick={()=>{onDate(endpoint,'');close();}}>پاک کردن تاریخ</button>}
    </div>}
  </>;
}
