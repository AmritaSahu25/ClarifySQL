SELECT product_id, product_name, unit_price
FROM public.products
WHERE unit_price BETWEEN 500 AND 2000
ORDER BY unit_price, product_id;
