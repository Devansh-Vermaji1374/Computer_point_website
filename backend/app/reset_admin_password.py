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

from .db import SessionLocal
from .models import User
from .security import hash_password


def main() -> None:
    email = input("Administrator email: ").strip().lower()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None or user.role != "super_admin":
            raise SystemExit("No administrator account found for that email.")

        password = getpass.getpass("New password (12+ characters): ")
        confirm = getpass.getpass("Confirm new password: ")
        if password != confirm:
            raise SystemExit("The passwords do not match.")
        if len(password) < 12:
            raise SystemExit("Password must be at least 12 characters.")

        user.password_hash = hash_password(password)
        db.commit()
        print("Administrator password updated.")


if __name__ == "__main__":
    main()
