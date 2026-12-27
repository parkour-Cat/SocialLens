from fastapi import APIRouter

from . import data, export, health, history, internal, items, library, meta, platforms, research, resolve, storage, system, tasks, tracking

router = APIRouter(prefix="/api/v1")
# Fixed-path routers first: platforms.router has /{platform}/... catch-alls.
router.include_router(system.router)
router.include_router(health.router)
router.include_router(storage.router)
router.include_router(export.router)
router.include_router(tasks.router)
router.include_router(internal.router)
router.include_router(items.router)
router.include_router(library.router)
router.include_router(history.router)
router.include_router(resolve.router)
router.include_router(meta.router)
router.include_router(research.router)
router.include_router(tracking.router)
router.include_router(data.router)
router.include_router(platforms.router)

__all__ = ["router"]
