-- Sectors, suites and products (decided 28 Nov 2026; PRD, "Sectors, suites and products").
-- Runs on Cloudflare D1 and on plain SQLite, after 0007. Safe to re-apply.
--
-- A sector holds suites, a suite holds products, and a product is what a product page covers.
-- Products are peers: the MVP's parent "deposits" over CASA and term deposits is retired, its
-- row left in place (rows in D1 may still point at it until the next deploy) but given no place,
-- so no screen shows it. A product with no place is not in the taxonomy.
-- The whole map is listed, covered or not: a product that no topic map or change entry
-- names is shown greyed out as not covered yet.
CREATE TABLE IF NOT EXISTS sector (
  id       INTEGER PRIMARY KEY,
  name     TEXT NOT NULL UNIQUE,
  position INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS suite (
  id        INTEGER PRIMARY KEY,
  name      TEXT NOT NULL UNIQUE,
  sector_id INTEGER NOT NULL REFERENCES sector(id),
  position  INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS suite_sector ON suite (sector_id);

CREATE TABLE IF NOT EXISTS product_place (
  product_id INTEGER PRIMARY KEY REFERENCES product(id),
  suite_id   INTEGER NOT NULL REFERENCES suite(id),
  position   INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS product_place_suite ON product_place (suite_id);

-- One topic-map rule can give its paragraphs several products (a definition that applies to
-- CASA and to term deposits). topic_map holds the first; this table holds the others.
CREATE TABLE IF NOT EXISTS topic_map_also (
  document_id INTEGER NOT NULL REFERENCES document(id),
  para_id     TEXT NOT NULL,
  product_id  INTEGER NOT NULL REFERENCES product(id),
  PRIMARY KEY (document_id, para_id, product_id)
);
CREATE INDEX IF NOT EXISTS topic_map_also_product ON topic_map_also (product_id);

UPDATE product SET parent_id = NULL WHERE parent_id IS NOT NULL;

-- One row per statement: D1 refuses a long compound SELECT ("too many terms in compound SELECT"),
-- which plain SQLite allows, so the seed rows are not joined with UNION ALL.
INSERT OR IGNORE INTO sector (name, position) VALUES ('banking', 1);
INSERT OR IGNORE INTO sector (name, position) VALUES ('broking', 2);
INSERT OR IGNORE INTO sector (name, position) VALUES ('wealth and asset management', 3);
INSERT OR IGNORE INTO sector (name, position) VALUES ('across all sectors', 4);

INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'casa', id, 1 FROM sector WHERE name = 'banking';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'deposits', id, 2 FROM sector WHERE name = 'banking';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'loans', id, 3 FROM sector WHERE name = 'banking';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'cards', id, 4 FROM sector WHERE name = 'banking';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'payments', id, 5 FROM sector WHERE name = 'banking';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'trade finance', id, 6 FROM sector WHERE name = 'banking';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'fx', id, 7 FROM sector WHERE name = 'banking';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'third-party products', id, 8 FROM sector WHERE name = 'banking';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'stock broking', id, 1 FROM sector WHERE name = 'broking';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'depository participants', id, 2 FROM sector WHERE name = 'broking';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'commodity broking', id, 3 FROM sector WHERE name = 'broking';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'mutual funds', id, 1 FROM sector WHERE name = 'wealth and asset management';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'portfolio management', id, 2 FROM sector WHERE name = 'wealth and asset management';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'investment advisers', id, 3 FROM sector WHERE name = 'wealth and asset management';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'alternative investment funds', id, 4 FROM sector WHERE name = 'wealth and asset management';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'distribution', id, 5 FROM sector WHERE name = 'wealth and asset management';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'kyc and aml', id, 1 FROM sector WHERE name = 'across all sectors';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'cyber and it', id, 2 FROM sector WHERE name = 'across all sectors';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'outsourcing', id, 3 FROM sector WHERE name = 'across all sectors';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'customer service and grievances', id, 4 FROM sector WHERE name = 'across all sectors';
INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT 'regulatory reporting', id, 5 FROM sector WHERE name = 'across all sectors';

-- Products, each in one suite. A suite with one product of the same name shows as that product.
INSERT OR IGNORE INTO product (name) VALUES ('casa');
INSERT OR IGNORE INTO product (name) VALUES ('term deposits');
INSERT OR IGNORE INTO product (name) VALUES ('loans');
INSERT OR IGNORE INTO product (name) VALUES ('cards');
INSERT OR IGNORE INTO product (name) VALUES ('upi');
INSERT OR IGNORE INTO product (name) VALUES ('neft');
INSERT OR IGNORE INTO product (name) VALUES ('rtgs');
INSERT OR IGNORE INTO product (name) VALUES ('imps');
INSERT OR IGNORE INTO product (name) VALUES ('nach');
INSERT OR IGNORE INTO product (name) VALUES ('bbps');
INSERT OR IGNORE INTO product (name) VALUES ('trade finance');
INSERT OR IGNORE INTO product (name) VALUES ('fx');
INSERT OR IGNORE INTO product (name) VALUES ('third-party products');
INSERT OR IGNORE INTO product (name) VALUES ('stock broking');
INSERT OR IGNORE INTO product (name) VALUES ('depository participants');
INSERT OR IGNORE INTO product (name) VALUES ('commodity broking');
INSERT OR IGNORE INTO product (name) VALUES ('mutual funds');
INSERT OR IGNORE INTO product (name) VALUES ('portfolio management');
INSERT OR IGNORE INTO product (name) VALUES ('investment advisers');
INSERT OR IGNORE INTO product (name) VALUES ('alternative investment funds');
INSERT OR IGNORE INTO product (name) VALUES ('distribution');
INSERT OR IGNORE INTO product (name) VALUES ('kyc and aml');
INSERT OR IGNORE INTO product (name) VALUES ('cyber and it');
INSERT OR IGNORE INTO product (name) VALUES ('outsourcing');
INSERT OR IGNORE INTO product (name) VALUES ('customer service and grievances');
INSERT OR IGNORE INTO product (name) VALUES ('regulatory reporting');

INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'casa' AND s.name = 'casa';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'term deposits' AND s.name = 'deposits';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'loans' AND s.name = 'loans';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'cards' AND s.name = 'cards';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'upi' AND s.name = 'payments';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 2 FROM product p, suite s WHERE p.name = 'neft' AND s.name = 'payments';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 3 FROM product p, suite s WHERE p.name = 'rtgs' AND s.name = 'payments';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 4 FROM product p, suite s WHERE p.name = 'imps' AND s.name = 'payments';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 5 FROM product p, suite s WHERE p.name = 'nach' AND s.name = 'payments';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 6 FROM product p, suite s WHERE p.name = 'bbps' AND s.name = 'payments';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'trade finance' AND s.name = 'trade finance';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'fx' AND s.name = 'fx';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'third-party products' AND s.name = 'third-party products';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'stock broking' AND s.name = 'stock broking';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'depository participants' AND s.name = 'depository participants';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'commodity broking' AND s.name = 'commodity broking';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'mutual funds' AND s.name = 'mutual funds';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'portfolio management' AND s.name = 'portfolio management';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'investment advisers' AND s.name = 'investment advisers';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'alternative investment funds' AND s.name = 'alternative investment funds';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'distribution' AND s.name = 'distribution';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'kyc and aml' AND s.name = 'kyc and aml';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'cyber and it' AND s.name = 'cyber and it';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'outsourcing' AND s.name = 'outsourcing';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'customer service and grievances' AND s.name = 'customer service and grievances';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 1 FROM product p, suite s WHERE p.name = 'regulatory reporting' AND s.name = 'regulatory reporting';
