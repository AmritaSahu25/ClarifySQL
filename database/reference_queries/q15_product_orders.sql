SELECT p.product_id, p.product_name, COUNT(DISTINCT i.order_id) AS order_count
FROM public.order_items AS i
JOIN public.orders AS o USING (order_id)
JOIN public.products AS p USING (product_id)
WHERE o.status = 'completed'
  AND EXISTS (
      SELECT 1 FROM public.payments AS pay
      WHERE pay.order_id = o.order_id AND pay.status = 'successful'
        AND pay.amount = o.total_amount
  )
GROUP BY p.product_id, p.product_name
ORDER BY order_count DESC, p.product_id;
