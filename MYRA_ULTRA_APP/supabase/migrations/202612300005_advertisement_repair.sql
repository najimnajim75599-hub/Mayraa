insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('myra-advertisements', 'myra-advertisements', false, 52428800, array['video/mp4'])
on conflict (id) do update set
  public = false,
  file_size_limit = 52428800,
  allowed_mime_types = array['video/mp4'];

create table if not exists public.advertisements (
  id uuid primary key default gen_random_uuid(),
  title text not null check (char_length(btrim(title)) between 1 and 160),
  description text not null default '',
  video_path text not null,
  duration integer not null check (duration between 1 and 30),
  status text not null default 'unpublished' check (status in ('published','unpublished')),
  created_by uuid references auth.users(id),
  created_at timestamptz not null default now(),
  published_at timestamptz,
  updated_at timestamptz not null default now()
);

create table if not exists public.advertisement_views (
  id uuid primary key default gen_random_uuid(),
  advertisement_id uuid not null references public.advertisements(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  started_at timestamptz,
  completed_at timestamptz,
  playback_status text not null default 'pending' check (playback_status in ('pending','started','completed','failed')),
  created_at timestamptz not null default now(),
  unique (advertisement_id, user_id)
);

alter table public.advertisements enable row level security;
alter table public.advertisement_views enable row level security;

drop policy if exists advertisements_admin_manage on public.advertisements;
create policy advertisements_admin_manage on public.advertisements for all
  using (public.myra_is_admin()) with check (public.myra_is_admin());

drop policy if exists advertisements_user_read_published on public.advertisements;
create policy advertisements_user_read_published on public.advertisements for select
  using (status = 'published');

drop policy if exists advertisement_views_insert_own on public.advertisement_views;
create policy advertisement_views_insert_own on public.advertisement_views for insert
  with check (user_id = auth.uid());

drop policy if exists advertisement_views_update_own on public.advertisement_views;
create policy advertisement_views_update_own on public.advertisement_views for update
  using (user_id = auth.uid()) with check (user_id = auth.uid());

drop policy if exists advertisement_views_admin_read on public.advertisement_views;
create policy advertisement_views_admin_read on public.advertisement_views for select
  using (public.myra_is_admin());

drop policy if exists myra_ad_upload on storage.objects;
drop policy if exists myra_ad_update on storage.objects;
drop policy if exists myra_ad_delete on storage.objects;
drop policy if exists myra_ad_read on storage.objects;

create policy myra_ad_upload on storage.objects for insert to authenticated
with check (bucket_id = 'myra-advertisements' and public.myra_is_admin());
create policy myra_ad_update on storage.objects for update to authenticated
using (bucket_id = 'myra-advertisements' and public.myra_is_admin())
with check (bucket_id = 'myra-advertisements' and public.myra_is_admin());
create policy myra_ad_delete on storage.objects for delete to authenticated
using (bucket_id = 'myra-advertisements' and public.myra_is_admin());
create policy myra_ad_read on storage.objects for select to authenticated
using (
  bucket_id = 'myra-advertisements'
  and (public.myra_is_admin() or exists (
    select 1 from public.advertisements a
    where a.video_path = name and a.status = 'published'
  ))
);

drop policy if exists advertisement_views_own on public.advertisement_views;
create policy advertisement_views_own on public.advertisement_views for select
  using (user_id = auth.uid() or public.myra_is_admin());

create index if not exists idx_advertisements_published on public.advertisements(status, published_at desc);
create index if not exists idx_advertisement_views_advertisement on public.advertisement_views(advertisement_id);
create index if not exists idx_advertisement_views_user on public.advertisement_views(user_id, created_at desc);

create or replace function public.myra_save_advertisement(p_title text, p_description text, p_video_path text, p_duration integer)
returns public.advertisements language plpgsql security definer set search_path = public as $$
declare v_ad public.advertisements;
begin
  if not public.myra_is_admin() then raise exception 'admin access required'; end if;
  if p_title is null or char_length(btrim(p_title)) = 0 then raise exception 'title required'; end if;
  if p_video_path is null or char_length(btrim(p_video_path)) = 0 then raise exception 'video required'; end if;
  if p_duration is null or p_duration < 1 or p_duration > 30 then raise exception 'duration must be between 1 and 30 seconds'; end if;
  insert into public.advertisements(title, description, video_path, duration, status, created_by)
  values (btrim(p_title), coalesce(p_description,''), btrim(p_video_path), p_duration, 'unpublished', auth.uid())
  returning * into v_ad;
  perform public.myra_log_admin_activity('created_advertisement', null, jsonb_build_object('advertisement_id',v_ad.id,'title',v_ad.title,'duration',v_ad.duration));
  return v_ad;
end;
$$;

create or replace function public.myra_set_advertisement_status(p_advertisement_id uuid, p_status text)
returns public.advertisements language plpgsql security definer set search_path = public as $$
declare v_ad public.advertisements;
begin
  if not public.myra_is_admin() then raise exception 'admin access required'; end if;
  if p_status not in ('published','unpublished') then raise exception 'invalid advertisement status'; end if;
  update public.advertisements set status=p_status,
    published_at=case when p_status='published' then coalesce(published_at,now()) else null end,
    updated_at=now() where id=p_advertisement_id returning * into v_ad;
  if v_ad.id is null then raise exception 'advertisement not found'; end if;
  perform public.myra_log_admin_activity(case when p_status='published' then 'published_advertisement' else 'unpublished_advertisement' end, null, jsonb_build_object('advertisement_id',v_ad.id,'title',v_ad.title));
  return v_ad;
end;
$$;

create or replace function public.myra_delete_advertisement(p_advertisement_id uuid)
returns boolean language plpgsql security definer set search_path = public as $$
begin
  if not public.myra_is_admin() then raise exception 'admin access required'; end if;
  delete from public.advertisements where id=p_advertisement_id;
  return found;
end;
$$;

create or replace function public.myra_pending_advertisements()
returns jsonb language sql stable security definer set search_path = public as $$
  select coalesce(jsonb_agg(jsonb_build_object('id',a.id,'title',a.title,'description',a.description,'video_path',a.video_path,'duration',a.duration,'published_at',a.published_at) order by a.published_at asc),'[]'::jsonb)
  from public.advertisements a
  where a.status='published'
    and not exists (
      select 1 from public.advertisement_views v
      where v.advertisement_id=a.id and v.user_id=auth.uid()
        and v.playback_status = 'completed'
    );
$$;

create or replace function public.myra_advertisement_started(p_advertisement_id uuid)
returns boolean language plpgsql security definer set search_path = public as $$
declare v_user uuid:=auth.uid();
begin
  if v_user is null then raise exception 'authentication required'; end if;
  if not exists (select 1 from public.advertisements where id=p_advertisement_id and status='published') then raise exception 'advertisement unavailable'; end if;
  insert into public.advertisement_views(advertisement_id,user_id,started_at,playback_status)
  values (p_advertisement_id,v_user,now(),'started')
  on conflict (advertisement_id,user_id) do update set
    started_at=coalesce(public.advertisement_views.started_at,now()),
    playback_status=case when public.advertisement_views.playback_status='completed' then 'completed' else 'started' end;
  return true;
end;
$$;

create or replace function public.myra_advertisement_completed(p_advertisement_id uuid)
returns boolean language plpgsql security definer set search_path = public as $$
declare v_user uuid:=auth.uid();
begin
  if v_user is null then raise exception 'authentication required'; end if;
  update public.advertisement_views set completed_at=now(),playback_status='completed'
  where advertisement_id=p_advertisement_id and user_id=v_user;
  return found;
end;
$$;

create or replace function public.myra_advertisement_failed(p_advertisement_id uuid)
returns boolean language plpgsql security definer set search_path = public as $$
declare v_user uuid:=auth.uid();
begin
  if v_user is null then raise exception 'authentication required'; end if;
  update public.advertisement_views set playback_status='failed'
  where advertisement_id=p_advertisement_id and user_id=v_user;
  if not found then insert into public.advertisement_views(advertisement_id,user_id,playback_status)
    values (p_advertisement_id,v_user,'failed'); end if;
  return true;
end;
$$;

do $$
begin
  begin alter publication supabase_realtime add table public.advertisements;
  exception when duplicate_object then null;
  end;
end;
$$;

grant select on public.advertisements to authenticated;
grant select, insert, update on public.advertisement_views to authenticated;
revoke all on function public.myra_save_advertisement(text,text,text,integer) from public;
revoke all on function public.myra_set_advertisement_status(uuid,text) from public;
revoke all on function public.myra_delete_advertisement(uuid) from public;
revoke all on function public.myra_pending_advertisements() from public;
revoke all on function public.myra_advertisement_started(uuid) from public;
revoke all on function public.myra_advertisement_completed(uuid) from public;
revoke all on function public.myra_advertisement_failed(uuid) from public;
grant execute on function public.myra_save_advertisement(text,text,text,integer) to authenticated;
grant execute on function public.myra_set_advertisement_status(uuid,text) to authenticated;
grant execute on function public.myra_delete_advertisement(uuid) to authenticated;
grant execute on function public.myra_pending_advertisements() to authenticated;
grant execute on function public.myra_advertisement_started(uuid) to authenticated;
grant execute on function public.myra_advertisement_completed(uuid) to authenticated;
grant execute on function public.myra_advertisement_failed(uuid) to authenticated;

-- Allow a started advertisement to replay after app restart until it is completed.
update public.advertisement_views
set playback_status = 'pending'
where playback_status = 'started'
and advertisement_id in (
  select id from public.advertisements where status = 'published'
);
