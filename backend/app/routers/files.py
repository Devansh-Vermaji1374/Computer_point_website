from pathlib import Path
from uuid import uuid4
from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from supabase import create_client
from ..audit import record_audit
from ..config import get_settings
from ..deps import CurrentUser, Db
from ..models import Document, Order

router=APIRouter(prefix='/files',tags=['private file storage'])
BUCKETS={'customer-documents','printing-uploads','repair-images','receipts','business-documents','invoices'}
ALLOWED={'.pdf':{'application/pdf'},'.docx':{'application/vnd.openxmlformats-officedocument.wordprocessingml.document'},'.png':{'image/png'},'.jpg':{'image/jpeg'},'.jpeg':{'image/jpeg'},'.webp':{'image/webp'}}

class SignedUrlOut(BaseModel):
    signed_url:str
    expires_in:int

def storage_client():
    settings=get_settings()
    if not settings.supabase_url or not settings.supabase_storage_key:
        raise HTTPException(503,'Private cloud storage is not configured. Set SUPABASE_URL and SUPABASE_SECRET_KEY on the backend.')
    return create_client(settings.supabase_url,settings.supabase_storage_key)

def _can_access_order(order:Order,user):
    if user.role in {'super_admin','manager'}:return True
    if user.role=='employee':return order.assigned_to_id==user.id
    if user.role=='customer':return user.customer_id is not None and order.customer_id==user.customer_id
    return False

def _can_access_document(document:Document,user,db):
    if user.role in {'super_admin','manager'}:return True
    if user.role=='customer':return user.customer_id is not None and document.customer_id==user.customer_id
    if user.role=='employee' and document.order_id:
        order=db.get(Order,document.order_id)
        return bool(order and order.assigned_to_id==user.id)
    return False

@router.post('/{bucket}',status_code=201)
async def upload_file(bucket:str,db:Db,user:CurrentUser,file:UploadFile=File(...),order_id:int|None=None):
    if bucket not in BUCKETS:raise HTTPException(404,'Unknown private storage bucket.')
    order=db.get(Order,order_id) if order_id is not None else None
    if order_id is not None and order is None:raise HTTPException(404,'Order not found.')
    if user.role not in {'super_admin','manager','employee','customer'}:raise HTTPException(403,'Not authorized to upload documents.')
    if user.role in {'employee','customer'}:
        if order is not None and not _can_access_order(order,user):raise HTTPException(404,'Order not found.')
        if user.role=='employee' and (order is None or bucket not in {'customer-documents','printing-uploads','repair-images'}):
            raise HTTPException(403,'Workers may upload documents only to their assigned order.')
        if user.role=='customer' and bucket!='customer-documents':
            raise HTTPException(403,'Customers may upload only customer documents.')
    settings=get_settings()
    suffix=Path(file.filename or '').suffix.lower()
    if suffix not in ALLOWED or file.content_type not in ALLOWED[suffix]:raise HTTPException(415,'File type is not allowed. Use PDF, DOCX, PNG, JPG, or WEBP.')
    content=await file.read(settings.max_upload_bytes+1)
    if not content:raise HTTPException(422,'The uploaded file is empty.')
    if len(content)>settings.max_upload_bytes:raise HTTPException(413,f'Files must be no larger than {settings.max_upload_bytes//(1024*1024)} MB.')
    owner=user.customer_id if user.role=='customer' else (order.customer_id if order else None)
    safe_name=Path(file.filename or 'upload').name.replace('..','_')
    object_path=f'{owner or "business"}/{order_id or "unlinked"}/{uuid4().hex}-{safe_name}'
    try:
        storage_client().storage.from_(bucket).upload(object_path,content,file_options={'content-type':file.content_type,'upsert':'false'})
    except HTTPException:raise
    except Exception as exc:raise HTTPException(502,'Cloud storage upload failed. Check bucket configuration and connectivity.') from exc
    document=Document(bucket=bucket,object_path=object_path,original_name=safe_name,content_type=file.content_type or 'application/octet-stream',size_bytes=len(content),customer_id=owner,order_id=order_id,uploaded_by_id=user.id)
    db.add(document);db.flush();record_audit(db,user,'upload','document',document.id,{'bucket':bucket,'size_bytes':len(content)})
    db.commit()
    return {'id':document.id,'bucket':bucket,'original_name':safe_name,'content_type':document.content_type,'size_bytes':len(content),'created_at':document.created_at}

@router.get('')
def list_files(db:Db,user:CurrentUser,order_id:int|None=None):
    query=select(Document).order_by(Document.created_at.desc())
    if user.role in {'super_admin','manager'}:
        if order_id is not None:query=query.where(Document.order_id==order_id)
    elif user.role=='customer':
        query=query.where(Document.customer_id==user.customer_id)
        if order_id is not None:query=query.where(Document.order_id==order_id)
    elif user.role=='employee':
        assigned=db.scalars(select(Order.id).where(Order.assigned_to_id==user.id)).all()
        query=query.where(Document.order_id.in_(assigned))
        if order_id is not None:query=query.where(Document.order_id==order_id)
    else:raise HTTPException(403,'Not authorized to list documents.')
    return [{'id':d.id,'bucket':d.bucket,'original_name':d.original_name,'content_type':d.content_type,'size_bytes':d.size_bytes,'customer_id':d.customer_id,'order_id':d.order_id,'created_at':d.created_at} for d in db.scalars(query)]

@router.post('/{document_id}/signed-url',response_model=SignedUrlOut)
def signed_download(document_id:int,db:Db,user:CurrentUser):
    document=db.get(Document,document_id)
    if document is None:raise HTTPException(404,'Document not found.')
    if not _can_access_document(document,user,db):raise HTTPException(404,'Document not found.')
    try:
        result=storage_client().storage.from_(document.bucket).create_signed_url(document.object_path,60)
        url=result.get('signedURL') or result.get('signedUrl')
        if not url:raise ValueError('Supabase did not return a signed URL.')
    except HTTPException:raise
    except Exception as exc:raise HTTPException(502,'Could not create secure download link.') from exc
    record_audit(db,user,'signed_download','document',document.id,{'expires_in':60});db.commit()
    return SignedUrlOut(signed_url=url,expires_in=60)
