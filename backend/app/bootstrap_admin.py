import getpass
import importlib.machinery
import sys

# Prefer SQLAlchemy's Python modules where Windows App Control blocks its
# optional compiled extension modules.
sys.path_hooks.insert(
    0,
    importlib.machinery.FileFinder.path_hook(
        (importlib.machinery.SourceFileLoader, importlib.machinery.SOURCE_SUFFIXES),
        (importlib.machinery.SourcelessFileLoader, importlib.machinery.BYTECODE_SUFFIXES),
        (importlib.machinery.ExtensionFileLoader, importlib.machinery.EXTENSION_SUFFIXES),
    ),
)
sys.path_importer_cache.clear()

from sqlalchemy import select
from .db import Base, engine, SessionLocal
from .models import User
from .security import hash_password

def main():
    Base.metadata.create_all(engine)
    email=input('Administrator email: ').strip().lower()
    name=input('Administrator name: ').strip()
    password=getpass.getpass('Password (12+ characters): ')
    if len(password)<12: raise SystemExit('Password must be at least 12 characters.')
    with SessionLocal() as db:
        existing=db.scalar(select(User).where(User.email==email))
        if existing:
            raise SystemExit('That account already exists. Use an authorized account provisioning workflow.')
        user=User(email=email,full_name=name,password_hash=hash_password(password),role='super_admin')
        db.add(user);db.commit()
        print(f'Super admin {email} created. Store credentials securely.')

if __name__=='__main__': main()
