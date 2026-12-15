import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import CustomerInsightsPage from './CustomerInsightsPage';

afterEach(()=>{cleanup();sessionStorage.clear();vi.unstubAllGlobals()});

describe('customer communication in staff insights',()=>{
  it('opens a customer conversation and sends a staff reply',async()=>{
    sessionStorage.setItem('cpi_access_token','staff-test-token');
    const requests:Array<{url:string;init?:RequestInit}> = [];
    const first:Record<string,unknown>={id:1,customer_id:8,customer_name:'Bharat',customer_email:'bharat@example.test',sender_user_id:80,sender_name:'Bharat',sender_role:'customer',message:'Any update on my repair?',read_at:null,created_at:'2026-12-10T10:00:00Z'};
    vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL,init?:RequestInit)=>{
      const url=String(input);requests.push({url,init});
      const result=url.includes('customer_id=8')?[{...first,read_at:'2026-12-10T10:05:00Z'}]:url.includes('/customer-messages')?[first]:[];
      return Promise.resolve(new Response(JSON.stringify(result),{status:200,headers:{'Content-Type':'application/json'}}));
    }));
    const notify=vi.fn();
    render(<CustomerInsightsPage signedIn onSignIn={()=>{}} notify={notify}/>);
    await screen.findByText('Bharat');
    fireEvent.click(screen.getByRole('button',{name:/Bharat/}));
    expect(await screen.findByText('Any update on my repair?')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Reply to customer'),{target:{value:'We will update you soon.'}});
    fireEvent.click(screen.getByRole('button',{name:'Send reply'}));
    await waitFor(()=>expect(requests.some(row=>row.url.endsWith('/customer-messages/8')&&row.init?.method==='POST')).toBe(true));
    expect(notify).toHaveBeenCalledWith('Reply sent to the customer.');
  });
});
