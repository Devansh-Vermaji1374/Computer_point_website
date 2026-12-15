from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from ..audit import record_audit
from ..deps import CurrentUser, Db
from ..models import Customer, User
from ..schemas import LoginIn, RegisterIn, TokenOut, UserOut
from ..security import create_access_token, hash_password, verify_password

router = APIRouter(prefix='/auth', tags=['authentication'])

@router.post('/register', response_model=TokenOut, status_code=201)
def register(payload: RegisterIn, db: Db):
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, 'An account with this email already exists.')
    customer=db.scalar(select(Customer).where(func.lower(Customer.email)==email))
    if customer is not None and not customer.is_active:
        raise HTTPException(403,'This customer profile is inactive. Contact the business to restore access.')
    if customer is None:
        customer=Customer(name=payload.full_name.strip(),email=email)
        db.add(customer);db.flush()
    user = User(email=email, full_name=payload.full_name.strip(), password_hash=hash_password(payload.password), role='customer',customer_id=customer.id)
    db.add(user); db.flush()
    record_audit(db, user, 'register', 'user', user.id)
    db.commit(); db.refresh(user)
    return TokenOut(access_token=create_access_token(str(user.id), user.role), user=user)

@router.post('/login', response_model=TokenOut)
def login(payload: LoginIn, db: Db):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, 'Email or password is incorrect.', headers={'WWW-Authenticate':'Bearer'})
    return TokenOut(access_token=create_access_token(str(user.id), user.role), user=user)

@router.get('/me', response_model=UserOut)
def me(user: CurrentUser):
    return user
