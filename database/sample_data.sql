-- Sample menu based on the existing Urban Café website. Safe to edit; manage everything later from the admin dashboard.
INSERT INTO categories(name, description, sort_order, is_active, created_at) VALUES
 ('Hot Coffee', 'Freshly brewed, served hot', 1, 1, '2026-01-01 00:00:00'),
 ('Cold Coffee', 'Chilled and refreshing', 2, 1, '2026-01-01 00:00:00'),
 ('Snacks', 'Something to go with your coffee', 3, 1, '2026-01-01 00:00:00'),
 ('Desserts', 'Sweet endings', 4, 1, '2026-01-01 00:00:00');

INSERT INTO products(category_id, name, description, price, image_url, is_veg, is_available, is_active, sort_order, created_at, updated_at) VALUES
 (1, 'Espresso', 'Rich, bold single shot with a golden crema.', 120, 'https://images.unsplash.com/photo-1510707577719-ae7c14805e3a?auto=format&fit=crop&w=700&q=80', 1, 1, 1, 1, '2026-01-01 00:00:00', '2026-01-01 00:00:00'),
 (1, 'Cappuccino', 'Espresso with velvety steamed milk and thick foam.', 150, 'https://images.unsplash.com/photo-1572442388796-11668a67e53d?auto=format&fit=crop&w=700&q=80', 1, 1, 1, 2, '2026-01-01 00:00:00', '2026-01-01 00:00:00'),
 (1, 'Americano', 'Smooth espresso lengthened with hot water.', 130, 'https://images.unsplash.com/photo-1514432324607-a09d9b4aefdd?auto=format&fit=crop&w=700&q=80', 1, 1, 1, 3, '2026-01-01 00:00:00', '2026-01-01 00:00:00'),
 (1, 'Caffè Latte', 'Creamy steamed milk poured over a shot of espresso.', 160, 'https://images.unsplash.com/photo-1509042239860-f550ce710b93?auto=format&fit=crop&w=700&q=80', 1, 1, 1, 4, '2026-01-01 00:00:00', '2026-01-01 00:00:00'),
 (1, 'Caramel Mocha', 'Chocolate, espresso and caramel drizzle, topped with cream.', 180, 'https://images.unsplash.com/photo-1578314675249-a6910f80cc4e?auto=format&fit=crop&w=700&q=80', 1, 1, 1, 5, '2026-01-01 00:00:00', '2026-01-01 00:00:00'),
 (2, 'Cold Coffee', 'Chilled, creamy and refreshing over ice.', 170, 'https://images.unsplash.com/photo-1461023058943-07fcbe16d735?auto=format&fit=crop&w=700&q=80', 1, 1, 1, 1, '2026-01-01 00:00:00', '2026-01-01 00:00:00'),
 (3, 'Veg Burger', 'Crispy veg patty, fresh lettuce and house sauce.', 140, 'https://images.unsplash.com/photo-1568901346375-23c9450c58cd?w=600'),
 (3, 'French Fries', 'Golden, crisp and lightly salted.', 110, 'https://images.unsplash.com/photo-1573080496219-bb080dd4f877?w=600' ),
 (4, 'Chocolate Brownie', 'Warm fudgy brownie with chocolate sauce.', 130, 'https://images.unsplash.com/photo-1606313564200-e75d5e30476c?w=600');

INSERT INTO product_variants(product_id, name, extra_price, is_available) VALUES
 (2, 'Regular', 0, 1), (2, 'Large', 40, 1),
 (4, 'Regular', 0, 1), (4, 'Large', 40, 1),
 (6, 'Regular', 0, 1), (6, 'Large', 40, 1),
 (7, 'Single patty', 0, 1), (7, 'Double patty', 50, 1);

INSERT INTO offers(name, code, discount_type, discount_value, min_order_value, max_discount, online_only, auto_apply, is_active, created_at)
VALUES ('10% off on online payment', NULL, 'PERCENT', 10, 200, 100, 1, 1, 1, '2026-01-01 00:00:00');
