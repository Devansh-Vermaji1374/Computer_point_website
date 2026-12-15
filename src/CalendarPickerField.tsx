import { CalendarDays } from 'lucide-react';
import './calendar-picker.css';

type Props={id:string;name:string;label:string;optional?:boolean;required?:boolean};

export default function CalendarPickerField({id,name,label,optional,required}:Props){
 return <div className="calendar-picker-field"><label htmlFor={id}>{label}{optional&&<> <span className="optional">Optional</span></>}</label><div className="calendar-picker-control"><input id={id} name={name} type="date" required={required}/><button type="button" aria-label={`Choose ${label.toLowerCase()} from calendar`} title="Choose from calendar" onClick={event=>{const input=event.currentTarget.parentElement?.querySelector('input[type="date"]') as (HTMLInputElement&{showPicker?:()=>void})|null;try{input?.showPicker?.()}catch{input?.focus()}}}><CalendarDays size={15}/></button></div></div>;
}
