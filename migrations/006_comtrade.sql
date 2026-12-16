ALTER TABLE trade.sources DROP CONSTRAINT sources_endpoint_check,
  ADD CONSTRAINT sources_endpoint_check CHECK (
    endpoint LIKE 'https://api.wto.org/%' OR
    (name='comtrade' AND endpoint='https://comtradeapi.un.org/public/v1/preview/C/A/HS')
  );
INSERT INTO trade.sources(name,endpoint) VALUES
 ('comtrade','https://comtradeapi.un.org/public/v1/preview/C/A/HS');
