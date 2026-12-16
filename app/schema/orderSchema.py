import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schema.commonSchema import ObjectIdStr, SafeText, StrictModel

OrderStatus = Literal["pending", "order_taken", "shipping", "delivered", "cancelled"]

# valid forward transitions (admin)
TRANSITIONS: dict[str, list[str]] = {
    "pending":     ["order_taken", "cancelled"],
    "order_taken": ["shipping",    "cancelled"],
    "shipping":    ["delivered",   "cancelled"],
    "delivered":   [],
    "cancelled":   [],
}


class OrderCreate(StrictModel):
    bookId: ObjectIdStr
    quantity: int = Field(ge=1, le=5)
    phone: str
    address: SafeText = Field(min_length=10, max_length=300)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        v = re.sub(r"[\s\-]", "", v)
        if not re.fullmatch(r"\d{10}", v):
            raise ValueError("Enter a valid 10-digit mobile number")
        return v


class OrderCancel(StrictModel):
    reason: SafeText = Field(min_length=3, max_length=300)


class OrderStatusUpdate(StrictModel):
    status: Literal["order_taken", "shipping", "delivered", "cancelled"]
    note: SafeText | None = Field(default=None, max_length=300)


class StatusHistoryEntry(BaseModel):
    status: str
    changedAt: datetime
    note: str | None = None


class OrderResponse(BaseModel):
    id: str
    userId: str
    bookId: str
    bookName: str
    bookPrice: float
    quantity: int
    totalPrice: float
    phone: str
    address: str
    status: str
    cancelReason: str | None = None
    statusHistory: list[StatusHistoryEntry] = []
    createdAt: datetime
    updatedAt: datetime
