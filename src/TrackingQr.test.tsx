import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import TrackingQr from './TrackingQr';

vi.mock('qrcode',()=>({default:{toDataURL:vi.fn(async()=> 'data:image/png;base64,qr-image')}}));

describe('repair tracking QR',()=>{
 it('creates a downloadable QR that points to this repair tracking page',async()=>{
  render(<TrackingQr token="unique-repair-token"/>);
  expect(await screen.findByAltText('Scan to track this repair')).toBeInTheDocument();
  expect(screen.getByRole('link',{name:/Open tracking page/})).toHaveAttribute('href',`${window.location.origin}/track/unique-repair-token`);
  expect(screen.getByRole('button',{name:'Download QR'})).toBeEnabled();
 });
});
