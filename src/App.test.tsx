import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import { signIn } from './api';

afterEach(()=>{cleanup();sessionStorage.clear();vi.unstubAllGlobals()});

describe('tab-specific sign-in',()=>{
  it('stores authentication in this tab session instead of shared local storage',async()=>{
    vi.stubGlobal('fetch',vi.fn(()=>Promise.resolve(new Response(JSON.stringify({access_token:'admin-tab-token',user:{id:2,email:'admin@123',full_name:'Admin',role:'super_admin'}}),{status:200,headers:{'Content-Type':'application/json'}}))));
    await signIn('admin@123','123');
    expect(sessionStorage.getItem('cpi_access_token')).toBe('admin-tab-token');
    expect(sessionStorage.getItem('cpi_user')).toContain('super_admin');
    expect(localStorage.getItem('cpi_access_token')).toBeNull();
    expect(localStorage.getItem('cpi_user')).toBeNull();
  });
});

function useAdminSession(){
  sessionStorage.setItem('cpi_access_token','test-token');
  sessionStorage.setItem('cpi_user',JSON.stringify({id:1,email:'admin@example.com',full_name:'Admin',role:'super_admin'}));
  vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL)=>{
    const url=String(input);
    if(url.includes('/auth/me'))return Promise.resolve(new Response(JSON.stringify({id:1,email:'admin@example.com',full_name:'Admin',role:'super_admin'}),{status:200,headers:{'Content-Type':'application/json'}}));
    if(url.includes('/notifications'))return Promise.resolve(new Response('[]',{status:200,headers:{'Content-Type':'application/json'}}));
    if(url.includes('/dashboard/financial'))return Promise.resolve(new Response(JSON.stringify({from_date:'2026-01-01',to_date:'2026-01-07',revenue_accrual:'0',expenses_accrual:'0',gross_profit:'0',net_profit_before_tax:'0',cash_inflows:'0',cash_outflows:'0',net_cash_flow:'0',outstanding_collections:'0',transaction_count:0,source:'persisted_records'}),{status:200,headers:{'Content-Type':'application/json'}}));
    if(url.includes('/transactions'))return Promise.resolve(new Response('[]',{status:200,headers:{'Content-Type':'application/json'}}));
    return Promise.resolve(new Response('[]',{status:200,headers:{'Content-Type':'application/json'}}));
  }));
}

describe('Computer Point Intelligence dashboard',()=>{
  it('renders the dashboard with clear demonstration-data labeling',async()=>{
    useAdminSession();
    const {container}=render(<App/>);
    expect(screen.getByText('Good afternoon, Sir')).toBeInTheDocument();
    expect(screen.getByText('SAMPLE SERIES')).toBeInTheDocument();
    expect(screen.getByText('Financial performance')).toBeInTheDocument();
  });
  it('changes the selected dashboard period',async()=>{
    useAdminSession();
    const {container}=render(<App/>);
    fireEvent.click(screen.getByRole('button',{name:/Last 7 days/}));
    fireEvent.click(screen.getByRole('button',{name:'This month'}));
    expect(container.querySelector('.period-button')?.textContent).toContain('This month');
  });
  it('requires authentication when no session exists',async()=>{
    render(<App/>);
    expect(screen.getByRole('heading',{name:'Sign in to your business'})).toBeInTheDocument();
    expect(screen.queryByRole('button',{name:'Expenses'})).not.toBeInTheDocument();
  });
  it('keeps customer sessions inside the customer portal',async()=>{
    sessionStorage.setItem('cpi_access_token','test-token');
    sessionStorage.setItem('cpi_user',JSON.stringify({id:7,email:'customer@example.com',full_name:'Casey Customer',role:'customer'}));
    vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL)=>String(input).includes('/auth/me')?Promise.resolve(new Response(JSON.stringify({id:7,email:'customer@example.com',full_name:'Casey Customer',role:'customer'}),{status:200,headers:{'Content-Type':'application/json'}})):Promise.resolve(new Response('[]',{status:200,headers:{'Content-Type':'application/json'}}))));
    render(<App/>);
    expect(await screen.findByText('My service requests',{selector:'h2'})).toBeInTheDocument();
    expect(screen.queryByText('Financial performance')).not.toBeInTheDocument();
    expect(screen.queryByRole('button',{name:'Expenses'})).not.toBeInTheDocument();
    expect(screen.getByText('No service requests yet')).toBeInTheDocument();
    expect(screen.getByText('Messages with the admin team')).toBeInTheDocument();
    expect(screen.getByRole('button',{name:'Send message'})).toBeDisabled();
    expect(screen.getByRole('button',{name:'Repair timeline'})).toBeInTheDocument();
    expect(screen.queryByRole('button',{name:'My Requests'})).not.toBeInTheDocument();
  });
  it('keeps worker sessions in their assigned request workspace',async()=>{
    sessionStorage.setItem('cpi_access_token','worker-token');
    sessionStorage.setItem('cpi_user',JSON.stringify({id:8,email:'work@example.com',full_name:'Worker',role:'employee'}));
    vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL)=>{
      const url=String(input);
      if(url.includes('/auth/me'))return Promise.resolve(new Response(JSON.stringify({id:8,email:'work@example.com',full_name:'Worker',role:'employee'}),{status:200,headers:{'Content-Type':'application/json'}}));
      if(url.includes('/orders/assigned-to-me'))return Promise.resolve(new Response(JSON.stringify([{id:41,order_number:'CP-REPAIR-41',service_type:'repair',status:'received',description:'Laptop will not start',customer_id:null,total_amount:'8500',due_date:null,created_at:'2026-12-09T10:00:00Z',events:[]}]),{status:200,headers:{'Content-Type':'application/json'}}));
      return Promise.resolve(new Response('[]',{status:200,headers:{'Content-Type':'application/json'}}));
    }));
    render(<App/>);
    expect(await screen.findByText('My work',{selector:'h2'})).toBeInTheDocument();
    expect(screen.getByText('My assigned work',{selector:'h3'})).toBeInTheDocument();
    expect(await screen.findByText('CP-REPAIR-41')).toBeInTheDocument();
    expect(screen.getByRole('button',{name:'Accept assignment'})).toBeInTheDocument();
    expect(screen.getByRole('button',{name:'My Requests'})).toBeInTheDocument();
    expect(screen.queryByRole('button',{name:'Expenses'})).not.toBeInTheDocument();
    expect(screen.queryByRole('button',{name:'Team'})).not.toBeInTheDocument();
  });
  it('offers repair completion while a worker is diagnosing',async()=>{
    sessionStorage.setItem('cpi_access_token','worker-token');
    sessionStorage.setItem('cpi_user',JSON.stringify({id:8,email:'work@example.com',full_name:'Worker',role:'employee'}));
    vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL)=>{
      const url=String(input);
      if(url.includes('/auth/me'))return Promise.resolve(new Response(JSON.stringify({id:8,email:'work@example.com',full_name:'Worker',role:'employee'}),{status:200,headers:{'Content-Type':'application/json'}}));
      if(url.includes('/orders/assigned-to-me'))return Promise.resolve(new Response(JSON.stringify([{id:42,order_number:'CP-REPAIR-DIAG',service_type:'repair',status:'diagnosing',description:'Repair is already fixed',customer_id:5,customer_name:'Bharat',total_amount:'1000',due_date:null,created_at:'2026-12-15T10:00:00Z',events:[]}]),{status:200,headers:{'Content-Type':'application/json'}}));
      return Promise.resolve(new Response('[]',{status:200,headers:{'Content-Type':'application/json'}}));
    }));
    render(<App/>);
    const select=await screen.findByLabelText('Next status for CP-REPAIR-DIAG');
    expect(select.querySelector('option[value="repair_completed"]')).toBeInTheDocument();
  });
  it('gives managers operational navigation without financial or system settings access',async()=>{
    sessionStorage.setItem('cpi_access_token','manager-token');
    sessionStorage.setItem('cpi_user',JSON.stringify({id:3,email:'manager@example.com',full_name:'Manager',role:'manager'}));
    vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL)=>{
      const url=String(input);
      if(url.includes('/auth/me'))return Promise.resolve(new Response(JSON.stringify({id:3,email:'manager@example.com',full_name:'Manager',role:'manager'}),{status:200,headers:{'Content-Type':'application/json'}}));
      return Promise.resolve(new Response('[]',{status:200,headers:{'Content-Type':'application/json'}}));
    }));
    render(<App/>);
    expect(await screen.findByText('Manager',{selector:'.profile-copy span'})).toBeInTheDocument();
    expect(screen.getByRole('button',{name:'Requests'})).toBeInTheDocument();
    expect(screen.getByRole('button',{name:/^Repairs/})).toBeInTheDocument();
    expect(screen.getByRole('button',{name:'Customers'})).toBeInTheDocument();
    expect(screen.getByRole('button',{name:'Team'})).toBeInTheDocument();
    expect(screen.queryByRole('button',{name:'Expenses'})).not.toBeInTheDocument();
    expect(screen.queryByRole('button',{name:'Settings'})).not.toBeInTheDocument();
  });
});

