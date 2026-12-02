import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError

from app.config import cors_origins
from app.database import DatabaseConfigurationError
from app.routes import customer_voice, health, ml, orders, telegram

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(
    title="CakeAI Owner API",
    description="Confirmed cake orders from Vapi and the owner dashboard.",
    version="1.0.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(
        dict.fromkeys(
            [
                *cors_origins(),
                "http://localhost:5173",
                "http://127.0.0.1:5173",
                "http://localhost:5174",
                "http://127.0.0.1:5174",
            ]
        )
    ),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Vapi-Secret",
        "X-Telegram-Bot-Api-Secret-Token",
        "X-Telegram-Voice-Token",
    ],
)
app.include_router(health.router)
app.include_router(orders.router)
app.include_router(telegram.router)
app.include_router(customer_voice.router)
app.include_router(ml.router)


async def database_error_handler(request, exc: Exception) -> JSONResponse:
    logging.getLogger(__name__).exception("MongoDB operation failed", exc_info=exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "MongoDB is unavailable or not configured. Check the backend database settings."},
    )


app.add_exception_handler(PyMongoError, database_error_handler)
app.add_exception_handler(DatabaseConfigurationError, database_error_handler)


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {"name": "CakeAI Owner API", "docs": "/docs", "health": "/api/health"}
