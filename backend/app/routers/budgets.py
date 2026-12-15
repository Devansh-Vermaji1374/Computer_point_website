from datetime import date
from decimal import Decimal
from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from ..audit import record_audit
from ..deps import Db, FinanceUser
from ..models import Budget, Category, Transaction
from ..schemas import BudgetIn, BudgetOut

router=APIRouter(prefix='/budgets',tags=['financial planning'])

@router.get('',response_model=list[BudgetOut])
def list_budgets(db:Db,_user:FinanceUser,from_date:date|None=None,to_date:date|None=None,q:str|None=None):
    today=date.today();result=[]
    query_budgets=select(Budget).order_by(Budget.period_start.desc())
    if from_date:query_budgets=query_budgets.where(Budget.period_end>=from_date)
    if to_date:query_budgets=query_budgets.where(Budget.period_start<=to_date)
    if from_date and to_date and to_date<from_date:raise HTTPException(422,'to_date must be on or after from_date.')
    if q and q.strip():query_budgets=query_budgets.where(Budget.name.ilike(f'%{q.strip()}%'))
    for item in db.scalars(query_budgets).all():
        query=select(Transaction).where(Transaction.kind==item.kind,Transaction.occurred_on>=item.period_start,Transaction.occurred_on<=item.period_end,Transaction.status!='void')
        if item.category_id is not None:query=query.where(Transaction.category_id==item.category_id)
        actual=sum((row.amount for row in db.scalars(query).all()),Decimal('0'))
        duration=max(1,(item.period_end-item.period_start).days+1)
        elapsed=min(duration,max(0,(min(today,item.period_end)-item.period_start).days+1))
        forecast=(actual*Decimal(duration)/Decimal(elapsed)).quantize(Decimal('0.01')) if elapsed else Decimal('0')
        result.append({'id':item.id,'name':item.name,'kind':item.kind,'category_id':item.category_id,'amount':item.amount,
            'period_start':item.period_start,'period_end':item.period_end,'created_at':item.created_at,
            'actual_amount':actual,'remaining_amount':item.amount-actual,'forecast_amount':forecast,
            'forecast_variance':item.amount-forecast})
    return result

@router.post('',response_model=BudgetOut,status_code=201)
def create_budget(payload:BudgetIn,db:Db,user:FinanceUser):
    if payload.category_id is not None:
        category=db.get(Category,payload.category_id)
        if category is None or not category.is_active:raise HTTPException(422,'The selected budget category is unavailable.')
        if category.kind!=payload.kind:raise HTTPException(422,'Budget type must match the selected category type.')
    duplicate=db.scalar(select(Budget.id).where(Budget.period_start==payload.period_start,
        Budget.category_id==payload.category_id,Budget.kind==payload.kind))
    if duplicate is not None:raise HTTPException(409,'A budget for this category and period start already exists.')
    item=Budget(**payload.model_dump());db.add(item);db.flush()
    record_audit(db,user,'create','budget',item.id,{'amount':str(item.amount),'period_start':str(item.period_start)})
    db.commit();db.refresh(item);return item
