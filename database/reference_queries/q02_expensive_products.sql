SELECT product_id, product_name, unit_price
FROM public.products
ORDER BY unit_price DESC, product_id
LIMIT 10;
