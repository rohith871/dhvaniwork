CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  phone VARCHAR(15) UNIQUE NOT NULL,
  role VARCHAR(10) NOT NULL CHECK (role IN ('worker', 'owner')),
  name VARCHAR(100),
  language VARCHAR(10) DEFAULT 'hi',
  skill_primary VARCHAR(50),
  area VARCHAR(100),
  district VARCHAR(100),
  state VARCHAR(50),
  max_travel_radius_km INT DEFAULT 15 CHECK (max_travel_radius_km > 0),
  lat DECIMAL(9, 6),
  lng DECIMAL(9, 6),
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS call_sessions (
  session_id VARCHAR(64) PRIMARY KEY,
  phone VARCHAR(15) NOT NULL,
  role VARCHAR(10) NOT NULL CHECK (role IN ('worker', 'owner')),
  flow_type VARCHAR(20) NOT NULL CHECK (flow_type IN ('worker_job', 'owner_job', 'payment')),
  state VARCHAR(32) NOT NULL,
  language VARCHAR(10) DEFAULT 'hi',
  retry_count INT DEFAULT 0 CHECK (retry_count >= 0),
  slots_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  status VARCHAR(20) DEFAULT 'active' CHECK (status IN ('active', 'completed', 'abandoned')),
  updated_at TIMESTAMPTZ DEFAULT now(),
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS jobs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id UUID NOT NULL REFERENCES users(id),
  work_type VARCHAR(50) NOT NULL,
  seats_total INT NOT NULL CHECK (seats_total >= 1),
  seats_filled INT NOT NULL DEFAULT 0 CHECK (seats_filled >= 0 AND seats_filled <= seats_total),
  area VARCHAR(100) NOT NULL,
  district VARCHAR(100) NOT NULL,
  state VARCHAR(50) NOT NULL,
  location_text VARCHAR(200) NOT NULL,
  lat DECIMAL(9, 6),
  lng DECIMAL(9, 6),
  work_date DATE NOT NULL,
  start_time TIME NOT NULL,
  wage_per_day INT NOT NULL CHECK (wage_per_day > 0),
  food_provided BOOLEAN DEFAULT false,
  transport_provided BOOLEAN DEFAULT false,
  status VARCHAR(20) DEFAULT 'open' CHECK (status IN ('open', 'matched', 'completed', 'cancelled')),
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS applications (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id UUID NOT NULL REFERENCES jobs(id),
  worker_id UUID NOT NULL REFERENCES users(id),
  status VARCHAR(20) DEFAULT 'interested' CHECK (status IN ('interested', 'hired', 'rejected', 'completed')),
  callback_attempts INT DEFAULT 0 CHECK (callback_attempts >= 0),
  last_callback_at TIMESTAMPTZ,
  applied_at TIMESTAMPTZ DEFAULT now(),
  hired_at TIMESTAMPTZ,
  UNIQUE (job_id, worker_id)
);

CREATE TABLE IF NOT EXISTS attendance (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  application_id UUID UNIQUE NOT NULL REFERENCES applications(id),
  check_in_time TIMESTAMPTZ DEFAULT now(),
  check_in_method VARCHAR(10) DEFAULT 'voice',
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS payments (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  application_id UUID UNIQUE NOT NULL REFERENCES applications(id),
  amount INT NOT NULL CHECK (amount > 0),
  status VARCHAR(20) DEFAULT 'pending' CHECK (status IN ('pending', 'confirmed', 'disputed')),
  confirmed_by_worker BOOLEAN DEFAULT false,
  confirmed_by_owner BOOLEAN DEFAULT false,
  upi_link VARCHAR(500),
  upi_txn_id VARCHAR(100),
  created_at TIMESTAMPTZ DEFAULT now(),
  confirmed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS disputes (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  payment_id UUID NOT NULL REFERENCES payments(id),
  raised_by_role VARCHAR(10) CHECK (raised_by_role IN ('worker', 'owner')),
  reason TEXT NOT NULL,
  status VARCHAR(20) DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'escalated')),
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS work_history (
  worker_id UUID PRIMARY KEY REFERENCES users(id),
  total_jobs INT DEFAULT 0 CHECK (total_jobs >= 0),
  total_earnings INT DEFAULT 0 CHECK (total_earnings >= 0),
  avg_rating DECIMAL(3, 2) DEFAULT 0.00,
  last_work_date DATE
);

CREATE TABLE IF NOT EXISTS sms_logs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  recipient_phone VARCHAR(15) NOT NULL,
  role VARCHAR(10),
  message TEXT NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_jobs_geo_status ON jobs (state, district, area, work_date, status);
CREATE INDEX IF NOT EXISTS idx_applications_job_worker ON applications (job_id, worker_id);
CREATE INDEX IF NOT EXISTS idx_call_sessions_phone ON call_sessions (phone, status);

CREATE TABLE IF NOT EXISTS complaints (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  application_id UUID NOT NULL REFERENCES applications(id),
  employer_phone VARCHAR(15) NOT NULL,
  worker_phone VARCHAR(15) NOT NULL,
  kind VARCHAR(20) NOT NULL CHECK (kind IN ('not_paid', 'fee_demanded', 'other')),
  work_type VARCHAR(50),
  created_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (application_id, kind)
);
CREATE INDEX IF NOT EXISTS idx_complaints_employer ON complaints (employer_phone);
