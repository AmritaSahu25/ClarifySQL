-- Run through scripts.init_db in a single transaction, as clarifysql_owner.
CREATE TABLE public.customers (
    customer_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name varchar(150) NOT NULL CHECK (full_name !~ '^[[:space:]]|[[:space:]]$' AND full_name <> ''),
    email varchar(254) NOT NULL UNIQUE CHECK (email = lower(email) AND email ~ '^[^@[:space:]]+@example[.](com|org|net)$'),
    city varchar(100) NOT NULL CHECK (city !~ '^[[:space:]]|[[:space:]]$' AND city <> ''),
    state varchar(100) NOT NULL CHECK (state !~ '^[[:space:]]|[[:space:]]$' AND state <> ''),
    created_at timestamptz NOT NULL CHECK (isfinite(created_at))
);

CREATE TABLE public.categories (
    category_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category_name varchar(100) NOT NULL UNIQUE
        CHECK (category_name <> '' AND category_name !~ '^[[:space:]]|[[:space:]]$'),
    description text CHECK (description <> '' AND description !~ '^[[:space:]]|[[:space:]]$')
);

CREATE TABLE public.products (
    product_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    category_id bigint NOT NULL REFERENCES public.categories ON UPDATE RESTRICT ON DELETE RESTRICT,
    product_name varchar(200) NOT NULL CHECK (product_name <> '' AND product_name !~ '^[[:space:]]|[[:space:]]$'),
    sku varchar(64) NOT NULL UNIQUE CHECK (sku = upper(sku) AND sku <> '' AND sku !~ '^[[:space:]]|[[:space:]]$'),
    unit_price numeric(12,2) NOT NULL CHECK (unit_price > 0 AND unit_price < 'Infinity'::numeric),
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL CHECK (isfinite(created_at))
);

CREATE TABLE public.orders (
    order_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id bigint NOT NULL REFERENCES public.customers ON UPDATE RESTRICT ON DELETE RESTRICT,
    order_date timestamptz NOT NULL CHECK (isfinite(order_date)),
    status varchar(16) NOT NULL CHECK (status IN ('pending', 'processing', 'completed', 'cancelled')),
    total_amount numeric(12,2) NOT NULL CHECK (total_amount > 0 AND total_amount < 'Infinity'::numeric),
    completed_at timestamptz CHECK (isfinite(completed_at) AND completed_at >= order_date),
    cancelled_at timestamptz CHECK (isfinite(cancelled_at) AND cancelled_at >= order_date),
    CHECK ((status = 'completed') = (completed_at IS NOT NULL)),
    CHECK ((status = 'cancelled') = (cancelled_at IS NOT NULL))
);

CREATE TABLE public.order_items (
    order_item_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id bigint NOT NULL REFERENCES public.orders ON UPDATE RESTRICT ON DELETE RESTRICT,
    product_id bigint NOT NULL REFERENCES public.products ON UPDATE RESTRICT ON DELETE RESTRICT,
    quantity integer NOT NULL CHECK (quantity > 0),
    unit_price numeric(12,2) NOT NULL CHECK (unit_price > 0 AND unit_price < 'Infinity'::numeric),
    UNIQUE (order_id, product_id)
);

CREATE TABLE public.payments (
    payment_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id bigint NOT NULL REFERENCES public.orders ON UPDATE RESTRICT ON DELETE RESTRICT,
    transaction_reference varchar(100) NOT NULL UNIQUE
        CHECK (transaction_reference <> '' AND transaction_reference !~ '^[[:space:]]|[[:space:]]$'),
    payment_method varchar(20) NOT NULL CHECK (payment_method IN ('upi', 'card', 'net_banking', 'wallet')),
    status varchar(16) NOT NULL CHECK (status IN ('pending', 'successful', 'failed')),
    amount numeric(12,2) NOT NULL CHECK (amount > 0 AND amount < 'Infinity'::numeric),
    payment_date timestamptz NOT NULL CHECK (isfinite(payment_date))
);

CREATE INDEX products_category_idx ON public.products (category_id);
CREATE INDEX orders_customer_date_idx ON public.orders (customer_id, order_date);
CREATE INDEX orders_date_idx ON public.orders (order_date);
CREATE INDEX orders_completed_idx ON public.orders (completed_at) WHERE status = 'completed';
CREATE INDEX items_product_idx ON public.order_items (product_id);
CREATE INDEX payments_history_idx ON public.payments (order_id, payment_date, payment_id);
CREATE UNIQUE INDEX payments_one_capture ON public.payments (order_id) WHERE status = 'successful';
CREATE UNIQUE INDEX payments_one_pending ON public.payments (order_id) WHERE status = 'pending';
