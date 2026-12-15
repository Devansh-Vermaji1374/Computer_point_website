from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, or_, select
from ..audit import record_audit
from ..deps import Db, ManagerUser
from ..models import Customer
from ..schemas import CustomerIn, CustomerOut

router=APIRouter(prefix='/customers',tags=['customers'])

@router.get('',response_model=list[CustomerOut])
def list_customers(db:Db,_user:ManagerUser,q:str|None=None,active_only:bool=False,limit:int=Query(100,ge=1,le=500)):
    query=select(Customer).order_by(Customer.name).limit(limit)
    if active_only:query=query.where(Customer.is_active.is_(True))
    if q:
        pattern=f'%{q.strip()}%'
        predicates=[Customer.name.ilike(pattern),Customer.email.ilike(pattern),Customer.phone.ilike(pattern)]
        if q.strip().isdigit():predicates.append(Customer.id==int(q.strip()))
        query=query.where(or_(*predicates))
    return db.scalars(query).all()

@router.post('',response_model=CustomerOut,status_code=201)
def create_customer(payload:CustomerIn,db:Db,user:ManagerUser):
    if payload.email and db.scalar(select(Customer.id).where(func.lower(Customer.email)==payload.email.lower())):
        raise HTTPException(409,'A customer with this email already exists. Search and select that profile.')
    customer=Customer(**payload.model_dump());db.add(customer);db.flush()
    record_audit(db,user,'create','customer',customer.id)
    db.commit();db.refresh(customer);return customer

@router.get('/{customer_id}',response_model=CustomerOut)
def get_customer(customer_id:int,db:Db,_user:ManagerUser):
    customer=db.get(Customer,customer_id)
    if customer is None:raise HTTPException(404,'Customer not found.')
    return customer
