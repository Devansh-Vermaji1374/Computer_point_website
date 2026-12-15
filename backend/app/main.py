from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .config import get_settings
from . import models
from .routers import admin, analytics, auth, budgets, categories, customer_messages, customers, files, inventory, orders, portal, purchasing, reports, requests, settings as settings_router, transactions

settings=get_settings()

@asynccontextmanager
async def lifespan(_app:FastAPI):
    settings.validate_startup()
    yield

app=FastAPI(title=settings.app_name,version='0.2.0',description='Role-protected business operations and financial record API. Financial amounts use decimal values.',lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=settings.origins,allow_credentials=True,allow_methods=['GET','POST','PATCH','DELETE'],allow_headers=['Authorization','Content-Type','Idempotency-Key'])
app.include_router(auth.router,prefix='/api/v1')
app.include_router(categories.router,prefix='/api/v1')
app.include_router(transactions.router,prefix='/api/v1')
app.include_router(customers.router,prefix='/api/v1')
app.include_router(orders.router,prefix='/api/v1')
app.include_router(budgets.router,prefix='/api/v1')
app.include_router(reports.router,prefix='/api/v1')
app.include_router(portal.router,prefix='/api/v1')
app.include_router(customer_messages.router,prefix='/api/v1')
app.include_router(files.router,prefix='/api/v1')
app.include_router(inventory.router,prefix='/api/v1')
app.include_router(purchasing.router,prefix='/api/v1')
app.include_router(admin.router,prefix='/api/v1')
app.include_router(requests.router,prefix='/api/v1')
app.include_router(analytics.router,prefix='/api/v1')
app.include_router(settings_router.router,prefix='/api/v1')

@app.get('/health',tags=['system'])
def health():
    return {'status':'ok','service':'computer-point-intelligence-api'}
