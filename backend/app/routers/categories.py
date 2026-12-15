from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from ..audit import record_audit
from ..deps import AdminUser, Db, FinanceUser
from ..models import Category
from ..schemas import CategoryIn, CategoryOut

router = APIRouter(prefix='/categories', tags=['financial setup'])

@router.get('', response_model=list[CategoryOut])
def list_categories(db: Db, _user: FinanceUser, kind: str | None = None):
    query=select(Category).where(Category.is_active.is_(True)).order_by(Category.name)
    if kind: query=query.where(Category.kind==kind)
    return db.scalars(query).all()

@router.post('', response_model=CategoryOut, status_code=201)
def create_category(payload: CategoryIn, db: Db, user: AdminUser):
    if db.scalar(select(Category).where(Category.name == payload.name)): raise HTTPException(409, 'Category name already exists.')
    item=Category(**payload.model_dump()); db.add(item); db.flush()
    record_audit(db,user,'create','category',item.id,{'name':item.name,'kind':item.kind})
    db.commit(); db.refresh(item); return item
