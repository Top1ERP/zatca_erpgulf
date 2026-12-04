"""Explicit server-side closure of legacy production paths during adoption.

Default-off compatibility policy, separate from native issuance enablement.
It neither activates an owner nor proves that older workers or HTTP calls have
stopped. Installed configuration/fleet adoption remains an operational gate.
"""

from .issuing_attempt import IssuingAttemptError


CONFIG = 'zatca_native_only'
REVIEW = 'Legacy ZATCA production issuance is disabled by this site policy. Complete the reviewed issuing-unit transition and use retained native issuance. No new legacy request was sent by this operation.'


class NativeOnlyError(IssuingAttemptError):
    def __init__(self, code):
        super().__init__(code)
        self.template = REVIEW
        self.args = (REVIEW,)


def _value(runtime):
    failed = False
    try:
        getter = getattr(getattr(runtime, 'conf', None), 'get', None)
        value = getter(CONFIG) if callable(getter) else None
    except Exception:
        failed = True
    # No raw configuration/loader exception becomes a public error context.
    # Unavailable configuration is not permission to reopen legacy sending.
    if failed:
        raise NativeOnlyError('native_only_configuration_unavailable')
    return value


def configured(runtime):
    """Inspect explicit policy before a legacy schema fast-path may return.

    Unknown values still require inspection. They must never behave like false
    simply because Python considers a malformed string or collection falsey.
    """
    value = _value(runtime)
    return not (value is None or value is False or type(value) is int and value == 0)


def enabled(runtime):
    value = _value(runtime)
    if value is None or value is False or type(value) is int and value == 0:
        return False
    if value is True or type(value) is int and value == 1:
        return True
    raise NativeOnlyError('native_only_configuration')


def reject_legacy_production(runtime):
    """Negative production guard; no DB transaction, record repair or transport.

    An owned producer proceeds only to the existing exact-payload handoff; it
    cannot obtain legacy HTTP permission. The native dispatcher has its own
    durable artifact/attempt/activation admission and actual sending adapter.
    """
    if not enabled(runtime):
        return
    from .native_preparation import active_preparation
    if active_preparation(runtime) is not None:
        return
    raise NativeOnlyError('native_only_owned_issuance_required')
