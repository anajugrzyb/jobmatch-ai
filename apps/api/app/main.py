from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.job_routes import router as job_router
from app.api.v1.match_routes import router as match_router
from app.api.v1.profile_routes import router as profile_router
from app.api.v1.routes import router
from app.core.config import settings

app = FastAPI(title="JobMatch AI API", version="0.3.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
)
app.include_router(router)
app.include_router(profile_router)
app.include_router(job_router)
app.include_router(match_router)


@app.exception_handler(RequestValidationError)
async def matching_validation_error(request: Request, error: RequestValidationError):
    if request.url.path.startswith("/api/v1/matches/evaluations"):
        return JSONResponse(
            status_code=422,
            content={
                "detail": {
                    "code": "validation_error",
                    "message": "Invalid matching request.",
                }
            },
        )
    return await request_validation_exception_handler(request, error)
