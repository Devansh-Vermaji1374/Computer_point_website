import { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { ExternalLink } from 'lucide-react';
import './repair-tracking.css';

export default function TrackingQr({token}:{token:string|null|undefined}){
 const [image,setImage]=useState('');
 const [error,setError]=useState('');
 const url=token?new URL(`/track/${encodeURIComponent(token)}`,window.location.origin).toString():'';
 useEffect(()=>{let active=true;if(!url){setImage('');return}QRCode.toDataURL(url,{width:220,margin:2,errorCorrectionLevel:'M'}).then(value=>{if(active){setImage(value);setError('')}}).catch(()=>{if(active)setError('Could not create the tracking QR code.')});return()=>{active=false}},[url]);
 if(!token)return <span className="tracking-qr-unavailable">Tracking code unavailable</span>;
 return <div className="tracking-qr-content">{error?<span>{error}</span>:image?<img src={image} alt="Scan to track this repair" width={176} height={176}/>:<span>Creating tracking QR…</span>}<div><strong>Scan to track repair</strong><a href={url} target="_blank" rel="noreferrer">Open tracking page <ExternalLink size={12}/></a><button type="button" onClick={()=>{if(!image)return;const link=document.createElement('a');link.href=image;link.download=`${token.slice(0,10)}-repair-tracking.png`;link.click()}} disabled={!image}>Download QR</button></div></div>;
}
