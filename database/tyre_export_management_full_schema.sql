-- ============================================================
-- OLD TYRE EXPORT MANAGEMENT SYSTEM
-- FULL & CLEAN COMBINED DATABASE SCHEMA
-- PostgreSQL | SINGLE RUN | PRODUCTION READY
-- ============================================================

BEGIN;

CREATE USER tyre_admin WITH PASSWORD 'admin123';

-- ============================================================
-- DROP TABLES
-- ============================================================
DROP TABLE IF EXISTS transactions CASCADE;
DROP TABLE IF EXISTS exports CASCADE;
DROP TABLE IF EXISTS processing CASCADE;
DROP TABLE IF EXISTS stock CASCADE;
DROP TABLE IF EXISTS tyre_purchases CASCADE;
DROP TABLE IF EXISTS agents CASCADE;
DROP TABLE IF EXISTS financials CASCADE;
DROP TABLE IF EXISTS pricing_config CASCADE;
DROP TABLE IF EXISTS users CASCADE;

-- ============================================================
-- DROP ENUM TYPES
-- ============================================================
DROP TYPE IF EXISTS tyre_type_enum CASCADE;
DROP TYPE IF EXISTS stock_stage_enum CASCADE;
DROP TYPE IF EXISTS transaction_type_enum CASCADE;
DROP TYPE IF EXISTS gst_status_enum CASCADE;
DROP TYPE IF EXISTS export_status_enum CASCADE;

-- ============================================================
-- ENUM DEFINITIONS
-- ============================================================
CREATE TYPE tyre_type_enum AS ENUM ('bike', 'car', 'others');
CREATE TYPE stock_stage_enum AS ENUM ('raw', 'cut', 'exported');
CREATE TYPE transaction_type_enum AS ENUM ('inflow', 'outflow');
CREATE TYPE gst_status_enum AS ENUM ('calculated', 'filed', 'received');

CREATE TYPE export_status_enum AS ENUM (
    'export_initiated',
    'stock_received_and_validated',
    'payment_pending_excluding_gst',
    'payment_received_excluding_gst',
    'gst_filing_pending',
    'gst_submitted',
    'awaiting_seller_settlement',
    'gst_payment_received',
    'export_completed'
);

-- ============================================================
-- USERS
-- ============================================================
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(100) UNIQUE NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    hashed_password VARCHAR(255) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_users_username ON users(username);
CREATE INDEX idx_users_email ON users(email);

-- ============================================================
-- AGENTS
-- ============================================================
CREATE TABLE agents (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    phone VARCHAR(20),
    allocated_funds NUMERIC(15,2) DEFAULT 0,
    used_amount NUMERIC(15,2) DEFAULT 0,
    balance NUMERIC(15,2) DEFAULT 0,
    outstanding NUMERIC(15,2) DEFAULT 0,
    last_transaction_date TIMESTAMP,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_agents_name ON agents(name);
CREATE INDEX idx_agents_active ON agents(is_active);

-- ============================================================
-- TYRE PURCHASES
-- ============================================================
CREATE TABLE tyre_purchases (
    id SERIAL PRIMARY KEY,
    agent_id INTEGER NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    tyre_type tyre_type_enum NOT NULL,
    tyre_count INTEGER DEFAULT 0,
    weight NUMERIC(10,2) NOT NULL,
    price_per_kg NUMERIC(10,2) NOT NULL,
    total_value NUMERIC(15,2) NOT NULL,
    purchase_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    notes TEXT
);

CREATE INDEX idx_purchases_agent ON tyre_purchases(agent_id);
CREATE INDEX idx_purchases_date ON tyre_purchases(purchase_date);
CREATE INDEX idx_purchases_type ON tyre_purchases(tyre_type);

-- ============================================================
-- STOCK
-- ============================================================
CREATE TABLE stock (
    id SERIAL PRIMARY KEY,
    tyre_type tyre_type_enum NOT NULL,
    stage stock_stage_enum NOT NULL,
    weight NUMERIC(10,2) DEFAULT 0,
    value NUMERIC(15,2) DEFAULT 0,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT unique_stock UNIQUE (tyre_type, stage)
);

-- ============================================================
-- PROCESSING
-- ============================================================
CREATE TABLE processing (
    id SERIAL PRIMARY KEY,
    weight_processed NUMERIC(10,2) NOT NULL,
    cutting_cost_per_kg NUMERIC(10,2) NOT NULL,
    loading_cost_per_kg NUMERIC(10,2) NOT NULL,
    transport_cost_per_kg NUMERIC(10,2) NOT NULL,
    total_cost NUMERIC(15,2) NOT NULL,
    processing_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    notes TEXT
);

-- ============================================================
-- EXPORTS
-- ============================================================
CREATE TABLE exports (
    id SERIAL PRIMARY KEY,
    export_date TIMESTAMP NOT NULL,
    vehicle_number VARCHAR(50) NOT NULL,
    weight NUMERIC(10,2) NOT NULL,
    price_per_kg NUMERIC(10,2) NOT NULL,
    taxable_amount NUMERIC(15,2) NOT NULL,
    gst_percentage NUMERIC(5,2) DEFAULT 5.0,
    gst_amount NUMERIC(15,2) NOT NULL,
    total_invoice NUMERIC(15,2) NOT NULL,
    seller_paid_amount NUMERIC(15,2) DEFAULT 0,
    gst_status gst_status_enum DEFAULT 'calculated',
    gst_filing_date TIMESTAMP,
    gst_receipt_number VARCHAR(100),
    gst_collection_date TIMESTAMP,
    gst_receipt_file_path VARCHAR(500),
    seller_name VARCHAR(255),
    seller_contact VARCHAR(100),
    loading_cost NUMERIC(15,2) DEFAULT 0,
    transport_cost NUMERIC(15,2) DEFAULT 0,
    total_export_cost NUMERIC(15,2) DEFAULT 0,
    actual_amount NUMERIC(15,2),
    status_comment TEXT,
    export_status export_status_enum DEFAULT 'export_initiated',
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- TRANSACTIONS
-- ============================================================
CREATE TABLE transactions (
    id SERIAL PRIMARY KEY,
    transaction_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    transaction_type transaction_type_enum NOT NULL,
    category VARCHAR(100) NOT NULL,
    amount NUMERIC(15,2) NOT NULL,
    description TEXT,
    balance_after NUMERIC(15,2) NOT NULL,
    reference_id INTEGER,
    reference_type VARCHAR(50),
    created_by INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- FINANCIALS
-- ============================================================
CREATE TABLE financials (
    id SERIAL PRIMARY KEY,
    total_investment NUMERIC(15,2) DEFAULT 0,
    current_capital NUMERIC(15,2) DEFAULT 0,
    total_revenue NUMERIC(15,2) DEFAULT 0,
    total_expenses NUMERIC(15,2) DEFAULT 0,
    net_profit NUMERIC(15,2) DEFAULT 0,
    gst_pending NUMERIC(15,2) DEFAULT 0,
    agent_purchase_amount NUMERIC(15,2) DEFAULT 0,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================
-- PRICING CONFIG
-- ============================================================
CREATE TABLE pricing_config (
    id SERIAL PRIMARY KEY,
    tyre_type tyre_type_enum NOT NULL,
    purchase_price_per_kg NUMERIC(10,2) DEFAULT 10,
    cutting_cost_per_kg NUMERIC(10,2) DEFAULT 1,
    loading_cost_per_kg NUMERIC(10,2) DEFAULT 0.5,
    transport_cost_per_kg NUMERIC(10,2) DEFAULT 0.5,
    selling_price_per_kg NUMERIC(10,2) DEFAULT 14,
    gst_percentage NUMERIC(5,2) DEFAULT 5,
    is_active BOOLEAN DEFAULT TRUE,
    effective_from TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT unique_pricing UNIQUE (tyre_type, is_active)
);

-- ============================================================
-- UPDATED_AT TRIGGER
-- ============================================================
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = CURRENT_TIMESTAMP;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_users BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION update_updated_at();
CREATE TRIGGER trg_agents BEFORE UPDATE ON agents FOR EACH ROW EXECUTE FUNCTION update_updated_at();
CREATE TRIGGER trg_stock BEFORE UPDATE ON stock FOR EACH ROW EXECUTE FUNCTION update_updated_at();
CREATE TRIGGER trg_exports BEFORE UPDATE ON exports FOR EACH ROW EXECUTE FUNCTION update_updated_at();
CREATE TRIGGER trg_financials BEFORE UPDATE ON financials FOR EACH ROW EXECUTE FUNCTION update_updated_at();
CREATE TRIGGER trg_pricing BEFORE UPDATE ON pricing_config FOR EACH ROW EXECUTE FUNCTION update_updated_at();

-- ============================================================
-- DEFAULT DATA
-- ============================================================
INSERT INTO financials (total_investment, current_capital)
VALUES (500000, 500000);

INSERT INTO pricing_config (tyre_type) VALUES ('bike'), ('car');

INSERT INTO stock (tyre_type, stage) VALUES
('bike','raw'),('bike','cut'),('bike','exported'),
('car','raw'),('car','cut'),('car','exported');

-- ============================================================
-- PERMISSIONS
-- ============================================================
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO tyre_admin;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO tyre_admin;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO tyre_admin;

COMMIT;

-- ============================================================
-- END OF FILE
-- ============================================================
