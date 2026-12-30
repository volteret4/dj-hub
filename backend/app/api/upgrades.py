"""Library songs that need a better version."""
from fastapi import APIRouter

from ..services import upgrades

router = APIRouter()


@router.get("/upgrades")
def flagged():
    return upgrades.flagged()
