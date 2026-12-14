SELECT p.product_id, p.product_name
FROM public.products AS p
WHERE NOT EXISTS (
    SELECT 1 FROM public.order_items AS i
    JOIN public.orders AS o USING (order_id)
    WHERE i.product_id = p.product_id AND o.status = 'completed'
      AND EXISTS (
          SELECT 1 FROM public.payments AS pay
          WHERE pay.order_id = o.order_id AND pay.status = 'successful'
            AND pay.amount = o.total_amount
      )
)
ORDER BY p.product_id;
