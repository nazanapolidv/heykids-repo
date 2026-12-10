REVOKE EXECUTE ON FUNCTION
    public.audit_auditevent_append_only_guard_fn(),
    public.families_guardian_grace_immutable_fn()
FROM PUBLIC;

ALTER DEFAULT PRIVILEGES FOR ROLE heykids_owner
    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
