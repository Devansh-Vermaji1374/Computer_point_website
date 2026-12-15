export type SessionUser = { id:number; email:string; full_name:string; role:string };
export type NotificationRecord = { id:number; request_id:number|null; event_type:string; message:string; read_at:string|null; created_at:string };
export type FinancialSummary = { from_date:string; to_date:string; revenue_accrual:string; expenses_accrual:string; gross_profit:string; net_profit_before_tax:string; cash_inflows:string; cash_outflows:string; net_cash_flow:string; outstanding_collections:string; outstanding_payables:string; transaction_count:number; source:'persisted_records' };
export type TransactionRecord = { id:number; kind:string; amount:string; description:string; status:string; occurred_on:string; payment_method:string|null; customer_id:number|null; order_id:number|null };
const configuredBase=(import.meta as any).env?.VITE_API_URL;
const base=configuredBase || '/api/v1';
const TOKEN_KEY='cpi_access_token';
let localDevAuth=false;
export const enableLocalDevAuth=()=>{localDevAuth=true};
export const isLocalDevAuthEnabled=()=>localDevAuth;
// sessionStorage is scoped to a single browser tab. This lets admin, worker,
// and customer accounts stay signed in independently while sharing one API.
export const getToken=()=>sessionStorage.getItem(TOKEN_KEY);
export const getSavedUser=():SessionUser|null=>{try{return JSON.parse(sessionStorage.getItem('cpi_user')||'null')}catch{return null}};
export function clearSession(){sessionStorage.removeItem(TOKEN_KEY);sessionStorage.removeItem('cpi_user')}
export async function api<T>(path:string, options:RequestInit={}, token:string|null=getToken()):Promise<T>{
  const headers=new Headers(options.headers);
  if(options.body&&!(options.body instanceof FormData)&&!headers.has('Content-Type'))headers.set('Content-Type','application/json');
  if(token)headers.set('Authorization',`Bearer ${token}`);
  const response=await fetch(`${base}${path}`,{...options,headers});
  if(!response.ok){let message=`API request failed (${response.status})`;try{const detail=await response.json();if(typeof detail.detail==='string')message=detail.detail;else if(Array.isArray(detail.detail)){message=detail.detail.map((issue:any)=>{const field=Array.isArray(issue.loc)?issue.loc.filter((part:string)=>part!=='body'&&part!=='query').join('.'):'record';return `${field?`${field}: `:''}${issue.msg||'is invalid'}`}).join('; ')||message}}catch{}throw new Error(message)}
  if(response.status===204)return undefined as T;
  return response.json() as Promise<T>;
}
export async function signIn(email:string,password:string){const result=await api<{access_token:string;user:SessionUser}>('/auth/login',{method:'POST',body:JSON.stringify({email,password})},null);sessionStorage.setItem(TOKEN_KEY,result.access_token);sessionStorage.setItem('cpi_user',JSON.stringify(result.user));return result.user}
export async function signUp(email:string,full_name:string,password:string){const result=await api<{access_token:string;user:SessionUser}>('/auth/register',{method:'POST',body:JSON.stringify({email,full_name,password})},null);sessionStorage.setItem(TOKEN_KEY,result.access_token);sessionStorage.setItem('cpi_user',JSON.stringify(result.user));return result.user}
