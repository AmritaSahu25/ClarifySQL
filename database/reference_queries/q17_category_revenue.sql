SELECT c.category_id, c.category_name, SUM(i.quantity * i.unit_price) AS revenue
FROM public.order_items AS i
JOIN public.orders AS o USING (order_id)
JOIN public.products AS p USING (product_id)
JOIN public.categories AS c USING (category_id)
WHERE o.status = 'completed'
  AND EXISTS (
      SELECT 1 FROM public.payments AS pay
      WHERE pay.order_id = o.order_id AND pay.status = 'successful'
        AND pay.amount = o.total_amount
  )
GROUP BY c.category_id, c.category_name
ORDER BY revenue DESC, c.category_id;
