from datetime import date, datetime, timezone
from decimal import Decimal
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, event
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base

def now_utc() -> datetime:
    return datetime.now(timezone.utc)

class User(Base):
    __tablename__ = 'users'
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(24), default='employee', index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey('customers.id', ondelete='SET NULL'), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    transactions: Mapped[list['Transaction']] = relationship(back_populates='created_by')

class Category(Base):
    __tablename__ = 'categories'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    classification: Mapped[str] = mapped_column(String(24), default='operating')
    is_fixed: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

class Customer(Base):
    __tablename__ = 'customers'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    email: Mapped[str | None] = mapped_column(String(255), index=True)
    phone: Mapped[str | None] = mapped_column(String(32), index=True)
    address: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

class Supplier(Base):
    __tablename__ = 'suppliers'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(32))
    address: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

class Product(Base):
    __tablename__ = 'products'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    category: Mapped[str] = mapped_column(String(80), default='General')
    sku: Mapped[str | None] = mapped_column(String(64), unique=True)
    quantity: Mapped[int] = mapped_column(Integer, default=0)
    reorder_level: Mapped[int] = mapped_column(Integer, default=0)
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    selling_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey('suppliers.id', ondelete='SET NULL'))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

class InventoryMovement(Base):
    __tablename__ = 'inventory_movements'
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey('products.id', ondelete='RESTRICT'), index=True)
    quantity_delta: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(160))
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    reference: Mapped[str | None] = mapped_column(String(96))
    created_by_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)

class Order(Base):
    __tablename__ = 'orders'
    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    repair_tracking_token: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(96), unique=True, index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey('customers.id', ondelete='SET NULL'), index=True)
    assigned_to_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'), index=True)
    service_type: Mapped[str] = mapped_column(String(48), index=True)
    status: Mapped[str] = mapped_column(String(32), default='received', index=True)
    description: Mapped[str] = mapped_column(Text, default='')
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    device_name: Mapped[str | None] = mapped_column(String(160))
    device_model: Mapped[str | None] = mapped_column(String(160))
    serial_number: Mapped[str | None] = mapped_column(String(120))
    reported_issue: Mapped[str | None] = mapped_column(Text)
    repair_diagnosis: Mapped[str | None] = mapped_column(Text)
    repair_parts_used: Mapped[str | None] = mapped_column(Text)
    repair_test_results: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(16), default='normal', index=True)
    advance_payment_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    advance_payment_method: Mapped[str | None] = mapped_column(String(32))
    additional_instructions: Mapped[str | None] = mapped_column(Text)
    due_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)
    items: Mapped[list['OrderItem']] = relationship(back_populates='order', cascade='all, delete-orphan')
    service_job: Mapped['ServiceOrderDetail | None'] = relationship(back_populates='order', uselist=False, cascade='all, delete-orphan')

    @property
    def service_details(self):
        if self.service_job is None:
            return None
        import json
        return json.loads(self.service_job.details_json)

    @property
    def payment_status(self) -> str:
        total = Decimal(self.total_amount or 0)
        paid = Decimal(self.advance_payment_amount or 0)
        if total <= 0:
            return 'not_required'
        if paid <= 0:
            return 'unpaid'
        if paid >= total:
            return 'paid'
        return 'partial'

@event.listens_for(Order, 'before_insert')
def assign_repair_tracking_token(_mapper, _connection, order: Order) -> None:
    if order.service_type == 'repair' and not order.repair_tracking_token:
        import secrets
        order.repair_tracking_token = secrets.token_urlsafe(32)

class OrderItem(Base):
    __tablename__ = 'order_items'
    __table_args__ = (UniqueConstraint('order_id', 'product_id', name='uq_order_product'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id', ondelete='CASCADE'), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey('products.id', ondelete='RESTRICT'), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    order: Mapped['Order'] = relationship(back_populates='items')

class OrderStockReturn(Base):
    __tablename__ = 'order_stock_returns'
    __table_args__ = (UniqueConstraint('order_id', 'reference', name='uq_order_return_reference'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id', ondelete='RESTRICT'), index=True)
    reference: Mapped[str] = mapped_column(String(96))
    reason: Mapped[str] = mapped_column(Text)
    created_by_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)

class OrderStockReturnItem(Base):
    __tablename__ = 'order_stock_return_items'
    __table_args__ = (UniqueConstraint('return_id', 'order_item_id', name='uq_order_return_item'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    return_id: Mapped[int] = mapped_column(ForeignKey('order_stock_returns.id', ondelete='CASCADE'), index=True)
    order_item_id: Mapped[int] = mapped_column(ForeignKey('order_items.id', ondelete='RESTRICT'), index=True)
    quantity: Mapped[int] = mapped_column(Integer)

class OrderStatusEvent(Base):
    __tablename__ = 'order_status_events'
    __table_args__ = (Index('ix_order_status_events_order_created', 'order_id', 'created_at'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id', ondelete='CASCADE'), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'), index=True)
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str] = mapped_column(String(32))
    note: Mapped[str] = mapped_column(Text, default='')
    event_type: Mapped[str] = mapped_column(String(24), default='status', index=True)
    customer_visible: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    customer_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)

class ServicePricingRule(Base):
    __tablename__ = 'service_pricing_rules'
    __table_args__ = (UniqueConstraint('service_type', 'name', name='uq_service_pricing_rule_name'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    service_type: Mapped[str] = mapped_column(String(24), index=True)
    name: Mapped[str] = mapped_column(String(120))
    unit_label: Mapped[str] = mapped_column(String(32))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    updated_by_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)

class ServiceOrderDetail(Base):
    __tablename__ = 'service_order_details'
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id', ondelete='CASCADE'), unique=True, index=True)
    pricing_rule_id: Mapped[int] = mapped_column(ForeignKey('service_pricing_rules.id', ondelete='RESTRICT'), index=True)
    billable_units: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    details_json: Mapped[str] = mapped_column(Text)
    completion_note: Mapped[str | None] = mapped_column(Text)
    order: Mapped['Order'] = relationship(back_populates='service_job')

class RepairAssignmentHistory(Base):
    __tablename__ = 'repair_assignment_history'
    __table_args__ = (Index('ix_repair_assignment_order_assigned', 'order_id', 'assigned_at'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id', ondelete='CASCADE'), index=True)
    worker_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'), index=True)
    assigned_by_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'), index=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)
    unassigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str] = mapped_column(Text, default='')

class Transaction(Base):
    __tablename__ = 'transactions'
    __table_args__ = (UniqueConstraint('idempotency_key', name='uq_transactions_idempotency'), Index('ix_transaction_kind_date', 'kind', 'occurred_on'))
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default='INR')
    description: Mapped[str] = mapped_column(String(240))
    category_id: Mapped[int | None] = mapped_column(ForeignKey('categories.id', ondelete='SET NULL'), index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey('customers.id', ondelete='SET NULL'), index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey('orders.id', ondelete='SET NULL'), index=True)
    payment_method: Mapped[str | None] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24), default='settled', index=True)
    cash_effective: Mapped[bool] = mapped_column(Boolean, default=True)
    occurred_on: Mapped[date] = mapped_column(Date, default=date.today, index=True)
    due_on: Mapped[date | None] = mapped_column(Date)
    idempotency_key: Mapped[str | None] = mapped_column(String(96))
    reversal_of_id: Mapped[int | None] = mapped_column(ForeignKey('transactions.id', ondelete='RESTRICT'), unique=True)
    receipt_path: Mapped[str | None] = mapped_column(String(500))
    created_by_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    created_by: Mapped[User] = relationship(back_populates='transactions')

class Budget(Base):
    __tablename__ = 'budgets'
    __table_args__ = (UniqueConstraint('period_start', 'category_id', 'kind', name='uq_budget_period_category_kind'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(16), default='expense')
    category_id: Mapped[int | None] = mapped_column(ForeignKey('categories.id', ondelete='SET NULL'))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    period_start: Mapped[date] = mapped_column(Date, index=True)
    period_end: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)

class AuditLog(Base):
    __tablename__ = 'audit_logs'
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'), index=True)
    action: Mapped[str] = mapped_column(String(48), index=True)
    entity_type: Mapped[str] = mapped_column(String(48))
    entity_id: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)

class WorkRequest(Base):
    __tablename__ = 'work_requests'
    __table_args__ = (Index('ix_work_requests_assignee_status_due', 'assigned_to_id', 'status', 'due_date'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(180))
    description: Mapped[str] = mapped_column(Text, default='')
    priority: Mapped[str] = mapped_column(String(16), default='normal', index=True)
    status: Mapped[str] = mapped_column(String(24), default='new', index=True)
    due_date: Mapped[date | None] = mapped_column(Date, index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey('customers.id', ondelete='SET NULL'), index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey('orders.id', ondelete='SET NULL'), index=True)
    created_by_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    assigned_to_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)

class WorkRequestActivity(Base):
    __tablename__ = 'work_request_activity'
    __table_args__ = (Index('ix_work_request_activity_request_created', 'request_id', 'created_at'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey('work_requests.id', ondelete='CASCADE'), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'), index=True)
    event_type: Mapped[str] = mapped_column(String(24))
    from_status: Mapped[str | None] = mapped_column(String(24))
    to_status: Mapped[str | None] = mapped_column(String(24))
    note: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)

class Notification(Base):
    __tablename__ = 'notifications'
    __table_args__ = (Index('ix_notifications_user_read_created', 'user_id', 'read_at', 'created_at'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    request_id: Mapped[int | None] = mapped_column(ForeignKey('work_requests.id', ondelete='SET NULL'), index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey('orders.id', ondelete='SET NULL'), index=True)
    event_type: Mapped[str] = mapped_column(String(24))
    message: Mapped[str] = mapped_column(String(240))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)

class CustomerMessage(Base):
    __tablename__ = 'customer_messages'
    __table_args__ = (Index('ix_customer_messages_customer_created', 'customer_id', 'created_at'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey('customers.id', ondelete='CASCADE'), index=True)
    sender_user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    message: Mapped[str] = mapped_column(Text)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)

class Document(Base):
    __tablename__ = 'documents'
    id: Mapped[int] = mapped_column(primary_key=True)
    bucket: Mapped[str] = mapped_column(String(48), index=True)
    object_path: Mapped[str] = mapped_column(String(500), unique=True)
    original_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey('customers.id', ondelete='SET NULL'), index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey('orders.id', ondelete='SET NULL'), index=True)
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)

class BusinessSetting(Base):
    __tablename__ = 'business_settings'
    id: Mapped[int] = mapped_column(primary_key=True)
    business_name: Mapped[str] = mapped_column(String(160), default='Computer Point')
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(32))
    address: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(String(3), default='INR')
    timezone: Mapped[str] = mapped_column(String(80), default='Asia/Kolkata')
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)

class RepairPartUsage(Base):
    __tablename__ = 'repair_part_usage'
    __table_args__ = (UniqueConstraint('order_id', 'reference', name='uq_repair_part_usage_order_reference'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id', ondelete='CASCADE'), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey('products.id', ondelete='RESTRICT'), index=True)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    reference: Mapped[str] = mapped_column(String(96))
    note: Mapped[str] = mapped_column(Text, default='')
    used_by_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)

class SupplierPurchaseOrder(Base):
    __tablename__ = 'supplier_purchase_orders'
    __table_args__ = (Index('ix_supplier_purchase_supplier_status', 'supplier_id', 'status', 'created_at'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(96), unique=True, index=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey('suppliers.id', ondelete='RESTRICT'), index=True)
    status: Mapped[str] = mapped_column(String(24), default='ordered', index=True)
    approved_by_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL', name='fk_supplier_po_approved_by'))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    notes: Mapped[str] = mapped_column(Text, default='')
    expected_on: Mapped[date | None] = mapped_column(Date)
    created_by_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)

class SupplierPurchaseOrderItem(Base):
    __tablename__ = 'supplier_purchase_order_items'
    __table_args__ = (UniqueConstraint('purchase_order_id', 'product_id', name='uq_purchase_order_product'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_order_id: Mapped[int] = mapped_column(ForeignKey('supplier_purchase_orders.id', ondelete='CASCADE'), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey('products.id', ondelete='RESTRICT'), index=True)
    quantity_ordered: Mapped[int] = mapped_column(Integer)
    quantity_received: Mapped[int] = mapped_column(Integer, default=0)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(14, 2))

class SupplierReceipt(Base):
    __tablename__ = 'supplier_receipts'
    __table_args__ = (UniqueConstraint('purchase_order_id', 'reference', name='uq_supplier_receipt_reference'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_order_id: Mapped[int] = mapped_column(ForeignKey('supplier_purchase_orders.id', ondelete='CASCADE'), index=True)
    reference: Mapped[str] = mapped_column(String(96))
    created_by_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)

class SupplierReceiptItem(Base):
    __tablename__ = 'supplier_receipt_items'
    id: Mapped[int] = mapped_column(primary_key=True)
    receipt_id: Mapped[int] = mapped_column(ForeignKey('supplier_receipts.id', ondelete='CASCADE'), index=True)
    purchase_order_item_id: Mapped[int] = mapped_column(ForeignKey('supplier_purchase_order_items.id', ondelete='RESTRICT'), index=True)
    quantity_received: Mapped[int] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint('receipt_id', 'purchase_order_item_id', name='uq_supplier_receipt_po_item'),)

class SupplierInvoice(Base):
    __tablename__ = 'supplier_invoices'
    __table_args__ = (UniqueConstraint('supplier_id', 'invoice_number', name='uq_supplier_invoice_number'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_order_id: Mapped[int] = mapped_column(ForeignKey('supplier_purchase_orders.id', ondelete='RESTRICT'), index=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey('suppliers.id', ondelete='RESTRICT'), index=True)
    invoice_number: Mapped[str] = mapped_column(String(96))
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    due_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default='unpaid', index=True)
    created_by_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)

class SupplierPayment(Base):
    __tablename__ = 'supplier_payments'
    __table_args__ = (UniqueConstraint('idempotency_key', name='uq_supplier_payment_idempotency'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey('supplier_invoices.id', ondelete='RESTRICT'), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    payment_method: Mapped[str] = mapped_column(String(32))
    idempotency_key: Mapped[str] = mapped_column(String(96))
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey('transactions.id', ondelete='SET NULL'), unique=True)
    paid_on: Mapped[date] = mapped_column(Date, default=date.today, index=True)
    created_by_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='RESTRICT'), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
