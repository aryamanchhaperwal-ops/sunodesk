-- ============================================================================
-- SunoDesk PostgreSQL Schema & Row-Level Security Migration
-- Target: Supabase PostgreSQL 15+
-- ============================================================================

create extension if not exists "pgcrypto";

-- ----------------------------------------------------------------------------
-- Helper: updated_at trigger
-- ----------------------------------------------------------------------------
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

-- ----------------------------------------------------------------------------
-- 1. profiles
-- ----------------------------------------------------------------------------
create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  full_name text not null default '',
  phone text,
  preferred_language text not null default 'hinglish' check (preferred_language in ('hi-IN', 'en-IN', 'hinglish')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create trigger trg_profiles_updated_at
  before update on public.profiles
  for each row execute function public.set_updated_at();

-- ----------------------------------------------------------------------------
-- 2. businesses
-- ----------------------------------------------------------------------------
create table if not exists public.businesses (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references public.profiles(id) on delete cascade,
  name text not null,
  category text not null default 'Retail & Kirana',
  phone text,
  address text,
  gstin text,
  currency text not null default 'INR',
  is_demo boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_businesses_owner_id on public.businesses(owner_id);

create trigger trg_businesses_updated_at
  before update on public.businesses
  for each row execute function public.set_updated_at();

-- ----------------------------------------------------------------------------
-- 3. customers
-- ----------------------------------------------------------------------------
create table if not exists public.customers (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  name text not null,
  phone text,
  email text,
  notes text,
  outstanding_balance numeric(12,2) not null default 0 check (outstanding_balance >= 0),
  next_due_date date,
  is_demo boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_customers_business_id on public.customers(business_id);
create index if not exists idx_customers_name on public.customers(business_id, lower(name));

create trigger trg_customers_updated_at
  before update on public.customers
  for each row execute function public.set_updated_at();

-- ----------------------------------------------------------------------------
-- 4. products
-- ----------------------------------------------------------------------------
create table if not exists public.products (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  name text not null,
  sku text,
  category text not null default 'General',
  unit text not null default 'pcs',
  stock_quantity numeric(12,2) not null default 0 check (stock_quantity >= 0),
  low_stock_threshold numeric(12,2) not null default 10 check (low_stock_threshold >= 0),
  purchase_price numeric(12,2) not null default 0 check (purchase_price >= 0),
  selling_price numeric(12,2) not null default 0 check (selling_price >= 0),
  is_demo boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_products_business_id on public.products(business_id);
create index if not exists idx_products_low_stock on public.products(business_id, stock_quantity, low_stock_threshold);

create trigger trg_products_updated_at
  before update on public.products
  for each row execute function public.set_updated_at();

-- ----------------------------------------------------------------------------
-- 5. transactions
-- ----------------------------------------------------------------------------
create table if not exists public.transactions (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  customer_id uuid references public.customers(id) on delete set null,
  product_id uuid references public.products(id) on delete set null,
  type text not null check (type in ('sale', 'credit_sale', 'purchase', 'expense', 'payment_received')),
  amount numeric(12,2) not null check (amount > 0),
  quantity numeric(12,2) not null default 1 check (quantity > 0),
  category text not null default 'General',
  description text not null,
  payment_status text not null default 'paid' check (payment_status in ('paid', 'pending', 'overdue')),
  due_date date,
  voice_transcript text,
  voice_language text check (voice_language in ('hi-IN', 'en-IN', 'hinglish')),
  is_demo boolean not null default false,
  transaction_date timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_transactions_business_date on public.transactions(business_id, transaction_date desc);
create index if not exists idx_transactions_customer on public.transactions(customer_id);
create index if not exists idx_transactions_type_status on public.transactions(business_id, type, payment_status);

create trigger trg_transactions_updated_at
  before update on public.transactions
  for each row execute function public.set_updated_at();

-- ----------------------------------------------------------------------------
-- 6. invoices
-- ----------------------------------------------------------------------------
create table if not exists public.invoices (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  customer_id uuid references public.customers(id) on delete set null,
  invoice_number text not null,
  customer_name text not null,
  customer_phone text,
  issue_date date not null default current_date,
  due_date date,
  subtotal numeric(12,2) not null default 0 check (subtotal >= 0),
  tax_amount numeric(12,2) not null default 0 check (tax_amount >= 0),
  total_amount numeric(12,2) not null default 0 check (total_amount >= 0),
  status text not null default 'pending' check (status in ('paid', 'pending', 'overdue', 'draft')),
  notes text,
  is_demo boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (business_id, invoice_number)
);

create index if not exists idx_invoices_business_id on public.invoices(business_id, issue_date desc);

create trigger trg_invoices_updated_at
  before update on public.invoices
  for each row execute function public.set_updated_at();

-- ----------------------------------------------------------------------------
-- 7. invoice_items
-- ----------------------------------------------------------------------------
create table if not exists public.invoice_items (
  id uuid primary key default gen_random_uuid(),
  invoice_id uuid not null references public.invoices(id) on delete cascade,
  product_id uuid references public.products(id) on delete set null,
  description text not null,
  quantity numeric(12,2) not null check (quantity > 0),
  unit_price numeric(12,2) not null check (unit_price >= 0),
  line_total numeric(12,2) not null check (line_total >= 0),
  created_at timestamptz not null default now()
);

create index if not exists idx_invoice_items_invoice_id on public.invoice_items(invoice_id);

-- ----------------------------------------------------------------------------
-- 8. payment_records
-- ----------------------------------------------------------------------------
create table if not exists public.payment_records (
  id uuid primary key default gen_random_uuid(),
  business_id uuid not null references public.businesses(id) on delete cascade,
  customer_id uuid references public.customers(id) on delete set null,
  transaction_id uuid references public.transactions(id) on delete set null,
  invoice_id uuid references public.invoices(id) on delete set null,
  customer_name text not null,
  amount numeric(12,2) not null check (amount > 0),
  status text not null default 'pending' check (status in ('pending', 'received', 'overdue')),
  payment_method text not null default 'upi' check (payment_method in ('cash', 'upi', 'bank_transfer', 'card')),
  due_date date,
  paid_at timestamptz,
  notes text,
  is_demo boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_payment_records_business on public.payment_records(business_id, status);
create index if not exists idx_payment_records_customer on public.payment_records(customer_id);

create trigger trg_payment_records_updated_at
  before update on public.payment_records
  for each row execute function public.set_updated_at();

-- ----------------------------------------------------------------------------
-- Ownership Helper Function for RLS
-- ----------------------------------------------------------------------------
create or replace function public.owns_business(target_business_id uuid)
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1
    from public.businesses b
    where b.id = target_business_id
      and b.owner_id = auth.uid()
  );
$$;

-- ----------------------------------------------------------------------------
-- Enable Row-Level Security on All Tables
-- ----------------------------------------------------------------------------
alter table public.profiles enable row level security;
alter table public.businesses enable row level security;
alter table public.customers enable row level security;
alter table public.products enable row level security;
alter table public.transactions enable row level security;
alter table public.invoices enable row level security;
alter table public.invoice_items enable row level security;
alter table public.payment_records enable row level security;

-- profiles policies
create policy "Users can view own profile"
  on public.profiles for select
  using (auth.uid() = id);

create policy "Users can update own profile"
  on public.profiles for update
  using (auth.uid() = id)
  with check (auth.uid() = id);

create policy "Users can insert own profile"
  on public.profiles for insert
  with check (auth.uid() = id);

-- businesses policies
create policy "Users can manage own businesses"
  on public.businesses for all
  using (auth.uid() = owner_id)
  with check (auth.uid() = owner_id);

-- customers policies
create policy "Users can manage own customers"
  on public.customers for all
  using (public.owns_business(business_id))
  with check (public.owns_business(business_id));

-- products policies
create policy "Users can manage own products"
  on public.products for all
  using (public.owns_business(business_id))
  with check (public.owns_business(business_id));

-- transactions policies
create policy "Users can manage own transactions"
  on public.transactions for all
  using (public.owns_business(business_id))
  with check (public.owns_business(business_id));

-- invoices policies
create policy "Users can manage own invoices"
  on public.invoices for all
  using (public.owns_business(business_id))
  with check (public.owns_business(business_id));

-- invoice_items policies (via parent invoice)
create policy "Users can manage own invoice items"
  on public.invoice_items for all
  using (
    exists (
      select 1 from public.invoices inv
      where inv.id = invoice_id
        and public.owns_business(inv.business_id)
    )
  )
  with check (
    exists (
      select 1 from public.invoices inv
      where inv.id = invoice_id
        and public.owns_business(inv.business_id)
    )
  );

-- payment_records policies
create policy "Users can manage own payment records"
  on public.payment_records for all
  using (public.owns_business(business_id))
  with check (public.owns_business(business_id));

-- ----------------------------------------------------------------------------
-- Auto-create profile and starter business on signup
-- ----------------------------------------------------------------------------
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
declare
  new_business_id uuid;
begin
  insert into public.profiles (id, full_name, preferred_language)
  values (
    new.id,
    coalesce(new.raw_user_meta_data ->> 'full_name', split_part(new.email, '@', 1)),
    'hinglish'
  )
  on conflict (id) do nothing;

  insert into public.businesses (owner_id, name, category)
  values (
    new.id,
    coalesce(new.raw_user_meta_data ->> 'business_name', 'My SunoDesk Store'),
    'Retail & Kirana'
  )
  returning id into new_business_id;

  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();
