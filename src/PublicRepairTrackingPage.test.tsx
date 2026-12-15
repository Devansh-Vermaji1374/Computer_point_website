import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import PublicRepairTrackingPage from './PublicRepairTrackingPage';
import { api } from './api';

vi.mock('./api',()=>({api:vi.fn()}));
const apiMock=vi.mocked(api);

describe('public repair tracking',()=>{
 beforeEach(()=>vi.clearAllMocks());
 it('loads a scan link without authentication and shows customer-safe progress and report',async()=>{
  apiMock.mockResolvedValue({order_number:'CP-TRACK-1',device_name:'Laptop',device_model:'Model X',status:'repair_completed',received_at:'2026-12-15T10:00:00Z',due_date:null,events:[{to_status:'repair_completed',event_type:'status',customer_message:'Your repair is complete.',created_at:'2026-12-15T12:00:00Z'}],completion_report:{diagnosis:'Loose display cable.',parts_used:'One display cable.',test_results:'Display test passed.'},photos:[]} as any);
  render(<PublicRepairTrackingPage token="random-opaque-token"/>);
  expect(await screen.findByText(/CP-TRACK-1/)).toBeInTheDocument();
  expect(screen.getByText('Loose display cable.')).toBeInTheDocument();
  expect(screen.getByText('Your repair is complete.')).toBeInTheDocument();
  expect(apiMock).toHaveBeenCalledWith('/portal/track/random-opaque-token',{},null);
  expect(screen.queryByText(/phone|email|serial number/i)).not.toBeInTheDocument();
 });
 it('shows an unavailable state for an invalid tracking token',async()=>{
  apiMock.mockRejectedValue(new Error('Repair tracking link not found.'));
  render(<PublicRepairTrackingPage token="unknown"/>);
  expect(await screen.findByText('Tracking link unavailable')).toBeInTheDocument();
  expect(screen.getByText('Repair tracking link not found.')).toBeInTheDocument();
 });
});
