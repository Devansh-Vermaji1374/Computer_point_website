from fastapi import APIRouter

from ..audit import record_audit
from ..deps import AdminUser, Db
from ..models import BusinessSetting
from ..schemas import BusinessSettingsIn, BusinessSettingsOut

router = APIRouter(prefix='/settings', tags=['business settings'])


def _settings(db: Db) -> BusinessSetting:
    item = db.get(BusinessSetting, 1)
    if item is None:
        item = BusinessSetting(id=1, business_name='Computer Point', currency='INR', timezone='Asia/Kolkata')
        db.add(item)
        db.commit()
        db.refresh(item)
    return item


@router.get('', response_model=BusinessSettingsOut)
def get_settings(db: Db, _user: AdminUser):
    return _settings(db)


@router.put('', response_model=BusinessSettingsOut)
def update_settings(payload: BusinessSettingsIn, db: Db, user: AdminUser):
    item = _settings(db)
    for key, value in payload.model_dump().items():
        setattr(item, key, value)
    item.updated_by_id = user.id
    record_audit(db, user, 'update', 'business_settings', item.id)
    db.commit()
    db.refresh(item)
    return item
