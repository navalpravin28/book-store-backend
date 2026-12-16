from __future__ import annotations

from datetime import date, timedelta

from app.core.exception import BadRequestException, ConflictException, ForbiddenException, NotFoundException
from app.core.utils import day_start_utc, escape_regex, to_object_id, utcnow
from app.schema.orderSchema import TRANSITIONS, OrderCancel, OrderCreate, OrderStatusUpdate
from app.services.auditService import AuditService

# statuses that have already consumed stock
STOCK_CONSUMED = {"order_taken", "shipping", "delivered"}


class OrderService:
    def __init__(self, db):
        self.db = db
        self.col = db.orders
        self.books = db.books
        self.audit = AuditService(db)

    # ---------------------------------------------------------------- viewer
    async def create(self, data: OrderCreate, user: dict) -> dict:
        book_oid = to_object_id(data.bookId)
        book = await self.books.find_one({"_id": book_oid}, {"name": 1, "price": 1, "stock": 1})
        if not book:
            raise NotFoundException("Book not found")
        if book.get("stock", 0) < 1:
            raise ConflictException("Book is out of stock")

        now = utcnow()
        doc = {
            "userId": user["_id"],
            "bookId": book_oid,
            "bookName": book["name"],
            "bookPrice": book["price"],
            "quantity": data.quantity,
            "totalPrice": round(book["price"] * data.quantity, 2),
            "phone": data.phone,
            "address": data.address,
            "status": "pending",
            "cancelReason": None,
            "statusHistory": [{"status": "pending", "changedAt": now, "note": None}],
            "createdAt": now,
            "updatedAt": now,
        }
        result = await self.col.insert_one(doc)
        await self.audit.log(user["id"], "order.create", "order", str(result.inserted_id),
                             {"bookId": data.bookId, "quantity": data.quantity})
        return await self.col.find_one({"_id": result.inserted_id})

    async def get_mine(self, order_id: str, user: dict) -> dict:
        doc = await self.col.find_one({"_id": to_object_id(order_id)})
        if not doc:
            raise NotFoundException("Order not found")
        if doc["userId"] != user["_id"]:
            raise ForbiddenException()
        return doc

    async def list_mine(self, user: dict, *, page: int, limit: int, status: str | None) -> dict:
        query: dict = {"userId": user["_id"]}
        if status:
            query["status"] = status
        total = await self.col.count_documents(query)
        cursor = self.col.find(query).sort("createdAt", -1).skip((page - 1) * limit).limit(limit)
        return {"items": [d async for d in cursor], "total": total, "page": page, "limit": limit}

    async def cancel_mine(self, order_id: str, data: OrderCancel, user: dict) -> dict:
        doc = await self.get_mine(order_id, user)
        if doc["status"] != "pending":
            raise ConflictException("Only pending orders can be cancelled by the viewer")
        return await self._apply_status(doc, "cancelled", data.reason, actor_id=user["id"])

    # ---------------------------------------------------------------- admin
    async def get(self, order_id: str) -> dict:
        doc = await self.col.find_one({"_id": to_object_id(order_id)})
        if not doc:
            raise NotFoundException("Order not found")
        return doc

    async def list_all(self, *, page: int, limit: int, status: str | None,
                       user_id: str | None, book_id: str | None,
                       date_from: date | None, date_to: date | None) -> dict:
        query: dict = {}
        if status:
            query["status"] = status
        if user_id:
            query["userId"] = to_object_id(user_id)
        if book_id:
            query["bookId"] = to_object_id(book_id)
        if date_from or date_to:
            rng: dict = {}
            if date_from:
                rng["$gte"] = day_start_utc(date_from)
            if date_to:
                rng["$lt"] = day_start_utc(date_to + timedelta(days=1))
            query["createdAt"] = rng
        total = await self.col.count_documents(query)
        cursor = self.col.find(query).sort("createdAt", -1).skip((page - 1) * limit).limit(limit)
        return {"items": [d async for d in cursor], "total": total, "page": page, "limit": limit}

    async def update_status(self, order_id: str, data: OrderStatusUpdate, admin: dict) -> dict:
        doc = await self.get(order_id)
        current = doc["status"]
        new_status = data.status

        if new_status not in TRANSITIONS.get(current, []):
            raise ConflictException(f"Cannot move order from '{current}' to '{new_status}'")

        # moving TO order_taken → reduce stock atomically
        if new_status == "order_taken":
            qty = doc["quantity"]
            updated_book = await self.books.find_one_and_update(
                {"_id": doc["bookId"], "stock": {"$gte": qty}},
                {"$inc": {"stock": -qty}, "$set": {"updatedAt": utcnow()}},
            )
            if not updated_book:
                raise ConflictException("Not enough stock to confirm this order")

        # moving FROM a stock-consumed state TO cancelled → restore stock
        if new_status == "cancelled" and current in STOCK_CONSUMED:
            await self.books.update_one(
                {"_id": doc["bookId"]},
                {"$inc": {"stock": doc["quantity"]}, "$set": {"updatedAt": utcnow()}},
            )

        cancel_reason = data.note if new_status == "cancelled" else None
        return await self._apply_status(doc, new_status, cancel_reason, actor_id=admin["id"])

    async def delete(self, order_id: str, admin: dict) -> None:
        doc = await self.col.find_one_and_delete({"_id": to_object_id(order_id)})
        if not doc:
            raise NotFoundException("Order not found")
        await self.audit.log(admin["id"], "order.delete", "order", order_id)

    # ---------------------------------------------------------------- helper
    async def _apply_status(self, doc: dict, new_status: str, reason: str | None, actor_id: str) -> dict:
        now = utcnow()
        entry = {"status": new_status, "changedAt": now, "note": reason}
        update: dict = {
            "$set": {"status": new_status, "updatedAt": now},
            "$push": {"statusHistory": entry},
        }
        if new_status == "cancelled":
            update["$set"]["cancelReason"] = reason
        await self.col.update_one({"_id": doc["_id"]}, update)
        await self.audit.log(actor_id, f"order.{new_status}", "order", str(doc["_id"]))
        return await self.col.find_one({"_id": doc["_id"]})
