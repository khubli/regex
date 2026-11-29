-- Two payments products for RBI's payments Directions (29 Nov 2026; PRD, "Next products").
-- Runs on Cloudflare D1 and on plain SQLite, after 0009. Safe to re-apply.
--
-- Domestic money transfer: cash pay-out to people without an account and cash pay-in to an
-- account, through banks, business correspondents and payment system operators (RBI's Domestic
-- Money Transfer Directions). E-mandates: recurring payments on cards, prepaid instruments and
-- UPI (RBI's E-mandate Framework). BBPS already has its place.
INSERT OR IGNORE INTO product (name) VALUES ('money transfer');
INSERT OR IGNORE INTO product (name) VALUES ('e-mandates');

INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 7 FROM product p, suite s WHERE p.name = 'money transfer' AND s.name = 'payments';
INSERT OR IGNORE INTO product_place (product_id, suite_id, position)
  SELECT p.id, s.id, 8 FROM product p, suite s WHERE p.name = 'e-mandates' AND s.name = 'payments';
