INSERT INTO customers(name, email, created_at)
SELECT
    'Customer_' || g,
    'customer_' || g || '@mail.com',
    NOW() - (random() * interval '365 days')
FROM generate_series(1,500000) g
ON CONFLICT (email) DO NOTHING;


INSERT INTO products(name, price, created_at)
SELECT
    'Product_' || g,
    round((random()*10000)::numeric,2),
    NOW() - (random() * interval '365 days')
FROM generate_series(1,10000) g
ON CONFLICT (id) DO NOTHING;


INSERT INTO orders(customer_id, status, created_at, updated_at)
SELECT
    (1 + floor(random()*500000)::int),
    (ARRAY['pending','paid','shipped','cancelled'])[floor(random()*4+1)],
    NOW() - (random() * interval '180 days'),
    NOW() - (random() * interval '180 days')
FROM generate_series(1,500000)
ON CONFLICT (id) DO NOTHING;


INSERT INTO order_products(order_id, product_id, quantity)
SELECT
    1 + floor(random()*500000)::int,
    1 + floor(random()*10000)::int,
    1 + floor(random()*5)::int
FROM generate_series(1,700000)
ON CONFLICT DO NOTHING;