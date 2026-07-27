"""Web (HTML) routes — collected into a single APIRouter."""

from fastapi import APIRouter

from cerip.api.web import onboarding, pages

router = APIRouter()
router.include_router(pages.router)
router.include_router(onboarding.router)
