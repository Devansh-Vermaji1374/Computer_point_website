import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import userEvent from '@testing-library/user-event';
import ModulePage from './ModulePage';

afterEach(() => { cleanup(); sessionStorage.clear(); vi.unstubAllGlobals(); });

describe('navigation module coverage', () => {
  it('renders a persisted workspace view for every business navigation page', async () => {
    sessionStorage.setItem('cpi_access_token', 'module-test-token');
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response('[]', { status: 200, headers: { 'Content-Type': 'application/json' } }))));
    const pages = [
      'Business intelligence', 'Revenue analytics', 'Expenses', 'Profit & loss', 'Cash flow',
      'Budget & forecast', 'Reports', 'Orders', 'Repairs', 'Inventory',
      'Customers', 'Customer insights', 'Document storage', 'Team', 'Activity log', 'Settings',
    ];
    for (const page of pages) {
      const view = render(<ModulePage page={page} signedIn onSignIn={() => {}} notify={() => {}}/>);
      expect(screen.getByText('PERSISTED WORKSPACE RECORDS')).toBeInTheDocument();
      expect(screen.queryByText('view is unavailable')).not.toBeInTheDocument();
      await waitFor(()=>expect(screen.queryByText('Loading persisted records…')).not.toBeInTheDocument());
      view.unmount();
    }
  });

  it('renders dedicated printing and form-filling workflows', async () => {
    sessionStorage.setItem('cpi_access_token', 'module-test-token');
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response('[]', {status:200,headers:{'Content-Type':'application/json'}}))));
    for (const page of ['Printing','Form filling']) {
      const view=render(<ModulePage page={page} signedIn onSignIn={()=>{}} notify={()=>{}}/>);
      expect(await screen.findByRole('heading',{name:`${page} workflow`})).toBeInTheDocument();
      expect(await screen.findByRole('button',{name:'New job'})).toBeInTheDocument();
      view.unmount();
    }
  });

  it('creates a purchase order with selected supplier and product data', async () => {
    sessionStorage.setItem('cpi_access_token', 'module-test-token');
    const requests: Array<{url:string;init?:RequestInit}> = [];
    vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL,init?:RequestInit)=>{
      const url=String(input);requests.push({url,init});
      const body=url.includes('/suppliers?')?JSON.stringify([{id:4,name:'Test Supplier',email:'vendor@example.test',phone:'555-0100',address:null,is_active:true}]):
        url.includes('/products?')?JSON.stringify([{id:9,name:'Test SSD',sku:'TSSD',quantity:2,purchase_price:'100.00'}]):'[]';
      return Promise.resolve(new Response(body,{status:200,headers:{'Content-Type':'application/json'}}));
    }));
    const user=userEvent.setup();
    render(<ModulePage page="Suppliers" signedIn onSignIn={()=>{}} notify={()=>{}}/>);
    await screen.findByText('Test Supplier');
    await user.click(screen.getByRole('button',{name:/Purchase order/i}));
    await user.selectOptions(screen.getByLabelText('Supplier'),'4');
    await user.selectOptions(screen.getByLabelText('Product'),'9');
    await user.clear(screen.getByLabelText('Unit cost (₹)'));
    await user.type(screen.getByLabelText('Unit cost (₹)'),'100');
    await user.clear(screen.getByLabelText('Tax rate (%)'));
    await user.type(screen.getByLabelText('Tax rate (%)'),'5');
    await user.click(screen.getByRole('button',{name:'Create purchase order'}));
    await waitFor(()=>expect(requests.some(request=>request.url.endsWith('/purchase-orders'))).toBe(true));
    const purchase=requests.find(request=>request.url.endsWith('/purchase-orders'));
    expect(JSON.parse(String(purchase?.init?.body))).toMatchObject({supplier_id:4,tax_rate:'5',items:[{product_id:9,quantity_ordered:1,unit_cost:'100'}]});
  });

  it('requires selecting a CRM customer and sends the selected relationship with an order', async () => {
    sessionStorage.setItem('cpi_access_token', 'module-test-token');
    const requests: Array<{url:string;init?:RequestInit}> = [];
    vi.stubGlobal('fetch', vi.fn((input:RequestInfo|URL, init?:RequestInit) => {
      const url=String(input); requests.push({url,init});
      const data=url.includes('/customers')?JSON.stringify([{id:72,name:'Repair Customer',phone:'555-0200',email:'repair@example.test',is_active:true}]):url.includes('/products')?JSON.stringify([{id:9,name:'Test SSD',sku:'TSSD',quantity:4,selling_price:'100.00'}]):'[]';
      return Promise.resolve(new Response(data,{status:200,headers:{'Content-Type':'application/json'}}));
    }));
    const user=userEvent.setup();
    render(<ModulePage page="Orders" signedIn onSignIn={()=>{}} notify={()=>{}}/>);
    await user.click(screen.getByRole('button',{name:/Add record/i}));
    const customer=await screen.findByRole('combobox',{name:'Customer profile'});
    await user.selectOptions(customer,'72');
    await user.selectOptions(screen.getByLabelText('Service'),'printing');
    await user.type(screen.getByLabelText('Description'),'A4 color printing');
    await user.selectOptions(await screen.findByLabelText('Product'),'9');
    await user.clear(screen.getByLabelText('Qty'));
    await user.type(screen.getByLabelText('Qty'),'2');
    await user.click(screen.getByRole('button',{name:'Save record'}));
    await waitFor(()=>expect(requests.some(request=>request.url.endsWith('/orders'))).toBe(true));
    const orderRequest=requests.find(request=>request.url.endsWith('/orders'));
    expect(JSON.parse(String(orderRequest?.init?.body))).toMatchObject({customer_id:72,service_type:'printing',description:'A4 color printing',items:[{product_id:9,quantity:2,unit_price:'100.00',discount_amount:'0',tax_rate:'0'}]});
  });

  it('creates a priced print job with specifications and an assigned employee', async()=>{
    sessionStorage.setItem('cpi_access_token','service-test-token');
    const requests:Array<{url:string;init?:RequestInit}> = [];
    vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL,init?:RequestInit)=>{
      const url=String(input);requests.push({url,init});
      const data=url.includes('/customers?')?JSON.stringify([{id:12,name:'Print Customer',phone:'555-1000',email:null}]):
        url.includes('/admin/users')?JSON.stringify([{id:18,email:'worker@example.test',full_name:'Print Worker',role:'employee'}]):
        url.includes('/service-pricing')?JSON.stringify([{id:21,service_type:'printing',name:'A4 color',unit_label:'page',unit_price:'5.00',is_active:true}]):'[]';
      return Promise.resolve(new Response(data,{status:200,headers:{'Content-Type':'application/json'}}));
    }));
    const user=userEvent.setup();render(<ModulePage page="Printing" signedIn onSignIn={()=>{}} notify={()=>{}}/>);
    await user.click(await screen.findByRole('button',{name:'New job'}));
    await user.selectOptions(await screen.findByLabelText('Customer'),'12');
    await user.selectOptions(screen.getByLabelText('Assign employee'),'18');
    await user.selectOptions(screen.getByLabelText('Pricing rule'),'21');
    await user.clear(screen.getByLabelText('Page count'));await user.type(screen.getByLabelText('Page count'),'4');
    await user.clear(screen.getByLabelText('Copies'));await user.type(screen.getByLabelText('Copies'),'3');
    await user.selectOptions(screen.getByLabelText('Color mode'),'color');
    await user.selectOptions(screen.getByLabelText('Paper size'),'A4');
    await user.selectOptions(screen.getByLabelText('Binding'),'stapled');
    await user.click(screen.getByRole('button',{name:'Create and assign'}));
    await waitFor(()=>expect(requests.some(request=>request.url.endsWith('/orders')&&request.init?.method==='POST')).toBe(true));
    const body=JSON.parse(String(requests.find(request=>request.url.endsWith('/orders')&&request.init?.method==='POST')?.init?.body));
    expect(body).toMatchObject({service_type:'printing',customer_id:12,assigned_to_id:18,pricing_rule_id:21,service_details:{page_count:4,copies:3,color_mode:'color',paper_size:'A4',binding:'stapled'}});
  });

  it('creates a form-filling service with a required-document checklist', async()=>{
    sessionStorage.setItem('cpi_access_token','service-test-token');
    const requests:Array<{url:string;init?:RequestInit}> = [];
    vi.stubGlobal('fetch',vi.fn((input:RequestInfo|URL,init?:RequestInit)=>{
      const url=String(input);requests.push({url,init});
      const data=url.includes('/customers?')?JSON.stringify([{id:22,name:'Form Customer',phone:null,email:null}]):
        url.includes('/admin/users')?JSON.stringify([{id:28,email:'worker@example.test',full_name:'Form Worker',role:'employee'}]):
        url.includes('/service-pricing')?JSON.stringify([{id:31,service_type:'form_filling',name:'Standard form',unit_label:'application',unit_price:'300.00',is_active:true}]):'[]';
      return Promise.resolve(new Response(data,{status:200,headers:{'Content-Type':'application/json'}}));
    }));
    const user=userEvent.setup();render(<ModulePage page="Form filling" signedIn onSignIn={()=>{}} notify={()=>{}}/>);
    await user.click(await screen.findByRole('button',{name:'New job'}));
    await user.selectOptions(await screen.findByLabelText('Customer'),'22');
    await user.selectOptions(screen.getByLabelText('Assign employee'),'28');
    await user.selectOptions(screen.getByLabelText('Pricing rule'),'31');
    await user.type(screen.getByLabelText('Application type'),'Passport renewal');
    await user.type(screen.getByLabelText('Application details'),'Renew existing adult passport');
    await user.type(screen.getByLabelText(/Required document checklist/),'Photo ID{Enter}Address proof');
    await user.click(screen.getByRole('button',{name:'Create and assign'}));
    await waitFor(()=>expect(requests.some(request=>request.url.endsWith('/orders')&&request.init?.method==='POST')).toBe(true));
    const body=JSON.parse(String(requests.find(request=>request.url.endsWith('/orders')&&request.init?.method==='POST')?.init?.body));
    expect(body).toMatchObject({service_type:'form_filling',customer_id:22,assigned_to_id:28,pricing_rule_id:31,service_details:{application_type:'Passport renewal',required_documents:[{name:'Photo ID',complete:false},{name:'Address proof',complete:false}]}});
  });
});
