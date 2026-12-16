# Order Feature API Guide

Cash-on-delivery orders for viewers. A valid viewer access token is required for
all order endpoints. The examples use the default prefix `/api/v1`.

## Base URL and authentication

```
API_BASE_URL = http://localhost:8000
Authorization: Bearer <accessToken>
```

Get the token from `POST /api/v1/auth/login`.  
All requests use `Content-Type: application/json`.

---

## Order status flow

```
pending → order_taken → shipping → delivered
pending → cancelled   (by viewer, with reason)
any     → cancelled   (by admin, with reason)
```

Status can only move **forward** (except cancellation).  
Admin drives all forward transitions; viewer can only cancel a `pending` order.

---

## Order object

```json
{
  "id": "6650c1a217cd9bf223598f10",
  "userId": "6650aab217cd9bf223598ee1",
  "bookId": "6650b12d17cd9bf223598ef0",
  "bookName": "Wings of Fire",
  "bookPrice": 250.0,
  "quantity": 2,
  "totalPrice": 500.0,
  "phone": "9876543210",
  "address": "12, Gandhi Street, Chennai - 600001",
  "status": "pending",
  "cancelReason": null,
  "statusHistory": [
    {
      "status": "pending",
      "changedAt": "2026-10-18T10:00:00Z",
      "note": null
    }
  ],
  "createdAt": "2026-10-18T10:00:00Z",
  "updatedAt": "2026-10-18T10:00:00Z"
}
```

- `bookName` and `bookPrice` are snapshots taken at order time (price changes later won't affect the order).
- `totalPrice` = `bookPrice × quantity`.
- `statusHistory` is an append-only log; each entry has `status`, `changedAt` (UTC ISO-8601), and an optional `note`.
- `cancelReason` is `null` unless the order is cancelled.

---

## Viewer APIs

### Place an order

```http
POST /api/v1/orders
Authorization: Bearer <viewerAccessToken>
Content-Type: application/json
```

Request:

```json
{
  "bookId": "6650b12d17cd9bf223598ef0",
  "quantity": 2,
  "phone": "9876543210",
  "address": "12, Gandhi Street, Chennai - 600001"
}
```

| Field      | Required | Rules                                      |
|------------|----------|--------------------------------------------|
| `bookId`   | yes      | Must be an existing book with stock > 0    |
| `quantity` | yes      | Integer 1 – 5                              |
| `phone`    | yes      | 10-digit mobile number                     |
| `address`  | yes      | 10 – 300 characters                        |

Response (`201 Created`) — full order object (see above).

> Stock is **not** reduced at this point. It is reduced when admin sets status to `order_taken`.

---

### List my orders

```http
GET /api/v1/orders/my?page=1&limit=20&status=pending
Authorization: Bearer <viewerAccessToken>
```

Query params:

| Param    | Default | Notes                                                              |
|----------|---------|--------------------------------------------------------------------|
| `page`   | 1       | Min 1                                                              |
| `limit`  | 20      | Min 1, max 100                                                     |
| `status` | —       | Optional filter: `pending`, `order_taken`, `shipping`, `delivered`, `cancelled` |

Response (`200 OK`):

```json
{
  "items": [ /* order objects */ ],
  "total": 5,
  "page": 1,
  "limit": 20
}
```

---

### Track a single order

```http
GET /api/v1/orders/my/{orderId}
Authorization: Bearer <viewerAccessToken>
```

Returns the full order object including `statusHistory`.  
Returns `404` if the order does not belong to the logged-in viewer.

---

### Cancel my order

```http
PATCH /api/v1/orders/my/{orderId}/cancel
Authorization: Bearer <viewerAccessToken>
Content-Type: application/json
```

Request:

```json
{
  "reason": "Changed my mind"
}
```

| Field    | Required | Rules              |
|----------|----------|--------------------|
| `reason` | yes      | 3 – 300 characters |

- Only allowed when current status is `pending`.
- Returns `409 Conflict` if the order is already past `pending`.

Response (`200 OK`) — updated order object with `status: "cancelled"` and `cancelReason` set.

---

## Admin APIs

### List all orders

```http
GET /api/v1/orders?page=1&limit=20&status=pending&userId=...&bookId=...&dateFrom=2026-10-01&dateTo=2026-10-31
Authorization: Bearer <adminAccessToken>
```

Query params:

| Param      | Default | Notes                                      |
|------------|---------|--------------------------------------------|
| `page`     | 1       | Min 1                                      |
| `limit`    | 20      | Min 1, max 100                             |
| `status`   | —       | Optional status filter                     |
| `userId`   | —       | Optional filter by viewer                  |
| `bookId`   | —       | Optional filter by book                    |
| `dateFrom` | —       | `YYYY-MM-DD` — filter by `createdAt` start |
| `dateTo`   | —       | `YYYY-MM-DD` — filter by `createdAt` end   |

Response (`200 OK`) — same paginated shape as viewer list.

---

### Get one order (admin)

```http
GET /api/v1/orders/{orderId}
Authorization: Bearer <adminAccessToken>
```

Returns the full order object for any order regardless of owner.

---

### Update order status

```http
PATCH /api/v1/orders/{orderId}/status
Authorization: Bearer <adminAccessToken>
Content-Type: application/json
```

Request:

```json
{
  "status": "order_taken",
  "note": "Confirmed by store"
}
```

| Field    | Required | Rules                                                        |
|----------|----------|--------------------------------------------------------------|
| `status` | yes      | One of `order_taken`, `shipping`, `delivered`, `cancelled`   |
| `note`   | no       | Optional note stored in `statusHistory` (max 300 characters) |

Allowed transitions:

| From         | To                                          |
|--------------|---------------------------------------------|
| `pending`    | `order_taken`, `cancelled`                  |
| `order_taken`| `shipping`, `cancelled`                     |
| `shipping`   | `delivered`, `cancelled`                    |
| `delivered`  | *(no further transitions)*                  |
| `cancelled`  | *(no further transitions)*                  |

- Moving to `order_taken` **reduces book stock** by the order quantity atomically.
- Moving to `cancelled` from `order_taken` or later **restores** the stock.
- Returns `409 Conflict` for an invalid transition.

Response (`200 OK`) — updated order object.

---

### Delete an order

```http
DELETE /api/v1/orders/{orderId}
Authorization: Bearer <adminAccessToken>
```

Hard deletes the order record.  
Response: `204 No Content`.

---

## Error responses

All errors follow the existing API shape:

```json
{
  "success": false,
  "message": "Order is already past pending and cannot be cancelled by viewer",
  "errors": []
}
```

| HTTP code | When                                                  |
|-----------|-------------------------------------------------------|
| `400`     | Validation error (bad field values)                   |
| `401`     | Missing or expired token                              |
| `403`     | Viewer trying to access another user's order or admin route |
| `404`     | Order or book not found                               |
| `409`     | Invalid status transition or not enough stock         |
| `422`     | Request body schema error                             |
