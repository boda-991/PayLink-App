from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.authmiddleware import require_roles
from app.core.database import Database
from app.modules.fees.policy_store import read_policy, replace_policy
from app.modules.fees.pricing import FeePolicy
from app.modules.user.dtos import Role, UserDTO

router = APIRouter(prefix="/admin/fee-policy", tags=["Fees"])
Admin = Annotated[UserDTO, Depends(require_roles(Role.Admin))]


class UpdateFeePolicy(BaseModel):
    policy: FeePolicy
    reason: str = Field(min_length=1, max_length=1000)


@router.get("", response_model=FeePolicy)
def get_fee_policy(actor: Admin) -> FeePolicy:
    database = Database.get_instance()
    connection = database.get_conn()
    try:
        with connection:
            return read_policy(connection)
    finally:
        database.release_conn(connection)


@router.put("", response_model=FeePolicy)
def update_fee_policy(payload: UpdateFeePolicy, actor: Admin) -> FeePolicy:
    database = Database.get_instance()
    connection = database.get_conn()
    try:
        with connection:
            replace_policy(
                connection,
                actor_id=actor.user_id,
                policy=payload.policy,
                reason=payload.reason,
            )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    finally:
        database.release_conn(connection)
    return payload.policy
