import os
import time
from datetime import datetime, timezone
from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import DictCursor
from pymongo import MongoClient, UpdateOne

load_dotenv()

SYNC_FILE = os.path.join(os.path.dirname(__file__), "last_sync.txt")
SYNC_INTERVAL = int(os.getenv("SYNC_INTERVAL", 60))
BATCH_SIZE = int(os.getenv("BATCH_SIZE", 5000))  

PG_HOST = os.getenv("POSTGRES_HOST", "postgres")
PG_DB = os.getenv("POSTGRES_DB")
PG_USER = os.getenv("POSTGRES_USER")
PG_PASSWORD = os.getenv("POSTGRES_PASSWORD")
PG_PORT = int(os.getenv("POSTGRES_PORT", 5432))

MONGO_HOST = os.getenv("MONGO_HOST", "mongodb")
MONGO_PORT = int(os.getenv("MONGO_PORT", 27017))
MONGO_DB = os.getenv("MONGO_DB")
MONGO_USER = os.getenv("MONGO_USER")
MONGO_PASSWORD = os.getenv("MONGO_PASSWORD")

def get_last_sync():
    if not os.path.exists(SYNC_FILE):
        return datetime(2000, 1, 1, tzinfo=timezone.utc)
    with open(SYNC_FILE, "r") as f:
        return datetime.fromisoformat(f.read().strip())

def save_last_sync():
    with open(SYNC_FILE, "w") as f:
        f.write(datetime.now(timezone.utc).isoformat())

def wait_for_postgres():
    while True:
        try:
            conn = psycopg2.connect(
                host=PG_HOST, database=PG_DB, user=PG_USER, password=PG_PASSWORD, port=PG_PORT
            )
            conn.close()
            print("PostgreSQL is ready!")
            break
        except psycopg2.OperationalError:
            print("PostgreSQL not ready, retrying in 5 seconds...")
            time.sleep(5)

def upsert_customers(mongo_coll, customers):
    if not customers:
        return
    ops = []
    for c in customers:
        doc = {
            "_id": c["id"],
            "name": c["name"],
            "email": c["email"],
            "orders": [],
            "synced_at": datetime.now(timezone.utc)
        }
        ops.append(UpdateOne({"_id": doc["_id"]}, {"$setOnInsert": doc}, upsert=True))
    mongo_coll.bulk_write(ops)
    print(f"Upserted {len(customers)} customers")

def upsert_products(mongo_coll, products):
    if not products:
        return
    ops = []
    for p in products:
        doc = {
            "_id": p["id"],
            "name": p["name"],
            "price": float(p["price"]),
            "deleted_at": p["deleted_at"],
            "created_at": p["created_at"]
        }
        ops.append(UpdateOne({"_id": doc["_id"]}, {"$set": doc}, upsert=True))
    mongo_coll.bulk_write(ops)
    print(f"Upserted {len(products)} products")

def upsert_orders(mongo_coll, orders, pg_cur):
    if not orders:
        return
    ops = []
    total = 0
    for o in orders:
        pg_cur.execute("""
            SELECT p.id, p.name, p.price, op.quantity
            FROM order_products op
            JOIN products p ON op.product_id = p.id
            WHERE op.order_id = %s
        """, (o["id"],))
        products = pg_cur.fetchall()
        products_list = [
            {"product_id": p[0], "name": p[1], "price": float(p[2]), "quantity": p[3]}
            for p in products
        ]
        order_doc = {
            "order_id": o["id"],
            "status": o["status"],
            "placed_at": o["created_at"],
            "updated_at": o["updated_at"],
            "deleted_at": o["deleted_at"],
            "products": products_list
        }
        ops.append(UpdateOne(
            {"_id": o["customer_id"], "orders.order_id": {"$ne": o["id"]}},
            {"$push": {"orders": order_doc}}
        ))
        if o["deleted_at"]:
            ops.append(UpdateOne(
                {"_id": o["customer_id"], "orders.order_id": o["id"]},
                {"$set": {"orders.$.deleted_at": o["deleted_at"]}}
            ))
        total += 1
        if len(ops) >= BATCH_SIZE:
            mongo_coll.bulk_write(ops)
            ops = []
    if ops:
        mongo_coll.bulk_write(ops)
    print(f"Upserted {total} orders")

def replicate():
    wait_for_postgres()
    last_sync = get_last_sync()
    try:
        pg_conn = psycopg2.connect(
            host=PG_HOST, database=PG_DB, user=PG_USER, password=PG_PASSWORD, port=PG_PORT
        )
        pg_cur = pg_conn.cursor(cursor_factory=DictCursor)
        mongo_client = MongoClient(f"mongodb://{MONGO_USER}:{MONGO_PASSWORD}@{MONGO_HOST}:{MONGO_PORT}/")
        mongo_db = mongo_client[MONGO_DB]

        pg_cur.execute("""
            SELECT id, name, email, created_at
            FROM customers
            WHERE created_at > %s
        """, (last_sync,))
        new_customers = pg_cur.fetchall()
        upsert_customers(mongo_db.customers, new_customers)

        pg_cur.execute("""
            SELECT id, name, price, deleted_at, created_at
            FROM products
            WHERE created_at > %s OR deleted_at > %s
        """, (last_sync, last_sync))
        new_products = pg_cur.fetchall()
        upsert_products(mongo_db.products, new_products)

        pg_cur.execute("""
            SELECT id, customer_id, status, created_at, updated_at, deleted_at
            FROM orders
            WHERE updated_at > %s OR (deleted_at IS NOT NULL AND deleted_at > %s)
        """, (last_sync, last_sync))
        new_orders = pg_cur.fetchall()
        upsert_orders(mongo_db.customers, new_orders, pg_cur)

        save_last_sync()
        print(f"Replication complete: {len(new_customers)} customers, {len(new_products)} products, {len(new_orders)} orders")

    except Exception as e:
        print(f"Replication failed: {e}")
    finally:
        if 'pg_cur' in locals():
            pg_cur.close()
        if 'pg_conn' in locals():
            pg_conn.close()
        if 'mongo_client' in locals():
            mongo_client.close()

if __name__ == "__main__":
    while True:
        replicate()
        time.sleep(SYNC_INTERVAL)