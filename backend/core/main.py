from core.domain import API_PREFIX
from core.db.database import engine
from core.db.models import Base
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from client.api import router as client_router
from auth.api import router as auth_router
from incasso.api import router as incasso_router
from scanner.api import router as scanner_router

ORIGINS = [
    # TODO: remove localhost when "production"
    # FastAPI dev server
    "http://localhost:8000",
    # Angular app
    "http://localhost:4200",
    # Postgres db
    "http://localhost:5173",
]

Base.metadata.create_all(bind=engine)

app = FastAPI()

# CORS answers preflights (which never carry `Authorization`) before any route
# runs, and adds its headers to the 401 raised by `get_current_user`.
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Every router but `auth` is protected by `get_current_user` on the router itself.
app.include_router(router=auth_router, prefix=API_PREFIX)
app.include_router(router=client_router, prefix=API_PREFIX)
app.include_router(router=incasso_router, prefix=API_PREFIX)
app.include_router(router=scanner_router, prefix=API_PREFIX)
