-- 0001 land schema: users, farms, fields (docs/ARCHITECTURE.md §8, now implemented behind a flag).
CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TYPE land_class AS ENUM ('agricultural_field','pasture','orchard','greenhouse','other');
CREATE TYPE crop_type  AS ENUM ('wheat','barley','maize','potatoes','cotton','rice','alfalfa','vegetables','grassland','other');
CREATE TYPE irrigation_method AS ENUM ('none','furrow','flood','sprinkler','drip','unknown');
CREATE TYPE boundary_source AS ENUM ('drawn','imported');

CREATE TABLE app_user (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  issuer      text NOT NULL,
  subject     text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (issuer, subject)
);

CREATE TABLE farm (
  id          uuid PRIMARY KEY,
  owner_id    uuid NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
  name        varchar(120) NOT NULL CHECK (length(btrim(name)) > 0),
  created_at  timestamptz NOT NULL,
  updated_at  timestamptz NOT NULL,
  UNIQUE (id, owner_id)
);
CREATE INDEX farm_owner_idx ON farm (owner_id);

CREATE TABLE field (
  id              uuid PRIMARY KEY,
  owner_id        uuid NOT NULL REFERENCES app_user(id) ON DELETE CASCADE,
  farm_id         uuid NOT NULL,
  name            varchar(120) NOT NULL CHECK (length(btrim(name)) > 0),
  land_class      land_class NOT NULL,
  crop            crop_type NOT NULL,
  planting_date   date,
  irrigation      irrigation_method NOT NULL,
  notes           varchar(2000) NOT NULL DEFAULT '',
  boundary        geometry(Polygon, 4326) NOT NULL
                  CHECK (ST_IsValid(boundary) AND ST_NumInteriorRings(boundary) = 0 AND NOT ST_IsEmpty(boundary)),
  boundary_source boundary_source NOT NULL,
  area_m2         double precision GENERATED ALWAYS AS (ST_Area(boundary::geography)) STORED,
  schema_version  smallint NOT NULL DEFAULT 1,
  created_at      timestamptz NOT NULL,
  updated_at      timestamptz NOT NULL,
  -- A field's farm must belong to the same owner. A plain FK on farm_id would not enforce this:
  -- foreign-key checks bypass row-level security.
  FOREIGN KEY (farm_id, owner_id) REFERENCES farm (id, owner_id) ON DELETE CASCADE
);
CREATE INDEX field_owner_idx    ON field (owner_id);
CREATE INDEX field_farm_idx     ON field (farm_id);
CREATE INDEX field_boundary_gix ON field USING GIST (boundary);
