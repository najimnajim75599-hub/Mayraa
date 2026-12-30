-- Run after the admin email has been created in Supabase Authentication.
-- This grants MYRA Admin access using the verified account UUID.

insert into public.user_roles (user_id, role)
select id, 'admin'
from auth.users
where lower(email) = 'najimnajim75599@gmail.com'
on conflict (user_id) do update
set role = 'admin';

update public.profiles
set email = 'najimnajim75599@gmail.com',
    full_name = coalesce(full_name, 'MYRA Admin')
where id = (
  select id
  from auth.users
  where lower(email) = 'najimnajim75599@gmail.com'
);

grant usage on schema public to anon, authenticated;
grant select on public.system_settings to anon, authenticated;
grant select on public.myra_updates to anon, authenticated;
grant select, insert, update on public.profiles to authenticated;
grant select on public.update_requests to authenticated;
grant insert, select, update on public.update_requests to authenticated;
grant select on public.admin_activity_logs to authenticated;
grant insert, select, update, delete on public.myra_updates to authenticated;
grant insert, select, update, delete on public.system_settings to authenticated;
grant insert, select on public.admin_activity_logs to authenticated;

create or replace function public.myra_save_system_settings(
  p_system_enabled boolean,
  p_maintenance_enabled boolean,
  p_maintenance_message text
)
returns public.system_settings
language plpgsql
security definer
set search_path = public
as $$
declare
  v_row public.system_settings;
begin
  if not public.myra_is_admin() then
    raise exception 'admin access required';
  end if;

  update public.system_settings
  set system_enabled = p_system_enabled,
      maintenance_enabled = p_maintenance_enabled,
      maintenance_message = p_maintenance_message,
      updated_at = now(),
      updated_by = auth.uid()
  where id = 1
  returning * into v_row;

  insert into public.admin_activity_logs(admin_id, action, details)
  values (
    auth.uid(),
    'changed_system_status',
    jsonb_build_object(
      'system_enabled', p_system_enabled,
      'maintenance_enabled', p_maintenance_enabled
    )
  );

  return v_row;
end;
$$;

revoke all on function public.myra_save_system_settings(boolean, boolean, text) from public;
grant execute on function public.myra_save_system_settings(boolean, boolean, text) to authenticated;
grant execute on function public.myra_system_status() to anon, authenticated;

create or replace function public.myra_save_update(
  p_title text,
  p_version text,
  p_description text,
  p_changelog text,
  p_download_url text,
  p_sha256 text,
  p_is_draft boolean,
  p_enabled boolean,
  p_published_at timestamptz
)
returns public.myra_updates
language plpgsql
security definer
set search_path = public
as $$
declare
  v_row public.myra_updates;
begin
  if not public.myra_is_admin() then
    raise exception 'admin access required';
  end if;

  if btrim(p_title) = '' or btrim(p_version) = '' then
    raise exception 'title and version are required';
  end if;

  insert into public.myra_updates(
    title, version, description, changelog, download_url, sha256,
    is_draft, enabled, published_at, created_by
  ) values (
    btrim(p_title), btrim(p_version), coalesce(p_description, ''), coalesce(p_changelog, ''),
    nullif(btrim(p_download_url), ''), nullif(btrim(p_sha256), ''),
    p_is_draft, p_enabled, p_published_at, auth.uid()
  ) returning * into v_row;

  insert into public.admin_activity_logs(admin_id, action, details)
  values (
    auth.uid(),
    case when p_is_draft then 'saved_update_draft' else 'published_update' end,
    jsonb_build_object('title', p_title, 'version', p_version)
  );

  return v_row;
end;
$$;

revoke all on function public.myra_save_update(text, text, text, text, text, text, boolean, boolean, timestamptz) from public;
grant execute on function public.myra_save_update(text, text, text, text, text, text, boolean, boolean, timestamptz) to authenticated;

select u.email, r.role
from auth.users u
join public.user_roles r on r.user_id = u.id
where lower(u.email) = 'najimnajim75599@gmail.com';
