-- OB Learning Hub: bảng tiến độ riêng trong dự án Supabase dùng chung (pldc-learning-hub).
-- Chỉ TẠO MỚI bảng public.progress_ob; không sửa bất kỳ bảng nào đã có.
-- Đã chạy trên dự án (migration "create_progress_ob").
create table if not exists public.progress_ob (
  user_id uuid primary key references auth.users (id) on delete cascade,
  data jsonb not null,
  updated_at timestamptz not null default now()
);

alter table public.progress_ob enable row level security;

create policy ob_select_own on public.progress_ob for select to authenticated using ((select auth.uid()) = user_id);
create policy ob_insert_own on public.progress_ob for insert to authenticated with check ((select auth.uid()) = user_id);
create policy ob_update_own on public.progress_ob for update to authenticated using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create policy ob_delete_own on public.progress_ob for delete to authenticated using ((select auth.uid()) = user_id);

revoke all on public.progress_ob from anon;
grant select, insert, update, delete on public.progress_ob to authenticated;
