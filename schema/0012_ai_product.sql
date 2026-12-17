-- AI and model risk, a product of its own (17 Dec 2026), for RBI's Guidance on Regulatory Principles for
-- Model Risk Management, 2026 and its Guidance on Responsible Adoption of Artificial Intelligence in the
-- Financial Sector, 2026. Placed in its own suite under Across all sectors, beside Cyber and IT.
-- Runs on Cloudflare D1 and on plain SQLite, after 0011. Safe to re-apply.
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'ai and model risk', id, 6 FROM sector WHERE name = 'across all sectors';
INSERT OR IGNORE INTO product (name) VALUES ('ai and model risk');
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'ai and model risk' AND s.name = 'ai and model risk';
