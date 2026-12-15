from typing import Annotated
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from .config import get_settings
from .db import get_db
from .models import User
from .security import decode_access_token

oauth2 = OAuth2PasswordBearer(tokenUrl='/api/v1/auth/login', auto_error=False)
Db = Annotated[Session, Depends(get_db)]

def current_user(token: Annotated[str | None, Depends(oauth2)], db: Db, request: Request) -> User:
    user = None
    if token is None:
        client_host = request.client.host if request.client else ''
        if get_settings().development_auth_enabled and client_host in {'127.0.0.1', '::1'}:
            user = db.scalar(select(User).where(User.role == 'super_admin', User.is_active.is_(True)).order_by(User.id).limit(1))
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Authentication is required.', headers={'WWW-Authenticate':'Bearer'})
    else:
        try:
            payload = decode_access_token(token)
            user_id = int(payload['sub'])
        except (ValueError, KeyError, TypeError):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Invalid authentication credentials.', headers={'WWW-Authenticate':'Bearer'})
        user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail='User account is inactive or unavailable.')
    if db.bind and db.bind.dialect.name == 'postgresql':
        db.execute(text("select set_config('app.user_role', :role, true), set_config('app.user_id', :user_id, true), set_config('app.customer_id', :customer_id, true)"), {'role':user.role,'user_id':str(user.id),'customer_id':str(user.customer_id or '')})
    return user

CurrentUser = Annotated[User, Depends(current_user)]

# Older local databases used these labels before roles were standardized.
# Treat them as their current equivalents at the authorization boundary.
ROLE_ALIASES = {
    'admin': 'super_admin',
    'administrator': 'super_admin',
    'superadmin': 'super_admin',
    'worker': 'employee',
}

def canonical_role(role: str) -> str:
    return ROLE_ALIASES.get(role.strip().lower(), role.strip().lower())

def require_roles(*roles: str):
    def check(user: CurrentUser) -> User:
        if canonical_role(user.role) not in {canonical_role(role) for role in roles}:
            accepted = ', '.join(roles)
            raise HTTPException(
                status_code=403,
                detail=f"Your signed-in role is '{user.role}'. This action requires: {accepted}.",
            )
        return user
    return check

AdminUser = Annotated[User, Depends(require_roles('super_admin'))]
FinanceUser = Annotated[User, Depends(require_roles('super_admin'))]
ManagerUser = Annotated[User, Depends(require_roles('super_admin', 'manager'))]
# Operational CRUD belongs to administrators and managers. Workers use only
# their assigned request and repair routes, which enforce record ownership.
StaffUser = ManagerUser
