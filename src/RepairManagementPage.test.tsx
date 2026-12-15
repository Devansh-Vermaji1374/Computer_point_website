import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import RepairManagementPage from './RepairManagementPage';

describe('Repair management customer assignment',()=>{
 it('creates a customer and assigns their repair to a worker in one request',async()=>{
  const fetchMock=vi.fn((input:RequestInfo|URL,init?:RequestInit)=>{
   const url=String(input);
   if(url.includes('/orders?service_type=repair'))return Promise.resolve(new Response('[]',{status:200}));
   if(url.includes('/admin/users'))return Promise.resolve(new Response(JSON.stringify([{id:9,email:'worker@example.com',full_name:'Repair Worker',role:'employee'}]),{status:200}));
   if(url.includes('/customers'))return Promise.resolve(new Response('[]',{status:200}));
   if(url.endsWith('/orders')&&init?.method==='POST')return Promise.resolve(new Response(JSON.stringify({id:55}),{status:201}));
   return Promise.resolve(new Response('[]',{status:200}));
  });
  vi.stubGlobal('fetch',fetchMock);
  const notify=vi.fn();render(<RepairManagementPage notify={notify}/>);
  await screen.findByText('No repair jobs yet');
  fireEvent.change(screen.getByLabelText('Detailed repair description'),{target:{value:'Laptop keyboard repair'}});
  fireEvent.change(screen.getByLabelText('Device / product'),{target:{value:'Laptop'}});
  fireEvent.change(screen.getByLabelText('Customer-reported problem'),{target:{value:'Keyboard keys are stuck'}});
  fireEvent.change(screen.getByLabelText('Customer name'),{target:{value:'Asha Patel'}});
  fireEvent.change(screen.getByLabelText('Email Optional'),{target:{value:'asha@example.com'}});
  fireEvent.change(screen.getByLabelText('Phone Optional'),{target:{value:'9876543210'}});
  fireEvent.change(screen.getByLabelText('Assign to worker'),{target:{value:'9'}});
  fireEvent.click(screen.getByRole('button',{name:'Create repair and assign work'}));
  await waitFor(()=>expect(fetchMock).toHaveBeenCalledWith(expect.stringContaining('/orders'),expect.objectContaining({method:'POST',body:expect.any(String)})));
  const createCall=fetchMock.mock.calls.find(([url,init])=>String(url).endsWith('/orders')&&init?.method==='POST');
  const payload=JSON.parse(String(createCall?.[1]?.body));
  expect(payload.customer_details).toEqual({name:'Asha Patel',email:'asha@example.com',phone:'9876543210',address:null});
  expect(payload.assigned_to_id).toBe(9);
  expect(notify).toHaveBeenCalledWith('Repair created with its customer and assigned to the worker.');
 });

 it('searches existing customer records instead of asking for a numeric ID',async()=>{
  vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL)=>{
   const url=String(input);
   if(url.includes('/orders?service_type=repair'))return Promise.resolve(new Response('[]',{status:200}));
   if(url.includes('/admin/users'))return Promise.resolve(new Response('[]',{status:200}));
   if(url.includes('/customers?q='))return Promise.resolve(new Response(JSON.stringify([{id:12,name:'Asha Patel',email:'asha@example.com',phone:'9876543210'}]),{status:200}));
   return Promise.resolve(new Response('[]',{status:200}));
  }));
  render(<RepairManagementPage notify={vi.fn()}/>);
  await screen.findByText('No repair jobs yet');
  fireEvent.click(screen.getByRole('button',{name:'Find existing customer'}));
  fireEvent.change(screen.getByLabelText('Customer'),{target:{value:'Asha'}});
  expect(await screen.findByRole('button',{name:/Asha Patel/})).toBeInTheDocument();
 });

 it('keeps customer fields visible and explains staff permission failures',async()=>{
  vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL)=>{
   const url=String(input);const body=JSON.stringify({detail:'Only administrators and assigned workers can access orders.'});
   if(url.includes('/orders?service_type=repair'))return Promise.resolve(new Response(body,{status:403}));
   if(url.includes('/admin/users'))return Promise.resolve(new Response(JSON.stringify({detail:'You do not have permission.'}),{status:403}));
   if(url.includes('/customers'))return Promise.resolve(new Response(JSON.stringify({detail:'You do not have permission.'}),{status:403}));
   return Promise.resolve(new Response('[]',{status:200}));
  }));
  render(<RepairManagementPage role="super_admin" notify={vi.fn()}/>);
  expect(await screen.findByLabelText('Customer name')).toBeInTheDocument();
  expect(await screen.findByText(/Stop the old API and restart python run_dev.py/)).toBeInTheDocument();
  expect(screen.getByText(/Worker list failed/)).toBeInTheDocument();
 });
});
