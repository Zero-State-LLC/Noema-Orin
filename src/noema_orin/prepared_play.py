"""Opt-in receipt-backed play for a Controller with an authenticated scope."""

from contextlib import contextmanager

from noema_client.errors import FailureClass, NoemaProtocolError

from .outcome_memory import OutcomeJournal
from .scope import PersistenceScope


class PreparedJournalHooks:
    def __init__(self, client, scope, journal, adapter, lookup):
        self.expected_genesis_id = scope.genesis_id
        self.journal = journal
        self._scope = scope
        self._client = client
        self._lookup = lookup
        self._adapter = adapter

    def begin(self, observation):
        identity = observation.identity
        if identity is None or PersistenceScope(
            identity.world_id, identity.genesis_id, identity.profile, identity.protocol,
            identity.controller_id, identity.player_id,
        ) != self._scope:
            raise NoemaProtocolError("PREPARED_SCOPE_MISMATCH", "The active scope does not match the journal.",
                                     failure=FailureClass.PROTOCOL)
        last_receipt_sequence = max((row["sequence"] for row in self.journal.recovered_receipts), default=0)
        if identity.sequence < last_receipt_sequence:
            raise NoemaProtocolError("OBSERVATION_SEQUENCE_REGRESSED", "Observation precedes the journal's receipt.",
                                     failure=FailureClass.PROTOCOL)
        self.journal.begin_session()

    def stage(self, proposal, prepared):
        try:
            if self._adapter.outcome_journal is not self.journal:
                raise RuntimeError("the adapter changed journals during prepared play")
            self.journal.stage_prepared_proposal(self._adapter.take_prepared_attempt(), proposal, prepared)
        except (ValueError, RuntimeError) as error:
            raise NoemaProtocolError("PREPARED_JOURNAL_REJECTED", "Prepared action was not admitted to the journal.",
                                     failure=FailureClass.PROTOCOL) from error
        except OSError as error:
            raise NoemaProtocolError("PREPARED_JOURNAL_WRITE_FAILED", "Prepared action could not be stored.",
                                     failure=FailureClass.PROTOCOL) from error

    def confirm(self, result):
        current_outcome = {key: value for key, value in result.raw.items() if key != "_http_status"}
        if self.journal.settle_prepared(self._client, self._lookup, expected_outcome=current_outcome,
                                        require_visible=True):
            return self._client.observation
        return None


@contextmanager
def prepared_play_journal(client, root, scope: PersistenceScope, adapter, lookup):
    """Open the original receipt journal before allowing a Runner session."""
    from .players import PacedAdapter

    if client.transport_pref != "http":
        raise ValueError("prepared play requires explicit HTTP transport")
    inner = adapter.inner if isinstance(adapter, PacedAdapter) else adapter
    if not callable(getattr(inner, "take_prepared_attempt", None)):
        raise TypeError("prepared play requires a journal-aware Orin adapter")
    if getattr(inner, "phase2_enabled", False):
        raise NoemaProtocolError("PREPARED_PHASE2_BINDING_REQUIRED", "Phase II needs shared journal initialization.",
                                 failure=FailureClass.PROTOCOL)
    with OutcomeJournal.open_prepared(root, scope) as journal:
        if journal.prepared_pending and not journal.recover_prepared(client, lookup, require_visible=True):
            raise NoemaProtocolError("COMMAND_RECEIPT_MISSING", "Prepared action remains pending.",
                                     failure=FailureClass.COMMAND_RECEIPT_MISSING)
        previous = getattr(inner, "outcome_journal", None)
        inner.outcome_journal = journal
        try:
            yield PreparedJournalHooks(client, scope, journal, inner, lookup)
        finally:
            inner.outcome_journal = previous
