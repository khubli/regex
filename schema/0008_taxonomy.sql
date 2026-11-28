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

INSERT OR IGNORE INTO sector (name, position) VALUES
  ('banking', 1), ('broking', 2), ('wealth and asset management', 3), ('across all sectors', 4);

INSERT OR IGNORE INTO suite (name, sector_id, position) SELECT v.name, s.id, v.position FROM (
            SELECT 'banking' AS sector, 'casa' AS name, 1 AS position
  UNION ALL SELECT 'banking', 'deposits', 2
  UNION ALL SELECT 'banking', 'loans', 3
  UNION ALL SELECT 'banking', 'cards', 4
  UNION ALL SELECT 'banking', 'payments', 5
  UNION ALL SELECT 'banking', 'trade finance', 6
  UNION ALL SELECT 'banking', 'fx', 7
  UNION ALL SELECT 'banking', 'third-party products', 8
  UNION ALL SELECT 'broking', 'stock broking', 1
  UNION ALL SELECT 'broking', 'depository participants', 2
  UNION ALL SELECT 'broking', 'commodity broking', 3
  UNION ALL SELECT 'wealth and asset management', 'mutual funds', 1
  UNION ALL SELECT 'wealth and asset management', 'portfolio management', 2
  UNION ALL SELECT 'wealth and asset management', 'investment advisers', 3
  UNION ALL SELECT 'wealth and asset management', 'alternative investment funds', 4
  UNION ALL SELECT 'wealth and asset management', 'distribution', 5
  UNION ALL SELECT 'across all sectors', 'kyc and aml', 1
  UNION ALL SELECT 'across all sectors', 'cyber and it', 2
  UNION ALL SELECT 'across all sectors', 'outsourcing', 3
  UNION ALL SELECT 'across all sectors', 'customer service and grievances', 4
  UNION ALL SELECT 'across all sectors', 'regulatory reporting', 5
) v JOIN sector s ON s.name = v.sector;

-- Products, each in one suite. A suite with one product of the same name shows as that product.
INSERT OR IGNORE INTO product (name) VALUES
  ('casa'), ('term deposits'), ('loans'), ('cards'), ('upi'), ('neft'), ('rtgs'), ('imps'), ('nach'), ('bbps'),
  ('trade finance'), ('fx'), ('third-party products'),
  ('stock broking'), ('depository participants'), ('commodity broking'),
  ('mutual funds'), ('portfolio management'), ('investment advisers'), ('alternative investment funds'), ('distribution'),
  ('kyc and aml'), ('cyber and it'), ('outsourcing'), ('customer service and grievances'), ('regulatory reporting');

INSERT OR IGNORE INTO product_place (product_id, suite_id, position) SELECT p.id, s.id, v.position FROM (
            SELECT 'casa' AS suite, 'casa' AS product, 1 AS position
  UNION ALL SELECT 'deposits', 'term deposits', 1
  UNION ALL SELECT 'loans', 'loans', 1
  UNION ALL SELECT 'cards', 'cards', 1
  UNION ALL SELECT 'payments', 'upi', 1
  UNION ALL SELECT 'payments', 'neft', 2
  UNION ALL SELECT 'payments', 'rtgs', 3
  UNION ALL SELECT 'payments', 'imps', 4
  UNION ALL SELECT 'payments', 'nach', 5
  UNION ALL SELECT 'payments', 'bbps', 6
  UNION ALL SELECT 'trade finance', 'trade finance', 1
  UNION ALL SELECT 'fx', 'fx', 1
  UNION ALL SELECT 'third-party products', 'third-party products', 1
  UNION ALL SELECT 'stock broking', 'stock broking', 1
  UNION ALL SELECT 'depository participants', 'depository participants', 1
  UNION ALL SELECT 'commodity broking', 'commodity broking', 1
  UNION ALL SELECT 'mutual funds', 'mutual funds', 1
  UNION ALL SELECT 'portfolio management', 'portfolio management', 1
  UNION ALL SELECT 'investment advisers', 'investment advisers', 1
  UNION ALL SELECT 'alternative investment funds', 'alternative investment funds', 1
  UNION ALL SELECT 'distribution', 'distribution', 1
  UNION ALL SELECT 'kyc and aml', 'kyc and aml', 1
  UNION ALL SELECT 'cyber and it', 'cyber and it', 1
  UNION ALL SELECT 'outsourcing', 'outsourcing', 1
  UNION ALL SELECT 'customer service and grievances', 'customer service and grievances', 1
  UNION ALL SELECT 'regulatory reporting', 'regulatory reporting', 1
) v JOIN suite s ON s.name = v.suite JOIN product p ON p.name = v.product;
