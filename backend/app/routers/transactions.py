from datetime import date, timedelta
from decimal import Decimal
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import or_, select
from ..audit import record_audit
from ..deps import Db, FinanceUser
from ..models import Category, SupplierInvoice, Transaction
from ..schemas import DashboardOut, TransactionIn, TransactionOut

router = APIRouter(tags=['financial records'])

@router.get('/transactions', response_model=list[TransactionOut])
def list_transactions(db: Db, _user: FinanceUser, from_date: date | None = None, to_date: date | None = None, kind: str | None = None, q: str | None = None, limit: int = Query(100, ge=1, le=500)):
    query = select(Transaction).order_by(Transaction.occurred_on.desc(), Transaction.id.desc()).limit(limit)
    if from_date: query = query.where(Transaction.occurred_on >= from_date)
    if to_date: query = query.where(Transaction.occurred_on <= to_date)
    if kind: query = query.where(Transaction.kind == kind)
    if q and q.strip():
        pattern=f'%{q.strip()}%'
        query=query.where(or_(Transaction.description.ilike(pattern), Transaction.payment_method.ilike(pattern)))
    return db.scalars(query).all()

@router.post('/transactions', response_model=TransactionOut, status_code=201)
def create_transaction(payload: TransactionIn, db: Db, user: FinanceUser):
    if payload.idempotency_key:
        existing = db.scalar(select(Transaction).where(Transaction.idempotency_key == payload.idempotency_key))
        if existing: return existing
    if payload.category_id:
        category = db.get(Category, payload.category_id)
        if category is None or not category.is_active: raise HTTPException(422, 'The selected category is unavailable.')
        expected = 'income' if payload.kind in ('income', 'refund') else 'expense'
        if category.kind != expected: raise HTTPException(422, 'Category type does not match transaction kind.')
    if payload.order_id is not None:
        from ..models import Order
        if db.get(Order, payload.order_id) is None: raise HTTPException(404, 'Order not found.')
    if payload.reversal_of_id:
        original = db.get(Transaction, payload.reversal_of_id)
        if original is None: raise HTTPException(404, 'Original transaction not found.')
        if original.reversal_of_id is not None: raise HTTPException(422, 'A reversal cannot itself be reversed.')
        if db.scalar(select(Transaction.id).where(Transaction.reversal_of_id == original.id)): raise HTTPException(409, 'This transaction has already been reversed.')
        if payload.amount != original.amount: raise HTTPException(422, 'Reversal amount must equal the original transaction amount.')
        if payload.kind != 'reversal': raise HTTPException(422, 'Use transaction kind reversal when referencing an original.')
    tx = Transaction(**payload.model_dump(), created_by_id=user.id)
    db.add(tx); db.flush()
    record_audit(db, user, 'create', 'transaction', tx.id, {'kind':tx.kind,'amount':str(tx.amount),'status':tx.status})
    db.commit(); db.refresh(tx)
    return tx

@router.post('/transactions/{transaction_id}/reverse', response_model=TransactionOut, status_code=201)
def reverse_transaction(transaction_id: int, db: Db, user: FinanceUser):
    original = db.get(Transaction, transaction_id)
    if original is None: raise HTTPException(404, 'Transaction not found.')
    if original.reversal_of_id is not None: raise HTTPException(422, 'A reversal cannot itself be reversed.')
    if db.scalar(select(Transaction.id).where(Transaction.reversal_of_id == original.id)): raise HTTPException(409, 'This transaction has already been reversed.')
    reversal = Transaction(kind='reversal', amount=original.amount, description=f'Reversal: {original.description}', category_id=original.category_id, customer_id=original.customer_id, order_id=original.order_id, payment_method=original.payment_method, status='settled', cash_effective=original.cash_effective, occurred_on=date.today(), reversal_of_id=original.id, created_by_id=user.id)
    db.add(reversal); db.flush()
    record_audit(db, user, 'reverse', 'transaction', original.id, {'reversal_id':reversal.id})
    db.commit(); db.refresh(reversal)
    return reversal

@router.get('/dashboard/financial', response_model=DashboardOut)
def dashboard_financial(db: Db, _user: FinanceUser, from_date: date = Query(default_factory=lambda: date.today()-timedelta(days=6)), to_date: date = Query(default_factory=date.today)):
    if to_date < from_date: raise HTTPException(422, 'to_date must be on or after from_date.')
    records = db.scalars(select(Transaction).where(Transaction.occurred_on >= from_date, Transaction.occurred_on <= to_date, Transaction.status != 'void')).all()
    revenue=Decimal('0');expenses=Decimal('0');direct_costs=Decimal('0');cash_in=Decimal('0');cash_out=Decimal('0')
    for item in records:
        if item.kind=='income': revenue+=item.amount
        elif item.kind=='refund': revenue-=item.amount
        elif item.kind=='expense':
            expenses+=item.amount
            category=db.get(Category,item.category_id) if item.category_id else None
            if category and category.classification=='direct':direct_costs+=item.amount
        elif item.kind=='reversal' and item.reversal_of_id:
            original=db.get(Transaction,item.reversal_of_id)
            if original and original.kind=='income':revenue-=item.amount
            elif original and original.kind=='refund':revenue+=item.amount
            elif original and original.kind=='expense':
                expenses-=item.amount
                category=db.get(Category,original.category_id) if original.category_id else None
                if category and category.classification=='direct':direct_costs-=item.amount
        if item.cash_effective and item.status=='settled':
            if item.kind=='income':cash_in+=item.amount
            elif item.kind in ('expense','refund'):cash_out+=item.amount
            elif item.kind=='reversal' and item.reversal_of_id:
                original=db.get(Transaction,item.reversal_of_id)
                if original and original.cash_effective and original.status=='settled':
                    if original.kind=='income':cash_out+=item.amount
                    elif original.kind in ('expense','refund'):cash_in+=item.amount
    outstanding = sum((t.amount for t in records if t.kind == 'income' and t.status in ('pending','partial')), Decimal('0'))
    payable_rows = db.scalars(select(SupplierInvoice).where(SupplierInvoice.status.in_(['unpaid','partial']))).all()
    outstanding_payables = sum((row.amount - row.amount_paid for row in payable_rows), Decimal('0'))
    gross = revenue-direct_costs
    net = revenue-expenses
    return DashboardOut(from_date=from_date,to_date=to_date,revenue_accrual=revenue,expenses_accrual=expenses,gross_profit=gross,net_profit_before_tax=net,cash_inflows=cash_in,cash_outflows=cash_out,net_cash_flow=cash_in-cash_out,outstanding_collections=outstanding,outstanding_payables=outstanding_payables,transaction_count=len(records))
