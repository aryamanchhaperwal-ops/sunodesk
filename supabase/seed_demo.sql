-- ============================================================================
-- Optional Demo Seeder RPC for Authenticated Supabase Users
-- Run after 001_initial_schema.sql in Supabase SQL Editor.
-- Allows a signed-in user to load realistic Indian retail sample records
-- tagged with is_demo = true so they remain clearly distinguishable.
-- ============================================================================

create or replace function public.seed_sunodesk_demo(target_business_id uuid)
returns void
language plpgsql
security invoker
set search_path = public
as $$
declare
  c_rahul uuid;
  c_sunita uuid;
  c_meera uuid;
  p_atta uuid;
  p_oil uuid;
  p_rice uuid;
begin
  if not public.owns_business(target_business_id) then
    raise exception 'Access denied for business %', target_business_id;
  end if;

  update public.businesses
  set name = 'Sharma Kirana & General Store (Demo)',
      category = 'Kirana & Daily Essentials',
      is_demo = true
  where id = target_business_id;

  insert into public.customers (business_id, name, phone, notes, outstanding_balance, next_due_date, is_demo)
  values
    (target_business_id, 'Rahul Verma', '+91 98765 43210', 'Regular monthly ration buyer', 1850, current_date + 3, true)
  returning id into c_rahul;

  insert into public.customers (business_id, name, phone, notes, outstanding_balance, next_due_date, is_demo)
  values
    (target_business_id, 'Sunita Devi', '+91 97841 22019', 'Tiffin center bulk account', 3400, current_date - 2, true)
  returning id into c_sunita;

  insert into public.customers (business_id, name, phone, notes, outstanding_balance, next_due_date, is_demo)
  values
    (target_business_id, 'Meera Joshi', '+91 94140 88512', 'UPI delivery customer', 0, null, true)
  returning id into c_meera;

  insert into public.products (business_id, name, sku, category, unit, stock_quantity, low_stock_threshold, purchase_price, selling_price, is_demo)
  values
    (target_business_id, 'Aashirvaad Atta 10kg', 'GRN-101', 'Staples & Grains', 'bags', 6, 10, 385, 440, true)
  returning id into p_atta;

  insert into public.products (business_id, name, sku, category, unit, stock_quantity, low_stock_threshold, purchase_price, selling_price, is_demo)
  values
    (target_business_id, 'Fortune Mustard Oil 1L', 'OIL-204', 'Edible Oils', 'bottles', 4, 12, 138, 165, true)
  returning id into p_oil;

  insert into public.products (business_id, name, sku, category, unit, stock_quantity, low_stock_threshold, purchase_price, selling_price, is_demo)
  values
    (target_business_id, 'India Gate Basmati Rice 5kg', 'GRN-108', 'Staples & Grains', 'bags', 18, 8, 460, 540, true)
  returning id into p_rice;

  insert into public.transactions (business_id, customer_id, product_id, type, amount, quantity, category, description, payment_status, due_date, is_demo, transaction_date)
  values
    (target_business_id, c_meera, p_rice, 'sale', 1620, 3, 'Retail Sale', '3x India Gate Basmati Rice 5kg (UPI)', 'paid', null, true, now() - interval '2 hours'),
    (target_business_id, c_rahul, p_atta, 'credit_sale', 880, 2, 'Credit Sale (Udhaar)', '2x Aashirvaad Atta 10kg on credit', 'pending', current_date + 3, true, now() - interval '1 hour'),
    (target_business_id, null, null, 'expense', 650, 1, 'Transport & Delivery', 'Tempo delivery charges from mandi', 'paid', null, true, now() - interval '30 minutes'),
    (target_business_id, c_sunita, p_oil, 'credit_sale', 3400, 20, 'Credit Sale (Udhaar)', 'Tiffin center bulk oil & staples', 'overdue', current_date - 2, true, now() - interval '5 days');

  insert into public.payment_records (business_id, customer_id, customer_name, amount, status, payment_method, due_date, notes, is_demo)
  values
    (target_business_id, c_rahul, 'Rahul Verma', 1850, 'pending', 'upi', current_date + 3, 'Atta + prior credit', true),
    (target_business_id, c_sunita, 'Sunita Devi', 3400, 'overdue', 'cash', current_date - 2, 'Overdue by 2 days', true);
end;
$$;
