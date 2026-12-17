INSERT INTO accounts(owner,name) VALUES ('E102','Avery Linden'),('E101','Mira Vale') ON CONFLICT DO NOTHING;
INSERT INTO balances VALUES ('E102',2026,'annual',24,12,true), ('E101',2026,'annual',24,21,true), ('E102',2026,'sick',8,1,false) ON CONFLICT DO NOTHING;
INSERT INTO equipment VALUES ('LT-203','E102','ThinkPad T14 Gen 4','Laptop','2027-06-30'),('HS-154','E102','Jabra Evolve2 40','Headset',NULL),('LT-205','E101','Latitude 5440','Laptop','2027-04-14') ON CONFLICT DO NOTHING;

