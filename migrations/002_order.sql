ALTER TABLE trade.members ADD COLUMN ordinal integer CHECK (ordinal >= 0);
