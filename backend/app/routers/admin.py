from fastapi import APIRouter, HTTPException
from typing import Literal
from sqlalchemy import select
from ..audit import record_audit
from ..deps import AdminUser, Db, ManagerUser
from ..models import AuditLog, User
from ..schemas import StaffProvisionIn, UserOut
from ..security import hash_password

router=APIRouter(prefix='/admin',tags=['administration'])

@router.get('/users',response_model=list[UserOut])
def list_users(db:Db,user:ManagerUser,role:Literal['super_admin','manager','employee','customer']|None=None):
    query=select(User).order_by(User.created_at.desc())
    if user.role == 'manager':
        query=query.where(User.role=='employee')
    if role:query=query.where(User.role==role)
    return db.scalars(query).all()

@router.post('/users',response_model=UserOut,status_code=201)
def provision_user(payload:StaffProvisionIn,db:Db,user:ManagerUser):
    email=payload.email.lower()
    if db.scalar(select(User.id).where(User.email==email)):raise HTTPException(409,'An account with this email already exists.')
    member=User(email=email,full_name=payload.full_name.strip(),password_hash=hash_password(payload.password),role=payload.role)
    db.add(member);db.flush();record_audit(db,user,'provision','user',member.id,{'role':member.role})
    db.commit();db.refresh(member);return member

@router.get('/audit-logs')
def audit_logs(db:Db,user:ManagerUser,limit:int=100):
    if not 1<=limit<=500:raise HTTPException(422,'Limit must be between 1 and 500.')
    query=select(AuditLog).order_by(AuditLog.created_at.desc())
    if user.role == 'manager':
        query=query.where(AuditLog.entity_type.in_(['customer','order','repair_order','work_request','product','supplier','document','user']))
    return [{'id':item.id,'actor_id':item.actor_id,'action':item.action,'entity_type':item.entity_type,'entity_id':item.entity_id,'detail':item.detail,'created_at':item.created_at} for item in db.scalars(query.limit(limit))]
