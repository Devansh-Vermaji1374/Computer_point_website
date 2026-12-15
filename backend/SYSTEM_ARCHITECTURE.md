# Computer Point Intelligence architecture and workflows

This diagram documents the current local implementation; hosted PostgreSQL/RLS and private storage still require verification.

## System architecture

```mermaid
flowchart LR
  Admin[Administrator UI]
  Manager[Manager UI]
  Worker[Worker workspace]
  Customer[Customer portal]
  Frontend[React + TypeScript + Vite]
  API[FastAPI REST API\nJWT authentication + role checks]
  DB[(SQLAlchemy database\nLocal SQLite / configured PostgreSQL)]
  Storage[(Private Supabase Storage\nHosted verification pending)]
  Admin --> Frontend
  Manager --> Frontend
  Worker --> Frontend
  Customer --> Frontend
  Frontend -->|Bearer token + JSON| API
  API --> DB
  API -->|server-side credentials only| Storage
```

## Role permissions

| Role | Access summary |
|---|---|
| Administrator | All application modules, finance, settings, team and operational records. |
| Manager | CRM and operational workflows, orders/repairs, inventory and permitted activity; finance/settings are restricted. |
| Worker | Assigned requests, repairs, printing and form-filling orders; updates only assigned records and linked private documents; no CRM browse or finance access. |
| Customer | Own profile, repair, printing and form-filling timelines/documents, and private conversation with business staff; other customer data and business modules are excluded. |

## Admin → worker → customer repair workflow

```mermaid
sequenceDiagram
  participant A as Admin/Manager
  participant API as FastAPI
  participant DB as Database
  participant W as Assigned Worker
  participant C as Customer Portal
  A->>API: Create customer / select CRM customer
  A->>API: Create repair + estimate + worker assignment
  API->>DB: Save order, assignment history, status event and invoice/advance ledger links
  API-->>W: Persisted assignment notification
  W->>API: Accept and update status / notes
  API->>DB: Save status events and audit trail
  API-->>A: Updated repair visible in management view
  API-->>C: Customer-visible timeline event only
  A->>API: Record payment
  API->>DB: Save idempotent payment and update outstanding invoice
  C->>API: Request own repairs
  API-->>C: Return own customer-visible timeline (private notes filtered)
  API->>DB: Generate a unique random tracking token for every repair
  C->>API: Scan QR at /track/{token} (public, read-only capability link)
  API->>DB: Select the repair and customer-visible events for that token only
  API-->>C: Show safe status, completion report and repair photos
  W->>API: Submit diagnosis, parts used, test results and optional before/after photos
  API->>DB: Persist report and status event; keep private work note separate
  API-->>A: Show completion report and repair history
  API-->>C: Show report and customer-facing timeline
```

## Business operations flow

```mermaid
flowchart TD
  Supplier[Supplier]
  PurchaseOrder[Purchase order + item lines]
  Receipt[Partial/full receipt]
  Invoice[Supplier invoice + payable]
  SupplierPayment[Supplier payment]
  Customer[Customer CRM profile]
  Service[Repair / service order]
  OrderLines[Order item lines]
  Fulfillment[Fulfillment / return stock movements]
  Assignment[Worker assignment + request queue]
  Work[Worker progress + customer-visible events]
  Inventory[Stock movements + repair parts]
  Payment[Order payment / invoice balance]
  Ledger[Persisted transactions]
  Analytics[Dashboard, P&L, cash flow, budget actuals]
  Reports[CSV transaction export]
  Supplier --> PurchaseOrder --> Receipt --> Inventory
  PurchaseOrder --> Invoice --> SupplierPayment --> Ledger
  Customer --> Service
  Service --> OrderLines --> Fulfillment --> Inventory
  Service --> Assignment --> Work
  Work --> Inventory
  Service --> Payment --> Ledger
  Inventory --> Ledger
  Ledger --> Analytics --> Reports
```

## Printing and form-filling workflow

```mermaid
sequenceDiagram
  participant Staff as Administrator/Manager
  participant API as FastAPI
  participant DB as Database
  participant Worker as Assigned employee
  participant Customer as Customer portal
  Staff->>API: Select CRM customer, choose service and price rule
  Staff->>API: Submit printing specifications or application details/checklist
  API->>DB: Save order, service details, initial status and assignment history
  API-->>Worker: Persist assignment notification
  Worker->>API: Process, update checklist/status and add private note
  API->>DB: Save status events, checklist and audit records
  API-->>Customer: Expose customer-facing update only
  Worker->>API: Complete quality/review and mark ready/delivered
  Staff->>API: Record payment
  API->>DB: Save idempotent payment and ledger entry
  Customer->>API: Read own order timeline or upload linked document
```

Supplier purchase orders start in `pending_approval`. An administrator or manager records approval before receipts can post stock movements. Partial and final receipts are reference-idempotent; supplier invoices maintain payable balances, and supplier payments create linked expenses once per payment.

## Customer ↔ business conversation

```mermaid
sequenceDiagram
  participant C as Customer portal
  participant API as FastAPI
  participant DB as Database
  participant Staff as Admin/Manager insights inbox
  C->>API: Send private customer message
  API->>DB: Persist message under the linked customer profile
  API->>DB: Notify active administrators and managers
  Staff->>API: Open Customer insights conversation
  API->>DB: Return only staff-visible inbox messages and mark inbound unread messages read
  Staff->>API: Reply to the selected customer
  API->>DB: Persist staff reply and audit event
  C->>API: Refresh own message thread
  API-->>C: Return messages for the linked customer profile only
```

## Current database relationship overview

```mermaid
erDiagram
  USERS ||--o| CUSTOMERS : portal_link
  CUSTOMERS ||--o{ ORDERS : owns
  USERS o|--o{ ORDERS : assigned_worker
  ORDERS ||--o{ ORDER_STATUS_EVENTS : timeline
  ORDERS ||--o{ DOCUMENTS : repair_photos
  ORDERS ||--|{ ORDER_ITEMS : contains
  PRODUCTS ||--o{ ORDER_ITEMS : sold_product
  ORDERS ||--o{ ORDER_STOCK_RETURNS : has_returns
  ORDER_STOCK_RETURNS ||--|{ ORDER_STOCK_RETURN_ITEMS : contains
  ORDER_ITEMS ||--o{ ORDER_STOCK_RETURN_ITEMS : returned_line
  ORDERS ||--o{ REPAIR_ASSIGNMENT_HISTORY : assignments
  CUSTOMERS ||--o{ CUSTOMER_MESSAGES : conversation
  USERS ||--o{ CUSTOMER_MESSAGES : sends
  ORDERS ||--o| SERVICE_ORDER_DETAILS : typed_service_specification
  USERS ||--o{ SERVICE_PRICING_RULES : creates_or_updates
  ORDERS ||--o{ REPAIR_PART_USAGE : consumes
  PRODUCTS ||--o{ REPAIR_PART_USAGE : used_product
  PRODUCTS ||--o{ INVENTORY_MOVEMENTS : stock_history
  SUPPLIERS o|--o{ PRODUCTS : supplies
  SUPPLIERS ||--o{ SUPPLIER_PURCHASE_ORDERS : receives_orders
  SUPPLIER_PURCHASE_ORDERS ||--|{ SUPPLIER_PURCHASE_ORDER_ITEMS : contains
  PRODUCTS ||--o{ SUPPLIER_PURCHASE_ORDER_ITEMS : ordered_product
  SUPPLIER_PURCHASE_ORDERS ||--o{ SUPPLIER_RECEIPTS : partial_delivery
  SUPPLIER_RECEIPTS ||--|{ SUPPLIER_RECEIPT_ITEMS : records
  SUPPLIER_PURCHASE_ORDER_ITEMS ||--o{ SUPPLIER_RECEIPT_ITEMS : received_quantity
  SUPPLIER_PURCHASE_ORDERS ||--o{ SUPPLIER_INVOICES : billed_by
  SUPPLIERS ||--o{ SUPPLIER_INVOICES : invoices
  SUPPLIER_INVOICES ||--o{ SUPPLIER_PAYMENTS : settled_by
  TRANSACTIONS o|--o| SUPPLIER_PAYMENTS : linked_expense
  ORDERS ||--o{ TRANSACTIONS : invoice_and_payments
  CUSTOMERS ||--o{ TRANSACTIONS : customer_ledger
  CATEGORIES o|--o{ TRANSACTIONS : category
  USERS ||--o{ AUDIT_LOGS : actor
  USERS ||--o{ NOTIFICATIONS : recipient
  USERS ||--o{ WORK_REQUESTS : assigned_worker
  CUSTOMERS o|--o{ WORK_REQUESTS : related_customer
  ORDERS o|--o{ WORK_REQUESTS : related_order
  USERS ||--o{ DOCUMENTS : uploader
  CUSTOMERS o|--o{ DOCUMENTS : linked_customer
  ORDERS o|--o{ DOCUMENTS : linked_order
```

## Repair QR and completion report

Migration `0014_repair_tracking_and_reports` stores an unguessable per-repair tracking token plus diagnosis, parts-used and test-results fields on `orders`. Existing repair records receive distinct tokens during migration; no customer or repair history is removed. The public `/api/v1/portal/track/{token}` endpoint is read-only and returns only the repair ticket, device label, customer-visible events, customer-facing completion report and signed repair-image URLs. It does not include customer contacts, serial numbers, estimates, or internal notes. PostgreSQL row policies scope public reads to the supplied token and customer-visible timeline rows. Signed images use the private `repair-images` bucket and expire after one hour.

Workers can mark repairs complete only after entering a diagnosis, parts-used statement, and test results. Their private work note stays in the internal audit/status history. Optional before/after images are uploaded to private storage and linked to the repair. The worker, admin, signed-in customer, and QR tracker receive the appropriate view of the completion report.

The database represents supplier purchase orders, approval, item lines, receipt batches, invoices, and payments. Supplier payment expenses are recognized in the ledger when paid; invoice balances track payables. Sales order lines persist product, quantity, discounts, tax and totals. Delivered orders create idempotent stock movements; managers can authorize partial returns with reference idempotency. Printing/form-filling specifications live in `service_order_details`, and configurable prices live in `service_pricing_rules`; the existing order, status, assignment, payment, document and ledger records are reused. Local SQLite behavior is covered by tests. Hosted PostgreSQL policies and Supabase private storage still require a separate configured environment verification.
