from fastapi import APIRouter

from app.api.v1 import api_keys, auth, documents, engines, health, jobs, results, users

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(api_keys.router)
api_router.include_router(documents.router)
api_router.include_router(results.router)
api_router.include_router(jobs.router)
api_router.include_router(engines.router)
