from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

class RegisterIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=12, max_length=128)

class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str

    @field_validator('email')
    @classmethod
    def normalize_login_email(cls, value: str) -> str:
        return value.strip().lower()

class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    # Existing local admin accounts may use the reserved .local domain.
    email: str
    full_name: str
    role: str

class StaffProvisionIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=12, max_length=128)
    role: Literal['employee'] = 'employee'

class TokenOut(BaseModel):
    access_token: str
    token_type: str = 'bearer'
    user: UserOut

class CategoryIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    kind: Literal['income', 'expense']
    classification: Literal['direct', 'operating', 'other', 'tax'] = 'operating'
    is_fixed: bool = False

class CategoryOut(CategoryIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    is_active: bool

class TransactionIn(BaseModel):
    kind: Literal['income', 'expense', 'refund', 'reversal']
    amount: Decimal = Field(gt=Decimal('0'), max_digits=14, decimal_places=2)
    description: str = Field(min_length=2, max_length=240)
    category_id: int | None = None
    customer_id: int | None = None
    order_id: int | None = None
    payment_method: Literal['cash', 'card', 'upi', 'bank_transfer', 'other'] | None = None
    status: Literal['pending', 'partial', 'settled', 'void'] = 'settled'
    cash_effective: bool = True
    occurred_on: date
    due_on: date | None = None
    idempotency_key: str | None = Field(default=None, max_length=96)
    reversal_of_id: int | None = None
    receipt_path: str | None = None
    @model_validator(mode='after')
    def reconcile_record_kind(self):
        if self.kind == 'reversal' and self.reversal_of_id is None:
            raise ValueError('A reversal must reference the original transaction.')
        if self.status in ('pending','partial') and self.cash_effective:
            self.cash_effective = False
        return self

class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    amount: Decimal
    currency: str
    description: str
    category_id: int | None
    customer_id: int | None
    order_id: int | None
    payment_method: str | None
    status: str
    cash_effective: bool
    occurred_on: date
    due_on: date | None
    reversal_of_id: int | None
    receipt_path: str | None
    created_by_id: int
    created_at: datetime

class CustomerIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=1000)
    notes: str | None = None

class CustomerOut(CustomerIn):
    model_config = ConfigDict(from_attributes=True)
    # Existing customer rows can contain login identifiers such as user@123;
    # new CRM input remains validated by CustomerIn.
    email: str | None = None
    is_active: bool = True
    id: int
    created_at: datetime

class OrderItemIn(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=100000)
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    discount_amount: Decimal = Field(default=Decimal('0'), ge=0, max_digits=14, decimal_places=2)
    tax_rate: Decimal = Field(default=Decimal('0'), ge=0, le=100, max_digits=5, decimal_places=2)

    def calculated_total(self) -> tuple[Decimal, Decimal]:
        subtotal = self.unit_price * self.quantity
        if self.discount_amount > subtotal:
            raise ValueError('Line discount cannot exceed the line subtotal.')
        taxable = subtotal - self.discount_amount
        tax = (taxable * self.tax_rate / Decimal('100')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        return tax, taxable + tax

class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    product_id: int
    quantity: int
    unit_price: Decimal
    discount_amount: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    line_total: Decimal

class OrderIn(BaseModel):
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=96)
    customer_id: int | None = None
    customer_details: CustomerIn | None = None
    assigned_to_id: int | None = None
    service_type: Literal['printing', 'photocopying', 'scanning', 'form_filling', 'repair', 'other']
    description: str = Field(default='', max_length=4000)
    total_amount: Decimal = Field(default=Decimal('0'), ge=0, max_digits=14, decimal_places=2)
    device_name: str | None = Field(default=None, max_length=160)
    device_model: str | None = Field(default=None, max_length=160)
    serial_number: str | None = Field(default=None, max_length=120)
    reported_issue: str | None = Field(default=None, max_length=4000)
    priority: Literal['low', 'normal', 'high', 'urgent'] = 'normal'
    advance_payment_amount: Decimal = Field(default=Decimal('0'), ge=0, max_digits=14, decimal_places=2)
    advance_payment_method: Literal['cash', 'card', 'upi', 'bank_transfer', 'other'] | None = None
    additional_instructions: str | None = Field(default=None, max_length=4000)
    due_date: date | None = None
    items: list[OrderItemIn] = Field(default_factory=list, max_length=100)
    pricing_rule_id: int | None = Field(default=None, gt=0)
    service_details: dict[str, Any] | None = None

    @model_validator(mode='after')
    def validate_customer_choice(self):
        product_ids = [item.product_id for item in self.items]
        if len(product_ids) != len(set(product_ids)):
            raise ValueError('A product can appear only once on an order.')
        if self.items:
            self.total_amount = sum((line.calculated_total()[1] for line in self.items), Decimal('0')).quantize(Decimal('0.01'))
        if self.service_details is not None:
            details = self.service_details
            if self.service_type == 'printing':
                if int(details.get('page_count', 0)) < 1 or int(details.get('copies', 0)) < 1:
                    raise ValueError('Printing requires a positive page count and copy count.')
                if details.get('color_mode') not in {'mono', 'color'}:
                    raise ValueError('Choose mono or color printing.')
                if details.get('paper_size') not in {'A4', 'A3', 'Letter', 'Legal'}:
                    raise ValueError('Choose a supported paper size.')
                if details.get('binding', 'none') not in {'none', 'spiral', 'comb', 'stapled'}:
                    raise ValueError('Choose a supported binding option.')
                if self.pricing_rule_id is None:
                    raise ValueError('Select an active printing price rule.')
            elif self.service_type == 'form_filling':
                if len(str(details.get('application_type', '')).strip()) < 2:
                    raise ValueError('Form filling requires an application type.')
                if len(str(details.get('application_details', '')).strip()) < 2:
                    raise ValueError('Add the application details.')
                documents = details.get('required_documents')
                if not isinstance(documents, list) or not documents or any(len(str(item).strip()) < 2 for item in documents):
                    raise ValueError('Add at least one required document to the checklist.')
                if self.pricing_rule_id is None:
                    raise ValueError('Select an active form-filling price rule.')
            else:
                raise ValueError('Service details are supported for printing and form filling only.')
        if self.customer_id is not None and self.customer_details is not None:
            raise ValueError('Choose an existing customer or enter new customer details, not both.')
        if self.advance_payment_amount > 0 and self.advance_payment_method is None:
            raise ValueError('Select how the advance payment was received.')
        if self.advance_payment_amount > self.total_amount:
            raise ValueError('Advance payment cannot exceed the repair estimate.')
        return self

class CustomerRepairRequestIn(BaseModel):
    device_name: str = Field(min_length=2, max_length=160)
    device_model: str | None = Field(default=None, max_length=160)
    serial_number: str | None = Field(default=None, max_length=120)
    reported_issue: str = Field(min_length=3, max_length=4000)

    @field_validator('device_name', 'reported_issue')
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError('This field is required.')
        return cleaned

class OrderStatusIn(BaseModel):
    status: Literal['received', 'accepted', 'diagnosing', 'in_progress', 'waiting_for_parts', 'repair_completed', 'quality_check', 'ready_for_delivery', 'delivered', 'blocked', 'rejected', 'awaiting_approval', 'ready', 'completed', 'cancelled']
    note: str = Field(default='', max_length=2000)
    customer_message: str | None = Field(default=None, max_length=1000)

class OrderAssignmentIn(BaseModel):
    assigned_to_id: int | None = None

class OrderWorkerStatusIn(BaseModel):
    status: Literal['accepted', 'diagnosing', 'in_progress', 'waiting_for_parts', 'repair_completed', 'quality_check', 'ready_for_delivery', 'delivered', 'blocked', 'rejected', 'awaiting_approval', 'ready', 'completed']
    note: str = Field(default='', max_length=2000)
    customer_message: str | None = Field(default=None, max_length=1000)
    repair_diagnosis: str | None = Field(default=None, max_length=4000)
    repair_parts_used: str | None = Field(default=None, max_length=4000)
    repair_test_results: str | None = Field(default=None, max_length=4000)

class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    order_number: str
    repair_tracking_token: str | None = None
    customer_id: int | None
    assigned_to_id: int | None
    service_type: str
    status: str
    description: str
    total_amount: Decimal
    device_name: str | None
    device_model: str | None
    serial_number: str | None
    reported_issue: str | None
    repair_diagnosis: str | None = None
    repair_parts_used: str | None = None
    repair_test_results: str | None = None
    priority: str
    advance_payment_amount: Decimal
    payment_status: Literal['not_required','unpaid','partial','paid']
    advance_payment_method: str | None
    additional_instructions: str | None
    due_date: date | None
    created_at: datetime
    items: list[OrderItemOut] = Field(default_factory=list)
    service_details: dict[str, Any] | None = None

class RepairStatusEventOut(BaseModel):
    id: int
    from_status: str | None
    to_status: str
    note: str
    event_type: str = 'status'
    customer_visible: bool = False
    customer_message: str | None = None
    created_at: datetime

class RepairAssignmentOut(BaseModel):
    id: int
    worker_id: int | None
    worker_name: str | None
    assigned_by_id: int | None
    assigned_at: datetime
    unassigned_at: datetime | None
    note: str

class RepairTimelineOut(BaseModel):
    id: int
    order_number: str
    repair_tracking_token: str | None = None
    service_type: str = 'repair'
    service_type: str
    status: str
    description: str
    device_name: str | None
    device_model: str | None
    reported_issue: str | None
    repair_diagnosis: str | None = None
    repair_parts_used: str | None = None
    repair_test_results: str | None = None
    repair_photos: list[dict[str, Any]] = Field(default_factory=list)
    priority: str
    total_amount: Decimal
    advance_payment_amount: Decimal
    advance_payment_method: str | None
    due_date: date | None
    created_at: datetime
    events: list[RepairStatusEventOut]
    service_details: dict[str, Any] | None = None

class AssignedRepairOut(BaseModel):
    id: int
    order_number: str
    repair_tracking_token: str | None = None
    service_type: str = 'repair'
    service_type: str
    status: str
    description: str
    customer_id: int | None
    customer_name: str | None
    customer_phone: str | None
    customer_email: str | None = None
    customer_address: str | None = None
    assigned_at: datetime | None = None
    device_name: str | None
    device_model: str | None
    serial_number: str | None
    reported_issue: str | None
    repair_diagnosis: str | None = None
    repair_parts_used: str | None = None
    repair_test_results: str | None = None
    repair_photos: list[dict[str, Any]] = Field(default_factory=list)
    priority: str
    additional_instructions: str | None
    total_amount: Decimal
    advance_payment_amount: Decimal
    advance_payment_method: str | None
    due_date: date | None
    created_at: datetime
    service_details: dict[str, Any] | None = None
    events: list[RepairStatusEventOut]
    assignments: list[RepairAssignmentOut] = Field(default_factory=list)

class ServicePricingRuleIn(BaseModel):
    service_type: Literal['printing', 'form_filling']
    name: str = Field(min_length=2, max_length=120)
    unit_label: str = Field(min_length=1, max_length=32)
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    is_active: bool = True

class ServicePricingRuleOut(ServicePricingRuleIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    updated_at: datetime

class ServiceDetailsUpdateIn(BaseModel):
    details: dict[str, Any]
    completion_note: str | None = Field(default=None, max_length=2000)

class OrderReturnLineIn(BaseModel):
    order_item_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=100000)

class OrderReturnIn(BaseModel):
    reference: str = Field(min_length=3, max_length=96)
    reason: str = Field(min_length=3, max_length=1000)
    items: list[OrderReturnLineIn] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def unique_items(self):
        ids = [item.order_item_id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError('An order line can appear only once per return.')
        return self

class BudgetIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    kind: Literal['income', 'expense'] = 'expense'
    category_id: int | None = None
    amount: Decimal = Field(gt=Decimal('0'), max_digits=14, decimal_places=2)
    period_start: date
    period_end: date
    @model_validator(mode='after')
    def valid_period(self):
        if self.period_end < self.period_start:
            raise ValueError('Period end must be on or after period start.')
        return self

class BudgetOut(BudgetIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    actual_amount: Decimal = Decimal('0')
    remaining_amount: Decimal = Decimal('0')
    forecast_amount: Decimal = Decimal('0')
    forecast_variance: Decimal = Decimal('0')

class DashboardOut(BaseModel):
    from_date: date
    to_date: date
    revenue_accrual: Decimal
    expenses_accrual: Decimal
    gross_profit: Decimal
    net_profit_before_tax: Decimal
    cash_inflows: Decimal
    cash_outflows: Decimal
    net_cash_flow: Decimal
    outstanding_collections: Decimal
    outstanding_payables: Decimal = Decimal('0')
    transaction_count: int
    source: Literal['persisted_records'] = 'persisted_records'

class WorkRequestCreate(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(default='', max_length=4000)
    priority: Literal['low', 'normal', 'high', 'urgent'] = 'normal'
    due_date: date | None = None
    customer_id: int | None = None
    order_id: int | None = None
    assigned_to_id: int | None = None

class WorkRequestUpdate(BaseModel):
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(default='', max_length=4000)
    priority: Literal['low', 'normal', 'high', 'urgent'] = 'normal'
    due_date: date | None = None
    customer_id: int | None = None
    order_id: int | None = None
    assigned_to_id: int | None = None

class WorkRequestStatusChange(BaseModel):
    status: Literal['accepted', 'in_progress', 'needs_information', 'blocked', 'completed']
    note: str = Field(default='', max_length=2000)

class WorkRequestComment(BaseModel):
    note: str = Field(min_length=1, max_length=2000)

class WorkRequestActivityOut(BaseModel):
    id: int
    actor_id: int | None
    actor_name: str | None
    event_type: str
    from_status: str | None
    to_status: str | None
    note: str
    created_at: datetime

class WorkRequestOut(BaseModel):
    id: int
    title: str
    description: str
    priority: str
    status: str
    due_date: date | None
    customer_id: int | None
    order_id: int | None
    created_by_id: int
    created_by_name: str
    assigned_to_id: int | None
    assigned_to_name: str | None
    created_at: datetime
    updated_at: datetime
    activity: list[WorkRequestActivityOut] = Field(default_factory=list)

class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    request_id: int | None
    order_id: int | None = None
    event_type: str
    message: str
    read_at: datetime | None
    created_at: datetime

class CustomerMessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)

    @field_validator('message')
    @classmethod
    def message_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('Write a message before sending.')
        return value

class CustomerMessageOut(BaseModel):
    id: int
    customer_id: int
    customer_name: str
    customer_email: str | None
    sender_user_id: int
    sender_name: str
    sender_role: str
    message: str
    read_at: datetime | None
    created_at: datetime

class SupplierIn(BaseModel):
    name: str = Field(min_length=2,max_length=160)
    email: EmailStr | None = None
    phone: str | None = Field(default=None,max_length=32)
    address: str | None = None

class SupplierOut(SupplierIn):
    model_config=ConfigDict(from_attributes=True)
    id:int
    is_active:bool
    created_at:datetime

class SupplierUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    address: str | None = None
    is_active: bool | None = None

class SupplierPurchaseOrderItemIn(BaseModel):
    product_id: int = Field(gt=0)
    quantity_ordered: int = Field(gt=0, le=100000)
    unit_cost: Decimal = Field(ge=0, max_digits=14, decimal_places=2)

class SupplierPurchaseOrderIn(BaseModel):
    supplier_id: int = Field(gt=0)
    items: list[SupplierPurchaseOrderItemIn] = Field(min_length=1, max_length=100)
    tax_rate: Decimal = Field(default=Decimal('0'), ge=0, le=100, max_digits=5, decimal_places=2)
    notes: str = Field(default='', max_length=2000)
    expected_on: date | None = None
    idempotency_key: str = Field(min_length=8, max_length=96)

    @model_validator(mode='after')
    def unique_products(self):
        ids = [item.product_id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError('A product can appear only once on a purchase order.')
        return self

class PurchaseOrderItemOut(BaseModel):
    id: int
    product_id: int
    product_name: str
    sku: str | None
    quantity_ordered: int
    quantity_received: int
    unit_cost: Decimal

class SupplierPurchaseOrderOut(BaseModel):
    id: int
    order_number: str
    supplier_id: int
    supplier_name: str
    status: str
    approved_by_id: int | None = None
    approved_at: datetime | None = None
    subtotal: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    notes: str
    expected_on: date | None
    created_at: datetime
    items: list[PurchaseOrderItemOut]

class SupplierReceiptLineIn(BaseModel):
    item_id: int = Field(gt=0)
    quantity_received: int = Field(gt=0, le=100000)

class SupplierReceiptIn(BaseModel):
    reference: str = Field(min_length=3, max_length=96)
    items: list[SupplierReceiptLineIn] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def unique_items(self):
        ids = [item.item_id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError('A purchase order line can appear only once per receipt.')
        return self

class SupplierInvoiceIn(BaseModel):
    invoice_number: str = Field(min_length=2, max_length=96)
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    due_on: date | None = None

class SupplierInvoiceOut(BaseModel):
    id: int
    purchase_order_id: int
    supplier_id: int
    supplier_name: str
    invoice_number: str
    amount: Decimal
    amount_paid: Decimal
    outstanding_amount: Decimal
    due_on: date | None
    status: str
    created_at: datetime

class SupplierPaymentIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    payment_method: Literal['cash','card','upi','bank_transfer','other']
    idempotency_key: str = Field(min_length=8, max_length=72)
    paid_on: date

class SupplierPaymentOut(BaseModel):
    id: int
    invoice_id: int
    amount: Decimal
    payment_method: str
    idempotency_key: str
    transaction_id: int | None
    paid_on: date
    created_at: datetime

class ProductIn(BaseModel):
    name:str=Field(min_length=2,max_length=160)
    category:str=Field(default='General',max_length=80)
    sku:str|None=Field(default=None,max_length=64)
    quantity:int=Field(default=0,ge=0)
    reorder_level:int=Field(default=0,ge=0)
    purchase_price:Decimal=Field(default=Decimal('0'),ge=0,max_digits=14,decimal_places=2)
    selling_price:Decimal=Field(default=Decimal('0'),ge=0,max_digits=14,decimal_places=2)
    supplier_id:int|None=None

class ProductOut(ProductIn):
    model_config=ConfigDict(from_attributes=True)
    id:int
    is_active:bool

class InventoryMovementIn(BaseModel):
    quantity_delta:int
    reason:str=Field(min_length=2,max_length=160)
    unit_cost:Decimal|None=Field(default=None,ge=0,max_digits=14,decimal_places=2)
    reference:str|None=Field(default=None,max_length=96)

class OrderPaymentIn(BaseModel):
    amount: Decimal = Field(gt=Decimal('0'), max_digits=14, decimal_places=2)
    payment_method: Literal['cash','card','upi','bank_transfer','other']
    idempotency_key: str = Field(min_length=8, max_length=80)

class RepairPartUsageIn(BaseModel):
    product_id: int
    quantity: int = Field(gt=0, le=10000)
    unit_cost: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    reference: str = Field(min_length=8, max_length=96)
    note: str = Field(default='', max_length=1000)

class BusinessSettingsIn(BaseModel):
    business_name: str = Field(min_length=2, max_length=160)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=1000)
    currency: Literal['INR'] = 'INR'
    timezone: str = Field(default='Asia/Kolkata', min_length=1, max_length=80)

class BusinessSettingsOut(BusinessSettingsIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    updated_by_id: int | None
    updated_at: datetime
