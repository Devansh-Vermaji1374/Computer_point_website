import os
os.environ['DATABASE_URL']='sqlite://'
os.environ['JWT_SECRET']='test-secret-that-is-long-enough-for-local-test'
os.environ['APP_ENV']='development'
os.environ['LOCAL_DEV_AUTH']='false'
import pytest
from sqlalchemy.orm import sessionmaker
from app.db import Base,make_engine
from app import models

@pytest.fixture()
def db_session():
    engine=make_engine('sqlite://')
    Base.metadata.create_all(engine)
    Session=sessionmaker(bind=engine,expire_on_commit=False)
    db=Session()
    try:yield db
    finally:
        db.close();engine.dispose()
