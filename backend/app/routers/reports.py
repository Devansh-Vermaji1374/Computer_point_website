import csv
from datetime import date
from io import StringIO
from fastapi import APIRouter, Response
from sqlalchemy import select
from ..deps import Db, FinanceUser
from ..models import Category, Transaction

router=APIRouter(prefix='/reports',tags=['reports'])

@router.get('/transactions.csv')
def transactions_csv(db:Db,_user:FinanceUser,from_date:date|None=None,to_date:date|None=None):
    query=select(Transaction).order_by(Transaction.occurred_on,Transaction.id)
    if from_date:query=query.where(Transaction.occurred_on>=from_date)
    if to_date:query=query.where(Transaction.occurred_on<=to_date)
    output=StringIO(newline='');writer=csv.writer(output)
    writer.writerow(['Transaction ID','Date','Type','Description','Category','Amount (INR)','Status','Payment method','Cash effective'])
    for item in db.scalars(query):
        category=db.get(Category,item.category_id) if item.category_id else None
        writer.writerow([item.id,item.occurred_on,item.kind,item.description,category.name if category else '',str(item.amount),item.status,item.payment_method or '',item.cash_effective])
    return Response(output.getvalue(),media_type='text/csv',headers={'Content-Disposition':'attachment; filename="computer-point-transactions.csv"'})
