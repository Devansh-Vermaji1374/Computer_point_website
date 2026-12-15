from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, or_, select

from ..audit import record_audit
from ..deps import Db, ManagerUser
from ..models import (
    Category, InventoryMovement, Notification, Product, Supplier, SupplierInvoice,
    SupplierPayment, SupplierPurchaseOrder, SupplierPurchaseOrderItem,
    SupplierReceipt, SupplierReceiptItem, Transaction, User, now_utc,
)
from ..schemas import (
    SupplierIn, SupplierInvoiceIn, SupplierInvoiceOut, SupplierOut,
    SupplierPaymentIn, SupplierPaymentOut, SupplierPurchaseOrderIn,
    SupplierPurchaseOrderOut, SupplierReceiptIn, SupplierUpdateIn,
)

router = APIRouter(tags=['supplier purchasing'])
CENT = Decimal('0.01')


@router.get('/suppliers', response_model=list[SupplierOut])
def list_suppliers(db: Db, _user: ManagerUser, q: str | None = None,
                   active_only: bool = False, limit: int = Query(200, ge=1, le=500)):
    query = select(Supplier).order_by(Supplier.name).limit(limit)
    if active_only:
        query = query.where(Supplier.is_active.is_(True))
    if q and q.strip():
        pattern = f'%{q.strip()}%'
        query = query.where(or_(Supplier.name.ilike(pattern), Supplier.email.ilike(pattern),
                                Supplier.phone.ilike(pattern), Supplier.address.ilike(pattern)))
    return db.scalars(query).all()


@router.post('/suppliers', response_model=SupplierOut, status_code=201)
def create_supplier(payload: SupplierIn, db: Db, user: ManagerUser):
    if payload.email and db.scalar(select(Supplier.id).where(func.lower(Supplier.email) == payload.email.lower())):
        raise HTTPException(409, 'A supplier with this email already exists.')
    supplier = Supplier(**payload.model_dump())
    db.add(supplier)
    db.flush()
    record_audit(db, user, 'create', 'supplier', supplier.id)
    db.commit()
    db.refresh(supplier)
    return supplier


@router.patch('/suppliers/{supplier_id}', response_model=SupplierOut)
def update_supplier(supplier_id: int, payload: SupplierUpdateIn, db: Db, user: ManagerUser):
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(404, 'Supplier not found.')
    values = payload.model_dump(exclude_unset=True)
    if 'email' in values and values['email'] and db.scalar(select(Supplier.id).where(
        func.lower(Supplier.email) == values['email'].lower(), Supplier.id != supplier.id
    )):
        raise HTTPException(409, 'A supplier with this email already exists.')
    if not values:
        return supplier
    for key, value in values.items():
        setattr(supplier, key, value)
    record_audit(db, user, 'update', 'supplier', supplier.id, {'fields': sorted(values)})
    db.commit()
    db.refresh(supplier)
    return supplier


def _purchase_order_data(db: Db, order: SupplierPurchaseOrder) -> dict:
    supplier = db.get(Supplier, order.supplier_id)
    rows = db.execute(select(SupplierPurchaseOrderItem, Product.name, Product.sku)
                      .join(Product, Product.id == SupplierPurchaseOrderItem.product_id)
                      .where(SupplierPurchaseOrderItem.purchase_order_id == order.id)
                      .order_by(SupplierPurchaseOrderItem.id)).all()
    return {
        'id': order.id, 'order_number': order.order_number, 'supplier_id': order.supplier_id,
        'supplier_name': supplier.name if supplier else '', 'status': order.status,
        'subtotal': order.subtotal, 'tax_rate': order.tax_rate, 'tax_amount': order.tax_amount,
        'total_amount': order.total_amount, 'notes': order.notes, 'expected_on': order.expected_on,
        'created_at': order.created_at, 'approved_by_id': order.approved_by_id,
        'approved_at': order.approved_at,
        'items': [{'id': item.id, 'product_id': item.product_id, 'product_name': name, 'sku': sku,
                   'quantity_ordered': item.quantity_ordered, 'quantity_received': item.quantity_received,
                   'unit_cost': item.unit_cost} for item, name, sku in rows],
    }


@router.get('/purchase-orders', response_model=list[SupplierPurchaseOrderOut])
def list_purchase_orders(db: Db, _user: ManagerUser, q: str | None = None,
                         status_filter: str | None = None, supplier_id: int | None = None,
                         limit: int = Query(200, ge=1, le=500)):
    query = select(SupplierPurchaseOrder).join(Supplier).order_by(SupplierPurchaseOrder.created_at.desc()).limit(limit)
    if q and q.strip():
        pattern = f'%{q.strip()}%'
        query = query.where(or_(SupplierPurchaseOrder.order_number.ilike(pattern), Supplier.name.ilike(pattern)))
    if status_filter:
        query = query.where(SupplierPurchaseOrder.status == status_filter)
    if supplier_id:
        query = query.where(SupplierPurchaseOrder.supplier_id == supplier_id)
    return [_purchase_order_data(db, row) for row in db.scalars(query).all()]


@router.post('/purchase-orders', response_model=SupplierPurchaseOrderOut, status_code=201)
def create_purchase_order(payload: SupplierPurchaseOrderIn, db: Db, user: ManagerUser):
    existing = db.scalar(select(SupplierPurchaseOrder).where(
        SupplierPurchaseOrder.idempotency_key == payload.idempotency_key))
    if existing:
        saved_items = db.scalars(select(SupplierPurchaseOrderItem).where(
            SupplierPurchaseOrderItem.purchase_order_id == existing.id)).all()
        submitted = {row.product_id: (row.quantity_ordered, row.unit_cost) for row in payload.items}
        saved = {row.product_id: (row.quantity_ordered, row.unit_cost) for row in saved_items}
        if existing.supplier_id != payload.supplier_id or existing.tax_rate != payload.tax_rate or submitted != saved:
            raise HTTPException(409, 'This purchase order key was already used for different details.')
        return _purchase_order_data(db, existing)
    supplier = db.get(Supplier, payload.supplier_id)
    if supplier is None or not supplier.is_active:
        raise HTTPException(404, 'Active supplier not found.')
    products: dict[int, Product] = {}
    for line in payload.items:
        product = db.get(Product, line.product_id)
        if product is None or not product.is_active:
            raise HTTPException(404, f'Active product {line.product_id} was not found.')
        products[line.product_id] = product
    subtotal = sum((line.unit_cost * line.quantity_ordered for line in payload.items), Decimal('0')).quantize(CENT)
    tax_amount = (subtotal * payload.tax_rate / Decimal('100')).quantize(CENT, rounding=ROUND_HALF_UP)
    order = SupplierPurchaseOrder(
        order_number=f'PO-{uuid4().hex[:10].upper()}', idempotency_key=payload.idempotency_key,
        supplier_id=supplier.id, status='pending_approval', subtotal=subtotal, tax_rate=payload.tax_rate,
        tax_amount=tax_amount, total_amount=subtotal + tax_amount, notes=payload.notes.strip(),
        expected_on=payload.expected_on, created_by_id=user.id,
    )
    db.add(order)
    db.flush()
    db.add_all([SupplierPurchaseOrderItem(purchase_order_id=order.id, product_id=line.product_id,
                quantity_ordered=line.quantity_ordered, unit_cost=line.unit_cost)
                for line in payload.items])
    record_audit(db, user, 'create', 'supplier_purchase_order', order.id,
                 {'order_number': order.order_number, 'total': str(order.total_amount)})
    db.commit()
    db.refresh(order)
    return _purchase_order_data(db, order)


@router.post('/purchase-orders/{order_id}/approve')
def approve_purchase_order(order_id: int, db: Db, user: ManagerUser):
    order = db.scalar(select(SupplierPurchaseOrder).where(
        SupplierPurchaseOrder.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(404, 'Purchase order not found.')
    if order.status in {'ordered', 'partially_received', 'received'}:
        return {'id': order.id, 'status': order.status, 'approved_by_id': order.approved_by_id,
                'approved_at': order.approved_at, 'replayed': True}
    if order.status != 'pending_approval':
        raise HTTPException(409, 'Only a purchase order awaiting approval can be approved.')
    order.status = 'ordered'; order.approved_by_id = user.id; order.approved_at = now_utc()
    record_audit(db, user, 'approve', 'supplier_purchase_order', order.id,
                 {'order_number': order.order_number, 'total': str(order.total_amount)})
    db.commit(); db.refresh(order)
    return {'id': order.id, 'status': order.status, 'approved_by_id': order.approved_by_id,
            'approved_at': order.approved_at, 'replayed': False}


@router.post('/purchase-orders/{order_id}/cancel')
def cancel_purchase_order(order_id: int, db: Db, user: ManagerUser):
    order = db.scalar(select(SupplierPurchaseOrder).where(SupplierPurchaseOrder.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(404, 'Purchase order not found.')
    if order.status == 'cancelled':
        return {'id': order.id, 'status': order.status, 'replayed': True}
    if order.status not in {'pending_approval', 'ordered'}:
        raise HTTPException(409, 'Only an unreceived purchase order can be cancelled.')
    has_receipt = db.scalar(select(SupplierReceipt.id).where(SupplierReceipt.purchase_order_id == order.id))
    has_invoice = db.scalar(select(SupplierInvoice.id).where(SupplierInvoice.purchase_order_id == order.id))
    if has_receipt or has_invoice:
        raise HTTPException(409, 'A purchase order with receipts or invoices cannot be cancelled.')
    order.status = 'cancelled'
    record_audit(db, user, 'cancel', 'supplier_purchase_order', order.id)
    db.commit()
    return {'id': order.id, 'status': order.status, 'replayed': False}


@router.post('/purchase-orders/{order_id}/receipts', status_code=201)
def receive_purchase_order(order_id: int, payload: SupplierReceiptIn, db: Db, user: ManagerUser):
    order = db.scalar(select(SupplierPurchaseOrder).where(SupplierPurchaseOrder.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(404, 'Purchase order not found.')
    if order.status == 'cancelled':
        raise HTTPException(409, 'Cancelled purchase orders cannot receive stock.')
    requested = {line.item_id: line.quantity_received for line in payload.items}
    previous = db.scalar(select(SupplierReceipt).where(
        SupplierReceipt.purchase_order_id == order.id, SupplierReceipt.reference == payload.reference))
    if previous:
        saved_rows = db.scalars(select(SupplierReceiptItem).where(SupplierReceiptItem.receipt_id == previous.id)).all()
        saved = {row.purchase_order_item_id: row.quantity_received for row in saved_rows}
        if requested != saved:
            raise HTTPException(409, 'This receiving reference was already used with different quantities.')
        return {'id': previous.id, 'reference': previous.reference, 'status': order.status,
                'replayed': True, 'items': saved}
    if order.status not in {'ordered', 'partially_received'}:
        raise HTTPException(409, 'Approve the purchase order before receiving stock.')
    lines = {line.id: line for line in db.scalars(select(SupplierPurchaseOrderItem).where(
        SupplierPurchaseOrderItem.purchase_order_id == order.id).with_for_update()).all()}
    if not set(requested).issubset(lines):
        raise HTTPException(422, 'A received line does not belong to this purchase order.')
    for item_id, amount in requested.items():
        if lines[item_id].quantity_received + amount > lines[item_id].quantity_ordered:
            raise HTTPException(422, 'Received quantity cannot exceed the quantity ordered.')
    receipt = SupplierReceipt(purchase_order_id=order.id, reference=payload.reference.strip(), created_by_id=user.id)
    db.add(receipt)
    db.flush()
    product_ids = {lines[item_id].product_id for item_id in requested}
    products = {product.id: product for product in db.scalars(select(Product).where(
        Product.id.in_(product_ids)).with_for_update()).all()}
    for item_id, amount in requested.items():
        line = lines[item_id]
        product = products[line.product_id]
        previous_quantity = product.quantity
        product.quantity += amount
        line.quantity_received += amount
        db.add(SupplierReceiptItem(receipt_id=receipt.id, purchase_order_item_id=line.id,
                                   quantity_received=amount))
        db.add(InventoryMovement(product_id=product.id, quantity_delta=amount,
            reason=f'Supplier receipt · {order.order_number}', unit_cost=line.unit_cost,
            reference=f'po-{order.id}-{sha256(payload.reference.strip().encode()).hexdigest()[:24]}-{line.id}',
            created_by_id=user.id))
        if previous_quantity <= product.reorder_level < product.quantity:
            recipients = db.scalars(select(User).where(User.role.in_(['super_admin', 'manager']),
                                                        User.is_active.is_(True), User.id != user.id)).all()
            for recipient in recipients:
                db.add(Notification(user_id=recipient.id, actor_id=user.id, event_type='stock_received',
                    message=f'Stock received: {product.name} now has {product.quantity} units.'))
    all_lines = db.scalars(select(SupplierPurchaseOrderItem).where(
        SupplierPurchaseOrderItem.purchase_order_id == order.id)).all()
    order.status = 'received' if all(row.quantity_received >= row.quantity_ordered for row in all_lines) else 'partially_received'
    record_audit(db, user, 'receive', 'supplier_purchase_order', order.id,
                 {'reference': payload.reference.strip(), 'items': requested, 'status': order.status})
    db.commit()
    return {'id': receipt.id, 'reference': receipt.reference, 'status': order.status,
            'replayed': False, 'items': requested}


def _invoice_data(db: Db, invoice: SupplierInvoice) -> dict:
    supplier = db.get(Supplier, invoice.supplier_id)
    return {'id': invoice.id, 'purchase_order_id': invoice.purchase_order_id,
            'supplier_id': invoice.supplier_id, 'supplier_name': supplier.name if supplier else '',
            'invoice_number': invoice.invoice_number, 'amount': invoice.amount,
            'amount_paid': invoice.amount_paid, 'outstanding_amount': invoice.amount - invoice.amount_paid,
            'due_on': invoice.due_on, 'status': invoice.status, 'created_at': invoice.created_at}


@router.get('/supplier-invoices', response_model=list[SupplierInvoiceOut])
def list_supplier_invoices(db: Db, _user: ManagerUser, q: str | None = None,
                           status_filter: str | None = None, limit: int = Query(200, ge=1, le=500)):
    query = select(SupplierInvoice).join(Supplier).order_by(SupplierInvoice.created_at.desc()).limit(limit)
    if q and q.strip():
        pattern = f'%{q.strip()}%'
        query = query.where(or_(SupplierInvoice.invoice_number.ilike(pattern), Supplier.name.ilike(pattern)))
    if status_filter:
        query = query.where(SupplierInvoice.status == status_filter)
    return [_invoice_data(db, row) for row in db.scalars(query).all()]


@router.post('/purchase-orders/{order_id}/invoices', response_model=SupplierInvoiceOut, status_code=201)
def create_supplier_invoice(order_id: int, payload: SupplierInvoiceIn, db: Db, user: ManagerUser):
    order = db.scalar(select(SupplierPurchaseOrder).where(SupplierPurchaseOrder.id == order_id).with_for_update())
    if order is None:
        raise HTTPException(404, 'Purchase order not found.')
    if order.status == 'cancelled':
        raise HTTPException(409, 'Cancelled purchase orders cannot be invoiced.')
    if not db.scalar(select(SupplierReceipt.id).where(SupplierReceipt.purchase_order_id == order.id)):
        raise HTTPException(409, 'Receive at least part of this purchase order before recording its invoice.')
    if db.scalar(select(SupplierInvoice.id).where(SupplierInvoice.supplier_id == order.supplier_id,
                                                  SupplierInvoice.invoice_number == payload.invoice_number)):
        raise HTTPException(409, 'This supplier invoice number is already recorded.')
    invoiced = db.scalar(select(func.coalesce(func.sum(SupplierInvoice.amount), 0)).where(
        SupplierInvoice.purchase_order_id == order.id)) or Decimal('0')
    if invoiced + payload.amount > order.total_amount:
        raise HTTPException(422, 'Invoice total cannot exceed the purchase order total.')
    invoice = SupplierInvoice(purchase_order_id=order.id, supplier_id=order.supplier_id,
        invoice_number=payload.invoice_number.strip(), amount=payload.amount, due_on=payload.due_on,
        status='unpaid', created_by_id=user.id)
    db.add(invoice)
    db.flush()
    record_audit(db, user, 'record_invoice', 'supplier_invoice', invoice.id,
                 {'purchase_order_id': order.id, 'amount': str(invoice.amount)})
    db.commit()
    db.refresh(invoice)
    return _invoice_data(db, invoice)


@router.get('/supplier-invoices/{invoice_id}/payments', response_model=list[SupplierPaymentOut])
def list_supplier_payments(invoice_id: int, db: Db, _user: ManagerUser):
    if db.get(SupplierInvoice, invoice_id) is None:
        raise HTTPException(404, 'Supplier invoice not found.')
    return db.scalars(select(SupplierPayment).where(SupplierPayment.invoice_id == invoice_id)
                      .order_by(SupplierPayment.paid_on, SupplierPayment.id)).all()


@router.post('/supplier-invoices/{invoice_id}/payments', response_model=SupplierPaymentOut, status_code=201)
def pay_supplier_invoice(invoice_id: int, payload: SupplierPaymentIn, db: Db, user: ManagerUser):
    existing = db.scalar(select(SupplierPayment).where(
        SupplierPayment.idempotency_key == payload.idempotency_key))
    if existing:
        if existing.invoice_id != invoice_id or existing.amount != payload.amount or existing.payment_method != payload.payment_method:
            raise HTTPException(409, 'This payment key was already used for different payment details.')
        return existing
    invoice = db.scalar(select(SupplierInvoice).where(SupplierInvoice.id == invoice_id).with_for_update())
    if invoice is None:
        raise HTTPException(404, 'Supplier invoice not found.')
    outstanding = invoice.amount - invoice.amount_paid
    if payload.amount > outstanding:
        raise HTTPException(422, 'Payment cannot exceed the supplier invoice balance.')
    payment = SupplierPayment(invoice_id=invoice.id, amount=payload.amount,
        payment_method=payload.payment_method, idempotency_key=payload.idempotency_key,
        paid_on=payload.paid_on, created_by_id=user.id)
    db.add(payment)
    db.flush()
    category = db.scalar(select(Category).where(Category.name == 'Supplier payments'))
    if category is None:
        category = Category(name='Supplier payments', kind='expense', classification='direct', is_fixed=False)
        db.add(category)
        db.flush()
    supplier = db.get(Supplier, invoice.supplier_id)
    transaction = Transaction(kind='expense', amount=payment.amount, currency='INR',
        description=f'Supplier invoice {invoice.invoice_number} · {supplier.name if supplier else "supplier"}'[:240],
        category_id=category.id, payment_method=payment.payment_method, status='settled',
        cash_effective=True, occurred_on=payment.paid_on,
        idempotency_key=f'supplier-payment-{payment.idempotency_key}', created_by_id=user.id)
    db.add(transaction)
    db.flush()
    payment.transaction_id = transaction.id
    invoice.amount_paid += payment.amount
    invoice.status = 'paid' if invoice.amount_paid >= invoice.amount else 'partial'
    record_audit(db, user, 'pay', 'supplier_invoice', invoice.id,
                 {'payment_id': payment.id, 'amount': str(payment.amount), 'balance': str(invoice.amount - invoice.amount_paid)})
    db.commit()
    db.refresh(payment)
    return payment
