-- Turns on the "workload" reading (state of the inference service) on the devices
-- that run it, and pushes the new configuration to them (device-configuration
-- resends pending updates every minute). Edit the list if the devices change.
-- VPNNODE001 (production) does not run the service: it is not in the list.
--
--   docker compose exec -T postgresql psql -U postgres-sbc-pms -d db_sbc_pms < postgresql/scripts/activar_workload.sql

UPDATE DEVICE_READING_SETTINGS
SET PERIOD = 5, ACTIVE = TRUE
WHERE PARAMETER = 'workload'
  AND ID_DEVICE IN ('NODE001', 'NODE003', 'VPNNODE002');

INSERT INTO DEVICE_UPDATES (ID_DEVICE, HASH_UPDATE, ID_TYPE)
SELECT ID_DEVICE, substr(md5(random()::text), 1, 12), 'update'
FROM DEVICES WHERE ID_DEVICE IN ('NODE001', 'NODE003', 'VPNNODE002');

SELECT ID_DEVICE, PARAMETER, PERIOD, ACTIVE FROM DEVICE_READING_SETTINGS
WHERE PARAMETER = 'workload' ORDER BY ID_DEVICE;
