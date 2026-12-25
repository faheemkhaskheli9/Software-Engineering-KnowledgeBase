---
title: Design e-commerce checkout and inventory
category: case-studies
tags: [e-commerce, checkout, inventory, reservation, oversell, flash-sale, cart, saga, case-study]
use_cases:
  - "practice the Amazon or online shop system design interview question"
  - "we sold more items than we had in stock"
  - "survive a flash sale where thousands want the last hundred units"
  - "customers paid but no order was created"
  - "decide when to reserve stock: cart, checkout or payment"
status: draft
last_verified: 2026-12-25
sources:
  - https://docs.stripe.com/checkout/fulfillment
  - https://dev.to/stripe/building-an-ecommerce-store-33-webhook-endpoints-and-fulfillment-260j
  - "Designing Data-Intensive Applications (Martin Kleppmann), 2017, ch. 7 and 9"
---

# Design e-commerce checkout and inventory

## Summary
Browsing a shop is a read problem that caches solve. Checkout is a consistency problem: price, stock, payment and order must agree although they live in different systems and any step can fail. Reserve stock in one atomic database statement for a limited time when checkout starts, take the payment, then turn the reservation into a sale. Drive the order through an explicit state machine, make every step safe to repeat, and reconcile with the payment provider on a schedule. Paying itself is covered in [[design-payment-system]].

## Key concepts
- **On hand, reserved, available:** units in the warehouse; units promised to open checkouts; the difference, which is all you may sell.
- **Reservation (hold):** a promise with an expiry time. Without one, abandoned checkouts lock stock for ever.
- **Oversell:** accepting more orders than stock, typically by reading a number and later writing the decreased value (a lost update).
- **Conditional update:** `UPDATE ... SET reserved = reserved + :q WHERE sku = :s AND on_hand - reserved >= :q`. One statement checks and changes; zero affected rows means sold out.
- **Order snapshot:** the order copies name, price, tax and address. Later catalogue changes must not alter it.
- **Saga:** a series of local transactions with a compensating action for each ([[distributed-transactions-and-sagas]]).
- **Fulfilment:** acting on a paid order. Stripe's guide states that the function must tolerate being called several times, possibly at once, for the same session.
- **SKU:** the smallest sellable unit, such as one size in one colour.

## When to use / scenarios
Use it for shops, spare parts, grocery slots, and any sale of countable stock. For seats with individual identity, see [[design-ticket-booking]].
**When NOT to:** a small shop should use a hosted platform. Digital goods without a stock limit need no reservations. For made-to-order goods, promise a delivery date instead of a quantity.

## How it works / example

### 1. Requirements
**Functional:** catalogue, cart, prices with discounts and tax, stock reservation, payment, order tracking, cancel and return.
**Non-functional:** never charge without an order; oversell only where the business accepts it; browsing keeps working when checkout is down; survive bursts; an audit trail for money and stock.

### 2. Estimation (assumptions)
- 10 million visits a day with 20 page views: 200 million views, about 2,300 per second, and 10 times that at the peak. Mostly CDN and cache hits.
- 3% of visits order: 300,000 a day, about 3.5 per second and 35 at the peak. One relational database handles this easily.
- The exception is a flash sale: 100,000 people press "buy" within 10 seconds for one SKU, which is 10,000 attempts per second on one row.

### 3. API
```
PUT  /carts/{id}/items/{sku}   {quantity}
POST /checkouts                {cart_id}    Idempotency-Key  -> reserved until 12:15, exact total
POST /checkouts/{id}/pay                    Idempotency-Key  -> redirect to the provider
POST /webhooks/payments        signed by the provider        -> 200 after a durable write
GET  /orders/{id}
```

### 4. Data model
```
inventory   (sku, location, on_hand, reserved, CHECK (reserved >= 0 AND on_hand >= reserved))
reservation (checkout_id, sku, quantity, expires_at, status)     PK (checkout_id, sku)
orders      (id, customer_id, state, currency, total_cents, address_snapshot, created_at)
order_line  (order_id, sku, name_snapshot, unit_cents, quantity)
stock_ledger(id, sku, delta, reason, ref, at)                    append-only
outbox      (id, event, payload, published_at)
```

### 5. Architecture
```
 browser -> CDN/cache -> catalogue + search            (eventually consistent, fast)
        \-> cart (key-value, TTL)
        \-> checkout -> [reserve stock + create order + outbox]  one DB transaction
                              |                                       |
                              v                                       v
                       payment provider --webhook--> order state   events -> warehouse, email, search
        expiry job: releases holds       reconciliation job: provider list == our orders
```
```
 order:  pending_payment --paid--> paid --> packed --> shipped --> delivered
              | expired/failed       | refund
              v                      v
          cancelled               refunded
```

### 6. Reservation and payment events in SQL

```python
import sqlite3

db = sqlite3.connect(":memory:", isolation_level=None)
db.executescript("""
CREATE TABLE inventory(sku TEXT PRIMARY KEY, on_hand INT, reserved INT DEFAULT 0,
                       CHECK (reserved >= 0 AND on_hand >= reserved));
CREATE TABLE orders(id TEXT PRIMARY KEY, state TEXT, total INT, expires_at INT);
CREATE TABLE reservation(order_id TEXT, sku TEXT, qty INT, PRIMARY KEY(order_id, sku));
CREATE TABLE seen_event(id TEXT PRIMARY KEY);
CREATE TABLE outbox(event TEXT, order_id TEXT);
""")

class Tx:                                             # BEGIN IMMEDIATE ... COMMIT / ROLLBACK
    def __enter__(self): db.execute("BEGIN IMMEDIATE")
    def __exit__(self, kind, *_): db.execute("ROLLBACK" if kind else "COMMIT")

class SoldOut(Exception):
    pass

def hold(order_id, lines):
    for sku, qty in sorted(lines.items()):            # same lock order avoids deadlocks
        changed = db.execute("""UPDATE inventory SET reserved = reserved + ?
                                WHERE sku = ? AND on_hand - reserved >= ?""", (qty, sku, qty))
        if changed.rowcount == 0:
            raise SoldOut(sku)

def checkout(order_id, lines, total, now, ttl=900):
    with Tx():
        if db.execute("SELECT 1 FROM orders WHERE id=?", (order_id,)).fetchone():
            return "already created"                  # retry with the same key
        hold(order_id, lines)
        db.execute("INSERT INTO orders VALUES(?,?,?,?)",
                   (order_id, "pending_payment", total, now + ttl))
        db.executemany("INSERT INTO reservation VALUES(?,?,?)",
                       [(order_id, s, q) for s, q in lines.items()])
    return "reserved"

def lines_of(order_id):
    return dict(db.execute("SELECT sku, qty FROM reservation WHERE order_id=?", (order_id,)))

def expire(now):
    with Tx():
        for (oid,) in db.execute("""SELECT id FROM orders WHERE state='pending_payment'
                                    AND expires_at <= ?""", (now,)).fetchall():
            for sku, qty in lines_of(oid).items():
                db.execute("UPDATE inventory SET reserved = reserved - ? WHERE sku=?", (qty, sku))
            db.execute("UPDATE orders SET state='cancelled' WHERE id=?", (oid,))

def ship_stock(order_id):
    for sku, qty in lines_of(order_id).items():
        db.execute("""UPDATE inventory SET on_hand = on_hand - ?, reserved = reserved - ?
                      WHERE sku=?""", (qty, qty, sku))
    db.execute("UPDATE orders SET state='paid' WHERE id=?", (order_id,))
    db.execute("INSERT INTO outbox VALUES('order_paid', ?)", (order_id,))

def payment_succeeded(event_id, order_id, amount):
    with Tx():
        if db.execute("INSERT OR IGNORE INTO seen_event VALUES(?)", (event_id,)).rowcount == 0:
            return "duplicate event"
        state, total = db.execute("SELECT state, total FROM orders WHERE id=?",
                                  (order_id,)).fetchone()
        if amount != total:
            return "needs review"
        if state == "pending_payment":
            ship_stock(order_id)
            return "paid"
        if state == "cancelled":                      # money arrived after the hold expired
            db.execute("SAVEPOINT retry")
            try:
                hold(order_id, lines_of(order_id))
                ship_stock(order_id)
                return "paid late"
            except SoldOut:
                db.execute("ROLLBACK TO retry")       # undo a partly restored hold
                db.execute("INSERT INTO outbox VALUES('refund_needed', ?)", (order_id,))
                return "refund"
        return "ignored"

db.execute("INSERT INTO inventory(sku, on_hand) VALUES('mug', 3), ('pen', 1)")
assert checkout("o1", {"mug": 2}, 2000, now=0) == "reserved"
assert checkout("o1", {"mug": 2}, 2000, now=1) == "already created"
try:
    checkout("o2", {"mug": 1, "pen": 5}, 900, now=0)
except SoldOut as e:
    print("sold out:", e)
stock = lambda: dict(db.execute("SELECT sku, on_hand || '/' || reserved FROM inventory"))
assert stock() == {"mug": "3/2", "pen": "1/0"}        # the failed checkout held nothing

assert payment_succeeded("evt1", "o1", 2000) == "paid"
assert payment_succeeded("evt1", "o1", 2000) == "duplicate event"
assert payment_succeeded("evt2", "o1", 2000) == "ignored"
assert stock()["mug"] == "1/0"

checkout("o3", {"mug": 1}, 1000, now=0)
expire(now=901)
checkout("o4", {"mug": 1}, 1000, now=902)             # the freed unit is sold to someone else
assert payment_succeeded("evt3", "o3", 1000) == "refund"
assert stock()["mug"] == "1/1"
print(db.execute("SELECT * FROM outbox").fetchall())
```

Set the provider's session to expire before your hold does. Late payments then become rare, though never impossible.

### 7. Flash sales
1. Serve the product page as static content, and show "sold out" from a cache.
2. Admit people through a waiting room, or a token bucket in front of checkout ([[rate-limiting]]).
3. Take units from an atomic counter in a cache first, and let only the winners reach the database, which still has the final word.
4. If one row remains too hot, split its stock into several bucket rows and look in another bucket when one is empty.
5. Limit quantity per customer, and expect bots.

## Trade-offs
- **Reserve in the cart, at checkout or at payment:** in the cart is friendly and lets idle carts block stock; at payment never blocks and disappoints people late. Checkout is the usual middle way.
- **Strict stock or planned overselling:** strict loses sales when the count is wrong; airlines and some shops oversell on purpose and compensate.
- **One database or a service each:** one transaction over order and stock is simple and correct. Split only when teams or load force it, and pay with a saga.
- **Authorise then capture, or charge at once:** capturing at dispatch avoids refunds for missing items; authorisations expire.

## Gotchas
- Fulfilling on the browser's return page. Users close tabs, so use the webhook, with the return page only as a faster hint.
- Trusting prices or totals sent by the browser.
- Checking the stock in one statement and decreasing it in another.
- Calling the payment provider inside a database transaction holds locks for seconds.
- Showing a cached "1 left" as a promise. Only the reservation is one.
- Rounding tax and discounts per line in one place and per order in another ([[floating-point-and-money]]).
- Returned goods go back on sale only after inspection, as their own ledger entry.
- Warehouse counts are wrong in reality: theft, damage, mistakes. Plan for corrections and for telling the customer.

## Related
- [[design-payment-system]] - ledger, idempotency and reconciliation
- [[design-ticket-booking]] - holding individual seats
- [[distributed-transactions-and-sagas]] - when stock, order and payment are separate services
- [[state-machines]] - legal order transitions
- [[transactions-and-isolation-levels]] - why the lost update happens

## References
- Stripe, Fulfill orders: https://docs.stripe.com/checkout/fulfillment
- Stripe on DEV, Webhook endpoints and fulfilment: https://dev.to/stripe/building-an-ecommerce-store-33-webhook-endpoints-and-fulfillment-260j
- Martin Kleppmann, *Designing Data-Intensive Applications* (2017)
