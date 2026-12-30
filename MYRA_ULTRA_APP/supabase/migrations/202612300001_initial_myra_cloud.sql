create extension if not exists pgcrypto;

create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  full_name text not null default '',
  phone text not null default '',
  email text,
  last_activity timestamptz,
  created_at timestamptz not null default now()
);

create table if not exists public.user_roles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  role text not null default 'user' check (role in ('user','admin'))
);

create table if not exists public.myra_updates (
  id uuid primary key default gen_random_uuid(),
  title text not null,
  description text not null default '',
  changelog text not null default '',
  version text not null,
  download_url text,
  sha256 text,
  is_draft boolean not null default true,
  enabled boolean not null default true,
  published_at timestamptz,
  created_by uuid references auth.users(id),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.update_requests (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  email text,
  registered_name text,
  current_version text,
  is_first_request boolean not null default false,
  requested_at timestamptz not null default now(),
  unique (user_id)
);

create table if not exists public.system_settings (
  id smallint primary key default 1 check (id = 1),
  maintenance_enabled boolean not null default false,
  maintenance_message text not null default 'MYRA IS UNDER MAINTENANCE\n\nSystem temporarily unavailable. Our team is working on improvements. Please try again later.',
  system_enabled boolean not null default true,
  updated_at timestamptz not null default now(),
  updated_by uuid references auth.users(id)
);

insert into public.system_settings (id) values (1)
on conflict (id) do nothing;

create table if not exists public.admin_activity_logs (
  id uuid primary key default gen_random_uuid(),
  admin_id uuid references auth.users(id),
  action text not null,
  target_user_id uuid references auth.users(id),
  details jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists idx_myra_updates_published on public.myra_updates(published_at desc) where enabled and not is_draft;
create index if not exists idx_update_requests_requested on public.update_requests(requested_at desc);
create index if not exists idx_admin_activity_created on public.admin_activity_logs(created_at desc);

create or replace function public.myra_is_admin()
returns boolean language sql stable security definer set search_path = public as $$
  select exists (
    select 1 from public.user_roles
    where user_id = auth.uid() and role = 'admin'
  );
$$;

create or replace function public.myra_handle_new_user()
returns trigger language plpgsql security definer set search_path = public as $$
begin
  insert into public.profiles(id, full_name, phone, email)
  values (
    new.id,
    coalesce(new.raw_user_meta_data->>'full_name', ''),
    coalesce(new.raw_user_meta_data->>'phone', ''),
    new.email
  ) on conflict (id) do update set
    full_name = excluded.full_name,
    phone = excluded.phone,
    email = excluded.email;
  insert into public.user_roles(user_id, role)
  values (new.id, 'user') on conflict (user_id) do nothing;
  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
after insert on auth.users
for each row execute function public.myra_handle_new_user();

create or replace function public.myra_system_status()
returns jsonb language sql stable security definer set search_path = public as $$
  select jsonb_build_object(
    'maintenance_enabled', maintenance_enabled,
    'maintenance_message', maintenance_message,
    'system_enabled', system_enabled
  )
  from public.system_settings
  where id = 1;
$$;

create or replace function public.myra_request_update(p_current_version text)
returns jsonb language plpgsql security definer set search_path = public as $$
declare
  v_user uuid := auth.uid();
  v_profile public.profiles%rowtype;
  v_first boolean;
begin
  if v_user is null then
    raise exception 'authentication required';
  end if;
  select * into v_profile from public.profiles where id = v_user;
  v_first := not exists (select 1 from public.update_requests where user_id = v_user);
  insert into public.update_requests(user_id, email, registered_name, current_version, is_first_request)
  values (v_user, v_profile.email, v_profile.full_name, p_current_version, v_first)
  on conflict (user_id) do update set
    email = excluded.email,
    registered_name = excluded.registered_name,
    current_version = excluded.current_version,
    is_first_request = public.update_requests.is_first_request,
    requested_at = now();
  if v_first then
    insert into public.admin_activity_logs(action, target_user_id, details)
    values ('first_update_request', v_user, jsonb_build_object('email', v_profile.email, 'registered_name', v_profile.full_name, 'current_version', p_current_version));
  else
    insert into public.admin_activity_logs(action, target_user_id, details)
    values ('update_request', v_user, jsonb_build_object('email', v_profile.email, 'registered_name', v_profile.full_name, 'current_version', p_current_version));
  end if;
  return jsonb_build_object('first_request', v_first);
end;
$$;

create or replace function public.myra_log_admin_activity(p_action text, p_target_user_id uuid default null, p_details jsonb default '{}'::jsonb)
returns uuid language plpgsql security definer set search_path = public as $$
declare
  v_id uuid;
begin
  if not public.myra_is_admin() then raise exception 'admin access required'; end if;
  insert into public.admin_activity_logs(admin_id, action, target_user_id, details)
  values (auth.uid(), p_action, p_target_user_id, p_details)
  returning id into v_id;
  return v_id;
end;
$$;

grant usage on schema public to anon, authenticated;
grant select on public.profiles to anon, authenticated;
grant select, insert, update on public.profiles to authenticated;
grant select on public.user_roles to authenticated;
grant select on public.myra_updates to anon, authenticated;
grant select, insert, update, delete on public.myra_updates to authenticated;
grant select, insert, update on public.update_requests to authenticated;
grant select on public.system_settings to anon, authenticated;
grant select, insert, update, delete on public.system_settings to authenticated;
grant select, insert on public.admin_activity_logs to authenticated;

alter table public.profiles enable row level security;
alter table public.user_roles enable row level security;
alter table public.myra_updates enable row level security;
alter table public.update_requests enable row level security;
alter table public.system_settings enable row level security;
alter table public.admin_activity_logs enable row level security;

drop policy if exists profiles_select_own on public.profiles;
drop policy if exists profiles_update_own on public.profiles;
drop policy if exists user_roles_select_own on public.user_roles;
drop policy if exists updates_public_read on public.myra_updates;
drop policy if exists settings_public_read on public.system_settings;
drop policy if exists update_requests_own on public.update_requests;
drop policy if exists admin_read_requests on public.update_requests;
drop policy if exists admin_read_profiles on public.profiles;
drop policy if exists admin_read_logs on public.admin_activity_logs;
drop policy if exists admin_write_logs on public.admin_activity_logs;
drop policy if exists admin_manage_updates on public.myra_updates;
drop policy if exists admin_manage_settings on public.system_settings;
drop policy if exists admin_read_roles on public.user_roles;

create policy profiles_select_own on public.profiles for select using (id = auth.uid() or public.myra_is_admin());
create policy profiles_update_own on public.profiles for update using (id = auth.uid()) with check (id = auth.uid());
create policy user_roles_select_own on public.user_roles for select using (user_id = auth.uid());
create policy updates_public_read on public.myra_updates for select using (enabled = true and is_draft = false);
create policy settings_public_read on public.system_settings for select using (true);
create policy update_requests_own on public.update_requests for all using (user_id = auth.uid()) with check (user_id = auth.uid());
create policy admin_read_requests on public.update_requests for select using (public.myra_is_admin());
create policy admin_read_profiles on public.profiles for select using (public.myra_is_admin());
create policy admin_read_logs on public.admin_activity_logs for select using (public.myra_is_admin());
create policy admin_write_logs on public.admin_activity_logs for insert with check (public.myra_is_admin());
create policy admin_manage_updates on public.myra_updates for all using (public.myra_is_admin()) with check (public.myra_is_admin());
create policy admin_manage_settings on public.system_settings for all using (public.myra_is_admin()) with check (public.myra_is_admin());
create policy admin_read_roles on public.user_roles for select using (public.myra_is_admin());

revoke all on function public.myra_request_update(text) from public;
grant execute on function public.myra_request_update(text) to authenticated;
revoke all on function public.myra_log_admin_activity(text, uuid, jsonb) from public;
grant execute on function public.myra_log_admin_activity(text, uuid, jsonb) to authenticated;
revoke all on function public.myra_is_admin() from public;
grant execute on function public.myra_is_admin() to anon, authenticated;
