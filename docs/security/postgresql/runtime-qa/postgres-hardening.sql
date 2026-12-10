
-- Authentication
ALTER SYSTEM SET password_encryption = 'scram-sha-256';
ALTER SYSTEM SET scram_iterations = 16384;
ALTER SYSTEM SET authentication_timeout = '15s';

-- Connection limits
ALTER SYSTEM SET max_connections = 60;
ALTER SYSTEM SET reserved_connections = 0;
ALTER SYSTEM SET superuser_reserved_connections = 3;

-- Memory and parallelism
ALTER SYSTEM SET shared_buffers = '128MB';
ALTER SYSTEM SET effective_cache_size = '512MB';
ALTER SYSTEM SET work_mem = '4MB';
ALTER SYSTEM SET maintenance_work_mem = '64MB';
ALTER SYSTEM SET temp_buffers = '8MB';
ALTER SYSTEM SET max_parallel_workers = 2;
ALTER SYSTEM SET max_parallel_workers_per_gather = 1;

-- Logging
ALTER SYSTEM SET log_destination = 'stderr';
ALTER SYSTEM SET logging_collector = 'off';
ALTER SYSTEM SET log_connections = 'authentication,authorization';
ALTER SYSTEM SET log_disconnections = 'on';
ALTER SYSTEM SET log_statement = 'none';
ALTER SYSTEM SET log_duration = 'off';
ALTER SYSTEM SET log_min_duration_statement = -1;
ALTER SYSTEM SET log_min_duration_sample = -1;
ALTER SYSTEM SET log_transaction_sample_rate = 0;
ALTER SYSTEM SET log_parameter_max_length = 0;
ALTER SYSTEM SET log_parameter_max_length_on_error = 0;
ALTER SYSTEM SET log_min_error_statement = 'panic';
ALTER SYSTEM SET log_error_verbosity = 'terse';
ALTER SYSTEM SET log_lock_waits = 'off';
ALTER SYSTEM SET log_checkpoints = 'on';
ALTER SYSTEM SET log_line_prefix = '%m [%p] db=%d user=%u sqlstate=%e ';

-- Role-specific configuration
BEGIN;

ALTER ROLE heykids_app CONNECTION LIMIT 45;
ALTER ROLE heykids_migrator CONNECTION LIMIT 2;

ALTER ROLE heykids_app SET statement_timeout = '30s';
ALTER ROLE heykids_app SET lock_timeout = '10s';
ALTER ROLE heykids_app SET transaction_timeout = '60s';
ALTER ROLE heykids_app SET idle_in_transaction_session_timeout = '30s';

COMMIT;
