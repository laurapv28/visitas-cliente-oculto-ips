create extension if not exists pgcrypto;
create table if not exists public.visitas_users (
 id uuid primary key default gen_random_uuid(), username text unique not null,
 display_name text not null, salt text not null, password_hash text not null,
 iterations integer not null default 310000, active boolean not null default true,
 created_at timestamptz not null default now()
);
create table if not exists public.visitas_registros (
 id uuid primary key default gen_random_uuid(), fecha_actividad date not null,
 codigo_ips text not null, razon_social text not null, nombre_sede text not null,
 tipo_ips text not null check (tipo_ips in ('IPS exclusiva','IPS primaria')),
 regional text not null, zonal text not null, servicio text not null,
 tipo_actividad text not null check (tipo_actividad in ('Cliente Oculto','Visita')),
 usuario text not null, usuario_nombre text not null, payload jsonb not null default '{}'::jsonb,
 created_at timestamptz not null default now()
);
create index if not exists idx_visitas_fecha on public.visitas_registros(fecha_actividad);
create index if not exists idx_visitas_codigo on public.visitas_registros(codigo_ips);
create index if not exists idx_visitas_actividad on public.visitas_registros(tipo_actividad);
create index if not exists idx_visitas_region_zona on public.visitas_registros(regional,zonal);
alter table public.visitas_users enable row level security;
alter table public.visitas_registros enable row level security;
insert into storage.buckets(id,name,public) values('visitas-ips','visitas-ips',false) on conflict(id) do nothing;
