from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from clients.redis import close_redis, init_redis
from database import close_pool, init_pool
from routers.predict import router as predict_router
from routers.users import router as user_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_pool()
    await init_redis()
    try:
        yield
    finally:
        await close_redis()
        await close_pool()


app = FastAPI(lifespan=lifespan)

app.include_router(user_router)
app.include_router(predict_router)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    _request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={"detail": exc.errors()},
    )


@app.get("/")
async def root():
    return {"message": "Hello World"}
