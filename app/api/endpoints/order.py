from datetime import date

from fastapi import APIRouter, Depends, Query, Response

from app.core.db import get_db
from app.core.security import get_current_user, require_admin
from app.core.utils import serialize_doc
from app.schema.commonSchema import ObjectIdStr, Paginated
from app.schema.orderSchema import OrderCancel, OrderCreate, OrderResponse, OrderStatus, OrderStatusUpdate
from app.services.orderService import OrderService

router = APIRouter()


# ================================================================ VIEWER
@router.post("", response_model=OrderResponse, status_code=201, summary="Place a COD order")
async def place_order(payload: OrderCreate, user: dict = Depends(get_current_user), db=Depends(get_db)):
    return serialize_doc(await OrderService(db).create(payload, user))


@router.get("/my", response_model=Paginated[OrderResponse], summary="List my orders")
async def my_orders(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    status: OrderStatus | None = None,
    user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    return serialize_doc(await OrderService(db).list_mine(user, page=page, limit=limit, status=status))


@router.get("/my/{order_id}", response_model=OrderResponse, summary="Track my order")
async def track_order(order_id: ObjectIdStr, user: dict = Depends(get_current_user), db=Depends(get_db)):
    return serialize_doc(await OrderService(db).get_mine(order_id, user))


@router.patch("/my/{order_id}/cancel", response_model=OrderResponse, summary="Cancel my order")
async def cancel_order(
    order_id: ObjectIdStr,
    payload: OrderCancel,
    user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    return serialize_doc(await OrderService(db).cancel_mine(order_id, payload, user))


# ================================================================ ADMIN
@router.get("", response_model=Paginated[OrderResponse], summary="[Admin] List all orders")
async def list_orders(
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    status: OrderStatus | None = None,
    userId: ObjectIdStr | None = None,
    bookId: ObjectIdStr | None = None,
    dateFrom: date | None = None,
    dateTo: date | None = None,
    admin: dict = Depends(require_admin),
    db=Depends(get_db),
):
    result = await OrderService(db).list_all(
        page=page, limit=limit, status=status,
        user_id=userId, book_id=bookId,
        date_from=dateFrom, date_to=dateTo,
    )
    return serialize_doc(result)


@router.get("/{order_id}", response_model=OrderResponse, summary="[Admin] Get one order")
async def get_order(order_id: ObjectIdStr, admin: dict = Depends(require_admin), db=Depends(get_db)):
    return serialize_doc(await OrderService(db).get(order_id))


@router.patch("/{order_id}/status", response_model=OrderResponse, summary="[Admin] Update order status")
async def update_order_status(
    order_id: ObjectIdStr,
    payload: OrderStatusUpdate,
    admin: dict = Depends(require_admin),
    db=Depends(get_db),
):
    return serialize_doc(await OrderService(db).update_status(order_id, payload, admin))


@router.delete("/{order_id}", status_code=204, summary="[Admin] Delete an order")
async def delete_order(order_id: ObjectIdStr, admin: dict = Depends(require_admin), db=Depends(get_db)):
    await OrderService(db).delete(order_id, admin)
    return Response(status_code=204)
