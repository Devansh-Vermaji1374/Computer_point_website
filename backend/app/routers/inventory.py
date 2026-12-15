from datetime import date
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select
from ..audit import record_audit
from ..deps import Db, ManagerUser
from ..models import Category, InventoryMovement, Notification, Product, Supplier, Transaction, User
from ..schemas import InventoryMovementIn, ProductIn, ProductOut

router=APIRouter(tags=['inventory and suppliers'])

@router.get('/products',response_model=list[ProductOut])
def products(db:Db,_user:ManagerUser,low_stock:bool=False,limit:int=Query(200,ge=1,le=500)):
    query=select(Product).where(Product.is_active.is_(True)).order_by(Product.name).limit(limit)
    if low_stock:query=query.where(Product.quantity<=Product.reorder_level)
    return db.scalars(query).all()

@router.post('/products',response_model=ProductOut,status_code=201)
def create_product(payload:ProductIn,db:Db,user:ManagerUser):
    if payload.supplier_id and db.get(Supplier,payload.supplier_id) is None:raise HTTPException(404,'Supplier not found.')
    product=Product(**payload.model_dump());db.add(product);db.flush()
    if product.quantity:
        db.add(InventoryMovement(product_id=product.id,quantity_delta=product.quantity,reason='Opening stock',created_by_id=user.id))
    record_audit(db,user,'create','product',product.id,{'quantity':product.quantity});db.commit();db.refresh(product);return product

@router.post('/products/{product_id}/movements',status_code=201)
def stock_movement(product_id:int,payload:InventoryMovementIn,db:Db,user:ManagerUser):
    product=db.get(Product,product_id)
    if product is None or not product.is_active:raise HTTPException(404,'Product not found.')
    if payload.quantity_delta > 0 and payload.unit_cost is not None:
        if not payload.reference:
            raise HTTPException(422,'Add a purchase reference to record a stock purchase.')
        previous=db.scalar(select(InventoryMovement).where(InventoryMovement.product_id==product.id,InventoryMovement.reference==payload.reference))
        if previous:
            if previous.quantity_delta!=payload.quantity_delta or previous.unit_cost!=payload.unit_cost:
                raise HTTPException(409,'This stock reference was already used with different purchase details.')
            return {'id':previous.id,'product_id':product.id,'quantity':product.quantity,'quantity_delta':previous.quantity_delta,'reason':previous.reason,'replayed':True}
    balance=product.quantity+payload.quantity_delta
    if balance<0:raise HTTPException(422,'Stock movement cannot make inventory negative.')
    old_quantity=product.quantity
    product.quantity=balance
    movement=InventoryMovement(product_id=product.id,**payload.model_dump(),created_by_id=user.id)
    db.add(movement);db.flush()
    if payload.quantity_delta > 0 and payload.unit_cost is not None:
        category=db.scalar(select(Category).where(Category.name=='Inventory purchases'))
        if category is None:
            category=Category(name='Inventory purchases',kind='expense',classification='direct',is_fixed=False)
            db.add(category);db.flush()
        supplier=db.get(Supplier,product.supplier_id) if product.supplier_id else None
        db.add(Transaction(kind='expense',amount=payload.unit_cost*payload.quantity_delta,currency='INR',
            description=f"Inventory purchase: {product.name} · {supplier.name if supplier else 'supplier not specified'}",
            category_id=category.id,status='settled',cash_effective=True,occurred_on=date.today(),
            idempotency_key=f'inventory-purchase-{movement.id}',created_by_id=user.id))
    if old_quantity>product.reorder_level and balance<=product.reorder_level:
        recipients=db.scalars(select(User).where(User.role.in_(['super_admin','manager']),User.is_active.is_(True))).all()
        for recipient in recipients:
            db.add(Notification(user_id=recipient.id,actor_id=user.id,event_type='low_stock',
                message=f'Low stock: {product.name} has {balance} remaining (reorder at {product.reorder_level}).'))
    record_audit(db,user,'stock_movement','product',product.id,{'delta':payload.quantity_delta,'reason':payload.reason})
    db.commit();return {'id':movement.id,'product_id':product.id,'quantity':product.quantity,'quantity_delta':movement.quantity_delta,'reason':movement.reason}

@router.get('/products/{product_id}/movements')
def product_movements(product_id:int,db:Db,_user:ManagerUser):
    if db.get(Product,product_id) is None:raise HTTPException(404,'Product not found.')
    return [{'id':m.id,'quantity_delta':m.quantity_delta,'reason':m.reason,'unit_cost':m.unit_cost,'reference':m.reference,'created_at':m.created_at} for m in db.scalars(select(InventoryMovement).where(InventoryMovement.product_id==product_id).order_by(InventoryMovement.created_at.desc()))]

