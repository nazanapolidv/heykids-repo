CREATE FUNCTION public.heykids_immutable_update_guard_fn()
RETURNS trigger
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog
AS $$
BEGIN
    RAISE EXCEPTION 'Historical record is immutable'
        USING ERRCODE = '23514';
    RETURN NULL;
END;
$$;

REVOKE EXECUTE ON FUNCTION
    public.heykids_immutable_update_guard_fn()
FROM PUBLIC;

CREATE TRIGGER heykids_immutable_update_guard
BEFORE UPDATE ON public.alerts_alert
FOR EACH STATEMENT
EXECUTE FUNCTION
    public.heykids_immutable_update_guard_fn();

CREATE TRIGGER heykids_immutable_update_guard
BEFORE UPDATE ON public.contacts_adultcontactoperation
FOR EACH STATEMENT
EXECUTE FUNCTION
    public.heykids_immutable_update_guard_fn();

CREATE TRIGGER heykids_immutable_update_guard
BEFORE UPDATE ON public.contacts_contactpair
FOR EACH STATEMENT
EXECUTE FUNCTION
    public.heykids_immutable_update_guard_fn();

CREATE TRIGGER heykids_immutable_update_guard
BEFORE UPDATE ON public.messaging_conversationkey
FOR EACH STATEMENT
EXECUTE FUNCTION
    public.heykids_immutable_update_guard_fn();

CREATE TRIGGER heykids_immutable_update_guard
BEFORE UPDATE ON public.messaging_message
FOR EACH STATEMENT
EXECUTE FUNCTION
    public.heykids_immutable_update_guard_fn();

CREATE TRIGGER heykids_immutable_update_guard
BEFORE UPDATE ON public.moderation_moderationdecision
FOR EACH STATEMENT
EXECUTE FUNCTION
    public.heykids_immutable_update_guard_fn();

CREATE TRIGGER heykids_immutable_update_guard
BEFORE UPDATE ON public.risk_riskassessment
FOR EACH STATEMENT
EXECUTE FUNCTION
    public.heykids_immutable_update_guard_fn();

CREATE TRIGGER heykids_immutable_update_guard
BEFORE UPDATE ON public.risk_riskevidence
FOR EACH STATEMENT
EXECUTE FUNCTION
    public.heykids_immutable_update_guard_fn();
