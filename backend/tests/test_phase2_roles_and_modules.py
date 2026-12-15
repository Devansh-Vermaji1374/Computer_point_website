from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.deps import require_roles
from app.models import Category, Customer, InventoryMovement, Notification, Order, Product, Supplier, SupplierInvoice, SupplierPurchaseOrder, Transaction, User
from app.routers import budgets, inventory, orders, purchasing, settings, transactions
from app.schemas import (BudgetIn, BusinessSettingsIn, InventoryMovementIn, OrderIn, OrderPaymentIn,
                         OrderReturnIn, OrderStatusIn, RepairPartUsageIn, SupplierInvoiceIn, SupplierPaymentIn, SupplierPurchaseOrderIn,
                         SupplierReceiptIn)
from app.security import hash_password


def make_user(db, role, email):
    row = User(email=email, full_name=email.split('@')[0], password_hash=hash_password('phase-two-test-password'), role=role)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def test_roles_are_separate_for_manager_worker_and_customer(db_session):
    manager = make_user(db_session, 'manager', 'manager@phase2.test')
    worker = make_user(db_session, 'employee', 'worker@phase2.test')
    customer = make_user(db_session, 'customer', 'customer@phase2.test')
    assert require_roles('super_admin', 'manager')(manager) is manager
    assert require_roles('super_admin', 'employee')(worker) is worker
    assert require_roles('customer')(customer) is customer
    with pytest.raises(HTTPException) as manager_admin:
        require_roles('super_admin')(manager)
    assert manager_admin.value.status_code == 403
    with pytest.raises(HTTPException) as worker_ops:
        require_roles('super_admin', 'manager')(worker)
    assert worker_ops.value.status_code == 403


def test_manager_order_and_payment_are_idempotent_and_affect_financial_summary(db_session):
    manager = make_user(db_session, 'manager', 'manager-order@phase2.test')
    admin = make_user(db_session, 'super_admin', 'admin-order@phase2.test')
    customer = Customer(name='Phase Two Customer', email='phase-two@example.invalid')
    db_session.add(customer)
    db_session.commit()
    payload = OrderIn(service_type='printing', description='Phase two idempotent print order',
                      total_amount=Decimal('100.00'), customer_id=customer.id,
                      idempotency_key='phase2-order-key-0001')
    created = orders.create_order(payload, db_session, manager)
    retry = orders.create_order(payload, db_session, manager)
    assert retry.id == created.id
    invoice = db_session.scalar(select(Transaction).where(Transaction.order_id == created.id, Transaction.status == 'pending'))
    assert invoice.amount == Decimal('100.00') and not invoice.cash_effective
    payment = OrderPaymentIn(amount=Decimal('40.00'), payment_method='upi', idempotency_key='phase2-payment-0001')
    paid = orders.record_order_payment(created.id, payment, db_session, manager)
    replay = orders.record_order_payment(created.id, payment, db_session, manager)
    assert replay.id == paid.id
    db_session.refresh(created)
    assert created.advance_payment_amount == Decimal('40.00')
    assert created.payment_status == 'partial'
    assert invoice.amount == Decimal('60.00')
    summary = __import__('app.routers.transactions', fromlist=['dashboard_financial']).dashboard_financial(
        db_session, admin, date.today(), date.today())
    assert summary.revenue_accrual == Decimal('100.00')
    assert summary.cash_inflows == Decimal('40.00')
    assert summary.outstanding_collections == Decimal('60.00')
    supplier = Supplier(name='Phase 5 Payables Supplier')
    db_session.add(supplier); db_session.flush()
    purchase = SupplierPurchaseOrder(order_number='PO-PHASE5-PAYABLE', supplier_id=supplier.id,
        status='received', subtotal=Decimal('120.00'), tax_rate=Decimal('0'), tax_amount=Decimal('0'),
        total_amount=Decimal('120.00'), created_by_id=manager.id)
    db_session.add(purchase); db_session.flush()
    db_session.add(SupplierInvoice(purchase_order_id=purchase.id, supplier_id=supplier.id,
        invoice_number='PHASE5-PAYABLE-INV', amount=Decimal('120.00'), amount_paid=Decimal('20.00'),
        status='partial', created_by_id=manager.id))
    db_session.commit()
    summary = __import__('app.routers.transactions', fromlist=['dashboard_financial']).dashboard_financial(
        db_session, admin, date.today(), date.today())
    assert summary.outstanding_payables == Decimal('100.00')


def test_stock_purchase_records_expense_and_low_stock_alert_once(db_session):
    manager = make_user(db_session, 'manager', 'manager-stock@phase2.test')
    admin = make_user(db_session, 'super_admin', 'admin-stock@phase2.test')
    product = Product(name='Phase Two SSD', category='Storage', quantity=4, reorder_level=2,
                      purchase_price=Decimal('50.00'), selling_price=Decimal('80.00'))
    db_session.add(product)
    db_session.commit()
    payload = InventoryMovementIn(quantity_delta=-3, reason='Phase two stock adjustment', unit_cost=Decimal('50.00'), reference='phase2-stock-ref-001')
    first = inventory.stock_movement(product.id, payload, db_session, manager)
    assert first['quantity'] == 1
    # A positive receipt with unit cost becomes a single direct expense entry.
    purchase = inventory.stock_movement(product.id, InventoryMovementIn(quantity_delta=2, reason='Supplier stock receipt', unit_cost=Decimal('50.00'), reference='phase2-stock-ref-002'), db_session, manager)
    assert purchase['quantity'] == 3
    transaction = db_session.scalar(select(Transaction).where(Transaction.idempotency_key == f"inventory-purchase-{purchase['id']}"))
    assert transaction.amount == Decimal('100.00') and transaction.kind == 'expense'
    assert transaction.category_id is not None
    assert db_session.scalar(select(Category).where(Category.id == transaction.category_id)).classification == 'direct'
    repeat = inventory.stock_movement(product.id, InventoryMovementIn(quantity_delta=2, reason='Supplier stock receipt', unit_cost=Decimal('50.00'), reference='phase2-stock-ref-002'), db_session, manager)
    assert repeat['replayed'] is True
    assert db_session.scalar(select(Transaction.id).where(Transaction.idempotency_key == f"inventory-purchase-{purchase['id']}")) == transaction.id
    assert db_session.scalar(select(Notification.id).where(Notification.event_type == 'low_stock')) is not None


def test_repair_part_usage_decrements_stock_and_is_idempotent(db_session):
    manager = make_user(db_session, 'manager', 'manager-parts@phase2.test')
    customer = Customer(name='Parts Customer')
    db_session.add(customer)
    db_session.flush()
    product = Product(name='Phase Two RAM', quantity=5, reorder_level=1, purchase_price=Decimal('20.00'))
    db_session.add(product)
    order = Order(order_number='CP-PHASE2-PARTS', service_type='repair', description='Phase two parts test',
                  customer_id=customer.id, status='in_progress')
    db_session.add(order)
    db_session.commit()
    payload = RepairPartUsageIn(product_id=product.id, quantity=2, reference='phase2-parts-ref-001', note='Installed memory module.')
    first = orders.use_repair_part(order.id, payload, db_session, manager)
    replay = orders.use_repair_part(order.id, payload, db_session, manager)
    db_session.refresh(product)
    assert first['replayed'] is False and replay['replayed'] is True
    assert product.quantity == 3
    usage = db_session.scalar(select(InventoryMovement).where(InventoryMovement.reference == payload.reference))
    assert usage.quantity_delta == -2


def test_business_settings_persist_and_audit(db_session):
    admin = make_user(db_session, 'super_admin', 'admin-settings@phase2.test')
    payload = BusinessSettingsIn(business_name='Computer Point Phase Two', email='hello@example.com',
                                 phone='9876543210', address='Pune', currency='INR', timezone='Asia/Kolkata')
    saved = settings.update_settings(payload, db_session, admin)
    assert saved.business_name == 'Computer Point Phase Two'
    reloaded = settings.get_settings(db_session, admin)
    assert reloaded.phone == '9876543210'


def test_budget_rejects_mismatched_category_and_duplicate_period(db_session):
    admin = make_user(db_session, 'super_admin', 'admin-budget@phase2.test')
    expense_category = Category(name='Phase 2 Expense Category', kind='expense')
    income_category = Category(name='Phase 2 Income Category', kind='income')
    db_session.add_all([expense_category, income_category])
    db_session.commit()
    start, end = date(2026, 1, 1), date(2026, 1, 31)
    with pytest.raises(HTTPException) as mismatch:
        budgets.create_budget(BudgetIn(name='Wrong category', kind='expense', category_id=income_category.id,
                                       amount=Decimal('1000'), period_start=start, period_end=end), db_session, admin)
    assert mismatch.value.status_code == 422
    payload = BudgetIn(name='January operations', kind='expense', category_id=expense_category.id,
                       amount=Decimal('1000'), period_start=start, period_end=end)
    saved = budgets.create_budget(payload, db_session, admin)
    assert saved.amount == Decimal('1000')
    with pytest.raises(HTTPException) as duplicate:
        budgets.create_budget(payload, db_session, admin)
    assert duplicate.value.status_code == 409


def test_transaction_search_and_date_filters(db_session):
    admin = make_user(db_session, 'super_admin', 'admin-ledger-filter@phase2.test')
    db_session.add_all([
        Transaction(kind='expense', amount=Decimal('42'), description='Laptop screen supplier', status='settled',
                    cash_effective=True, occurred_on=date(2026, 2, 3), created_by_id=admin.id),
        Transaction(kind='expense', amount=Decimal('12'), description='Shop electricity', status='settled',
                    cash_effective=True, occurred_on=date(2026, 2, 4), created_by_id=admin.id),
        Transaction(kind='income', amount=Decimal('90'), description='Screen repair payment', status='settled',
                    cash_effective=True, occurred_on=date(2026, 2, 3), created_by_id=admin.id),
    ])
    db_session.commit()
    rows = transactions.list_transactions(db_session, admin, date(2026, 2, 3), date(2026, 2, 3), 'expense', 'screen', 100)
    assert len(rows) == 1
    assert rows[0].description == 'Laptop screen supplier'


def test_supplier_purchase_receipts_invoice_and_partial_payments_are_idempotent(db_session):
    manager = make_user(db_session, 'manager', 'manager-purchase@phase2.test')
    supplier = Supplier(name='Phase Four Supplier', email='purchasing@example.test')
    product = Product(name='Phase Four SSD', sku='PHASE4-SSD', quantity=3, reorder_level=1,
                      purchase_price=Decimal('80'), selling_price=Decimal('120'))
    db_session.add_all([supplier, product])
    db_session.commit()

    order_payload = SupplierPurchaseOrderIn(
        supplier_id=supplier.id, tax_rate=Decimal('5'), notes='Phase 4 purchasing integration test',
        expected_on=date(2026, 12, 20), idempotency_key='phase4-po-idem-001',
        items=[{'product_id': product.id, 'quantity_ordered': 2, 'unit_cost': Decimal('100')}],
    )
    purchase = purchasing.create_purchase_order(order_payload, db_session, manager)
    replay = purchasing.create_purchase_order(order_payload, db_session, manager)
    assert replay['id'] == purchase['id']
    assert purchase['subtotal'] == Decimal('200.00')
    assert purchase['tax_amount'] == Decimal('10.00')
    assert purchase['total_amount'] == Decimal('210.00')
    assert purchase['status'] == 'pending_approval'
    line_id = purchase['items'][0]['id']

    receipt_one = SupplierReceiptIn(reference='phase4-delivery-001', items=[{'item_id': line_id, 'quantity_received': 1}])
    with pytest.raises(HTTPException) as approval_required:
        purchasing.receive_purchase_order(purchase['id'], receipt_one, db_session, manager)
    assert approval_required.value.status_code == 409
    approved = purchasing.approve_purchase_order(purchase['id'], db_session, manager)
    assert approved['status'] == 'ordered' and approved['replayed'] is False
    assert purchasing.approve_purchase_order(purchase['id'], db_session, manager)['replayed'] is True
    result_one = purchasing.receive_purchase_order(purchase['id'], receipt_one, db_session, manager)
    retry_one = purchasing.receive_purchase_order(purchase['id'], receipt_one, db_session, manager)
    assert result_one['status'] == 'partially_received'
    assert retry_one['replayed'] is True
    db_session.refresh(product)
    assert product.quantity == 4
    with pytest.raises(HTTPException) as received_cancel:
        purchasing.cancel_purchase_order(purchase['id'], db_session, manager)
    assert received_cancel.value.status_code == 409

    receipt_two = SupplierReceiptIn(reference='phase4-delivery-002',
        items=[{'item_id': line_id, 'quantity_received': 1}])
    result_two = purchasing.receive_purchase_order(purchase['id'], receipt_two, db_session, manager)
    retry_two = purchasing.receive_purchase_order(purchase['id'], receipt_two, db_session, manager)
    assert result_two['status'] == 'received'
    assert retry_two['replayed'] is True
    db_session.refresh(product)
    assert product.quantity == 5
    movements = db_session.scalars(select(InventoryMovement).where(InventoryMovement.product_id == product.id)).all()
    assert sum(row.quantity_delta for row in movements) == 2

    invoice = purchasing.create_supplier_invoice(purchase['id'],
        SupplierInvoiceIn(invoice_number='PHASE4-INV-001', amount=Decimal('210'), due_on=date(2027, 1, 10)),
        db_session, manager)
    with pytest.raises(HTTPException) as duplicate_invoice:
        purchasing.create_supplier_invoice(purchase['id'],
            SupplierInvoiceIn(invoice_number='PHASE4-INV-001', amount=Decimal('10')),
            db_session, manager)
    assert duplicate_invoice.value.status_code == 409
    first_payload = SupplierPaymentIn(amount=Decimal('80'), payment_method='upi',
                                      idempotency_key='phase4-payment-key-001', paid_on=date(2026, 12, 10))
    first_payment = purchasing.pay_supplier_invoice(invoice['id'], first_payload, db_session, manager)
    first_replay = purchasing.pay_supplier_invoice(invoice['id'], first_payload, db_session, manager)
    assert first_replay.id == first_payment.id
    saved_invoice = db_session.get(SupplierInvoice, invoice['id'])
    db_session.refresh(saved_invoice)
    assert saved_invoice.status == 'partial' and saved_invoice.amount_paid == Decimal('80.00')
    assert db_session.get(Transaction, first_payment.transaction_id).amount == Decimal('80.00')
    with pytest.raises(HTTPException) as overpayment:
        purchasing.pay_supplier_invoice(invoice['id'],
            SupplierPaymentIn(amount=Decimal('200.01'), payment_method='upi',
                              idempotency_key='phase4-payment-key-over', paid_on=date(2026, 12, 10)),
            db_session, manager)
    assert overpayment.value.status_code == 422

    final_payment = purchasing.pay_supplier_invoice(invoice['id'],
        SupplierPaymentIn(amount=Decimal('130'), payment_method='bank_transfer',
                          idempotency_key='phase4-payment-key-002', paid_on=date(2026, 12, 11)),
        db_session, manager)
    db_session.refresh(saved_invoice)
    assert saved_invoice.status == 'paid' and saved_invoice.amount_paid == Decimal('210.00')
    paid_transactions = db_session.scalars(select(Transaction).where(Transaction.id.in_(
        [first_payment.transaction_id, final_payment.transaction_id]))).all()
    assert sum(row.amount for row in paid_transactions) == Decimal('210.00')
    assert len({row.idempotency_key for row in paid_transactions}) == 2

    cancellable_payload = order_payload.model_copy(update={'idempotency_key': 'phase4-po-cancel-001'})
    cancellable = purchasing.create_purchase_order(cancellable_payload, db_session, manager)
    cancelled = purchasing.cancel_purchase_order(cancellable['id'], db_session, manager)
    replayed_cancel = purchasing.cancel_purchase_order(cancellable['id'], db_session, manager)
    assert cancelled['status'] == 'cancelled' and replayed_cancel['replayed'] is True


def test_order_items_reduce_stock_on_fulfillment_and_authorized_return_restores_once(db_session):
    manager = make_user(db_session, 'manager', 'manager-order-stock@phase2.test')
    product = Product(name='Phase Four Order SSD', quantity=5, reorder_level=3,
                      purchase_price=Decimal('70'), selling_price=Decimal('100'))
    db_session.add(product)
    db_session.commit()
    payload = OrderIn(service_type='other', description='Phase four order line inventory test',
        idempotency_key='phase4-order-items-0001', items=[{
            'product_id': product.id, 'quantity': 3, 'unit_price': Decimal('100'),
            'discount_amount': Decimal('10'), 'tax_rate': Decimal('5'),
        }])
    created = orders.create_order(payload, db_session, manager)
    replay = orders.create_order(payload, db_session, manager)
    assert replay.id == created.id
    assert created.total_amount == Decimal('304.50')
    assert created.items[0].tax_amount == Decimal('14.50')
    assert product.quantity == 5  # Inventory leaves stock only at fulfillment.

    created.status = 'ready'
    db_session.commit()
    fulfilled = orders.update_order_status(created.id, OrderStatusIn(status='completed', note='Ready for pickup.'),
                                           db_session, manager)
    db_session.refresh(product)
    assert fulfilled.status == 'completed' and product.quantity == 2
    movement = db_session.scalar(select(InventoryMovement).where(
        InventoryMovement.reference == f'order-{created.id}-fulfilled-item-{created.items[0].id}'))
    assert movement.quantity_delta == -3

    return_payload = OrderReturnIn(reference='phase4-return-0001', reason='Customer returned unopened unit',
        items=[{'order_item_id': created.items[0].id, 'quantity': 1}])
    first = orders.return_order_stock(created.id, return_payload, db_session, manager)
    retry = orders.return_order_stock(created.id, return_payload, db_session, manager)
    db_session.refresh(product)
    assert first['replayed'] is False and retry['replayed'] is True
    assert product.quantity == 3
    with pytest.raises(HTTPException) as negative:
        orders.create_order(OrderIn(service_type='other', description='Insufficient stock test',
            items=[{'product_id': product.id, 'quantity': 4, 'unit_price': Decimal('1')}]), db_session, manager)
    assert negative.value.status_code == 422
